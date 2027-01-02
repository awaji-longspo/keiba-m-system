import unicodedata
import re
import json
import urllib.request
from pathlib import Path

REPO_ROOT = Path(r"C:\Users\awaji\keiba-m-system")
KARTE_DIR = REPO_ROOT / "frontend" / "public" / "data" / "karte"

def _safe_filename_part(text: str) -> str:
    norm = unicodedata.normalize("NFKC", str(text or ""))
    cleaned = re.sub(r'[\\/:*?"<>|\s]+', "_", norm)
    cleaned = re.sub(r"[^0-9A-Za-z_\-\u3040-\u309F\u30A0-\u30FF\u4E00-\u9FFF]", "", cleaned)
    cleaned = re.sub(r"_+", "_", cleaned).strip("_")
    return cleaned[:48] or "race"

OUT_DIR = REPO_ROOT / "exports" / "notebooklm"

FIXED_DISTANCES = {
    "202701040611": 2000,
    "202701040811": 1600,
}

VENUE_COORDS = {
    "Nakayama": (35.7261, 139.9592, "中山競馬場"),
    "中山": (35.7261, 139.9592, "中山競馬場"),
    "Kyoto": (34.9064, 135.7244, "京都競馬場"),
    "京都": (34.9064, 135.7244, "京都競馬場"),
    "Tokyo": (35.6631, 139.4856, "東京競馬場"),
    "東京": (35.6631, 139.4856, "東京競馬場"),
    "Hanshin": (34.7798, 135.3601, "阪神競馬場"),
    "阪神": (34.7798, 135.3601, "阪神競馬場"),
    "Chukyo": (35.0669, 136.9903, "中京競馬場"),
    "中京": (35.0669, 136.9903, "中京競馬場"),
}

WMO_JA = {
    0: "快晴", 1: "晴れ", 2: "薄曇り", 3: "曇り",
    45: "霧", 51: "小雨", 53: "雨", 61: "弱い雨",
    63: "雨", 65: "強い雨", 71: "小雪", 73: "雪",
    80: "にわか雨", 81: "強いにわか雨", 95: "雷雨",
}


def _weather_block(course: str, rdate: str) -> str:
    info = VENUE_COORDS.get(course)
    if not info:
        return f"（天気予報取得スキップ：未登録の競馬場 '{course}'）"
    lat, lon, label = info
    url = (
        f"https://api.open-meteo.com/v1/forecast"
        f"?latitude={lat}&longitude={lon}"
        f"&daily=weathercode,precipitation_probability_max,temperature_2m_max,temperature_2m_min"
        f"&timezone=Asia%2FTokyo&forecast_days=7"
    )
    try:
        with urllib.request.urlopen(url, timeout=8) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        daily = data.get("daily", {})
        dates = daily.get("time", [])
        lines = [f"### 開催場天気予報（{label} / Open-Meteo）"]
        for i, d in enumerate(dates):
            if rdate and d == rdate:
                code = daily["weathercode"][i]
                pop = daily["precipitation_probability_max"][i]
                tmax = daily["temperature_2m_max"][i]
                tmin = daily["temperature_2m_min"][i]
                lines.append(f"- {d}: {WMO_JA.get(code, code)} / 降水確率 {pop}% / {tmin}〜{tmax}℃")
        if len(lines) == 1:
            for i, d in enumerate(dates[:5]):
                code = daily["weathercode"][i]
                pop = daily["precipitation_probability_max"][i]
                lines.append(f"- {d}: {WMO_JA.get(code, code)} / 降水確率 {pop}%")
        return "\n".join(lines)
    except Exception as e:
        return f"（天気予報取得失敗: {e}）"


