@echo off
chcp 65001 >nul
cd /d "%~dp0"
where python >nul 2>nul
if errorlevel 1 (
  echo 未找到 Python。请先安装 Python 3，或用任意静态服务器打开本目录。
  echo 例如： npx serve .   或   php -S 127.0.0.1:8765
  pause
  exit /b 1
)
echo SSPU SP.League 本地预览： http://127.0.0.1:8765/
echo 按 Ctrl+C 停止。
start "" http://127.0.0.1:8765/
python -m http.server 8765 --bind 127.0.0.1
pause
