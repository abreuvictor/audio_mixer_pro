@echo off

REM Verifica se esta como admin
net session >nul 2>&1
if %ERRORLEVEL% neq 0 (
    powershell -Command "Start-Process '%~f0' -Verb RunAs -WindowStyle Hidden"
    exit /b
)

REM Vai para a pasta do script
cd /d "%~dp0"

REM Inicia com pythonw (sem janela de console)
start "" pythonw audio_mixer.py

exit
