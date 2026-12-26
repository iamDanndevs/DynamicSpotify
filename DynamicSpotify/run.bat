@echo off
cd /d "%~dp0"
python -m pip install PySide6 || (pause & exit /b)
start "" pythonw island.pyw --install
echo Done. Now load the "extension" folder in brave://extensions
pause
