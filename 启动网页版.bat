@echo off
cd /d "%~dp0"
title 多机位波形监控 (网页版)

set "PY=C:\ProgramData\anaconda3\python.exe"
if not exist "%PY%" set "PY=python"

echo 启动中，浏览器会自动打开 http://127.0.0.1:8080/
echo 关闭本窗口即停止服务。
echo.
"%PY%" "%~dp0网页版\多机位波形监控_网页版.py" --port 21021 --http 8080

echo.
echo ============================
echo   服务已停止，窗口可关闭
echo ============================
pause >nul
