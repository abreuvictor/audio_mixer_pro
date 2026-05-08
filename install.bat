@echo off
echo ============================================================
echo   AudioMixer Pro - Instalador de Dependencias
echo ============================================================
echo.

python --version >nul 2>&1
if %ERRORLEVEL% neq 0 (
    echo [ERRO] Python nao encontrado!
    echo Instale o Python 3.10+ de https://python.org
    echo Marque "Add Python to PATH" durante a instalacao.
    pause
    exit /b 1
)

echo [OK] Python encontrado.
echo.
echo Instalando dependencias...
echo.

pip install pycaw psutil pystray Pillow keyboard comtypes --upgrade

if %ERRORLEVEL% neq 0 (
    echo.
    echo [ERRO] Falha ao instalar dependencias.
    echo Tente rodar este script como Administrador.
    pause
    exit /b 1
)

echo.
echo ============================================================
echo   Dependencias instaladas com sucesso!
echo ============================================================
echo.
echo Para iniciar:
echo   - start.bat        (modo silencioso - so na bandeja)
echo   - start_debug.bat  (mostra console com logs)
echo   - stop.bat         (encerra o programa)
echo.
pause
