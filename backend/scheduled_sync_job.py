import inspect, json, os, shutil, subprocess, sys
from datetime import datetime, timedelta
from pathlib import Path

base_dir = Path(__file__).resolve().parent
root_dir = base_dir.parent
sys.path.insert(0, str(base_dir))
sys.path.insert(0, str(base_dir / "src"))

from notify_discord import notify_eve_card
from run_phase4 import run_prediction
from api.karte_router import list_karte_races, get_race_karte


def cleanup_stale_duckdb_lock():
    import time
    wal = base_dir / "data" / "keiba.duckdb.wal"
    if wal.exists():
        time.sleep(2)

def find_32bit_python() -> list[str]:
    """JV-Link (32bit COM) 用の Python 実行コマンドを自動検出"""
    candidates = [
        ["py", "-3.14-32"],
        ["py", "-3.12-32"],
        ["py", "-3.11-32"],
        ["py", "-3.10-32"],
        ["py", "-3-32"],
    ]
    for cmd in candidates:
        try:
            r = subprocess.run(cmd + ["-c", "import struct; print(struct.calcsize('P')*8)"],
                               capture_output=True, text=True, timeout=5)
            if r.returncode == 0 and r.stdout.strip() == "32":
                return cmd
        except Exception:
            continue
    return [sys.executable]

def fetch_realtime_safe(yyyymmdd: str) -> bool:
    """JV-Link 速報オッズ取得（32bit Python + 30秒タイムアウトでハング防止）"""
    if "--skip-jv" in sys.argv:
        print("[JV-Link] --skip-jv 指定のためスキップします", flush=True)
        return False
    py32 = find_32bit_python()
    code = f"""
import inspect, sys
sys.path.insert(0, r'{base_dir}')
import import_real_jv
for name, fn in inspect.getmembers(import_real_jv, inspect.isfunction):
    src = inspect.getsource(fn)
    if '"rt"' in src or "'rt'" in src:
        print('[JV-Link 32bit実行]', name)
        fn('{yyyymmdd}')
        break
"""
    try:
        res = subprocess.run([sys.executable, "-c", code], timeout=30, capture_output=True, text=True, encoding="utf-8", errors="ignore")
        if res.stdout:
            print(res.stdout.strip(), flush=True)
        if res.returncode != 0 and res.stderr:
            lines = [x for x in res.stderr.strip().splitlines() if x.strip()]
            if lines:
                print(f"[JV-Link 警告] {lines[-1]}", flush=True)
        return res.returncode == 0
    except subprocess.TimeoutExpired:
        print("[JV-Link タイムアウト] 30秒超過のためスキップして次工程へ進みます", flush=True)
        return False
    except Exception as e:
        print(f"[JV-Link スキップ] {e}", flush=True)
        return False

