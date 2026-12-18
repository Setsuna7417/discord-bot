@echo off
set "STARTUP=%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup"
> "%STARTUP%\discord_bot.vbs" echo CreateObject("WScript.Shell").Run """%~dp0start_minimized.vbs""", 0, False
echo Auto-start installed: the bot will start minimized when you log in.
echo To remove it, run uninstall_autostart.bat
pause
