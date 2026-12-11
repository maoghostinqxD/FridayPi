@echo off
rem Отдельное окно с живыми логами Friday с Raspberry Pi.
rem Запускать: friday-logs.cmd
title Friday logs (Raspberry Pi)
cd /d "%~dp0"
where wt.exe >nul 2>nul
if %errorlevel%==0 (
    start "Friday logs" wt.exe -d "%~dp0" cmd /k "ssh youlo@192.168.0.185 \"journalctl -u friday -f -o cat\""
) else (
    start "Friday logs" cmd /k "ssh youlo@192.168.0.185 \"journalctl -u friday -f -o cat\""
)
