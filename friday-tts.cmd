@echo off
rem Постоянный сервер живого голоса Friday (Microsoft Irina Desktop).
rem Запускать на ПК при включении, рядом с Ollama.
cd /d "%~dp0"
title Friday TTS Server (Irina)
python remote_tts_server.py
pause
