@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"
set PYTHONIOENCODING=utf-8
set PYTHONUTF8=1

rem 优先用 python，找不到再用 py -3
set "PY=python"
%PY% --version >nul 2>nul
if errorlevel 1 set "PY=py -3"
%PY% --version >nul 2>nul
if errorlevel 1 (
  echo 未找到 Python。请安装 Python 3.10 或更高版本，并勾选 "Add python.exe to PATH"。
  pause
  exit /b 1
)

%PY% -c "import serial" >nul 2>nul
if errorlevel 1 (
  echo 正在安装 pyserial ...
  %PY% -m pip install pyserial
  if errorlevel 1 (
    echo pyserial 安装失败，请检查网络后重试。
    pause
    exit /b 1
  )
)

echo 请确认电台已停在 DISPLAY 的 FSX 桌面，并已连接 USB。
echo 可在本脚本后加参数，例如：run-selftest.bat --port COM5
echo.
%PY% .\fsx_selftest.py %*
set "RC=%ERRORLEVEL%"
echo.
echo 自测结束，返回码 %RC%。日志 fsx-selftest-*.log 已保存在本目录。
pause
exit /b %RC%
