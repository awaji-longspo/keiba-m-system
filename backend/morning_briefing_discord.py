import os, sys, json, datetime, urllib.request, pathlib, duckdb

base_dir = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(base_dir))
sys.path.insert(0, str(base_dir / "src"))
import paper_trader as pt

def _load_webhook_url():
    for env_k in ("DISCORD_WEBHOOK_URL", "KEIBA_DISCORD_WEBHOOK"):
        if os.environ.get(env_k):
            return os.environ[env_k].strip()
    for p in [base_dir / ".env", base_dir.parent / ".env", base_dir / "config.json", base_dir / "data" / "discord_webhook.txt"]:
        if not p.exists():
            continue
        txt = p.read_text(encoding="utf-8", errors="ignore")
        if p.suffix == ".json":
            try:
                d = json.loads(txt)
                for k in ("discord_webhook_url", "webhook_url", "DISCORD_WEBHOOK_URL"):
                    if d.get(k):
                        return str(d[k]).strip()
            except Exception:
                pass
        elif p.suffix == ".txt":
            if txt.strip().startswith("http"):
                return txt.strip()
        else:
            for line in txt.splitlines():
                if "DISCORD" in line and "http" in line and "=" in line:
                    return line.split("=", 1)[1].strip().strip('"').strip("'")
    # race_day_daemon.py 等からフォールバック抽出
    for pyf in [base_dir / "race_day_daemon.py", base_dir / "pipeline_runner.py"]:
        if pyf.exists():
            import re
            m = re.search(r'https://discord(?:app)?\.com/api/webhooks/[A-Za-z0-9_\-/]+', pyf.read_text(encoding="utf-8", errors="ignore"))
            if m:
                return m.group(0)
    return ""

def send_discord_chunks(webhook_url: str, text: str):
    if not webhook_url:
        print("[WARN] Discord Webhook URL が見つかりません")
        return False
    chunks = []
    cur = ""
    for line in text.splitlines():
        if len(cur) + len(line) + 1 > 1900:
            chunks.append(cur)
            cur = line
        else:
            cur = f"{cur}\n{line}" if cur else line
    if cur:
        chunks.append(cur)
    for c in chunks:
        payload = json.dumps({"content": c}).encode("utf-8")
        req = urllib.request.Request(
            webhook_url,
            data=payload,
            headers={"Content-Type": "application/json", "User-Agent": "KeibaMSystem/1.0"}
        )
        with urllib.request.urlopen(req, timeout=15) as resp:
            _ = resp.read()
    return True

def run_morning_briefing(target_date: str = None, force: bool = False):
    if not target_date:
        target_date = datetime.date.today().strftime("%Y-%m-%d")
    db_path = base_dir / "data" / "keiba.duckdb"
    con = duckdb.connect(str(db_path), read_only=True)
    races = con.execute("""
        SELECT DISTINCT race_id, race_label, post_time
        FROM predictions
        WHERE race_date = ?
        ORDER BY post_time ASC, race_id ASC
    """, [target_date]).fetchall()

    if not races:
        con.close()
        print(f"[SKIP] {target_date} は開催日ではないため配信をスキップしました")
        return False

    picks_lines = []
    ticket_lines = []
    tot_yen = 0
    for rid, rlbl, ptime in races:
        rows_raw = con.execute("""
            SELECT e.horse_num, e.horse_id, COALESCE(p.live_odds, 0), COALESCE(p.prob, 0),
                   COALESCE(p.ev, 0), COALESCE(p.best_roi, 0), COALESCE(p.judge, ''),
                   COALESCE(p.reason, ''), COALESCE(p.m_score, 0), COALESCE(p.base_ability, 0),
                   COALESCE(p.race_label, ''), COALESCE(p.role_tag, 'NONE')
            FROM race_entries e
            LEFT JOIN predictions p ON e.race_id = p.race_id AND e.horse_id = p.horse_id
            WHERE e.race_id = ?
            ORDER BY e.horse_num
        """, [rid]).fetchall()
        rows = [{
            "race_id": rid, "hnum": int(hn), "horse_id": str(hid), "live_odds": float(od or 0),
            "prob": float(pr or 0), "ev": float(ev or 0), "best_roi": float(roi or 0),
            "judge": str(jg or ""), "reason": str(rs or ""), "m_score": float(ms or 0),
            "base_ability": float(ba or 0), "race_label": str(rlbl or ""), "role_tag": str(rt or "NONE")
        } for hn, hid, od, pr, ev, roi, jg, rs, ms, ba, rlbl, rt in rows_raw]
        for p in pt.select_race_bets(rid, rows):
            r = p["row"]
            st, _ = pt.calc_kelly_stake(100000, r["live_odds"], r["prob"], r["ev"], p["vec_score"], "中距離パターンC" in p["rule"], p["adj_mult"], p["rule"], r["m_score"], r["best_roi"])
            tot_yen += st
            hname = r["horse_id"].split(" (")[0]
            picks_lines.append(
                f"🔥 **{ptime} {rlbl}**｜**{r['hnum']}番 {hname}**\n"
                f" M指数:`{r['m_score']:.1f}` / オッズ:`{r['live_odds']:.1f}倍` / EV:`{r['ev']:.2f}` / 予定:`{st:,}円`\n"
                f" 根拠: {r['reason']}"
            )

    top_rows = con.execute("""
        SELECT post_time, race_label, hnum, horse_id, live_odds, ev, m_score, judge, reason
        FROM predictions
        WHERE race_date = ? AND hnum > 0 AND (m_score >= 65.0 OR ev >= 2.0)
        ORDER BY m_score DESC, ev DESC
        LIMIT 12
    """, [target_date]).fetchall()
    con.close()

    top_lines = []
    for t in top_rows:
        hname = str(t[3]).split(" (")[0]
        top_lines.append(
            f"・**{t[0]} {t[1]}**｜**{t[2]}番 {hname}** (M:`{t[6]:.1f}` / `{t[4]:.1f}倍` / EV:`{t[5]:.2f}`)\n"
            f" {t[8]}"
        )

    msg = (
        f"🏇 **【Keiba M-System 朝7時ブリーフィング】 {target_date}**\n"
        f"━━━━━━━━━━━━━━━━━━━━\n"
        f"📌 **本日の自動投票選出リスト（計{len(picks_lines)}頭 / 予定 {tot_yen:,}円）**\n\n"
        + ("\n\n".join(picks_lines) if picks_lines else "本日の自動投票選出馬はありません。")
        + "\n\n━━━━━━━━━━━━━━━━━━━━\n"
        + "🌟 **M指数上位 ＆ 高EV注目馬ピックアップ（M≧65 / EV≧2.0）**\n\n"
        + ("\n".join(top_lines) if top_lines else "該当馬なし")
    )

    wh = _load_webhook_url()
    ok = send_discord_chunks(wh, msg)
    print(f"[Discord Morning Briefing] target={target_date} sent={ok} picks={len(picks_lines)} top={len(top_lines)}")
    return ok

if __name__ == "__main__":
    d_arg = sys.argv[1] if len(sys.argv) > 1 else None
    run_morning_briefing(d_arg)
