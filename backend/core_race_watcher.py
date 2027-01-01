import json
import os
import re
import subprocess
import sys
import time
import urllib.request
from datetime import datetime, timedelta
from pathlib import Path
import duckdb

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

BASE_DIR = Path(__file__).resolve().parent
DB_PATH = BASE_DIR / "data" / "keiba.duckdb"
CFG_FILE = BASE_DIR / "config_notify.json"
STATE_FILE = BASE_DIR / "data" / "watcher_state.json"
LOCK_FILE = BASE_DIR / "logs" / "core_watcher.lock"
LOG_FILE = BASE_DIR / "logs" / "core_watcher.log"

sys.path.insert(0, str(BASE_DIR))

def _connect_db(path: str, read_only: bool = False, retries: int = 20, wait_sec: float = 1.5):
    """??????? DuckDB ????????????????"""
    import time as _time
    from db_lock import LOCK_PATH, _try_cleanup_stale_lock
    last_err = None
    for i in range(retries):
        if LOCK_PATH.exists():
            _try_cleanup_stale_lock()
            if LOCK_PATH.exists():
                _time.sleep(wait_sec)
                continue
        try:
            return duckdb.connect(path, read_only=read_only)
        except Exception as e:
            last_err = e
            msg = str(e).lower()
            if "lock" in msg or "used by another process" in msg or "io" in msg:
                _time.sleep(wait_sec)
                continue
            raise
    raise last_err if last_err else RuntimeError("DuckDB connection retry exhausted")

sys.path.insert(0, str(BASE_DIR / "src"))

from jv_schedule import check_jra_race_day
from db_lock import duckdb_lock
from odds_5m_guard import RetryPolicy, find_missing_5m_races, capture_5m_with_guard
from paper_trader import ensure_ledger_table, ensure_shadow_table, place_race_bets, settle_pending_bets, assign_five_tier_marks, record_shadow_recommendation

# 安全スイッチ：実投票を行う場合は True（検証中は False にすれば通知・スナップショット記録のみ実行）
AUTO_BET_ENABLED = True


def log(msg: str):
    line = f"[{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}] {msg}"
    print(line, flush=True)
    LOG_FILE.parent.mkdir(parents=True, exist_ok=True)
    with open(LOG_FILE, "a", encoding="utf-8") as f:
        f.write(line + "\n")


def acquire_singleton_lock() -> bool:
    LOCK_FILE.parent.mkdir(parents=True, exist_ok=True)
    if LOCK_FILE.exists():
        try:
            old_pid = int(LOCK_FILE.read_text(encoding="utf-8").strip())
            if old_pid != os.getpid():
                res = subprocess.run(["tasklist", "/FI", f"PID eq {old_pid}"], capture_output=True, text=True, encoding="utf-8", errors="replace")
                if str(old_pid) in res.stdout:
                    log(f"[EXIT] 既に core_race_watcher (PID:{old_pid}) が稼働中のため終了します")
                    return False
        except Exception:
            pass
    LOCK_FILE.write_text(str(os.getpid()), encoding="utf-8")
    return True


def load_state() -> set:
    if not STATE_FILE.exists():
        return set()
    try:
        data = json.loads(STATE_FILE.read_text(encoding="utf-8"))
        today_prefix = datetime.now().strftime("%Y-%m-%d")
        tmr_prefix = (datetime.now() + timedelta(days=1)).strftime("%Y-%m-%d")
        return {k for k in data.get("notified", []) if today_prefix in k or tmr_prefix in k or k.startswith(("30m_", "5m_", "settle_"))}
    except Exception:
        return set()


def save_state(notified: set):
    try:
        STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
        STATE_FILE.write_text(json.dumps({"updated_at": datetime.now().isoformat(), "notified": sorted(notified)}, ensure_ascii=False), encoding="utf-8")
    except Exception as e:
        log(f"[WARN] 状態保存失敗: {e}")


def _connect_db_under_lock(path: str, retries: int = 10, wait_sec: float = 0.5):
    """duckdb_lock 保持下でのみ呼び出す短時間リトライ付き接続（LOCK_PATH 自己待機によるデッドロックを回避）"""
    last_err = None
    for _ in range(retries):
        try:
            return duckdb.connect(path)
        except Exception as e:
            last_err = e
            msg = str(e).lower()
            if "lock" in msg or "used by another process" in msg or "io" in msg:
                time.sleep(wait_sec)
                continue
            raise
    raise last_err if last_err else RuntimeError("DuckDB connection under lock failed")


