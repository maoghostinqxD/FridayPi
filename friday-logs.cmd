@echo off
rem Живые логи Friday с Raspberry Pi в отдельном окне.
cd /d "%~dp0"
where wt.exe >nul 2>nul
if %errorlevel%==0 (
    start "Friday logs" wt.exe --title "Friday logs (Pi)" cmd /k "ssh youlo@192.168.0.185 journalctl -u friday -f -o cat"
) else (
    start "Friday logs" cmd /k "ssh youlo@192.168.0.185 journalctl -u friday -f -o cat"
)
