def _sync_all_with_paper_trader(_unused_con=None, race_list=None, rid=None, detail_obj=None):
    import duckdb, pathlib as _pl
    import sys as _sys
    _backend_dir = str(_pl.Path(__file__).resolve().parent)
    if _backend_dir not in _sys.path:
        _sys.path.insert(0, _backend_dir)
    try:
        import paper_trader as _pt
    except Exception:
        return race_list if race_list is not None else detail_obj

    db_p = _pl.Path(__file__).resolve().parent / "data" / "keiba.duckdb"
    local_con = duckdb.connect(str(db_p), read_only=True)
    try:
        def _get_ledger_bets(target_rid):
            try:
                rows = local_con.execute("""
                    SELECT horse_num, horse_name, COALESCE(odds, 0), COALESCE(stake, 0), COALESCE(reason, ''), COALESCE(status, 'PENDING')
                    FROM bet_ledger
                    WHERE race_id = ?
                    ORDER BY stake DESC, horse_num ASC
                """, [str(target_rid)]).fetchall()
                return [{
                    "hnum": int(hn),
                    "horse_name": str(hname or ""),
                    "odds": float(od or 0),
                    "stake": int(st or 0),
                    "reason": str(rs or ""),
                    "status": str(st_lbl or "PENDING")
                } for hn, hname, od, st, rs, st_lbl in rows]
            except Exception:
                return []

        def _get_locked_5m_odds(target_rid):
            try:
                rows = local_con.execute("""
                    SELECT horse_num, COALESCE(win_odds, 0)
                    FROM odds_snapshots_5m
                    WHERE race_id = ?
                """, [str(target_rid)]).fetchall()
                return {int(hn): float(od) for hn, od in rows if float(od or 0) > 0}
            except Exception:
                return {}

        def _build_rows(target_rid):
            locked_5m = _get_locked_5m_odds(target_rid)
            rows_raw = local_con.execute("""
                SELECT e.horse_num, e.horse_id, COALESCE(p.live_odds, 0), COALESCE(p.prob, 0),
                       COALESCE(p.ev, 0), COALESCE(p.best_roi, 0), COALESCE(p.judge, ''),
                       COALESCE(p.reason, ''), COALESCE(p.m_score, 0), COALESCE(p.base_ability, 0),
                       COALESCE(p.m_minus, 0), COALESCE(p.race_label, '')
                FROM race_entries e
                LEFT JOIN predictions p ON e.race_id = p.race_id AND e.horse_id = p.horse_id
                WHERE e.race_id = ?
                ORDER BY e.horse_num
            """, [target_rid]).fetchall()
            res = []
            for hn, hid, od, pr, ev, roi, jg, rs, ms, ba, mm, rlbl in rows_raw:
                h_int = int(hn)
                eff_od = locked_5m.get(h_int, float(od or 0))
                res.append({
                    "race_id": str(target_rid), "hnum": h_int, "horse_id": str(hid),
                    "live_odds": eff_od, "prob": float(pr or 0), "ev": float(ev or 0),
                    "best_roi": float(roi or 0), "judge": str(jg or ""), "reason": str(rs or ""),
                    "m_score": float(ms or 0), "base_ability": float(ba or 0), "m_minus": float(mm or 0),
                    "race_label": str(rlbl or "")
                })
            return res

        if race_list is not None:
            for item in race_list:
                r_id = str(item.get("race_id") or item.get("id") or "")
                if not r_id:
                    continue
                r_rows = _build_rows(r_id)
                st_info = _pt.analyze_race_strategy(r_id, r_rows)
                item["fav_badge"] = st_info.get("fav_badge", "")
                sh_obj = st_info.get("shadow")
                item["shadow_label"] = f"{sh_obj['tier_label']} {sh_obj['horse']['hnum']}番{sh_obj['horse']['horse_name']}" if sh_obj else ""
                ledger = _get_ledger_bets(r_id)
                if ledger:
                    item["has_pick"] = True
                    item["pick_count"] = len(ledger)
                    item["pick_horses"] = [
                        f"{b['hnum']}番{b['horse_name']}({b['odds']:.1f}倍/{b['stake']}円)"
                        for b in ledger
                    ]
                else:
                    picks = st_info["real_picks"]
                    item["has_pick"] = len(picks) > 0
                    item["pick_count"] = len(picks)
                    item["pick_horses"] = [
                        f"{p['row']['hnum']}番{str(p['row']['horse_id']).split(' (')[0]}({p['rule']})"
                        for p in picks
                    ]
            return race_list

        if detail_obj is not None and isinstance(detail_obj, dict):
            r_id = str(rid or detail_obj.get("race_id") or detail_obj.get("id") or "")
            entries = detail_obj.get("entries") or detail_obj.get("horses") or []
            if r_id and entries:
                st_d = _pt.analyze_race_strategy(r_id, _build_rows(r_id))
                fav_d = st_d.get("fav")
                sh_d = st_d.get("shadow")
                try:
                    from features.race_context_analyzer import estimate_race_pace as _erp
                    _p_info = _erp(local_con, r_id)
                    detail_obj["pace_label"] = _p_info.get("pace_label", detail_obj.get("pace_label", ""))
                    detail_obj["pace_reason"] = _p_info.get("pace_reason", detail_obj.get("pace_reason", ""))
                    detail_obj["formation"] = _p_info.get("formation", {"nige": [], "senko": [], "sashi": [], "oikomi": []})
                    detail_obj["position_shocks"] = _p_info.get("position_shocks", [])
                except Exception:
                    pass
                # 各馬 entries へ独立フィールドを書き戻し（基礎能力・Mスコア・EV・ROIの欠損防止）
                _row_map = {int(r["hnum"]): r for r in _build_rows(r_id)}
                for _e in entries:
                    _hn = int(_e.get("horse_num") or _e.get("umaban") or 0)
                    if _hn in _row_map:
                        _rr = _row_map[_hn]
                        _e["m_score"] = _rr["m_score"]
                        _e["base_ability"] = _rr["base_ability"]
                        _e["m_ev"] = _rr["ev"]
                        _e["ev"] = _rr["ev"]
                        _e["best_roi"] = _rr["best_roi"]
                        _e["m_minus"] = _rr["m_minus"]
                        if _rr.get("judge"):
                            _e["judge"] = _rr["judge"]
                        if _rr.get("reason"):
                            _e["factor_text"] = _rr["reason"]

                detail_obj["strategy_banner"] = {
                    "venue": st_d.get("venue", ""),
                    "fav_hnum": fav_d["hnum"] if fav_d else 0,
                    "fav_name": fav_d["horse_name"] if fav_d else "",
                    "fav_odds": fav_d["odds"] if fav_d else 0.0,
                    "fav_type": st_d.get("fav_type", "NONE"),
                    "fav_badge": st_d.get("fav_badge", ""),
                    "shadow_tier": sh_d["tier_code"] if sh_d else "",
                    "shadow_label": sh_d["tier_label"] if sh_d else "",
                    "shadow_horse": f"{sh_d['horse']['hnum']}番 {sh_d['horse']['horse_name']} ({sh_d['horse']['odds']:.1f}倍)" if sh_d else "",
                    "axis_horse": f"{st_d['axis']['hnum']}番 {st_d['axis']['horse_name']}" if st_d.get("axis") else "軸不在(見送り)",
                    "umaren_opps": [f"{x['hnum']}番{x['horse_name']}({x['odds']:.1f}倍)" for x in st_d.get("umaren_opps", [])],
                    "sanrentan_opps": [f"{x['hnum']}番{x['horse_name']}" for x in st_d.get("sanrentan_opps", [])],
                    "wide_picks": st_d.get("wide_picks", []),
                }
                if fav_d and st_d.get("fav_type") not in ("NONE", "SOLID"):
                    for e in entries:
                        if int(e.get("horse_num") or e.get("umaban") or 0) == fav_d["hnum"]:
                            e["fav_danger_badge"] = st_d.get("fav_badge", "")

                ledger = _get_ledger_bets(r_id)
                locked_5m = _get_locked_5m_odds(r_id)
                if ledger:
                    ledger_map = {b["hnum"]: (idx + 1, b) for idx, b in enumerate(ledger)}
                    for e in entries:
                        hn = int(e.get("horse_num") or e.get("umaban") or 0)
                        if hn in locked_5m:
                            e["live_odds"] = locked_5m[hn]
                            if "odds" in e:
                                e["odds"] = locked_5m[hn]
                        if hn in ledger_map:
                            rank_no, b = ledger_map[hn]
                            mark = "◎" if rank_no == 1 else "○"
                            if b["odds"] > 0:
                                e["live_odds"] = b["odds"]
                                if "odds" in e:
                                    e["odds"] = b["odds"]
                            e["judge"] = f"🔥 購入済 {mark} ({b['stake']}円)"
                            e["is_selected_bet"] = True
                            e["pick_rank"] = rank_no
                        else:
                            old_j = str(e.get("judge") or "")
                            if "🔥" in old_j or "GO" in old_j or "勝負軸" in old_j:
                                e["judge"] = "⏸ 見送り(選出外)"
                            e["is_selected_bet"] = False
                            e["pick_rank"] = 99
                    detail_obj["has_pick"] = True
                else:
                    picks = st_d["real_picks"]
                    pick_map = {int(p["hnum"]): (idx + 1, p["rule"]) for idx, p in enumerate(picks)}
                    for e in entries:
                        hn = int(e.get("horse_num") or e.get("umaban") or 0)
                        if hn in locked_5m:
                            e["live_odds"] = locked_5m[hn]
                            if "odds" in e:
                                e["odds"] = locked_5m[hn]
                        if hn in pick_map:
                            rank_no, rule_lbl = pick_map[hn]
                            mark = "◎" if rank_no == 1 else "○"
                            e["judge"] = f"🔥 GO {mark} ({rule_lbl})"
                            e["is_selected_bet"] = True
                            e["pick_rank"] = rank_no
                        else:
                            old_j = str(e.get("judge") or "")
                            if "🔥" in old_j or "GO" in old_j or "勝負軸" in old_j:
                                e["judge"] = "⏸ 見送り(選出外)"
                            e["is_selected_bet"] = False
                            e["pick_rank"] = 99
                    detail_obj["has_pick"] = len(picks) > 0
            return detail_obj
        return detail_obj
    finally:
        local_con.close()