def ensure_snapshot_table(con=None):
    own = con is None
    if own:
        with duckdb_lock(owner="watcher_ensure_snap"):
            c = _connect_db_under_lock(str(DB_PATH))
            try:
                ensure_snapshot_table(c)
            finally:
                c.close()
        return
    con.execute("""
        CREATE TABLE IF NOT EXISTS odds_snapshots_5m (
            race_id VARCHAR,
            stage VARCHAR,
            horse_num INT,
            horse_id VARCHAR,
            captured_at VARCHAR,
            minutes_to_post DOUBLE,
            win_odds DOUBLE,
            popularity INT,
            weight INT,
            weight_diff INT,
            m_score DOUBLE,
            ev DOUBLE,
            best_roi DOUBLE,
            mark VARCHAR,
            PRIMARY KEY (race_id, stage, horse_num)
        )
    """)


def save_odds_snapshot(race_id: str, stage: str, rows: list, minutes_to_post: float) -> int:
    """発走30分前・5分前時点のリアルオッズ・馬体重スナップショットを即座にDBへ永続保存（duckdb_lockはDB書込のみ）"""
    if not rows:
        return 0
    try:
        now_s = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        payloads = []
        valid_odds_cnt = 0
        for r in rows:
            hn = int(r.get("hnum") or r.get("horse_num") or 0)
            if hn <= 0:
                continue
            wod = float(r.get("live_odds") or 0.0)
            if wod > 0:
                valid_odds_cnt += 1
            payloads.append([
                str(race_id),
                str(stage),
                hn,
                str(r.get("horse_id") or ""),
                now_s,
                round(float(minutes_to_post), 2),
                wod,
                int(r.get("live_pop") or 0),
                int(r.get("cur_weight") or 0),
                int(r.get("cur_wdiff") or 0),
                float(r.get("m_score") or 0.0),
                float(r.get("ev") or 0.0),
                float(r.get("best_roi") or 0.0),
                str(r.get("_mark") or ""),
            ])
        if not payloads:
            return 0
        with duckdb_lock(owner=f"watcher_snap_{stage}"):
            con = _connect_db_under_lock(str(DB_PATH))
            try:
                ensure_snapshot_table(con)
                for p in payloads:
                    con.execute(
                        "INSERT OR REPLACE INTO odds_snapshots_5m VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                        p,
                    )
            finally:
                con.close()
        log(f"[Snapshot] {race_id} ({stage}) リアルオッズ {len(payloads)}頭 (有効オッズ{valid_odds_cnt}頭) を永続保存完了")
        return valid_odds_cnt
    except Exception as e:
        log(f"[WARN] スナップショット保存失敗 ({race_id}, {stage}): {e}")
        return 0


