@echo off
chcp 936 >nul
cd /d "%~dp0"
set HOST=0.0.0.0
echo 以局域网模式启动（手机/平板可访问）...
netstat -ano | findstr /C:"LISTENING" | findstr /C:":8777" >nul
if not errorlevel 1 (
  echo 服务已在运行，先双击 停止.bat 再试
  pause
  exit /b
)
start "media-lib" /min pythonw "%~dp0serve.py"
timeout /t 3 >nul
type "%~dp0访问地址.txt" 2>nul
echo.
echo 令牌在 访问地址.txt 里，手机上要带 ?t=令牌
pause