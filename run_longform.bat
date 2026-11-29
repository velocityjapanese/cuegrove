@echo off
cd /d "%~dp0"
echo ========================================================
echo   CUEGROVE - Live DJ Console Long-Form Generator
echo ========================================================
python bot.py --minutes 15
echo.
echo Render complete. Check output\ and FINAL_EXPORTED_VIDEOS.
pause