def run_5m_odds_guard(
    target_date_str: str,
    target_race_ids: list[str] | None = None,
    minutes_to_post: float = 5.0,
    policy: RetryPolicy | None = None,
    dry_run: bool = False,
) -> dict:
    """
    stage == '5m' 後に ZERO_SNAP / MISSING_5M_STAGE を検知し、欠損レースへ指数バックオフ再試行（5m_retry）を行う。
    - duckdb_lock は save_odds_snapshot() 内の DB 書き込みのみに限定
    - 再試行後も残る欠損レースは send_discord(..., channel='admin') で通知（起動時抑制フラグは維持）
    """
    missing = find_missing_5m_races(DB_PATH, target_date_str, target_race_ids=target_race_ids)
    if not missing:
        return {
            "race_date": target_date_str,
            "detected_missing": [],
            "attempts_used": 0,
            "saved_total": 0,
            "remaining_missing_races": [],
            "dry_run": dry_run,
        }

    summary_str = ", ".join(f"{m['race_id']}({m['reason']})" for m in missing[:8])
    log(f"[odds_5m_guard] 欠損検知 {target_date_str} {len(missing)}R: {summary_str}")

    eff_policy = policy or RetryPolicy(max_attempts=3, base_delay_sec=20.0, max_delay_sec=80.0)
    missing_ids = [m["race_id"] for m in missing]

    if dry_run:
        dry_notifies: list[str] = []
        dry_calls: list[tuple[list[str], str]] = []

        def _dry_fetch_and_save(pending_ids: list[str], retry_stage: str) -> int:
            eff_stage = "5m_retry" if retry_stage != "5m" else "5m_retry"
            dry_calls.append((list(pending_ids), eff_stage))
            return 0

        def _dry_notify(msg: str) -> None:
            dry_notifies.append(msg)

        res = capture_5m_with_guard(
            db_path=DB_PATH,
            race_date=target_date_str,
            race_ids=missing_ids,
            fetch_and_save_fn=_dry_fetch_and_save,
            policy=RetryPolicy(max_attempts=eff_policy.max_attempts, base_delay_sec=0.0, max_delay_sec=0.0),
            notify_fn=_dry_notify,
        )
        res["detected_missing"] = missing
        res["dry_run"] = True
        res["dry_calls"] = dry_calls
        res["dry_notifies"] = dry_notifies
        return res

    def _fetch_and_save(pending_ids: list[str], retry_stage: str) -> int:
        # 既に初回 stage=='5m' 実行後の欠損救済のため、再試行時は明示的に '5m_retry' で保存
        save_stage = "5m_retry"
        total_saved = 0
        for rid in pending_ids:
            # 通信・予測計算は duckdb_lock 外で実行
            fetch_jv_and_predict_isolated(target_date_str, race_id=rid, stage=save_stage, timeout_sec=35)
            retry_rows = load_race_rows_with_marks(rid)
            if retry_rows:
                # 既存の14列 INSERT OR REPLACE 経路で保存（duckdb_lock はこの中のみ）
                total_saved += save_odds_snapshot(rid, save_stage, retry_rows, minutes_to_post)
        return total_saved

    def _notify_admin(msg: str) -> None:
        try:
            send_discord(msg, channel="admin")
        except Exception as ne:
            log(f"[WARN] odds_5m_guard admin通知失敗: {ne}")

    res = capture_5m_with_guard(
        db_path=DB_PATH,
        race_date=target_date_str,
        race_ids=missing_ids,
        fetch_and_save_fn=_fetch_and_save,
        policy=eff_policy,
        notify_fn=_notify_admin,
    )
    res["detected_missing"] = missing
    res["dry_run"] = False
    log(
        f"[odds_5m_guard] 完了 {target_date_str}: attempts={res['attempts_used']} "
        f"saved={res['saved_total']} remaining={len(res['remaining_missing_races'])}"
    )
    return res


def trigger_async_site_publish(dates: list[str], rebuild: bool = False):
    """重いサイト同期・GitHubプッシュは完全非同期の子プロセスへ投げっぱなしにする（メインループを1ミリも止めない）"""
    cmd = [sys.executable, "-u", "-X", "utf8", str(BASE_DIR / "site_publisher.py")] + dates
    if rebuild:
        cmd.append("--rebuild")
    subprocess.Popen(cmd, cwd=str(BASE_DIR), creationflags=0x08000000 if os.name == "nt" else 0)


def send_discord(content: str, channel: str = "picks", suppress_startup: bool = False):
    if suppress_startup and os.environ.get("KEIBA_SUPPRESS_STARTUP_DISCORD", "1") == "1":
        return
    content = re.sub(r"\s*\(\d{8,12}\)", "", content)
    if not CFG_FILE.exists():
        log("[WARN] config_notify.json なし")
        return
    cfg = json.loads(CFG_FILE.read_text(encoding="utf-8-sig"))
    url = (cfg.get("discord_admin_webhook_url", "") if channel == "admin" else cfg.get("discord_webhook_url", "")).strip() or cfg.get("discord_webhook_url", "").strip()
    if not url:
        return

    chunks, cur = [], ""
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
            log(f"[Discord送信完了 ({idx+1}/{len(chunks)})] status={resp.status}")
        time.sleep(0.3)


