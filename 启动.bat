@echo off
chcp 936 >nul
cd /d "%~dp0"
rem 如果库不在默认位置，先改 config.py 或用环境变量，例如：
rem   set MEDIA_AV_LIB=E:\学习资料
netstat -ano | findstr /C:"LISTENING" | findstr /C:":8777" >nul
if not errorlevel 1 (
  echo 服务已经在跑了，直接打开页面
  start "" http://127.0.0.1:8777/
  exit /b
)
where pythonw >nul 2>nul
if errorlevel 1 (
  echo [错误] 没找到 pythonw，请先安装 Python 3.10+ 并勾选 "Add python.exe to PATH"
  pause
  exit /b 1
)
echo 正在启动本地媒体库服务...
start "media-lib" /min pythonw "%~dp0serve.py"
timeout /t 3 >nul
start "" http://127.0.0.1:8777/
echo 已启动。关闭本窗口不影响服务；要停服务请双击 停止.bat
timeout /t 3 >nul