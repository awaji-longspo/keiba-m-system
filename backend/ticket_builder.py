# -*- coding: utf-8 -*-
import re

def _clean_name(horse_id: str) -> str:
    return re.sub(r"\s*\([^)]*\)\s*$", "", str(horse_id or "")).strip()

def _get_role(r: dict) -> str:
    return str(r.get("role_tag") or "NONE").upper()

def build_ticket_block(rows: list, stage: str = "morning") -> str:
    if not rows:
        return ""

    if any(_get_role(r) == "DOMINANT_FAV" for r in rows):
        return "🎯 **連系・3連系**：⏸ 見送り推奨（`DOMINANT_FAV` 1強レース）"

    def _w_penalty(r: dict) -> float:
        wd = int(r.get("cur_wdiff") or 0)
        if stage in ("30m", "5m") and abs(wd) >= 12:
            return -10.0
        return 0.0

    def _is_danger(r: dict) -> bool:
        return _get_role(r) == "DANGER_FAV" or "危険" in str(r.get("judge") or "")

    v_axes = sorted(
        [r for r in rows if _get_role(r) == "VALUE_AXIS" and not _is_danger(r)],
        key=lambda r: (float(r.get("ev") or 0) * 10 + float(r.get("m_score") or 0) + _w_penalty(r)),
        reverse=True,
    )
    t_axes = sorted(
        [r for r in rows if _get_role(r) == "TRUST_AXIS" and not _is_danger(r)],
        key=lambda r: (float(r.get("m_score") or 0) + _w_penalty(r), float(r.get("prob") or 0)),
        reverse=True,
    )

    axis = v_axes[0] if v_axes else (t_axes[0] if t_axes else None)
    if not axis:
        return ""

    a_num = int(axis.get("hnum") or 0)
    a_name = _clean_name(axis.get("horse_id"))
    a_role = _get_role(axis)
    a_ev = float(axis.get("ev") or 0)
    a_od = float(axis.get("live_odds") or 0)
    a_wd = int(axis.get("cur_wdiff") or 0)

    himos = sorted(
        [r for r in rows if _get_role(r) == "HIMO" and not _is_danger(r)],
        key=lambda r: (float(r.get("m_score") or 0) + _w_penalty(r), float(r.get("ev") or 0)),
        reverse=True,
    )
    pool = [r for r in (t_axes + v_axes + himos) if int(r.get("hnum") or 0) != a_num]
    seen, opps = set(), []
    for o in pool:
        hn = int(o.get("hnum") or 0)
        if hn > 0 and hn not in seen:
            seen.add(hn)
            opps.append(o)

    if len(opps) < 2:
        return ""

    max_opp = 3 if stage == "5m" else 4
    o_nums = [str(int(x.get("hnum"))) for x in opps[:max_opp]]
    o2 = ",".join(o_nums[:2])
    o3 = ",".join(o_nums[:3])
    o4 = ",".join(o_nums)

    stage_lbl = {
        "morning": "先行フォーメーション",
        "30m": "結論フォーメーション（馬体重・直近オッズ反映）",
        "5m": "最終ロック（直前オッズ・絞り込み）",
    }.get(stage, "フォーメーション")

    w_note = f" / 馬体重 `{a_wd:+d}kg`" if (stage in ("30m", "5m") and int(axis.get("cur_weight") or 0) > 0) else ""
    lines = [
        f"🎯 **{stage_lbl}**｜軸 `{a_num}` {a_name}（`{a_role}` / `{a_od:.1f}倍` / EV `{a_ev:.2f}`{w_note}）",
        f"  ワイド: `{a_num} - {o3}` / 馬連: `{a_num} - {o4}` / 馬単: `{a_num} → {o3}`",
        f"  3連複: `{a_num} - {o4}` / 3連単: `{a_num} → {o2} → {o4}`",
    ]
    return "\n".join(lines)