def fetch_jv_and_predict_isolated(target_date_str: str, race_id: str = None, stage: str = "eve", timeout_sec: int = 55) -> bool:
    """JV-Link通信と予測計算をタイムアウト付きサブプロセスで実行（ハング時は強制打ち切り）"""
    ymd = target_date_str.replace("-", "")
    rid_arg = f"'{race_id}'" if race_id else "None"
    code = f"""
import sys
sys.path.insert(0, r'{BASE_DIR}')
sys.path.insert(0, r'{BASE_DIR / "src"}')
try:
    from import_real_jv import import_rt_data
    import_rt_data('{ymd}')
except Exception as e:
    print('[JV warn]', e)
from run_phase4 import run_prediction
run_prediction(target_date='{target_date_str}', target_race_id={rid_arg}, stage='{stage}')
"""
    try:
        res = subprocess.run(
            [sys.executable, "-u", "-X", "utf8", "-c", code],
            cwd=str(BASE_DIR),
            timeout=timeout_sec,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="ignore",
        )
        if res.returncode != 0:
            log(f"[WARN] 予測サブプロセス異常終了 (code={res.returncode}): {res.stderr[-250:]}")
            return False
        return True
    except subprocess.TimeoutExpired:
        log(f"[TIMEOUT] JV-Link/予測処理が {timeout_sec}秒 を超えたため強制打ち切り（メイン監視は継続）")
        return False
    except Exception as e:
        log(f"[WARN] サブプロセス起動例外: {e}")
        return False


ROLE_LABEL = {
    "◎ 勝負軸": "🔥 ◎ 勝負軸",
    "〇 相手筆頭": "〇 相手筆頭",
    "▲ 能力上位": "▲ 能力上位",
    "△ ヒモ": "△ ヒモ",
}


def load_race_rows_with_marks(race_id: str) -> list:
    con = _connect_db(str(DB_PATH), read_only=True)
    rows_raw = con.execute("""
        SELECT e.horse_num, e.horse_id,
               COALESCE(o.win_odds, p.live_odds, 0),
               COALESCE(o.popularity, 0),
               COALESCE(p.prob, 0),
               COALESCE(p.ev, 0),
               COALESCE(p.best_roi, 0),
               COALESCE(p.reason, ''),
               COALESCE(p.m_score, 0),
               COALESCE(p.base_ability, 0),
               COALESCE(w.weight, p.cur_weight, 0),
               COALESCE(w.weight_diff, p.cur_wdiff, 0),
               COALESCE(p.race_label, ''),
               COALESCE(p.judge, '')
        FROM race_entries e
        LEFT JOIN predictions p ON e.race_id = p.race_id AND e.horse_id = p.horse_id
        LEFT JOIN live_odds o ON e.race_id = o.race_id AND e.horse_num = o.horse_num
        LEFT JOIN live_weights w ON e.race_id = w.race_id AND e.horse_num = w.horse_num
        WHERE e.race_id = ?
        ORDER BY e.horse_num ASC
    """, [str(race_id)]).fetchall()

    m_map = {str(r[1]): (float(r[8] or 0), float(r[9] or 0)) for r in rows_raw}
    l_map = {}
    for hn, st, rs in con.execute("SELECT horse_num, stake, reason FROM bet_ledger WHERE race_id = ?", [str(race_id)]).fetchall():
        l_map[int(hn)] = (int(st), str(rs or ""))
    con.close()

    rows = []
    for hn, hid, wod, pop, prob, ev, roi, rsn, ms, ba, wt, wd, rlbl, jg in rows_raw:
        rows.append({
            "race_id": str(race_id),
            "hnum": int(hn),
            "horse_id": str(hid),
            "live_odds": float(wod or 0),
            "live_pop": int(pop or 0),
            "prob": float(prob or 0),
            "ev": float(ev or 0),
            "best_roi": float(roi or 0),
            "reason": str(rsn or ""),
            "m_score": float(ms or 0),
            "base_ability": float(ba or 0),
            "cur_weight": int(wt or 0),
            "cur_wdiff": int(wd or 0),
            "race_label": str(rlbl or race_id),
            "judge": str(jg or ""),
        })

    marks = assign_five_tier_marks(str(race_id), rows, m_map=m_map, ledger_map=l_map)
    for r in rows:
        info = marks.get(r["hnum"], {})
        r["_mark"] = info.get("mark", "・ 対象外")
        r["_role_lbl"] = ROLE_LABEL.get(r["_mark"], r["_mark"])
        r["_is_target"] = bool(info.get("is_target"))
        r["_is_auto_bet"] = bool(info.get("is_auto_bet"))
        r["_bet_stake"] = int(info.get("stake") or 0)
        if info.get("reason"):
            r["reason"] = info["reason"]
    return rows


