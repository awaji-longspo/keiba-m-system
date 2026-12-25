import json
import pathlib
import re
from collections import defaultdict
from datetime import datetime

ROOT = pathlib.Path(__file__).resolve().parent.parent
RACES_DIR = ROOT / "frontend" / "public" / "data" / "races"
OUT_PATH = ROOT / "frontend" / "public" / "data" / "lab_stats.json"


def parse_hnum(val) -> int:
    if isinstance(val, int):
        return val
    if isinstance(val, dict):
        return int(val.get("hnum") or val.get("horse_num") or val.get("umaban") or 0)
    if isinstance(val, str):
        m = re.match(r"^\s*(\d+)", val)
        if m:
            return int(m.group(1))
    return 0


def m_band(ms: float) -> str:
    if ms < 50: return "<50"
    if ms < 60: return "50-59"
    if ms < 65: return "60-64"
    if ms < 70: return "65-69"
    if ms < 75: return "70-74"
    if ms < 80: return "75-79"
    return "80+"


def pop_band(pop: int) -> str:
    if pop <= 0: return "不明"
    if pop <= 3: return "1-3人気"
    if pop <= 6: return "4-6人気"
    if pop <= 9: return "7-9人気"
    return "10人気~"


def init_stat():
    return {
        "n": 0, "win": 0, "second": 0, "third": 0, "out": 0,
        "ret_win": 0.0, "ret_place": 0.0,
        "sum_pop": 0.0, "n_pop": 0,
        "sum_odds": 0.0, "n_odds": 0,
        "hits": []
    }


def update_stat(st: dict, fr: int, odds: float, pop: int, win_pay: float, place_pay: float, name: str = "", rdate: str = "", rid: str = ""):
    st["n"] += 1
    if fr == 1:
        st["win"] += 1
        pay = win_pay if win_pay > 0 else (odds * 100.0 if odds > 0 else 0.0)
        st["ret_win"] += pay
        st["hits"].append({"name": name, "type": "単勝", "payout": int(round(pay)), "pop": pop, "odds": round(odds, 1), "date": rdate, "race_id": rid})
    elif fr == 2:
        st["second"] += 1
    elif fr == 3:
        st["third"] += 1
    else:
        st["out"] += 1

    if fr <= 3 and place_pay > 0:
        st["ret_place"] += place_pay
        if fr > 1:
            st["hits"].append({"name": name, "type": "複勝", "payout": int(round(place_pay)), "pop": pop, "odds": round(odds, 1), "date": rdate, "race_id": rid})

    if pop > 0:
        st["sum_pop"] += pop
        st["n_pop"] += 1
    if odds > 0:
        st["sum_odds"] += odds
        st["n_odds"] += 1


def finalize_stat(st: dict) -> dict:
    n = st["n"]
    if n == 0:
        return {
            "n": 0, "record": "0-0-0-0",
            "win": 0, "second": 0, "third": 0, "out": 0,
            "win_rate": 0.0, "top2_rate": 0.0, "top3_rate": 0.0,
            "win_roi": 0.0, "place_roi": 0.0,
            "avg_pop": 0.0, "avg_odds": 0.0,
            "top_hits": []
        }
    top2 = st["win"] + st["second"]
    top3 = top2 + st["third"]
    top_hits = sorted(st["hits"], key=lambda x: -x["payout"])[:3]
    return {
        "n": n,
        "record": f"{st['win']}-{st['second']}-{st['third']}-{st['out']}",
        "win": st["win"], "second": st["second"], "third": st["third"], "out": st["out"],
        "win_rate": round(st["win"] / n * 100, 1),
        "top2_rate": round(top2 / n * 100, 1),
        "top3_rate": round(top3 / n * 100, 1),
        "win_roi": round(st["ret_win"] / (n * 100.0) * 100, 1),
        "place_roi": round(st["ret_place"] / (n * 100.0) * 100, 1),
        "avg_pop": round(st["sum_pop"] / st["n_pop"], 1) if st["n_pop"] else 0.0,
        "avg_odds": round(st["sum_odds"] / st["n_odds"], 1) if st["n_odds"] else 0.0,
        "top_hits": top_hits,
    }


