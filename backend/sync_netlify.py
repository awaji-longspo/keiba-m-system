import json, shutil, subprocess, sys
from datetime import datetime
from pathlib import Path

base_dir = Path(__file__).resolve().parent
fe_dir, gh_dir = base_dir.parent / "frontend", base_dir.parent / ".gh-pages-deploy"
sys.path.insert(0, str(base_dir / "src"))
from api.main import list_races, get_race_detail, get_portfolio
from api.karte_router import list_karte_races, get_race_karte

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