def run_periodic_odds_refresh(target_date_str: str, label: str):
    t0 = time.time()
    log(f"定期オッズ更新開始 [{label}] {target_date_str}")
    ok = fetch_jv_and_predict_isolated(target_date_str, race_id=None, stage="eve", timeout_sec=65)
    if ok:
        trigger_async_site_publish([target_date_str], rebuild=False)
    log(f"定期オッズ更新完了 [{label}] 所要 {time.time() - t0:.1f}秒 (非同期サイト同期起動済)")


def run_eve_2300_summary(target_date_str: str):
    run_periodic_odds_refresh(target_date_str, "前日23:00確定")
    con = _connect_db(str(DB_PATH), read_only=True)
    races = con.execute("""
        SELECT r.race_id, COALESCE(MAX(p.race_label), r.race_id), r.post_time
        FROM races r
        LEFT JOIN predictions p ON r.race_id = p.race_id
        WHERE SUBSTR(CAST(r.date AS VARCHAR), 1, 10) = ?
        GROUP BY r.race_id, r.post_time
        ORDER BY r.post_time ASC, r.race_id ASC
    """, [target_date_str]).fetchall()
    con.close()

    lines_out = [f"🌙🏇 **【前日23:00確定・全レース評価一覧】{target_date_str} Mの法則推奨序列**"]
    picked = 0
    for rid, rlabel, ptime in races:
        rows = load_race_rows_with_marks(str(rid))
        recs = [r for r in rows if r["_is_target"] and r["_mark"] != "△ ヒモ"]
        if recs:
            picked += 1
            lines_out.append(f"\n**{rlabel}** ({ptime}発走)")
            for r in recs:
                hname = re.sub(r"\s*\([^)]*\)\s*$", "", r["horse_id"]).strip()
                pop_s = f"{r['live_pop']}人気" if r["live_pop"] > 0 else "人気算出中"
                bet_s = f" 💰自動投票候補【複勝 {r['_bet_stake']:,}円】" if r["_is_auto_bet"] else ""
                lines_out.append(f"  ・{r['_role_lbl']}{bet_s} | {r['hnum']}番 {hname} | {r['live_odds']:.1f}倍({pop_s}) | {r['reason'] or '-'}")
    if picked == 0:
        lines_out.append("\n※対象レースなし")
    send_discord("\n".join(lines_out))


