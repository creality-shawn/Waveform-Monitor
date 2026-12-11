@echo off
cd /d "%~dp0"
title 多机位实时波形观看器

set "PY=C:\ProgramData\anaconda3\python.exe"
if not exist "%PY%" set "PY=python"

"%PY%" "窗口版\多机位波形监控_窗口版.py"

echo.
echo ============================
echo   程序已退出，按任意键关闭
echo ============================
pause >nul
