@echo off
cd /d "%~dp0"
echo SSPU SP.League Director
echo Overlay:  http://127.0.0.1:8770/broadcast.html
echo Director: http://127.0.0.1:8770/director.html
start "" cmd /c "timeout /t 2 /nobreak >nul & start http://127.0.0.1:8770/director.html"
python tools\broadcast_server.py