def run_race_checkpoint(race_id: str, target_date_str: str, stage: str, minutes_to_post: float):
    t0 = time.time()
    log(f"チェックポイント開始 [{stage}] {race_id} (発走まで {minutes_to_post:.1f}分)")
    fetch_jv_and_predict_isolated(target_date_str, race_id=race_id, stage=stage, timeout_sec=35)
    rows = load_race_rows_with_marks(race_id)

    # 1. 最優先：5分前/30分前のリアルオッズスナップショットを即座に永続保存
    if rows:
        save_odds_snapshot(race_id, stage, rows, minutes_to_post)

    # 1b. stage == "5m" 処理後に欠損検知（ZERO_SNAP / MISSING_5M_STAGE）→ 指数バックオフ再試行（5m_retry）
    if stage == "5m":
        try:
            guard_res = run_5m_odds_guard(
                target_date_str=target_date_str,
                target_race_ids=[str(race_id)],
                minutes_to_post=minutes_to_post,
            )
            if guard_res.get("saved_total", 0) > 0:
                rows = load_race_rows_with_marks(race_id)
        except Exception as ge:
            log(f"[WARN] odds_5m_guard 例外 ({race_id}): {ge}")

    if not rows:
        return

    # 2. 発走5分前かつ自動投票ONのときのみ投票実行
    placed = 0
    if stage == "5m":
        try:
            record_shadow_recommendation(race_id, rows)
        except Exception as sh_e:
            log(f"[WARN] shadow記録エラー ({race_id}): {sh_e}")
    if stage == "5m" and AUTO_BET_ENABLED:
        try:
            placed = place_race_bets(race_id, rows)
            rows = load_race_rows_with_marks(race_id)
        except Exception as e:
            log(f"[WARN] place_race_bets エラー ({race_id}): {e}")

    # 3. Discord 即時通知（サイト同期より前に必ず送信完了させる）
    recs = [r for r in rows if r["_is_target"]]
    if recs:
        rlbl = rows[0].get("race_label") or race_id
        hdr = (
            f"⏳ **【発走30分前 注目馬速報】{rlbl}**"
            if stage == "30m"
            else f"🚨 **【発走5分前 最終確定判定】{rlbl}**（リアルオッズ・馬体重反映）"
        )
        lines = [hdr]
        for it in recs:
            wt_s = f"馬体重:{it['cur_weight']}kg({it['cur_wdiff']:+d}kg) / " if it["cur_weight"] > 0 else ""
            od_s = f"単勝**{it['live_odds']:.1f}倍({it['live_pop']}人気)**" if it["live_odds"] > 0 else "オッズ未取得"
            bt_m = f" 💰自動投票【複勝 {it['_bet_stake']:,}円】" if (stage == "5m" and it["_is_auto_bet"]) else ""
            hname = re.sub(r"\s*\([^)]*\)\s*$", "", it["horse_id"]).strip()
            lines.append(
                f"・**{it['_role_lbl']}{bt_m} | {it['hnum']}番 {hname}**\n"
                f"  {od_s} / {wt_s}EV:**{it['ev']:.2f}** / 基礎:**{it['base_ability']:.0f}** / 総合M:**{it['m_score']:.1f}**\n"
                f"  根拠: {it['reason'] or '-'}"
            )
        if placed > 0:
            lines.append(f"💰 **テスト運用台帳へ自動エントリー完了（計{placed}頭）**")
        try:
            from ticket_builder import build_ticket_block
            _tb = build_ticket_block(rows, stage=stage)
            if _tb:
                lines.append("")
                lines.append(_tb)
        except Exception as _tbe:
            log(f"[WARN] ticket_builder ??? ({race_id}): {_tbe}")
        send_discord("\n".join(lines))

    # 4. Webサイト同期は非同期で裏へ投げる（メイン監視をブロックしない）
    trigger_async_site_publish([target_date_str], rebuild=False)
    log(f"チェックポイント完了 [{stage}] {race_id} 所要 {time.time() - t0:.1f}秒")


