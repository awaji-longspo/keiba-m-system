import json, sys, urllib.request
from pathlib import Path
import duckdb

base_dir = Path(__file__).resolve().parent
cfg_file = base_dir / "config_notify.json"

def send_discord_text(content: str, channel: str = "picks"):
    if not cfg_file.exists(): return
    cfg = json.loads(cfg_file.read_text(encoding="utf-8-sig"))
    url = (cfg.get("discord_admin_webhook_url", "") if channel == "admin" else cfg.get("discord_webhook_url", "")).strip() or cfg.get("discord_webhook_url", "").strip()
    if not url: return
    payload = {"username": "Mの法則 AI競馬", "content": content[:1950]}
    req = urllib.request.Request(
        url, data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json", "User-Agent": "Mozilla/5.0"},
        method="POST"
    )
    with urllib.request.urlopen(req, timeout=15) as resp:
        print(f"[Discord送信成功] ステータス: {resp.status}")

def notify_weekday():
    con = duckdb.connect(str(base_dir / "data" / "keiba.duckdb"), read_only=True)
    tables = [r[0] for r in con.execute("SHOW TABLES").fetchall()]
    lines = ["📊 **【週次研究完了】Mの法則 次走解放待ち・精鋭リスト**\n"]
    if "next_race_targets" in tables:
        df = con.execute("""
            SELECT * FROM next_race_targets
            WHERE reason NOT LIKE '%④危険な実力負け%'
            ORDER BY ev_score DESC, popularity ASC LIMIT 8""").df()
        for i, (_, r) in enumerate(df.iterrows(), 1):
            w_str = f"{int(r['weight_diff']):+d}kg"
            lines.append(
                f"**{i}. {r['course']}{int(r['race_num'])}R {r['horse_id']}** "
                f"({int(r['finish_pos'])}着/{int(r['popularity'])}人気 / {w_str})\n"
                f"└ {r['reason']}"
            )
        dg = con.execute("""
            SELECT * FROM next_race_targets
            WHERE reason LIKE '%④危険な実力負け%'
            ORDER BY popularity ASC LIMIT 4""").df()
        if not dg.empty:
            lines.append("\n⚠️ **【次走危険な人気馬警告（過信禁物）】**")
            for _, r in dg.iterrows():
                lines.append(
                    f"・**{r['course']}{int(r['race_num'])}R {r['horse_id']}** "
                    f"({int(r['popularity'])}人気→{int(r['finish_pos'])}着)："
                    f"有利条件で完敗のため次走も危険"
                )
    con.close()
    send_discord_text("\n".join(lines))


def _load_races_json():
    try:
        return json.loads(urllib.request.urlopen("http://127.0.0.1:8000/api/races", timeout=5).read().decode("utf-8"))
    except Exception:
        p = base_dir.parent / "frontend" / "public" / "data" / "races.json"
        if p.exists():
            return json.loads(p.read_text(encoding="utf-8"))
        return []

def _load_race_detail_json(rid: str):
    try:
        return json.loads(urllib.request.urlopen(f"http://127.0.0.1:8000/api/races/{rid}", timeout=5).read().decode("utf-8"))
    except Exception:
        p = base_dir.parent / "frontend" / "public" / "data" / "races" / f"{rid}.json"
        if p.exists():
            return json.loads(p.read_text(encoding="utf-8"))
        return {}

def notify_weekend(force_all_upcoming: bool = False):
    from datetime import datetime
    today_str = datetime.now().strftime("%Y-%m-%d")
    now_hm = datetime.now().strftime("%H:%M")
    sent_file = base_dir / "data" / "notified_races.json"
    sent = set(json.loads(sent_file.read_text(encoding="utf-8"))) if sent_file.exists() else set()
    races = _load_races_json()
    today_races = [r for r in races if str((r.get("date") or r.get("race_date") or "")).startswith(today_str)]
    targets = []
    for r in today_races:
        rid = str(r["race_id"])
        pt = str(r.get("post_time") or "")
        if ":" not in pt and len(pt) == 4: pt = f"{pt[:2]}:{pt[2:]}"
        if pt and pt < now_hm: continue
        if not force_all_upcoming and rid in sent: continue
        if not force_all_upcoming and pt:
            diff = (int(pt[:2])*60 + int(pt[3:5])) - (datetime.now().hour*60 + datetime.now().minute)
            if diff > 45: continue
        det = _load_race_detail_json(rid)
        picks = [e for e in det.get("entries", []) if (e.get("ev") or 0) > 1.0 or e.get("is_target") or bool(e.get("judge"))]
        picks.sort(key=lambda x: x.get("ev") or 0, reverse=True)
        if picks:
            targets.append((r, pt, picks[:3]))
            sent.add(rid)
    if not targets:
        print(f"[Discord] {today_str} {now_hm} 時点で発走45分前以内の新規対象レースなし")
        return
    sent_file.write_text(json.dumps(sorted(sent)), encoding="utf-8")
    lines = [f"🏇 **【本日 {today_str} 直前推奨】Mの法則 発走前ピックアップ**\n"]
    for r, pt, picks in targets[:8]:
        rid = r["race_id"]
        p_lbl = det.get("pace_label", "⚖️ 平均")
        p_rsn = det.get("pace_reason", "")
        lines.append(f"**■ {r.get('course','')}{r.get('race_num','')}R {r.get('name','')}**（発走 {pt}）")
        lines.append(f" 展開想定：**{p_lbl}**（{p_rsn}）")
        for e in picks:
            w_tag = f" / {e.get('weight_tag')}" if e.get("weight_tag") else ""
            lines.append(f" {e.get('mark','・')} **{e.get('horse_num')}番 {e.get('horse_name','')}** (単勝{e.get('odds','-')}倍 / EV:{e.get('ev',0):.2f}{w_tag})")
        lines.append(f" 🔗 https://awaji-longspo.github.io/keiba-m-system/races/{rid}/")
    send_discord_text("\n".join(lines))

def notify_eve_card(race_count: int = 0, target_date: str = ""):
    cfg_net = base_dir / "config_netlify.json"
    site_url = "https://awaji-longspo.github.io/keiba-m-system/"
    if cfg_net.exists():
        c = json.loads(cfg_net.read_text(encoding="utf-8-sig"))
        site_url = c.get("site_url") or c.get("url") or site_url
    dt_str = f"（{target_date} 開催・全{race_count}R）" if target_date else (f"（全{race_count}R）" if race_count else "")
    msg = (
        f"📋 **明日の出馬表が作成されました**{dt_str}\n"
        f"発売開始直後オッズによる初期予測・期待値計算を反映済みです。\n"
        f"🔗 {site_url}"
    )
    print(f"[Discord送信試行] {msg.splitlines()[0]}")
    send_discord_text(msg)

if __name__ == "__main__":
    mode = sys.argv[1] if len(sys.argv) > 1 else "weekday"
    if mode == "weekday":
        notify_weekday()
    elif mode in ("eve", "eve_card"):
        from datetime import datetime, timedelta
        tmr = (datetime.now() + timedelta(days=1)).strftime("%Y-%m-%d")
        rs = _load_races_json()
        cnt = len([r for r in rs if str(r.get("date") or r.get("race_date") or "").startswith(tmr)])
        notify_eve_card(race_count=cnt, target_date=tmr)
    else:
        notify_weekend()
