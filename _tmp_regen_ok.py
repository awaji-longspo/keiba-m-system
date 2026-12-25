import json, sys
from pathlib import Path
sys.path.insert(0, r"backend")
import mine_tokubetu_karte_v2 as m2

targets = [
    ("有馬記念", "arima_kinen.json"),
    ("阪神カップ", "hanshin_cup.json"),
    ("ホープフルステークス", "hopeful_stakes.json"),
]
for name, fname in targets:
    res = m2.build_karte_json(name, 10)
    out = Path(r"frontend\public\data\karte") / fname
    out.write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
    secs = res.get("sections") or {}
    s2 = (secs.get("2_distance_konkan") or {}).get("summary_rows") or []
    lr = (secs.get("4_experience_link") or {}).get("linked_races") or []
    r1 = secs.get("8_rote_p1") or {}
    print(f"\n[OK] {name} -> {fname}")
    print(f"  ②大区分: {[(x['label'], x['record'], x['win_roi'], x['place_roi']) for x in s2]}")
    print(f"  ④経験リンク({len(lr)}件): {[x['label'] for x in lr[:10]]}")
    print(f"  ⑧-1件数: rows={len(r1.get('rows') or [])} / hidden={len(r1.get('hidden_rows') or [])}")
