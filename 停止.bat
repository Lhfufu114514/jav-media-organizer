@echo off
chcp 936 >nul
for /f "tokens=5" %%a in ('netstat -ano ^| findstr /C:"LISTENING" ^| findstr /C:":8777"') do (
  taskkill /f /pid %%a >nul 2>nul
)
echo ÒÑÍ£Ö¹¡£
timeout /t 2 >nul