def main():
    race_files = sorted(RACES_DIR.glob("*.json"))
    all_confirmed = []

    for jf in race_files:
        try:
            d = json.loads(jf.read_text(encoding="utf-8"))
        except Exception:
            continue
        ents = d.get("entries") or []
        if not any(int(e.get("finish_rank") or 0) > 0 for e in ents):
            continue
        rdate = jf.stem[:8]
        all_confirmed.append((rdate, jf.stem, d))

    dates = sorted({x[0] for x in all_confirmed})
    recent_dates = set(dates[-2:]) if len(dates) >= 2 else set(dates)

    go_total, go_recent = init_stat(), init_stat()
    honmei_total, honmei_recent = init_stat(), init_stat()  # 本命馬（購入馬以外）
    axis_total, axis_recent = init_stat(), init_stat()      # 連軸馬（購入馬以外）

    danger_total, danger_fav = init_stat(), init_stat()
    by_m = defaultdict(init_stat)
    by_cross = defaultdict(init_stat)
    by_surface = defaultdict(init_stat)

    tickets = {
        k: {"races": 0, "bets": 0, "hits": 0}
        for k in ["wide", "umaren", "umatan", "sanrenpuku", "sanrentan"]
    }

    for rdate, rid, d in all_confirmed:
        is_recent = rdate in recent_dates
        ents = d.get("entries") or []
        by_num = {int(e.get("horse_num") or 0): e for e in ents}

        surface = str(d.get("course") or d.get("surface") or "")
        sf_key = "芝" if "芝" in surface else ("ダート" if "ダ" in surface else "その他")

        sb = d.get("strategy_banner") or {}
        selected_nums = set()

        # 1) 購入馬（GO / is_selected_bet）
        for e in ents:
            fr = int(e.get("finish_rank") or 0)
            if fr <= 0:
                continue
            hn = int(e.get("horse_num") or 0)
            ms = float(e.get("m_score") or 0)
            pop = int(e.get("popularity") or 0)
            od = float(e.get("odds") or 0)
            wp = float(e.get("win_payout") or 0)
            pp = float(e.get("place_payout") or 0)
            hname = str(e.get("horse_name") or "")
            jg = str(e.get("judge") or "")
            fdb = str(e.get("fav_danger_badge") or "")

            if e.get("is_selected_bet") or ("GO" in jg or "Go" in jg or "🔥" in jg):
                selected_nums.add(hn)
                update_stat(go_total, fr, od, pop, wp, pp, hname, rdate, rid)
                if is_recent:
                    update_stat(go_recent, fr, od, pop, wp, pp, hname, rdate, rid)

            if "消耗" in jg or "危険" in jg or "消耗" in fdb or "消し" in fdb:
                update_stat(danger_total, fr, od, pop, wp, pp, hname, rdate, rid)
                if 1 <= pop <= 3:
                    update_stat(danger_fav, fr, od, pop, wp, pp, hname, rdate, rid)

            if ms > 0:
                mb = m_band(ms)
                pb = pop_band(pop)
                update_stat(by_m[mb], fr, od, pop, wp, pp, hname, rdate, rid)
                update_stat(by_cross[(mb, pb)], fr, od, pop, wp, pp, hname, rdate, rid)
                if ms >= 60:
                    update_stat(by_surface[sf_key], fr, od, pop, wp, pp, hname, rdate, rid)

        # 2) 本命馬（shadow_horse: 購入馬以外）
        hon_num = parse_hnum(sb.get("shadow_horse"))
        if hon_num and hon_num not in selected_nums and hon_num in by_num:
            e = by_num[hon_num]
            fr = int(e.get("finish_rank") or 0)
            if fr > 0:
                update_stat(honmei_total, fr, float(e.get("odds") or 0), int(e.get("popularity") or 0),
                            float(e.get("win_payout") or 0), float(e.get("place_payout") or 0),
                            str(e.get("horse_name") or ""), rdate, rid)
                if is_recent:
                    update_stat(honmei_recent, fr, float(e.get("odds") or 0), int(e.get("popularity") or 0),
                                float(e.get("win_payout") or 0), float(e.get("place_payout") or 0),
                                str(e.get("horse_name") or ""), rdate, rid)

        # 3) 連軸馬（axis_horse: 購入馬以外）
        ax_num = parse_hnum(sb.get("axis_horse"))
        if ax_num and ax_num not in selected_nums and ax_num in by_num:
            e = by_num[ax_num]
            fr = int(e.get("finish_rank") or 0)
            if fr > 0:
                update_stat(axis_total, fr, float(e.get("odds") or 0), int(e.get("popularity") or 0),
                            float(e.get("win_payout") or 0), float(e.get("place_payout") or 0),
                            str(e.get("horse_name") or ""), rdate, rid)
                if is_recent:
                    update_stat(axis_recent, fr, float(e.get("odds") or 0), int(e.get("popularity") or 0),
                                float(e.get("win_payout") or 0), float(e.get("place_payout") or 0),
                                str(e.get("horse_name") or ""), rdate, rid)

        # 4) 推奨馬券の的中率（ワイド / 馬連 / 馬単 / 3連複 / 3連単）
        if ax_num and ax_num in by_num:
            ax_fr = int(by_num[ax_num].get("finish_rank") or 99)

            wps = sb.get("wide_picks") or []
            if wps:
                tickets["wide"]["races"] += 1
                for w in wps:
                    opp = parse_hnum(w.get("opp_hnum") if isinstance(w, dict) else w)
                    if opp in by_num:
                        tickets["wide"]["bets"] += 1
                        opp_fr = int(by_num[opp].get("finish_rank") or 99)
                        if ax_fr <= 3 and opp_fr <= 3:
                            tickets["wide"]["hits"] += 1

            u_opps = [parse_hnum(x) for x in (sb.get("umaren_opps") or []) if parse_hnum(x) in by_num]
            if u_opps:
                tickets["umaren"]["races"] += 1
                tickets["umatan"]["races"] += 1
                for opp in u_opps:
                    opp_fr = int(by_num[opp].get("finish_rank") or 99)
                    tickets["umaren"]["bets"] += 1
                    if ax_fr <= 2 and opp_fr <= 2:
                        tickets["umaren"]["hits"] += 1
                    tickets["umatan"]["bets"] += 1
                    if ax_fr == 1 and opp_fr == 2:
                        tickets["umatan"]["hits"] += 1

            s_opps = [parse_hnum(x) for x in (sb.get("sanrentan_opps") or []) if parse_hnum(x) in by_num]
            if len(s_opps) >= 2:
                tickets["sanrenpuku"]["races"] += 1
                tickets["sanrentan"]["races"] += 1
                for i in range(len(s_opps)):
                    for j in range(i + 1, len(s_opps)):
                        o1, o2 = s_opps[i], s_opps[j]
                        f1 = int(by_num[o1].get("finish_rank") or 99)
                        f2 = int(by_num[o2].get("finish_rank") or 99)
                        tickets["sanrenpuku"]["bets"] += 1
                        if ax_fr <= 3 and f1 <= 3 and f2 <= 3:
                            tickets["sanrenpuku"]["hits"] += 1
                        tickets["sanrentan"]["bets"] += 2
                        if ax_fr == 1 and ((f1 == 2 and f2 == 3) or (f1 == 3 and f2 == 2)):
                            tickets["sanrentan"]["hits"] += 1

    for k, v in tickets.items():
        v["hit_rate"] = round(v["hits"] / v["bets"] * 100, 1) if v["bets"] else 0.0

    m_order = ["<50", "50-59", "60-64", "65-69", "70-74", "75-79", "80+"]
    p_order = ["1-3人気", "4-6人気", "7-9人気", "10人気~"]
    m_table = [{"band": k, **finalize_stat(by_m[k])} for k in m_order if by_m[k]["n"] > 0]
    cross_table = []
    for mb in m_order:
        if by_m[mb]["n"] == 0:
            continue
        cross_table.append({"band": mb, "cells": {pb: finalize_stat(by_cross[(mb, pb)]) for pb in p_order}})

    payload = {
        "updated_at": datetime.now().strftime("%Y-%m-%d %H:%M"),
        "confirmed_races": len(all_confirmed),
        "recent_dates": sorted(list(recent_dates)),
        "go": {"total": finalize_stat(go_total), "recent": finalize_stat(go_recent)},
        "honmei": {"total": finalize_stat(honmei_total), "recent": finalize_stat(honmei_recent)},
        "axis": {"total": finalize_stat(axis_total), "recent": finalize_stat(axis_recent)},
        "tickets": tickets,
        "wide": {"total": tickets["wide"], "recent": {"races": 0, "bets": 0, "hits": 0, "hit_rate": 0.0}},
        "danger": {"all": finalize_stat(danger_total), "fav": finalize_stat(danger_fav)},
        "m_table": m_table,
        "pop_order": p_order,
        "cross_table": cross_table,
        "by_surface_m60": {k: finalize_stat(v) for k, v in by_surface.items() if v["n"] > 0},
    }

    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUT_PATH.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[OK] Generated {OUT_PATH} ({len(all_confirmed)} races)")
    print("購入馬(GO):", payload["go"]["total"]["record"], f"単回:{payload['go']['total']['win_roi']}% 複回:{payload['go']['total']['place_roi']}% 人気:{payload['go']['total']['avg_pop']} オッズ:{payload['go']['total']['avg_odds']}")
    print("本命馬(購入以外):", payload["honmei"]["total"]["record"], f"単回:{payload['honmei']['total']['win_roi']}% 複回:{payload['honmei']['total']['place_roi']}% 人気:{payload['honmei']['total']['avg_pop']} オッズ:{payload['honmei']['total']['avg_odds']}")
    print("連軸馬(購入以外):", payload["axis"]["total"]["record"], f"単回:{payload['axis']['total']['win_roi']}% 複回:{payload['axis']['total']['place_roi']}% 人気:{payload['axis']['total']['avg_pop']} オッズ:{payload['axis']['total']['avg_odds']}")
    print("推奨馬券的中率:", {k: f"{v['hits']}/{v['bets']} ({v['hit_rate']}%)" for k, v in tickets.items()})


if __name__ == "__main__":
    main()
