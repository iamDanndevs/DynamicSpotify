@echo off
cd /d "%~dp0"
python -m pip install PySide6 winrt-runtime winrt-Windows.Foundation winrt-Windows.Foundation.Collections winrt-Windows.Media.Control winrt-Windows.Storage.Streams || (pause & exit /b)
start "" pythonw island.pyw --install
echo Done. Now load the "extension" folder in brave://extensions
pause
