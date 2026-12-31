@echo off
cd /d "%~dp0"
py -3 -m pip install -r requirements.txt pyinstaller
py -3 -m PyInstaller --noconsole --onefile --name EdgeTrash --collect-all tkinterdnd2 --hidden-import pystray._win32 --hidden-import settings_window --hidden-import winapi --hidden-import render --hidden-import fonts --hidden-import PIL._tkinter_finder edge_trash.pyw
pause
