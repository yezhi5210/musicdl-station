@echo off
rem MusicDL 音乐台启动脚本
cd /d "%~dp0"
start "" "%~dp0venv\Scripts\pythonw.exe" "%~dp0main.py"
