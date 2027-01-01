import json, shutil, subprocess, sys
from datetime import datetime
from pathlib import Path

base_dir = Path(__file__).resolve().parent
fe_dir, gh_dir = base_dir.parent / "frontend", base_dir.parent / ".gh-pages-deploy"
sys.path.insert(0, str(base_dir / "src"))
from api.main import list_races, get_race_detail, get_portfolio
from api.karte_router import list_karte_races, get_race_karte


# === KINPAI_KEEP_HELPER ===
def _merge_kinpai_karte_races(items, k_dir):
    if not isinstance(items, list):
        items = []
    seen = {str(x.get("race_id") or x.get("id") or "") for x in items if isinstance(x, dict)}
    specs = [
        ("g_日刊スポーツ賞中山金杯", "2027-01-05", "中山", "日刊スポーツ賞中山金杯"),
        ("g_スポーツニッポン賞京都金杯", "2027-01-05", "京都", "スポーツニッポン賞京都金杯"),
    ]
    for rid, dt, venue_jp, label in specs:
        if rid in seen:
            continue
        fp = Path(k_dir) / f"{rid}.json"
        doc = json.loads(fp.read_text(encoding="utf-8-sig")) if fp.exists() else {}
        name = str(doc.get("race_name") or doc.get("title") or doc.get("name") or label)
        items.append({
            "race_id": str(doc.get("race_id") or rid),
            "date": str(doc.get("date") or dt),
            "venue": str(doc.get("venue") or venue_jp),
            "course": str(doc.get("course") or venue_jp),
            "race_num": doc.get("race_num") or 11,
            "race_name": name,
            "name": name,
            "surface": str(doc.get("surface") or ""),
            "distance": doc.get("distance") or "",
        })
        seen.add(rid)
    return items

def export_json():
    d = fe_dir / "public" / "data"
    (d / "races").mkdir(parents=True, exist_ok=True)
    (d / "karte").mkdir(parents=True, exist_ok=True)

    races = list_races()
    if races:
        (d / "races.json").write_text(json.dumps(races, ensure_ascii=False), encoding="utf-8")
    else:
        print("[WARN] list_races() returned empty; preserving existing races.json", flush=True)
    (d / "portfolio.json").write_text(json.dumps(get_portfolio(), ensure_ascii=False), encoding="utf-8")
    for r in [x for x in races if str(x.get("date", "")) >= "2026-12-01"]:
        (d / "races" / f"{r['race_id']}.json").write_text(json.dumps(get_race_detail(str(r["race_id"])), ensure_ascii=False), encoding="utf-8")

    karte_races = list_karte_races()
    if karte_races:
        karte_races = _merge_kinpai_karte_races(karte_races, Path(__file__).resolve().parent.parent / 'frontend' / 'public' / 'data' / 'karte')
        (d / "karte_races.json").write_text(json.dumps(karte_races, ensure_ascii=False), encoding="utf-8")
    else:
        print("[WARN] list_karte_races() returned empty; preserving existing karte_races.json", flush=True)
    for kr in [x for x in karte_races if str(x.get("date", "")) >= "2026-12-01"]:
        kid = str(kr["race_id"])
        (d / "karte" / f"{kid}.json").write_text(json.dumps(get_race_karte(kid), ensure_ascii=False), encoding="utf-8")

    return len(races)

def sync_to_netlify(rebuild=False):
    export_json()
    if rebuild:
        out_dir = fe_dir / "out"
        if out_dir.exists():
            shutil.rmtree(out_dir)
        subprocess.run("npm run build", cwd=str(fe_dir), shell=True, check=True)
        if out_dir.exists():
            for item in out_dir.iterdir():
                dest = gh_dir / item.name
                if item.is_dir():
                    shutil.copytree(item, dest, dirs_exist_ok=True)
                else:
                    shutil.copy2(item, dest)
    shutil.copytree(fe_dir / "public" / "data", gh_dir / "data", dirs_exist_ok=True)
    (gh_dir / ".nojekyll").write_text("", encoding="utf-8")
    subprocess.run("git add -A", cwd=str(gh_dir), shell=True, check=True)
    if subprocess.run("git diff --cached --quiet", cwd=str(gh_dir), shell=True).returncode != 0:
        subprocess.run(f'git commit -m "sync {datetime.now():%Y-%m-%d %H:%M:%S}"', cwd=str(gh_dir), shell=True, check=True)
        subprocess.run("git push -u origin gh-pages", cwd=str(gh_dir), shell=True, check=True)
        print("[GitHub Pages] 最新UI＋データプッシュ完了")
    else:
        print("[GitHub Pages] 差分なし（最新状態です）")

if __name__ == "__main__":
    sync_to_netlify(rebuild="--rebuild" in sys.argv)
