# keiba-m-system 更新ルール (UPDATE_RULES.md)

ロジック修正時に出馬表の表示やDBデータに干渉させないための責務境界と標準手順。

## 1. ファイル別の「触る／触らない」ルール

| 変更内容 | 更新するファイル（ここだけ） | 触らない場所 |
|---|---|---|
| **ワイド・馬連・推奨買い目ロジック** | `backend/paper_trader.py` | `scheduled_sync_job.py`, `pipeline_runner.py`, `RaceClient.tsx` |
| **バッジ非表示・文言・レイアウト** | `frontend/src/app/races/[id]/RaceClient.tsx` / `page.tsx` | `paper_trader.py`, `site_publisher.py` |
| **JSONキー追加・同期ルート** | `backend/site_publisher.py`（`_sync_all_with_paper_trader`） | `scheduled_sync_job.py` に別ロジックを書かない |
| **DB取り込み・朝の自動処理** | `backend/pipeline_runner.py` / `import_real_jv.py` | 通常のロジック修正時には走らせない・止めない |

## 2. 禁止事項（事故防止）

1. **二重経路の禁止**
   - `scheduled_sync_job.py` は必ず `site_publisher._sync_all_with_paper_trader` 経由で `races.json` / `races/*.json` を書き出す。
   - 素の `sync_netlify` の出力を直接上書きしない。
2. **DB再構築の巻き込み禁止**
   - 買い目・UIロジックの修正時に `pipeline_runner.py auto_morning` やサーバー一括停止を混ぜない。
   - `auto_morning` は `races` / `race_entries` テーブルが実際に空になった・破損したときのみ実行する。
3. **サイレント失敗の放置禁止**
   - `import paper_trader` のパス（`backend`）が通っていることを前提に修正する。

## 3. アップデート時の標準3ステップ

1. **変更範囲の宣言**
   - パッチ適用前に「更新対象ファイル（1〜2ファイル）」と「触らないファイル」を明確にする。
2. **単体チェック（全件再生成より先に実行）**
   - Python 構文チェック: `py -3.14 -m py_compile backend\paper_trader.py`
   - 1レース単体テスト: `202612200601` 等で `_sync_all_with_paper_trader` を通し、`strategy_banner` / `wide_picks` を確認。
3. **最小範囲での反映**
   - ロジック変更のみ → `scheduled_sync_job.py` のみ実行（`PYTHONPATH` に `backend` と `backend\src` を含める）。
   - UI変更のみ → フロントエンドのリロード（`Ctrl + Shift + R`）のみ。

## 4. コマンド作成時の運用ルール

- 診断コマンドやログ確認コマンドは、原則として出力を自動でクリップボードへコピーする形（`| Set-Clipboard`）にする。