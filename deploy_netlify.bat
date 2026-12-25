@echo off
cd /d C:\Users\awaji\keiba-m-system\frontend
echo [1/3] ビルド中（開発サーバーとは別フォルダを使用）...
call npm run build
if errorlevel 1 (
  echo ビルドに失敗しました。
  pause
  exit /b 1
)
echo [2/3] 古いNetlifyキャッシュを除去中...
if exist .netlify rmdir /s /q .netlify
echo [3/3] Netlify本番環境へ直接アップロード中...
call npx netlify-cli deploy --prod --no-build --dir=out
echo 完了しました！
pause