def export_notebooklm_md(race_id: str, forced_override: dict | None = None) -> dict:
    src = KARTE_DIR / f"{race_id}.json"
    if not src.exists():
        raise FileNotFoundError(f"Karte JSON not found: {src}")
    data = json.loads(src.read_text(encoding="utf-8"))

    race = data.get("race", {})
    mining = data.get("mining", {})
    course = str(race.get("course") or "")
    rname = str(race.get("name") or mining.get("race_name") or race_id)
    rdate = str(race.get("date") or "")[:10]
    dist = FIXED_DISTANCES.get(race_id) or race.get("distance") or mining.get("distance") or "不明"

    hl = mining.get("highlights", {})

    def fmt_items(items: list) -> str:
        if not items:
            return "- なし"
        rows = []
        for it in items:
            rec = it.get("record") or f"n={it.get('n', '-')}"
            ex = " / ".join((it.get("examples_danger") or it.get("examples") or [])[:4])
            rows.append(f"- [{it.get('section', '')}] {it.get('label', '')} ({rec}) 例: {ex}")
        return "\n".join(rows)

    def fmt_forced(items: list) -> str:
        if not items:
            return ""
        rows = []
        for it in items:
            horses = ", ".join(it.get("horses") or [])
            ex = " / ".join((it.get("examples") or [])[:4])
            rows.append(f"- [統合] [{it.get('section', '')}] {it.get('label', '')} 馬: {horses} ({it.get('record', '')} / {it.get('roiText', '')}) 例: {ex}")
        return "\n".join(rows)

    fo = forced_override or {}
    win_txt = "\n".join(filter(None, [fmt_items(hl.get("win") or hl.get("buy") or []), fmt_forced(fo.get("winCards") or [])]))
    partner_txt = "\n".join(filter(None, [fmt_items(hl.get("partner") or []), fmt_forced(fo.get("partnerCards") or [])]))
    danger_txt = "\n".join(filter(None, [fmt_items(hl.get("danger") or hl.get("fade") or []), fmt_forced(fo.get("dangerCards") or [])]))

    horses = "\n".join(
        f"- {h.get('horse_num') or '-'}. {h.get('horse_name', '')}（{h.get('popularity') or '-'}人気 / {h.get('style_label') or '-'}）"
        for h in (data.get("horses") or [])
    ) or "- 未登録"

    weather = _weather_block(course, rdate)

    md = f"""# NotebookLM 作成用データ：{rname}（{rdate}）
- race_id: {race_id}
- コース・距離: {course} {dist}m

{weather}

## アワジの部屋 抽出データ
### 勝ち馬ピック条件
{win_txt}

### 相手ピック条件
{partner_txt}

### 危険（過信禁物）条件
{danger_txt}

### 出走馬一覧
{horses}

---

## NotebookLM 指示プロンプト
あなたは競馬歴30年の競馬馬券アナリスト。
以下のデータ解析と週末の天気予報を参照して予想を組み立て、テンプレート構成に従いnotebookLMに流すテキストを作成してください。

① レース特徴
当レースの開催特徴（過去10回のコース（AとかBとか、内回り外回り）、天候、馬場）から始まり、過去にどういう勝ち上がり馬・好走馬がいたかを振り返る。勝ち時計やラップ分析の傾向を語る。週末の天気予報が馬場傾向に与える影響も添える。

② 予想のポイント3点を1行テキストで挙げる

③ 予想印、馬名を挙げ、1頭ずつ推しポイントを説明。上位評価3頭は詳しく、下位3頭は端的に。

④ ②で挙げたポイントを詳しく、データを用いて補足説明する。データで足りない部分は検索して補完し、確定データと推測を分けて明記する。
"""
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    safe_name = _safe_filename_part(rname)
    out_path = OUT_DIR / f"{rdate or 'nodate'}_{race_id}_{safe_name}.txt"
    full_txt = build_full_notebooklm_text(data if "data" in locals() else {}, race_id if "race_id" in locals() else ""); md = full_txt; out_path.write_text(full_txt, encoding="utf-8")
    return {"path": str(out_path), "markdown": md}