def deploy_github_pages() -> bool:
    """frontend を静的ビルドし、gh-pages ブランチへ確実にデプロイする（ハング・ロック防止版）"""
    fe_dir = root_dir / "frontend"
    npm_bin = "npm.cmd" if os.name == "nt" else "npm"
    try:
        print("[Pages] 1/3 フロントエンド静的ビルド開始...", flush=True)
        b_res = subprocess.run([npm_bin, "run", "build"], cwd=str(fe_dir), text=True, encoding="utf-8", errors="ignore")
        if b_res.returncode != 0:
            print("[Pages ビルド失敗] npm run build がエラー終了しました", flush=True)
            return False

        out_dir = fe_dir / "out" if (fe_dir / "out").exists() else (fe_dir / "dist" if (fe_dir / "dist").exists() else None)
        if not out_dir:
            print("[Pages 警告] 出力ディレクトリ (out/dist) が見つかりません", flush=True)
            return False

        # public/data の最新JSONを確実に out/data へ同期コピー（Next.jsビルド時の取りこぼし恒久防止）
        pub_data = fe_dir / "public" / "data"
        if pub_data.exists():
            shutil.copytree(pub_data, out_dir / "data", dirs_exist_ok=True)
        (out_dir / ".nojekyll").write_text("", encoding="utf-8")
        print(f"[Pages] 2/3 gh-pages ブランチへ同期中 ({out_dir.name})...", flush=True)

        wt_dir = root_dir / ".gh-pages-wt"
        subprocess.run(["git", "worktree", "remove", "-f", str(wt_dir)], cwd=str(root_dir), capture_output=True)
        if wt_dir.exists():
            shutil.rmtree(wt_dir, ignore_errors=True)

        subprocess.run(["git", "fetch", "origin", "gh-pages"], cwd=str(root_dir), capture_output=True)
        wt_add = subprocess.run(["git", "worktree", "add", "-B", "gh-pages", str(wt_dir), "origin/gh-pages"], cwd=str(root_dir), capture_output=True)
        if wt_add.returncode != 0:
            subprocess.run(["git", "worktree", "add", "--orphan", "-b", "gh-pages", str(wt_dir)], cwd=str(root_dir), check=True)

        # 既存ファイルをクリアして out_dir の最新ビルド物をコピー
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
                shutil.copytree(item, dest, dirs_exist_ok=True)
            else:
                shutil.copy2(item, dest)

        print("[Pages] 3/3 gh-pages ブランチを GitHub へプッシュ中...", flush=True)
        subprocess.run(["git", "add", "-A"], cwd=str(wt_dir), check=True)
        diff = subprocess.run(["git", "diff", "--cached", "--quiet"], cwd=str(wt_dir))
        if diff.returncode != 0:
            subprocess.run(["git", "commit", "-m", "deploy: sync latest frontend & karte json"], cwd=str(wt_dir), check=True)
            subprocess.run(["git", "push", "-f", "origin", "gh-pages"], cwd=str(wt_dir), check=True)
            print("[Pages] gh-pages ブランチへの公開デプロイ完了！", flush=True)
        else:
            print("[Pages] gh-pages 差分なし（最新状態）", flush=True)

        subprocess.run(["git", "worktree", "remove", "-f", str(wt_dir)], cwd=str(root_dir), capture_output=True)
        # ビルドによる .next 上書きでローカル next dev が真っ白になるのを防ぐため自動再起動
        ps_script = root_dir / "start_local.ps1"
        if ps_script.exists() and os.name == "nt":
            subprocess.Popen(["powershell", "-ExecutionPolicy", "Bypass", "-File", str(ps_script)], cwd=str(root_dir))
        return True
    except Exception as e:
        print(f"[Pages 例外] {e}", flush=True)
        return False

        out_dir = fe_dir / "out" if (fe_dir / "out").exists() else (fe_dir / "dist" if (fe_dir / "dist").exists() else None)
        if not out_dir:
            print("[Pages 警告] 出力ディレクトリ (out/dist) が見つかりません", flush=True)
            return False

        (out_dir / ".nojekyll").write_text("", encoding="utf-8")
        print(f"[Pages] gh-pages ブランチへデプロイ中 ({out_dir.name})...", flush=True)
        d_res = subprocess.run([npx_bin, "gh-pages", "-d", out_dir.name, "-t", "true"], cwd=str(fe_dir), capture_output=True, text=True, encoding="utf-8", errors="ignore")
        if d_res.returncode == 0:
            print("[Pages] gh-pages ブランチへの公開デプロイ完了！", flush=True)
            return True
        print(f"[Pages デプロイ警告] {d_res.stderr[-300:]}", flush=True)
        return False
    except Exception as e:
        print(f"[Pages 例外] {e}", flush=True)
        return False

