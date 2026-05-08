@echo off
REM Encerra o AudioMixer Pro

taskkill /F /IM pythonw.exe >nul 2>&1
if %ERRORLEVEL% equ 0 (
    echo AudioMixer Pro encerrado.
) else (
    echo Nenhum processo encontrado.
)
timeout /t 2 >nul
