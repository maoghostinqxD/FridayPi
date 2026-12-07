@echo off
rem Открывает Friday в отдельном окне терминала, чтобы UI был цветным.
rem Примеры: friday.cmd --ui   (текстовый чат)
rem           friday.cmd        (голосовой режим)
cd /d "%~dp0"
where wt.exe >nul 2>nul
if %errorlevel%==0 (
    start "" wt.exe -d "%~dp0" cmd /k "python FridayPi.py %*"
) else (
    start "" cmd /k "python FridayPi.py %*"
)