def main():
    if not acquire_singleton_lock():
        return

    ensure_ledger_table()
    ensure_shadow_table()
    ensure_snapshot_table()
    notified = load_state()
    last_hb = 0.0

    log("=== Mの法則 コア監視・5分前オッズ記録エンジン起動 (PID:" + str(os.getpid()) + ") ===")
    try:
        send_discord("🟢 **【恒久分離コア監視エンジン起動】** サイトビルドと完全分離した軽量監視ループ（10秒周期・5分前スナップショット記録・自動復旧対応）を開始しました。", channel="admin", suppress_startup=True)
    except Exception as e:
        log(f"[WARN] 起動通知失敗: {e}")

    while True:
        try:
            now = datetime.now()
            today_str = now.strftime("%Y-%m-%d")
            tomorrow_str = (now + timedelta(days=1)).strftime("%Y-%m-%d")

            # 1分ごとのハートビート（生存証明ログ）
            if time.time() - last_hb >= 60:
                last_hb = time.time()
                log(f"[HEARTBEAT] 正常監視中 | notified_count={len(notified)}")

            # A. 前日20:00〜23:59 の間、30分間隔（00分/30分スロット）で翌日分オッズ＆EV更新
            if now.hour >= 20:
                slot30 = now.minute // 30
                k_eve30 = f"eve30_{tomorrow_str}_{now.hour:02d}_{slot30}"
                if k_eve30 not in notified and check_jra_race_day(tomorrow_str)[0]:
                    notified.add(k_eve30)
                    save_state(notified)
                    run_periodic_odds_refresh(tomorrow_str, "前日30分定期")

            # B. 前日23:00〜23:45 翌日確定一覧送信
            k_eve23 = f"eve23_{tomorrow_str}"
            if now.hour == 23 and now.minute < 45 and k_eve23 not in notified:
                if check_jra_race_day(tomorrow_str)[0]:
                    notified.add(k_eve23)
                    save_state(notified)
                    run_eve_2300_summary(tomorrow_str)

            # C. 当日早朝 (06:00〜08:59) 30分間隔オッズ更新
            if 6 <= now.hour <= 8:
                slot30 = now.minute // 30
                k_em = f"em_{today_str}_{now.hour:02d}_{slot30}"
                if k_em not in notified and check_jra_race_day(today_str)[0]:
                    notified.add(k_em)
                    save_state(notified)
                    run_periodic_odds_refresh(today_str, "早朝30分定期")

            # D. 当日開催中 (09:00〜16:35) 5分間隔オッズ更新
            if (9 <= now.hour <= 15) or (now.hour == 16 and now.minute <= 35):
                slot5 = (now.minute // 5) * 5
                k_d5 = f"d5_{today_str}_{now.hour:02d}{slot5:02d}"
                if k_d5 not in notified and check_jra_race_day(today_str)[0]:
                    notified.add(k_d5)
                    save_state(notified)
                    run_periodic_odds_refresh(today_str, "当日5分定期")
                    _restore_locked_5m_odds(today_str)

            # E. 当日開催レースの 30分前・5分前 チェック＆発走15分後の自動精算
            races = []
            try:
                con = _connect_db(str(DB_PATH), read_only=True)
                races = con.execute("""
                    SELECT r.race_id, COALESCE(NULLIF(r.post_time, ''), MAX(p.post_time), '') AS pt
                    FROM races r
                    LEFT JOIN predictions p ON r.race_id = p.race_id
                    WHERE SUBSTR(CAST(r.date AS VARCHAR), 1, 10) = ?
                    GROUP BY r.race_id, r.post_time
                    HAVING pt <> ''
                """, [today_str]).fetchall()
                con.close()
            except Exception as e:
                log(f"[WARN] レース時刻取得失敗: {e}")

            need_settle = False
            for race_id, pt in races:
                try:
                    hh, mm = map(int, pt.split(":"))
                    post_dt = now.replace(hour=hh, minute=mm, second=0, microsecond=0)
                    diff_min = (post_dt - now).total_seconds() / 60.0

                    # 発走 26〜32分前
                    k30 = f"30m_{race_id}"
                    if 26.0 <= diff_min <= 32.0 and k30 not in notified:
                        notified.add(k30)
                        save_state(notified)
                        run_race_checkpoint(str(race_id), today_str, "30m", diff_min)

                    # 発走 3.5〜7.5分前（厳密5分前枠・締切2分前までに十分間に合うタイミング）
                    k5 = f"5m_{race_id}"
                    if 3.5 <= diff_min <= 7.5 and k5 not in notified:
                        notified.add(k5)
                        save_state(notified)
                        run_race_checkpoint(str(race_id), today_str, "5m", diff_min)

                    # 発走後 12〜25分で自動精算
                    k_set = f"settle_{race_id}"
                    if -25.0 <= diff_min <= -12.0 and k_set not in notified:
                        notified.add(k_set)
                        save_state(notified)
                        need_settle = True
                except Exception as re_err:
                    log(f"[WARN] {race_id} 判定例外: {re_err}")

            if need_settle:
                try:
                    msgs = settle_pending_bets(now.strftime("%Y%m%d"))
                    if msgs:
                        send_discord("📊 **【テスト運用 自動精算速報】**\n" + "\n".join(msgs))
                        trigger_async_site_publish([today_str], rebuild=False)
                except Exception as se_err:
                    log(f"[WARN] 自動精算例外: {se_err}")

        except Exception as loop_err:
            log(f"[CRITICAL-RECOVERED] メインループ内例外を捕捉して継続: {loop_err}")

        time.sleep(10)



def _restore_locked_5m_odds(date_str: str):
    """発走5分前を過ぎたレース・購入済みレースの live_odds を5分前スナップショット/購入時オッズで固定保護する"""
    try:
        con = _connect_db(str(DB_PATH))
        now_dt = datetime.now()
        rows = con.execute("""
            SELECT r.race_id, COALESCE(NULLIF(r.post_time, ''), MAX(p.post_time), '') AS pt
            FROM races r
            LEFT JOIN predictions p ON r.race_id = p.race_id
            WHERE SUBSTR(CAST(r.date AS VARCHAR), 1, 10) = ?
            GROUP BY r.race_id, r.post_time
            HAVING pt <> ''
        """, [date_str]).fetchall()
        locked_rids = []
        for rid, pt in rows:
            try:
                hh, mm = map(int, str(pt).split(":"))
                p_dt = now_dt.replace(hour=hh, minute=mm, second=0, microsecond=0)
                if (p_dt - now_dt).total_seconds() / 60.0 <= 5.0:
                    locked_rids.append(str(rid))
            except Exception:
                pass
        for rid in locked_rids:
            # 1) odds_snapshots_5m がある場合はそのオッズで predictions.live_odds を固定
            con.execute("""
                UPDATE predictions AS p
                SET live_odds = s.win_odds
                FROM odds_snapshots_5m AS s
                WHERE p.race_id = ? AND s.race_id = p.race_id AND p.hnum = s.horse_num AND s.win_odds > 0
            """, [rid])
            # 2) bet_ledger に購入記録がある馬は購入時オッズで固定
            con.execute("""
                UPDATE predictions AS p
                SET live_odds = b.odds
                FROM bet_ledger AS b
                WHERE p.race_id = ? AND b.race_id = p.race_id AND p.hnum = b.horse_num AND b.odds > 0
            """, [rid])
        con.close()
        if locked_rids:
            log(f"[LOCK-5M] 発走5分前ロック済み {len(locked_rids)}R のオッズを保護しました")
    except Exception as e:
        log(f"[WARN] 5分前オッズ保護例外: {e}")



# --- Single Instance Lock (added to prevent duplicate watchers) ---
import os as _os_lock
import sys as _sys_lock
import msvcrt as _msvcrt_lock
import pathlib as _pathlib_lock

_WATCHER_LOCK_FP = None

def acquire_single_instance_lock(lock_name: str = "core_race_watcher.lock"):
    global _WATCHER_LOCK_FP
    lock_path = _pathlib_lock.Path(__file__).resolve().parent / "data" / lock_name
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    fp = open(lock_path, "a+")
    try:
        _msvcrt_lock.locking(fp.fileno(), _msvcrt_lock.LK_NBLCK, 1)
    except OSError:
        print(f"[SKIP] core_race_watcher is already running (lock held: {lock_path})")
        _sys_lock.exit(0)
    fp.seek(0)
    fp.truncate()
    fp.write(str(_os_lock.getpid()))
    fp.flush()
    _WATCHER_LOCK_FP = fp
    return fp
# ------------------------------------------------------------------

if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "dry_run_5m_guard":
        t_dt = sys.argv[2] if len(sys.argv) > 2 else datetime.now().strftime("%Y-%m-%d")
        t_rids = sys.argv[3:] if len(sys.argv) > 3 else None
        out = run_5m_odds_guard(t_dt, target_race_ids=t_rids, dry_run=True)
        print(json.dumps(out, ensure_ascii=False, indent=2))
        sys.exit(0)
    acquire_single_instance_lock()
    if len(sys.argv) > 1 and sys.argv[1] == "test_eve":
        t_dt = sys.argv[2] if len(sys.argv) > 2 else (datetime.now() + timedelta(days=1)).strftime("%Y-%m-%d")
        run_eve_2300_summary(t_dt)
    elif len(sys.argv) > 1 and sys.argv[1] == "test_odds":
        t_dt = sys.argv[2] if len(sys.argv) > 2 else (datetime.now() + timedelta(days=1)).strftime("%Y-%m-%d")
        run_periodic_odds_refresh(t_dt, "手動テスト更新")
    elif len(sys.argv) > 1 and sys.argv[1] == "test_race":
        rid = sys.argv[2]
        st = sys.argv[3] if len(sys.argv) > 3 else "5m"
        d_str = f"{rid[:4]}-{rid[4:6]}-{rid[6:8]}"
        run_race_checkpoint(rid, d_str, st, 5.0)
    else:
        main()