import json
import os
import shutil
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

BASE_DIR = Path(__file__).resolve().parent
ROOT_DIR = BASE_DIR.parent
LOCK_FILE = BASE_DIR / "logs" / "site_publisher.lock"
LOG_FILE = BASE_DIR / "logs" / "site_publisher.log"

sys.path.insert(0, str(BASE_DIR))
sys.path.insert(0, str(BASE_DIR / "src"))



# === KINPAI_KEEP_HELPER ===

def _write_json_utf8_atomic(path, payload):
    from pathlib import Path as _P
    import json as _j, os as _o, tempfile as _t
    target = _P(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    text = _j.dumps(payload, ensure_ascii=False)
    # 自己検証: UTF-8 BOMなし・再パース可能であること
    _j.loads(text)
    fd, tmp_name = _t.mkstemp(prefix=".tmp_", suffix=".json", dir=str(target.parent))
    try:
        with _o.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
        _o.replace(tmp_name, str(target))
    except Exception:
        try:
            _o.unlink(tmp_name)
        except OSError:
            pass
        raise


_FIXED_RACE_DISTANCES = {
    "202701040611": 2000,  # 日刊スポーツ賞中山金杯 (芝2000m)
    "202701040811": 1600,  # スポニチ賞京都金杯 (芝1600m)
}

def _apply_fixed_karte_distance(kid: str, payload: dict) -> dict:
    dist = _FIXED_RACE_DISTANCES.get(str(kid))
    if not dist or not isinstance(payload, dict):
        return payload
    race = payload.get("race")
    if isinstance(race, dict):
        race["distance"] = dist
    if "distance" in payload:
        payload["distance"] = dist
    mining = payload.get("mining")
    if isinstance(mining, dict) and "distance" in mining:
        mining["distance"] = dist
    return payload

def _merge_kinpai_karte_races(items, k_dir):
    cleaned = []
    for r in items:
        if not isinstance(r, dict):
            continue
        rid = str(r.get("race_id") or "")
        if rid.startswith("g_"):
            continue
        r = dict(r)
        if rid == "202701040611":
            r["distance"] = 2000
        if rid == "202612050611":
            r["surface"] = "Turf"
        cleaned.append(r)
    return cleaned


def log(msg: str):
    line = f"[{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}] {msg}"
    print(line, flush=True)
    LOG_FILE.parent.mkdir(parents=True, exist_ok=True)
    with open(LOG_FILE, "a", encoding="utf-8") as f:
        f.write(line + "\n")



def restart_local_servers():
    """--rebuild 後にローカルの FastAPI(8000) と Next.js(3000) を自動再起動し、古いメモリ/ビルドキャッシュを完全一掃する"""
    try:
        ps_kill = (
            "Get-CimInstance Win32_Process | "
            "Where-Object { $_.CommandLine -match 'uvicorn|next-server|next start|next dev' } | "
            "ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }"
        )
        subprocess.run(["powershell", "-NoProfile", "-Command", ps_kill], check=False, capture_output=True)
        time.sleep(1.0)
        subprocess.Popen(
            [r"C:\Users\awaji\AppData\Local\Programs\Python\Python314\python.exe", "-m", "uvicorn", "api.main:app", "--host", "127.0.0.1", "--port", "8000"],
            cwd=str(BASE_DIR / "src"),
            creationflags=0x08000000 if os.name == "nt" else 0,
        )
        subprocess.Popen(
            ["cmd.exe", "/c", "npm run start -- -p 3000"],
            cwd=str(ROOT_DIR / "frontend"),
            creationflags=0x08000000 if os.name == "nt" else 0,
        )
        log("[Local] ローカルサーバー (API:8000 / Frontend:3000) を最新ビルドで自動再起動しました")
    except Exception as e:
        log(f"[WARN] ローカルサーバー自動再起動スキップ: {e}")

def acquire_lock() -> bool:
    LOCK_FILE.parent.mkdir(parents=True, exist_ok=True)
    if LOCK_FILE.exists():
        try:
            old_pid = int(LOCK_FILE.read_text(encoding="utf-8").strip())
            # 10分以上前の古いロックは強制解除
            if time.time() - LOCK_FILE.stat().st_mtime > 600:
                LOCK_FILE.unlink(missing_ok=True)
            else:
                res = subprocess.run(["tasklist", "/FI", f"PID eq {old_pid}"], capture_output=True, text=True)
                if str(old_pid) in res.stdout:
                    log(f"[SKIP] 別の site_publisher (PID:{old_pid}) が実行中のため多重起動をスキップします")
                    return False
        except Exception:
            pass
    LOCK_FILE.write_text(str(os.getpid()), encoding="utf-8")
    return True


def release_lock():
    try:
        if LOCK_FILE.exists() and LOCK_FILE.read_text(encoding="utf-8").strip() == str(os.getpid()):
            LOCK_FILE.unlink(missing_ok=True)
    except Exception:
        pass


def export_shadow_portfolio_json(data_dir: Path, db_path: Path | None = None) -> None:
    import duckdb
    """shadow_axis_o3_20_mix3_state (300k Stage制) を portfolio.json に反映する。"""
    db = db_path or (Path(__file__).resolve().parent / "data" / "keiba.duckdb")
    if not db.exists():
        return
    con = duckdb.connect(str(db), read_only=True)
    try:
        tables = {r[0] for r in con.execute("SHOW TABLES").fetchall()}
        if "shadow_axis_o3_20_mix3_state" not in tables:
            return
        row = con.execute("""
            SELECT rule_version, current_stage, bankroll, peak_bankroll, updated_at
            FROM shadow_axis_o3_20_mix3_state
            ORDER BY updated_at DESC
            LIMIT 1
        """).fetchone()
        if not row:
            return
        rule_ver, stage, bankroll, peak, updated_at = row
        init_bal = 300_000
        net_profit = int(bankroll) - init_bal

        p_path = data_dir / "portfolio.json"
        existing = {}
        if p_path.exists():
            try:
                existing = json.loads(p_path.read_text(encoding="utf-8"))
            except Exception:
                existing = {}
        if not isinstance(existing, dict):
            existing = {}

        stage_stake = {0: 100, 1: 100, 2: 200, 3: 300, 4: 500}.get(int(stage), 100)
        existing.update({
            "rule_version": str(rule_ver),
            "bet_mode": "STAGE_MIX3",
            "strategy_badge": f"{rule_ver} / Stage {int(stage)} ({stage_stake}pt)",
            "current_stage": int(stage),
            "initial_balance": init_bal,
            "current_balance": int(bankroll),
            "peak_balance": int(peak),
            "net_profit": net_profit,
            "total_bets": 0,
            "settled_bets": 0,
            "pending_bets": 0,
            "win_count": 0,
            "win_rate": 0.0,
            "total_stake": 0,
            "total_payout": 0,
            "roi_pct": 0.0,
            "bets": [],
            "chart": [{"name": "2027/01/01 (Reset)", "balance": int(bankroll), "profit": net_profit}],
            "updated_at": str(updated_at),
        })
        _write_json_utf8_atomic(p_path, existing)
        out_fe = Path(r"C:\Users\awaji\keiba-m-system\frontend\public\data\portfolio.json")
        if out_fe.parent.exists():
            _write_json_utf8_atomic(out_fe, existing)
        print(f"[Export] portfolio.json synced to {rule_ver} Stage {stage} bankroll={bankroll}")
    finally:
        con.close()


def export_ev_m_v2_summary(data_dir: Path | None = None) -> Path | None:
    """ev_m_v2 シャドウ並走サマリー（3枠ROI/損益 + SKIP/NO_ODDS分離カバレッジ）を data/ev_m_v2_summary.json へ出力"""
    target_dir = Path(data_dir) if data_dir else (ROOT_DIR / "frontend" / "public" / "data")
    target_dir.mkdir(parents=True, exist_ok=True)
    out_path = target_dir / "ev_m_v2_summary.json"
    try:
        import ev_m_v2 as _ev2
        summary = _ev2.build_ev_m_v2_summary()
        if not isinstance(summary, dict) or "coverage" not in summary:
            log("[WARN] ev_m_v2_summary 生成結果が不正のためスキップ")
            return None
        # 縮小上書き防止ガード: 既存に精算済件数があるのに新規が0件なら上書きしない
        if out_path.exists():
            try:
                old_obj = json.loads(out_path.read_text(encoding="utf-8"))
                old_settled = int((old_obj.get("overall") or {}).get("settled") or 0)
                new_settled = int((summary.get("overall") or {}).get("settled") or 0)
                if old_settled > 0 and new_settled == 0:
                    log(f"[ガード] ev_m_v2_summary.json 空上書きを防止 (old_settled={old_settled}, new_settled=0)")
                    return out_path
            except Exception as _ge:
                log(f"[ガード警告] ev_m_v2_summary.json 既存読込スキップ: {_ge}")
        _write_json_utf8_atomic(out_path, summary)
        out_fe_data = ROOT_DIR / "frontend" / "out" / "data"
        if (ROOT_DIR / "frontend" / "out").exists():
            _write_json_utf8_atomic(out_fe_data / "ev_m_v2_summary.json", summary)
        cov = summary.get("coverage") or {}
        ov = summary.get("overall") or {}
        log(
            f"[Export] ev_m_v2_summary.json 書き出し完了 "
            f"(settled={ov.get('settled', 0)}, roi={ov.get('roi', 0.0)}%, "
            f"SKIP={cov.get('skip_horses', 0)}, NO_ODDS={cov.get('no_odds_horses', 0)}/{cov.get('total_horses', 0)})"
        )
        return out_path
    except Exception as e:
        log(f"[WARN] ev_m_v2_summary.json 書き出し失敗: {e}")
        return None


def export_json_files(target_dates: list[str]):
    import sync_netlify as sn
    from api.karte_router import list_karte_races, get_race_karte

    data_dir = ROOT_DIR / "frontend" / "public" / "data"
    (data_dir / "races").mkdir(parents=True, exist_ok=True)
    (data_dir / "karte").mkdir(parents=True, exist_ok=True)

    races = sn.list_races() if hasattr(sn, "list_races") else []
    if races:
        (data_dir / "races.json").write_text(json.dumps(_sync_all_with_paper_trader(None, race_list=races), ensure_ascii=False), encoding="utf-8")
    if hasattr(sn, "get_portfolio"):
        (data_dir / "portfolio.json").write_text(json.dumps(sn.get_portfolio(), ensure_ascii=False), encoding="utf-8")

    if hasattr(sn, "get_race_detail"):
        target_r = [r for r in races if str(r.get("date") or r.get("race_date") or "")[:10] in target_dates]
        for r in target_r:
            rid = str(r["race_id"])
            (data_dir / "races" / f"{rid}.json").write_text(
                json.dumps(_sync_all_with_paper_trader(None, rid=rid, detail_obj=sn.get_race_detail(rid)), ensure_ascii=False), encoding="utf-8"
            )
        log(f"[Export] 対象日 {target_dates} のレースJSON {len(target_r)}件 書き出し完了")

    karte_races = list_karte_races()
    karte_races = _merge_kinpai_karte_races(karte_races, Path(__file__).resolve().parent.parent / 'frontend' / 'public' / 'data' / 'karte')
    _write_json_utf8_atomic(data_dir / "karte_races.json", karte_races)
    for kr in [x for x in karte_races if str(x.get("date", ""))[:10] in target_dates]:
        kid = kr["race_id"]
        out_path = data_dir / "karte" / f"{kid}.json"
        new_data = _apply_fixed_karte_distance(kid, get_race_karte(kid))
        # FORCED_KARTE_PICKS_HOOK
        _forced_map = {
            "202701040611": {
                "forced_winner_picks": [
                    {"name": "トロヴァトーレ", "reason": "延長(400m~)×5〜9番手 (3-0-0-5 / 単回488.8%)", "forced": True},
                    {"name": "シャンパンカラー", "reason": "延長(400m~)×5〜9番手 (3-0-0-5 / 単回488.8%)", "forced": True},
                ],
                "forced_danger_picks": [
                    {"name": "マイネルモーント", "reason": "G2×7着〜 (複勝率0.0%/複回0.0%)", "forced": True},
                    {"name": "トロヴァトーレ", "reason": "G2×7着〜 (複勝率0.0%/複回0.0%)", "forced": True},
                    {"name": "ヴェローチェエラ", "reason": "前走中日新聞杯 (0-0-0-18)", "forced": True},
                    {"name": "グランディア", "reason": "前走中日新聞杯 (0-0-0-18)", "forced": True},
                    {"name": "ミッキーゴールド", "reason": "前走中日新聞杯 (0-0-0-18)", "forced": True},
                ],
            },
            "202701040811": {
                "forced_winner_picks": [
                    {"name": "ウォーターリヒト", "reason": "東京新聞杯(G3)連対経験 (2-0-0-0 / 単回970.0%)", "forced": True},
                ],
                "forced_opponent_picks": [
                    {"name": "リアライズシリウス", "reason": "短縮(400m~)×2〜4番手 (複勝率20.0%/複回542.0%)", "forced": True},
                ],
            },
        }
        if str(kid) in _forced_map:
            if not isinstance(new_data, dict):
                new_data = {"race_id": str(kid)}
            for _k, _v in _forced_map[str(kid)].items():
                new_data[_k] = _v

        if isinstance(new_data, dict) and not new_data.get("error"):
            if out_path.exists():
                try:
                    old_data = json.loads(out_path.read_text(encoding="utf-8"))
                    if isinstance(old_data, dict):
                        old_p10 = (old_data.get("past_10_trend") or {}).get("items") or []
                        new_p10 = (new_data.get("past_10_trend") or {}).get("items") or []
                        if old_p10 and not new_p10:
                            new_data["past_10_trend"] = old_data["past_10_trend"]
                            print(f"[ガード] {kid}: past_10_trend の空上書きを防止", flush=True)
                        if old_data.get("sections") and not new_data.get("sections"):
                            new_data["sections"] = old_data["sections"]
                            print(f"[ガード] {kid}: sections の空上書きを防止", flush=True)
                        # highlights (win/partner/danger/buy/fade) はロジック変更時に更新できるようガードしない
                except Exception as _ge:
                    print(f"[ガード警告] {kid}: 既存JSON読込スキップ ({_ge})", flush=True)
            _write_json_utf8_atomic(out_path, new_data)
        else:
            print(f"[ガード] {kid}: error または無効データのため上書きスキップ", flush=True)

    # ev_m_v2 サマリーJSONも同期出力
    export_ev_m_v2_summary(data_dir)
    export_shadow_portfolio_json(data_dir)

    # ローカル配信用 out/data にも即コピー
    out_data = ROOT_DIR / "frontend" / "out" / "data"
    if (ROOT_DIR / "frontend" / "out").exists():
        shutil.copytree(
            data_dir,
            out_data,
            dirs_exist_ok=True,
            ignore=shutil.ignore_patterns("*.bak*", "*.tmp*", "*.log", "__pycache__"),
        )


def _validate_gh_pages_staged_diff(git_bin: str, wt_dir: Path, rebuild: bool) -> tuple[bool, list[str], str]:
    """
    .gh-pages-wt2 のステージ差分を検査するガード:
    - *.bak* / *.tmp* / *.log など不要ファイル混入を拒否
    - rebuild=False の高速同期では data/ と .nojekyll（既存時のみ docs/data/）以外の変更を拒否
    """
    res = subprocess.run(
        [git_bin, "diff", "--cached", "--name-only", "--diff-filter=AMCR"],
        cwd=str(wt_dir),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="ignore",
        timeout=20,
    )
    files = [ln.strip() for ln in res.stdout.splitlines() if ln.strip()]
    if not files:
        return True, [], ""

    bad_ext = [f for f in files if ".bak" in Path(f).name or ".tmp" in Path(f).name or f.endswith(".log")]
    if bad_ext:
        return False, files, f"不要バックアップ/一時ファイル混入を検出: {bad_ext[:5]}"

    if not rebuild:
        unexpected = [
            f for f in files
            if not (f.startswith("data/") or f.startswith("docs/data/") or f == ".nojekyll")
        ]
        if unexpected:
            return False, files, f"rebuild=False 時に data/ 以外の変更を検出: {unexpected[:5]}"

    return True, files, ""


def push_data_to_gh_pages(rebuild: bool = False, dry_run: bool = False):
    fe_dir = ROOT_DIR / "frontend"
    data_dir = fe_dir / "public" / "data"
    out_dir = fe_dir / "out"
    npm_bin = "npm.cmd" if os.name == "nt" else "npm"
    git_bin = shutil.which("git")
    if not git_bin:
        for cand in (
            r"C:\Program Files\Git\cmd\git.exe",
            r"C:\Program Files\Git\bin\git.exe",
        ):
            if os.path.exists(cand):
                git_bin = cand
                break
    if not git_bin:
        log("[Pages エラー] git.exe が見つかりません")
        return False

    # 公開直前に最新の ev_m_v2_summary.json を生成
    export_ev_m_v2_summary(data_dir)

    if rebuild or not out_dir.exists():
        log("[Pages] フロントエンド完全ビルド (npm run build) 実行中...")
        build_env = os.environ.copy()
        fe_bin = str(fe_dir / "node_modules" / ".bin")
        build_env["PATH"] = fe_bin + os.pathsep + build_env.get("PATH", "")
        b_res = subprocess.run([npm_bin, "run", "build"], cwd=str(fe_dir), env=build_env, timeout=180, capture_output=True, text=True, encoding="utf-8", errors="ignore")
        if b_res.returncode != 0:
            log(f"[Pages エラー] npm run build 失敗: {b_res.stderr[-300:]}")
            return False

    ignore_junk = shutil.ignore_patterns("*.bak*", "*.tmp*", "*.log", "__pycache__")
    if out_dir.exists() and data_dir.exists():
        shutil.copytree(data_dir, out_dir / "data", dirs_exist_ok=True, ignore=ignore_junk)
    (out_dir / ".nojekyll").write_text("", encoding="utf-8")

    wt_dir = ROOT_DIR / ".gh-pages-wt2"
    subprocess.run([git_bin, "worktree", "remove", "-f", str(wt_dir)], cwd=str(ROOT_DIR), capture_output=True, timeout=20)
    if wt_dir.exists():
        shutil.rmtree(wt_dir, ignore_errors=True)

    try:
        subprocess.run([git_bin, "fetch", "origin", "gh-pages"], cwd=str(ROOT_DIR), capture_output=True, timeout=30)
        wt_add = subprocess.run([git_bin, "worktree", "add", "-B", "gh-pages", str(wt_dir), "origin/gh-pages"], cwd=str(ROOT_DIR), capture_output=True, timeout=30)
        if wt_add.returncode != 0:
            subprocess.run([git_bin, "worktree", "add", "--orphan", "-b", "gh-pages", str(wt_dir)], cwd=str(ROOT_DIR), check=True, timeout=30)

        if rebuild:
            shutil.rmtree(ROOT_DIR / 'frontend' / '.next', ignore_errors=True)
            for item in wt_dir.iterdir():
                if item.name == ".git":
                    continue
                if item.is_dir():
                    shutil.rmtree(item, ignore_errors=True)
                else:
                    item.unlink(missing_ok=True)
            for item in out_dir.iterdir():
                dest = wt_dir / item.name
                if item.is_dir():
                    shutil.copytree(item, dest, dirs_exist_ok=True, ignore=ignore_junk)
                else:
                    shutil.copy2(item, dest)
        else:
            # 高速モード：data フォルダのみを上書き同期（.bak*/.tmp* は除外）
            if data_dir.exists():
                dst_mining = wt_dir / "data" / "karte" / "mining_index.json"
                src_mining = data_dir / "karte" / "mining_index.json"
                backup_mining = None
                if dst_mining.exists() and src_mining.exists():
                    try:
                        dst_obj = json.loads(dst_mining.read_text(encoding="utf-8"))
                        src_obj = json.loads(src_mining.read_text(encoding="utf-8"))
                        if isinstance(dst_obj, dict) and isinstance(src_obj, dict):
                            if len(dst_obj) >= 10 and len(src_obj) < 10:
                                backup_mining = dst_mining.read_text(encoding="utf-8")
                                print(f"[ガード] mining_index.json 縮小上書きを防止 ({len(src_obj)} < {len(dst_obj)})", flush=True)
                    except Exception as _me:
                        print(f"[ガード警告] mining_index.json 判定スキップ ({_me})", flush=True)
                shutil.copytree(data_dir, wt_dir / "data", dirs_exist_ok=True, ignore=ignore_junk)
                if backup_mining is not None:
                    dst_mining.write_text(backup_mining, encoding="utf-8")
                # もし docs/data が既存する場合のみミラー出力（通常は gh-pages ルート data/ のみ）
                if (wt_dir / "docs" / "data").exists() and (data_dir / "ev_m_v2_summary.json").exists():
                    shutil.copy2(data_dir / "ev_m_v2_summary.json", wt_dir / "docs" / "data" / "ev_m_v2_summary.json")
            (wt_dir / ".nojekyll").write_text("", encoding="utf-8")

        subprocess.run([git_bin, "add", "-A"], cwd=str(wt_dir), check=True, timeout=30)
        # WT2_BAK_SWEEP_V2: ステージ前に wt_dir 配下の .bak* を除去
        _bak_removed = []
        for _bf in list(wt_dir.rglob("*")):
            if _bf.is_file() and ".git" not in _bf.parts and ".bak" in _bf.name:
                _bak_removed.append(str(_bf.relative_to(wt_dir)))
                _bf.unlink(missing_ok=True)
        if _bak_removed:
            subprocess.run([git_bin, "reset"], cwd=str(wt_dir), capture_output=True, timeout=20)
            subprocess.run([git_bin, "add", "-A"], cwd=str(wt_dir), check=True, timeout=30)
            log(f"[Pages] .bak* 除去済み ({len(_bak_removed)}件)")
        ok_diff, staged_files, guard_err = _validate_gh_pages_staged_diff(git_bin, wt_dir, rebuild=rebuild)
        if not ok_diff:
            # ガード前に wt2/data 配下の .bak* を除去して再検査
            _wt_data = wt_dir / "data"
            if _wt_data.exists():
                for _bf in list(_wt_data.rglob("*")):
                    if _bf.is_file() and ".bak" in _bf.name:
                        _bf.unlink(missing_ok=True)
            subprocess.run([git_bin, "add", "-A"], cwd=str(wt_dir), check=False)
            ok_diff, staged_files, guard_err = _validate_gh_pages_staged_diff(git_bin, wt_dir, rebuild=rebuild)
            if not ok_diff:
                log(f"[ガード中止] .gh-pages-wt2 差分異常のため push を中止しました: {guard_err}")
                return False
            return False

        if not staged_files:
            log("[Pages] 差分なし（最新状態）")
            return True

        if dry_run:
            log(f"[Pages DRY-RUN] 差分ガード通過 ({len(staged_files)}件): {staged_files[:15]}")
            return True

        subprocess.run([git_bin, "commit", "-m", f"deploy(data): sync live odds {datetime.now().strftime('%H:%M:%S')}"], cwd=str(wt_dir), check=True, timeout=30)
        subprocess.run([git_bin, "push", "-f", "origin", "gh-pages"], cwd=str(wt_dir), check=True, timeout=45)
        log(f"[Pages] gh-pages への高速デプロイ完了 ({len(staged_files)}件)")
        return True
    finally:
        subprocess.run([git_bin, "worktree", "remove", "-f", str(wt_dir)], cwd=str(ROOT_DIR), capture_output=True, timeout=20)
        if wt_dir.exists():
            shutil.rmtree(wt_dir, ignore_errors=True)


def main():
    if not acquire_lock():
        return
    try:
        rebuild = "--rebuild" in sys.argv
        dates = [a for a in sys.argv[1:] if not a.startswith("--") and len(a) == 10]
        if not dates:
            dates = [datetime.now().strftime("%Y-%m-%d")]
        t0 = time.time()
        log(f"サイト同期開始 (dates={dates}, rebuild={rebuild})")
        export_json_files(dates)
        push_data_to_gh_pages(rebuild=rebuild)
        log(f"サイト同期完了 (所要 {time.time() - t0:.1f}秒)")
    except Exception as e:
        log(f"[ERROR] サイト同期例外: {e}")
    finally:
        if rebuild:
            restart_local_servers()
        release_lock()


if __name__ == "__main__":
    main()



