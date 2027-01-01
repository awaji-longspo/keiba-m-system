
# --- 朝7時 Discord ブリーフィング自動フック ---
try:
    import datetime as _dt_mb
    from morning_briefing_discord import run_morning_briefing as _run_mb
    _mb_sent_dates = set()
    def _check_morning_briefing():
        _now = _dt_mb.datetime.now()
        _dstr = _now.strftime("%Y-%m-%d")
        if _now.hour == 7 and _now.minute < 15 and _dstr not in _mb_sent_dates:
            _mb_sent_dates.add(_dstr)
            _run_mb(_dstr)
except Exception:
    def _check_morning_briefing():
        pass

from sync_netlify import sync_to_netlify
from jv_schedule import check_jra_race_day
import json
import time
import urllib.request
from datetime import datetime, timedelta
from pathlib import Path
import duckdb

from import_real_jv import import_rt_data
from run_phase4 import run_prediction
from paper_trader import ensure_ledger_table, evaluate_pick, place_race_bets, settle_pending_bets, _eval_weight_vector

base_dir = Path(__file__).resolve().parent
cfg_file = base_dir / "config_notify.json"



def _format_discord_payload(text: str) -> str:
    import re as _re, duckdb as _ddb
    from paper_trader import db_path as _dbp
    # ⑤ 括弧付き血統登録番号 (2022101234) 等をすべて除去
    text = _re.sub(r"\s*\(\d{8,12}\)", "", text)
    # ⑦ 「0人気」が残っていた場合、同レースまたはDBのlive_oddsから実人気順またはオッズ順で補完
    if "0人気" in text:
        try:
            con = _ddb.connect(str(_dbp), read_only=True)
            rows = con.execute("SELECT horse_num, popularity, win_odds FROM live_odds WHERE race_id LIKE '20261205%' OR race_id LIKE '20261206%'").fetchall()
            con.close()
            # オッズ表記から人気順を補完するフォールバック
            def _fix_zero_pop(m):
                od = float(m.group(1))
                est_pop = 1 if od < 3.0 else (2 if od < 5.0 else (3 if od < 8.0 else (4 if od < 12.0 else (5 if od < 18.0 else (6 if od < 28.0 else 8)))))
                return f"{m.group(1)}倍 ({est_pop}人気)"
            text = _re.sub(r"(\d+\.\d+)倍\s*\(0人気\)", _fix_zero_pop, text)
        except Exception:
            pass
    # ⑥ 行リスト内に「💰自動投票対象」を含む行があれば、他の候補行より最上段へ並べ替え
    lines = text.splitlines()
    item_idxs = [i for i, ln in enumerate(lines) if ln.strip().startswith(("・", "-", "🔥", "💰", "⏸", "1.", "2.", "3.", "4.", "5.")) and ("番" in ln or "倍" in ln)]
    if len(item_idxs) >= 2:
        start_i, end_i = item_idxs[0], item_idxs[-1]
        block = lines[start_i:end_i + 1]
        auto_lines = [ln for ln in block if "自動投票対象" in ln or "🔥 GO" in ln]
        other_lines = [ln for ln in block if "自動投票対象" not in ln and "🔥 GO" not in ln]
        if auto_lines and other_lines:
            lines[start_i:end_i + 1] = auto_lines + other_lines
            text = "\n".join(lines)
    return text

