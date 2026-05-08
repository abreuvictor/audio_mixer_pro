@echo off

REM Versao DEBUG - mostra o console com logs em tempo real

net session >nul 2>&1
if %ERRORLEVEL% neq 0 (
    echo Solicitando privilegios de administrador...
    powershell -Command "Start-Process '%~f0' -Verb RunAs"
    exit /b
)

cd /d "%~dp0"

echo ============================================================
echo   AudioMixer Pro - Modo DEBUG
echo ============================================================
echo.

python audio_mixer.py

if %ERRORLEVEL% neq 0 (
    echo.
    echo [ERRO] Falha ao iniciar.
    pause
)