def sync_all_targets(target_dates: list[str], commit_msg: str) -> int:
    """予測再計算 -> カルテJSON書き出し -> mainプッシュ -> gh-pages公開デプロイ"""
    total_races = 0
    for dt_str in target_dates:
        df = run_prediction(target_date=dt_str, as_of_date=dt_str)
        if df is not None and not df.empty:
            total_races += df["race_id"].nunique()

    # 全レース一覧 (races.json / races/*.json / portfolio.json) を対象日限定で高速最新化
    print("[Export] races.json / portfolio.json / races/*.json 書き出し開始...", flush=True)
    import sync_netlify as sn
    d = root_dir / "frontend" / "public" / "data"
    (d / "races").mkdir(parents=True, exist_ok=True)
    races = sn.list_races() if hasattr(sn, "list_races") else []
    if races:
        (d / "races.json").write_text(json.dumps(races, ensure_ascii=False), encoding="utf-8")
    if hasattr(sn, "get_portfolio"):
        (d / "portfolio.json").write_text(json.dumps(sn.get_portfolio(), ensure_ascii=False), encoding="utf-8")
    if hasattr(sn, "get_race_detail"):
        target_r = [r for r in races if str(r.get("date") or r.get("race_date") or "")[:10] in target_dates]
        print(f"[Export] 対象日レース詳細 {len(target_r)}件 書き出し中...", flush=True)
        for r in target_r:
            rid = str(r["race_id"])
            (d / "races" / f"{rid}.json").write_text(json.dumps(sn.get_race_detail(rid), ensure_ascii=False), encoding="utf-8")
    print("[Export] 全レースJSON書き出し完了", flush=True)

    out_dir = root_dir / "frontend" / "public" / "data"
    (out_dir / "karte").mkdir(parents=True, exist_ok=True)
    karte_races = list_karte_races()
    (out_dir / "karte_races.json").write_text(json.dumps(karte_races, ensure_ascii=False), encoding="utf-8")
    for kr in [x for x in karte_races if str(x.get("date", "")) >= "2026-12-01"]:
        kid = kr["race_id"]
        (out_dir / "karte" / f"{kid}.json").write_text(json.dumps(get_race_karte(kid), ensure_ascii=False), encoding="utf-8")

    # 追跡対象を限定して安全に main へコミット・プッシュ（巨大ファイル混入防止）
    subprocess.run(["git", "add", ".gitignore", "frontend/public/data/", "backend/run_phase4.py", "backend/scheduled_sync_job.py"], cwd=str(root_dir), check=False)
    diff = subprocess.run(["git", "diff", "--cached", "--quiet"], cwd=str(root_dir))
    if diff.returncode != 0:
        subprocess.run(["git", "commit", "-m", commit_msg], cwd=str(root_dir), check=False)
        subprocess.run(["git", "push", "origin", "main"], cwd=str(root_dir), check=False)
        print("[GitHub] main ブランチへ最新JSON・コードをプッシュしました", flush=True)

    # GitHub Pages (gh-pagesブランチ) も必ず同時更新してローカルと一致させる
    deploy_github_pages()
    return total_races

def run_eve20():
    tmr = datetime.now() + timedelta(days=1)
    ymd_dash = tmr.strftime("%Y-%m-%d")
    ymd_num = tmr.strftime("%Y%m%d")
    sun_dash = (datetime.now() + timedelta(days=2)).strftime("%Y-%m-%d")
    print(f"[{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}] 前日20時ジョブ開始（対象日: {ymd_dash}）", flush=True)

    fetch_realtime_safe(ymd_num)

    target_dates = [ymd_dash]
    if tmr.weekday() == 5:
        target_dates.append(sun_dash)

    cnt = sync_all_targets(target_dates, f"chore(auto-eve20): sync odds & karte for {ymd_dash}")
    notify_eve_card(race_count=cnt, target_date=ymd_dash)
    print(f"[{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}] 前日20時ジョブ全工程完了（対象レース数: {cnt}）", flush=True)

def main():
    if "--eve20" in sys.argv:
        run_eve20()
        return
    now = datetime.now()
    print(f"[{now.strftime('%Y-%m-%d %H:%M:%S')}] 定時同期ジョブ開始", flush=True)
    fetch_realtime_safe(now.strftime("%Y%m%d"))
    sync_all_targets([now.strftime("%Y-%m-%d")], f"chore(auto-sync): update live odds & karte {now.strftime('%Y-%m-%d %H:%M')}")

if __name__ == "__main__":
    main()
