@echo off
cd /d %~dp0
echo Installing PyInstaller (one time)...
python -m pip install --upgrade pyinstaller
echo Building NtemFetch.exe ...
python tools\make_icons.py
python -m PyInstaller --onefile --windowed --name NtemFetch --icon assets\ntemfetch.ico --paths src main.py
echo.
echo Done. Your app is in the dist folder: dist\NtemFetch.exe
pause
