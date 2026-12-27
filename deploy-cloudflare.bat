@echo off
chcp 65001 >nul
cd /d "%~dp0"
python tools\build_cloudflare_pages.py || exit /b 1
npx --yes wrangler pages deploy cloudflare-pages --project-name=spleague --branch=main
if errorlevel 1 exit /b 1
echo.
echo Deployed: https://spleague.pages.dev/
pause