def build_full_notebooklm_text(data: dict, race_id: str = "") -> str:
    import json
    race = data.get("race") or {}
    trend = data.get("past_10_trend") or {}
    items = trend.get("items") or []
    formation = data.get("formation") or {}
    danger = data.get("danger_horses") or []
    horses = data.get("horses") or []
    forced_w = data.get("forced_winner_picks") or []
    forced_o = data.get("forced_opponent_picks") or []
    rid = race_id or str(race.get("race_id") or "")

    lines = []
    lines.append("============================================================")
    lines.append(f"RACE: {race.get('name', '')} ({rid})")
    lines.append(
        f"DATE/COURSE: {race.get('date', '')} {race.get('course', '')} "
        f"{race.get('surface', '')}{race.get('distance', '')}m / "
        f"{race.get('pace_label', '')} / {race.get('expected_lap_type', '')}"
    )
    lines.append(f"REASON: {race.get('pace_reason', '')}")
    lines.append(
        f"BENCHMARK: win={race.get('benchmark_win_time', '')} / "
        f"3f={race.get('benchmark_3f', '')}"
    )
    lines.append("============================================================")
    lines.append("")
    lines.append("[1. PAST_10_TREND SUMMARY]")
    lines.append(str(trend.get("summary", "")))
    lines.append("")
    lines.append("[2. PAST_10_RESULTS_LAPS_PAYOUTS]")
    for it in items:
        p = it.get("payouts") or {}
        lines.append(
            f"- {it.get('date')} {it.get('course')} ({it.get('baba')}) | "
            f"time={it.get('finish_time')} | "
            f"3F={it.get('front_3f')} / 5F={it.get('front_5f')} - {it.get('back_5f')} / "
            f"3F={it.get('back_3f')} | lap={it.get('lap_type')}"
        )
        top3_str = " / ".join(
            f"{t.get('finish_pos')}着:{t.get('horse_name')}("
            f"{t.get('sex_age')},{t.get('odds')}倍,{t.get('popularity')}人,"
            f"通過{t.get('pass_order')},上3F {t.get('last_3f')},"
            f"{t.get('jockey')},{t.get('sire_info')}/{t.get('bms_info')})"
            for t in (it.get("top3") or [])
        )
        lines.append(f"  TOP3: {top3_str}")
        pop1 = it.get("pop1") or {}
        if pop1:
            lines.append(
                f"  1人気: {pop1.get('finish_pos')}着 {pop1.get('horse_name')}("
                f"{pop1.get('odds')}倍,通過{pop1.get('pass_order')},上3F {pop1.get('last_3f')})"
            )
        lines.append(
            f"  配当: 単勝 {p.get('win','')} / 複勝 {p.get('place','')} / "
            f"馬連 {p.get('quinella','')} / 馬単 {p.get('exacta','')} / "
            f"3連複 {p.get('trio','')} / 3連単 {p.get('trifecta','')}"
        )
    lines.append("")
    lines.append("[3. FORMATION]")
    lines.append(json.dumps(formation, ensure_ascii=False, indent=2))
    lines.append("")
    lines.append("[4. DANGER_HORSES]")
    lines.append(json.dumps(danger, ensure_ascii=False, indent=2))
    lines.append("")
    lines.append("[5. FORCED_PICKS]")
    lines.append(
        json.dumps(
            {"forced_winner_picks": forced_w, "forced_opponent_picks": forced_o},
            ensure_ascii=False,
            indent=2,
        )
    )
    lines.append("")
    lines.append(f"[6. HORSES_DETAIL_WITH_PAST_RUNS (COUNT={len(horses)})]")
    for h in horses:
        lines.append(
            f"--- #{h.get('horse_num')} {h.get('horse_name')} ({h.get('sex_age')}) | "
            f"rank={h.get('rank')} M={h.get('m_score')} "
            f"odds={h.get('odds')}({h.get('popularity')}人) | "
            f"{h.get('style_label')}/{h.get('lap_aptitude')}/"
            f"{h.get('dist_tag')}/{h.get('rote_tag')} ---"
        )
        lines.append(
            f"  血統: 父 {h.get('sire')} / 母父 {h.get('bms')} | "
            f"traits={json.dumps(h.get('traits', {}), ensure_ascii=False)}"
        )
        if h.get("stress_notes"):
            lines.append("  notes: " + " / ".join(h.get("stress_notes") or []))
        for r in (h.get("past_runs") or []):
            lines.append(
                f"  走歴: {r.get('date')} {r.get('course')} {r.get('race_name')} "
                f"{r.get('surface')}{r.get('distance')}m({r.get('baba')}) "
                f"{r.get('finish_pos')}着({r.get('popularity')}人) "
                f"通過{r.get('pass_order')} 上3F {r.get('last_3f')} lap={r.get('lap_type')}"
            )
        lines.append(json.dumps(h, ensure_ascii=False, indent=2))
    return "\n".join(lines)
