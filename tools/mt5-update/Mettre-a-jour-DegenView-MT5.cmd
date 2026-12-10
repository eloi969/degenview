@echo off
rem MT5 gate verification: launcher comment only.
cd /d "%~dp0"
chcp 65001 >nul
where py.exe >nul 2>nul
if errorlevel 1 (
    python.exe -X utf8 "%~dp0Mettre-a-jour-DegenView-MT5.py" %*
) else (
    py.exe -3 -X utf8 "%~dp0Mettre-a-jour-DegenView-MT5.py" %*
)
if errorlevel 1 pause