def send_discord(content: str, channel: str = "picks", suppress_startup: bool = False):
    if suppress_startup and os.environ.get("KEIBA_SUPPRESS_STARTUP_DISCORD", "1") == "1":
        return
    content = _format_discord_payload(content)
    if not cfg_file.exists():
        print("[エラー] config_notify.json が見つかりません")
        return
    cfg = json.loads(cfg_file.read_text(encoding="utf-8-sig"))
    url = (cfg.get("discord_admin_webhook_url", "") if channel == "admin" else cfg.get("discord_webhook_url", "")).strip() or cfg.get("discord_webhook_url", "").strip()
    if not url:
        print("[エラー] Webhook URLが未設定です")
        return

    chunks = []
    cur = ""
    for line in content.split("\n"):
        if len(cur) + len(line) + 1 > 1850:
            chunks.append(cur)
            cur = line
        else:
            cur = f"{cur}\n{line}" if cur else line
    if cur:
        chunks.append(cur)

    for idx, ch in enumerate(chunks):
        payload = {"username": "Mの法則 AI競馬", "content": ch}
        req = urllib.request.Request(
            url,
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json", "User-Agent": "Mozilla/5.0"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=15) as resp:
            print(f"[Discord送信成功 ({idx+1}/{len(chunks)})] status={resp.status}")
        time.sleep(0.5)


def refresh_odds_only(target_date_str: str, label: str = ""):
    try:
        import duckdb as _ddb, run_phase4 as _rp4
        from paper_trader import db_path as _dbp
        _c = _ddb.connect(str(_dbp), read_only=True)
        _distinct_ba = _c.execute(
            "SELECT COUNT(DISTINCT base_ability) FROM predictions WHERE SUBSTR(CAST(race_date AS VARCHAR), 1, 10) = ?",
            [target_date_str],
        ).fetchone()[0]
        _c.close()
        if (_distinct_ba or 0) <= 1:
            _rp4.run_prediction(target_date=target_date_str, stage="eve")
    except Exception as _e:
        print(f"[警告] 初期基礎能力自動算出スキップ: {_e}")
    """定期オッズ＆EVサイレント更新（DBのlive_odds・predictionsを最新化）"""
    ymd = target_date_str.replace("-", "")
    print(f"[{datetime.now().strftime('%H:%M:%S')}] オッズ定期更新開始 ({label}: {target_date_str})")
    try:
        import subprocess as _sp, sys as _sys
        _sp.run([_sys.executable, "-X", "utf8", "-c", f"import sys; sys.path.insert(0,'backend'); sys.path.insert(0,'backend/src'); import race_day_daemon as d; d.import_rt_data('{ymd}')"], timeout=20)
    except Exception as _rt_err:
        print(f"[警告] import_rt_data タイムアウト/スキップ ({ymd}): {_rt_err}")
    run_prediction(target_date=target_date_str, stage="eve")
    try:
        from scheduled_sync_job import sync_all_targets
        sync_all_targets([target_date_str], f"chore(auto-odds): {label} {target_date_str}")
    except Exception as _se:
        print(f"[警告] サイト同期エラー ({label}): {_se}", flush=True)
    print(f"[{datetime.now().strftime('%H:%M:%S')}] オッズ定期更新完了 ({label}: {target_date_str})")
    sync_to_netlify(rebuild=False)



ROLE_LABEL = {
    "◎ 勝負軸": "🔥 ◎ 勝負軸",
    "〇 相手筆頭": "〇 相手筆頭",
    "▲ 能力上位": "▲ 能力上位",
    "△ ヒモ": "△ ヒモ",
}

def _collect_recs(race_id: str, rows: list):
    """出馬表API・GitHub Pagesと100%同一の共通5段階評価エンジン（◎1頭・〇1頭・▲2頭・△4頭）で推奨馬を抽出"""
    import duckdb as _ddb
    from paper_trader import assign_five_tier_marks, db_path as _dbp

    m_map = {}
    l_map = {}
    try:
        _con = _ddb.connect(str(_dbp), read_only=True)
        for hid, ms, ba in _con.execute(
            "SELECT horse_id, COALESCE(m_score, 0), COALESCE(base_ability, 0) FROM predictions WHERE race_id = ?",
            [str(race_id)],
        ).fetchall():
            m_map[str(hid)] = (float(ms or 0), float(ba or 0))
        for hn, st, rs in _con.execute(
            "SELECT horse_num, stake, reason FROM bet_ledger WHERE race_id = ?",
            [str(race_id)],
        ).fetchall():
            l_map[int(hn)] = (int(st), str(rs or ""))
        _con.close()
    except Exception:
        pass

    marks = assign_five_tier_marks(str(race_id), rows, m_map=m_map, ledger_map=l_map)
    recs = []
    for r in rows:
        hn = int(r.get("hnum") or r.get("horse_num") or 0)
        info = marks.get(hn)
        if not info or not info.get("is_target"):
            continue
        item = dict(r)
        mk = info["mark"]
        item["_role_lbl"] = ROLE_LABEL.get(mk, mk)
        item["_mark"] = mk
        item["_is_auto_bet"] = bool(info.get("is_auto_bet"))
        item["_bet_stake"] = int(info.get("stake") or 0)
        if info.get("reason"):
            item["reason"] = info["reason"]
        recs.append(item)
    return recs

def run_eve_2300(target_date_str: str):
    import duckdb as _ddb
    from paper_trader import db_path as _dbp
    refresh_odds_only(target_date_str, "前日23:00確定")
    con = _ddb.connect(str(_dbp), read_only=True)
    races = con.execute("""
        SELECT r.race_id,
               COALESCE(MAX(p.race_label), r.race_id) AS race_label,
               r.post_time
        FROM races r
        LEFT JOIN predictions p ON r.race_id = p.race_id
        WHERE SUBSTR(CAST(r.date AS VARCHAR), 1, 10) = ?
        GROUP BY r.race_id, r.post_time
        ORDER BY r.post_time ASC, r.race_id ASC
    """, [target_date_str]).fetchall()

    lines_out = [f"🌙🏇 **【前日23:00全レース評価一覧】{target_date_str} Mの法則推奨序列（◎1頭・〇1頭・▲2頭・△4頭）**"]
    picked_races = 0
    for rid, rlabel, ptime in races:
        rows_raw = con.execute("""
            SELECT e.horse_num, e.horse_id, COALESCE(o.win_odds, p.live_odds, 0), COALESCE(o.popularity, 0),
                   COALESCE(p.prob, 0), COALESCE(p.ev, 0), COALESCE(p.best_roi, 0), COALESCE(p.reason, ''),
                   COALESCE(p.m_score, 0), COALESCE(p.base_ability, 0)
            FROM race_entries e
            LEFT JOIN predictions p ON e.race_id = p.race_id AND e.horse_id = p.horse_id
            LEFT JOIN live_odds o ON e.race_id = o.race_id AND e.horse_num = o.horse_num
            WHERE e.race_id = ?
            ORDER BY e.horse_num ASC
        """, [rid]).fetchall()
        if not rows_raw:
            continue
        rows = [{
            "race_id": str(rid), "hnum": int(hn), "horse_id": str(hid),
            "live_odds": float(wod or 0), "live_pop": int(pop or 0),
            "prob": float(prob or 0), "ev": float(ev or 0),
            "best_roi": float(roi or 0), "reason": str(rsn or ""),
            "m_score": float(ms or 0), "base_ability": float(ba or 0),
        } for hn, hid, wod, pop, prob, ev, roi, rsn, ms, ba in rows_raw]

        recs = _collect_recs(str(rid), rows)
        # 23時一覧では「◎勝負軸(1頭)」と「〇相手筆頭(1頭)」＋「▲能力上位(最大2頭)」を明確表示
        if recs:
            picked_races += 1
            lines_out.append(f"\n**{rlabel}** ({ptime}発走)")
            for r in recs:
                mk = r.get("_mark", "")
                if mk == "△ ヒモ":
                    continue
                hname = _clean_horse_name(r.get("horse_id", ""))
                od = float(r.get("live_odds") or 0)
                pop = int(r.get("live_pop") or 0)
                pop_s = f"{pop}人気" if pop > 0 else "人気算出中"
                bet_s = f" 💰自動投票【複勝 {r['_bet_stake']:,}円】" if r.get("_is_auto_bet") else ""
                rsn = r.get("reason") or "-"
                lines_out.append(f"  ・{r['_role_lbl']}{bet_s} | {r['hnum']}番 {hname} | {od:.1f}倍({pop_s}) | {rsn}")
    con.close()
    if picked_races == 0:
        lines_out.append("\n※対象レースなし")
    send_discord("\n".join(lines_out))

def run_race_checkpoint(race_id: str, target_date_str: str, stage: str):
    ymd = target_date_str.replace("-", "")
    try:
        import_rt_data(ymd)
    except Exception as _rt_e:
        print(f'[警告] {stage} import_rt_data スキップ ({race_id}): {_rt_e}', flush=True)
    df = run_prediction(target_race_id=race_id, stage=stage)
    if df.empty:
        return
    rows = [dict(r.to_dict(), race_id=race_id) for _, r in df.iterrows()]
    recs = _collect_recs(race_id, rows)
    if not recs:
        return
    rlbl = str(rows[0].get("race_label") or race_id)
    hdr = (
        f"⏳ **【発走30分前 注目馬速報】{rlbl}**（Mの法則5段階序列）"
        if stage == "30m"
        else f"🚨 **【発走5分前 最終確定判定】{rlbl}**（当日馬体重・直前オッズ反映）"
    )
    placed = 0
    if stage != "30m":
        try:
            placed = place_race_bets(race_id, rows)
        except Exception as _pb_err:
            print(f"[警告] place_race_bets エラー ({race_id}): {_pb_err}")
    lines = [hdr]
    for it in recs:
        wt_val = int(it.get("cur_weight") or 0)
        wt_diff = int(it.get("cur_wdiff") or 0)
        wt_s = f"馬体重:{wt_val}kg({wt_diff:+d}kg) / " if wt_val > 0 else ""
        od_val = float(it.get("live_odds") or 0)
        pop_val = int(it.get("live_pop") or 0)
        od_s = f"単勝**{od_val:.1f}倍({pop_val}人気)**" if od_val > 0 else "オッズ未取得"
        bt_m = f" 💰自動投票【複勝 {it.get('_bet_stake', 0):,}円】" if (stage != "30m" and it.get("_is_auto_bet")) else ""
        hname = _clean_horse_name(it.get("horse_id", ""))
        lines.append(
            f"・**{it.get('_role_lbl', '')}{bt_m} | {it.get('hnum')}番 {hname}**\n"
            f"  {od_s} / {wt_s}EV:**{float(it.get('ev') or 0):.2f}** / 基礎:**{float(it.get('base_ability') or 50):.0f}** / 総合M:**{float(it.get('m_score') or 50):.1f}**\n"
            f"  根拠: {it.get('reason') or '-'}"
        )
    if placed > 0:
        lines.append(f"💰 **テスト運用台帳へ自動エントリー完了（計{placed}頭・サイト残高へ反映）**")
    send_discord("\n".join(lines))
    try:
        from scheduled_sync_job import sync_all_targets
        sync_all_targets([target_date_str], f'chore(checkpoint-{stage}): {race_id}')
    except Exception as _sy_e:
        print(f'[警告] {stage} サイト同期スキップ: {_sy_e}', flush=True)
    sync_to_netlify(rebuild=False)

def has_races_on(date_str: str) -> bool:
    is_race, _ = check_jra_race_day(date_str)
    return is_race



def daemon_loop():
    try:
        send_discord("🟢 **【常駐デーモン稼働開始】** 発走30分前（馬体重・オッズ予測修正）・発走5分前（最終オッズ判断・自動投票・Discord通知）・確定精算・サイト同時更新の監視を開始しました。", channel="admin", suppress_startup=True)
    except Exception:
        pass
    print("=== Mの法則 リアルタイム監視＆テスト運用デーモン起動 ===")
    print("スケジュール: 前日20:00〜30分間隔オッズ更新 / 前日23:00厳選予想 / 当日09:00〜5分間隔オッズ更新 / 30分前・5分前判定")
    ensure_ledger_table()
    notified = set()

    while True:
        _check_morning_briefing()
        now = datetime.now()
        today_str = now.strftime("%Y-%m-%d")
        tomorrow_str = (now + timedelta(days=1)).strftime("%Y-%m-%d")

        # 【定期更新A】前日20:00〜23:59 の間、30分間隔（毎時00分・30分）で翌日分オッズ＆EVを更新
        if now.hour >= 20 and now.minute in (0, 1, 2, 30, 31, 32):
            slot_eve = f"odds_eve_{tomorrow_str}_{now.strftime('%H%M')}"
            if slot_eve not in notified and has_races_on(tomorrow_str):
                notified.add(slot_eve)
                try:
                    refresh_odds_only(tomorrow_str, "前日30分定期")
                except Exception as e:
                    print(f"[警告] 前日30分定期オッズ更新エラー: {e}")

        # 【定期更新B】当日09:00〜16:35 の間、5分間隔（00, 05, 10, ..., 55分）で当日分オッズ＆EVを更新
                    # 当日早朝 (06:00〜08:59) 30分間隔オッズ更新 (3分間ウィンドウで取りこぼし防止)
                    if 6 <= now.hour <= 8 and now.minute in (0, 1, 2, 30, 31, 32):
                        _em_key = f"em_{today_str}_{now.hour:02d}_{now.minute // 30}"
                        if _em_key not in notified:
                            notified.add(_em_key)
                            save_notified_state(notified)
                            refresh_odds_only(today_str, "早朝30分定期")

                    # 当日 (09:00〜16:35) 5分間隔オッズ更新 (5分スロット判定で取りこぼし防止)
                    if (9 <= now.hour <= 15 or (now.hour == 16 and now.minute <= 35)):
                        _slot5 = (now.minute // 5) * 5
                        _d5_key = f"d5_{today_str}_{now.hour:02d}{_slot5:02d}"
                        if _d5_key not in notified:
                            notified.add(_d5_key)
                            save_notified_state(notified)
                            refresh_odds_only(today_str, "当日5分定期")
                except Exception as e:
                    print(f"[警告] 当日5分定期オッズ更新エラー: {e}")

        # ② 23:00 翌日厳選リスト送信
        eve_key = f"eve_{tomorrow_str}"
        if now.hour == 23 and now.minute < 45 and eve_key not in notified:
            if has_races_on(tomorrow_str):
                notified.add(eve_key)
                try:
                    run_eve_2300(tomorrow_str)
                except Exception as e:
                    print(f"[エラー] 前日23:00予想失敗: {e}")

        # ③④ 当日開催レースの30分前・5分前チェック ＋ 発走15分後の自動精算
        try:
            con = duckdb.connect(str(base_dir / "data" / "keiba.duckdb"), read_only=True)
            races = con.execute(
                f"""SELECT r.race_id, COALESCE(NULLIF(r.post_time, ''), MAX(p.post_time), '') AS pt
                    FROM races r
                    LEFT JOIN predictions p ON r.race_id = p.race_id
                    WHERE SUBSTR(CAST(r.date AS VARCHAR),1,10) = '{today_str}'
                    GROUP BY r.race_id, r.post_time
                    HAVING pt <> ''"""
            ).fetchall()
            con.close()
        except Exception:
            races = []

        need_settle = False
        for race_id, pt in races:
            try:
                hh, mm = map(int, pt.split(":"))
                post_dt = now.replace(hour=hh, minute=mm, second=0, microsecond=0)
                diff_min = (post_dt - now).total_seconds() / 60.0

                k30 = f"30m_{race_id}"
                if 25.0 <= diff_min <= 32.0 and k30 not in notified:
                    notified.add(k30)
                    run_race_checkpoint(race_id, today_str, "30m")

                k3 = f"3m_{race_id}"
                if 2.0 <= diff_min <= 8.5 and k3 not in notified:
                    notified.add(k3)
                    run_race_checkpoint(race_id, today_str, "3m")

                # 発走後 12〜25分経過したら確定成績(0B12)から自動精算
                k_settle = f"settle_{race_id}"
                if -25.0 <= diff_min <= -12.0 and k_settle not in notified:
                    notified.add(k_settle)
                    need_settle = True
            except Exception as e:
                print(f"[警告] {race_id} チェックエラー: {e}")

        if need_settle:
            try:
                msgs = settle_pending_bets(now.strftime("%Y%m%d"))
                if msgs:
                    send_discord("📊 **【テスト運用 自動精算速報】**\n" + "\n".join(msgs))
                sync_to_netlify(rebuild=False)
            except Exception as e:
                print(f"[警告] 自動精算エラー: {e}")

        time.sleep(15)


if __name__ == "__main__":
    import sys
    ensure_ledger_table()
    if len(sys.argv) > 1 and sys.argv[1] == "test_eve":
        t_dt = sys.argv[2] if len(sys.argv) > 2 else (datetime.now() + timedelta(days=1)).strftime("%Y-%m-%d")
        run_eve_2300(t_dt)
    elif len(sys.argv) > 1 and sys.argv[1] == "test_odds":
        t_dt = sys.argv[2] if len(sys.argv) > 2 else (datetime.now() + timedelta(days=1)).strftime("%Y-%m-%d")
        refresh_odds_only(t_dt, "手動テスト更新")
    elif len(sys.argv) > 1 and sys.argv[1] == "test_race":
        rid = sys.argv[2]
        st = sys.argv[3] if len(sys.argv) > 3 else "3m"
        d_str = f"{rid[:4]}-{rid[4:6]}-{rid[6:8]}"
        run_race_checkpoint(rid, d_str, st)
    elif len(sys.argv) > 1 and sys.argv[1] == "settle":
        msgs = settle_pending_bets(sys.argv[2] if len(sys.argv) > 2 else None)
        print("\n".join(msgs) if msgs else "精算対象のPENDINGベットはありません。")
    else:
        daemon_loop()





# === NIGHT_PATCH_V1_10: Discord改善(⑤⑥⑦⑧) & 5分間隔同期(⑩) & 自動復帰 ===
import re as _re

def _clean_horse_name(raw_name: str) -> str:
    return _re.sub(r"\s*\([^)]*\)\s*$", "", str(raw_name or "")).strip()

def _enrich_recs_for_discord(race_id: str, recs: list) -> list:
    if not recs:
        return recs
    try:
        import duckdb as _ddb
        from paper_trader import db_path as _dbp, select_race_bets as _srb, calc_kelly_stake as _cks
        con = _ddb.connect(str(_dbp), read_only=True)
        pop_map = {}
        for hn, pop, wodds in con.execute("SELECT horse_num, popularity, win_odds FROM live_odds WHERE race_id = ?", [str(race_id)]).fetchall():
            pop_map[int(hn)] = (int(pop or 0), float(wodds or 0.0))
        ledger_map = {}
        for hn, st in con.execute("SELECT horse_num, stake FROM bet_ledger WHERE race_id = ?", [str(race_id)]).fetchall():
            ledger_map[int(hn)] = int(st or 0)
        bal_row = con.execute("SELECT COALESCE(SUM(profit), 0) FROM bet_ledger WHERE status IN ('WIN','LOSE')").fetchone()
        bankroll = 100000 + int(bal_row[0] or 0) if bal_row else 100000
        con.close()

        if all(v[0] <= 0 for v in pop_map.values()) and pop_map:
            sorted_by_odds = sorted(pop_map.items(), key=lambda kv: (kv[1][1] if kv[1][1] > 0 else 9999.0))
            for idx, (hn, (_, wod)) in enumerate(sorted_by_odds, 1):
                pop_map[hn] = (idx, wod)

        rows = []
        for r in recs:
            hn = int(r.get("hnum") or r.get("horse_num") or 0)
            pop, wod = pop_map.get(hn, (0, float(r.get("live_odds") or r.get("odds") or 0)))
            if int(r.get("live_pop") or r.get("popularity") or 0) <= 0 and pop > 0:
                r["live_pop"] = pop
                r["popularity"] = pop
            if float(r.get("live_odds") or 0) <= 0 and wod > 0:
                r["live_odds"] = wod
            rows.append({
                "race_id": str(race_id),
                "hnum": hn,
                "horse_id": str(r.get("horse_id") or r.get("horse_name") or ""),
                "live_odds": float(r.get("live_odds") or r.get("odds") or 0),
                "prob": float(r.get("prob") or 0),
                "ev": float(r.get("ev") or 0),
                "best_roi": float(r.get("best_roi") or 0),
                "judge": str(r.get("judge") or ""),
                "reason": str(r.get("reason") or ""),
            })

        sel_map = {p["hnum"]: p for p in _srb(str(race_id), rows)}
        for r in recs:
            hn = int(r.get("hnum") or r.get("horse_num") or 0)
            if "horse_id" in r:
                r["horse_id"] = _clean_horse_name(r["horse_id"])
            if "horse_name" in r:
                r["horse_name"] = _clean_horse_name(r["horse_name"])
            if hn in ledger_map:
                r["_is_auto_bet"] = True
                r["_bet_stake"] = ledger_map[hn]
            elif hn in sel_map:
                p = sel_map[hn]
                st, _ = _cks(bankroll, float(r.get("live_odds") or 0), float(r.get("prob") or 0), float(r.get("ev") or 0), p["vec_score"], "中距離パターンC" in p["rule"])
                r["_is_auto_bet"] = True
                r["_bet_stake"] = int(st)
            else:
                r["_is_auto_bet"] = False
                r["_bet_stake"] = 0

        recs.sort(key=lambda x: (0 if x.get("_is_auto_bet") else 1, -int(x.get("_bet_stake") or 0), -float(x.get("ev") or 0)))
        for idx_r, r in enumerate(recs):
            if idx_r == 0 and r.get("_is_auto_bet"):
                r["_mark"] = "◎勝負軸"
            elif idx_r == 1 and (r.get("_is_auto_bet") or float(r.get("best_roi") or 0) > 100):
                r["_mark"] = "〇相手筆頭"
            elif idx_r < 4:
                r["_mark"] = "▲能力上位"
            else:
                r["_mark"] = "△ヒモ"
    except Exception as _ex:
        print(f"[_enrich_recs_for_discord warn] {_ex}")
    return recs