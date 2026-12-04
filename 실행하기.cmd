@echo off
chcp 65001 >nul
cd /d "%~dp0"
where node >nul 2>nul
if %errorlevel%==0 (
  set "HANKKI_NODE=node"
) else (
  set "HANKKI_NODE=C:\Program Files\WindowsApps\OpenAI.CodexPrimaryRuntime.v26-1123-915-0_26.1123.915.0_x64__3k8sg7r9htsxt\dependencies\node\bin\node.exe"
)
if not "%HANKKI_NODE%"=="node" if not exist "%HANKKI_NODE%" (
  echo Node.js를 찾을 수 없습니다.
  echo Node.js를 설치하거나 VS Code Live Server로 dist/index.html을 실행해주세요.
  pause
  exit /b 1
)
echo.
echo 숭실한끼 로컬 서버
echo 브라우저에서 http://127.0.0.1:4173 을 여세요.
echo 종료하려면 이 창에서 Ctrl+C를 누르세요.
echo.
"%HANKKI_NODE%" server.mjs
pause
