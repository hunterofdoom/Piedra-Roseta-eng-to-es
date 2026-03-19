@echo off
chcp 65001 >nul
setlocal enabledelayedexpansion
title Traductor de Audios EN-ES

:: ==========================================================================
::  TraductorAudios.bat  --  lanzador de la interfaz grafica
::  Doble clic para instalar, configurar y traducir tus audios EN->ES
::  con deteccion automatica de hablantes y clonado de voz con XTTS v2
:: ==========================================================================

set "ROOT=%~dp0"
set "VENV=%ROOT%venv"
set "PY=%VENV%\Scripts\python.exe"
set "APPFILE=%ROOT%traductor_app.py"

cls
echo.
echo  ==========================================================
echo   Traductor de Audios  EN to ES
echo   Deteccion de hablantes / Clonado de voz / Local
echo  ==========================================================
echo.

:: -- 1. Verificar que traductor_app.py existe --
if not exist "%APPFILE%" (
    echo  [!] No se encuentra traductor_app.py en la misma carpeta que este .bat
    echo.
    echo      Asegurate de que el archivo traductor_app.py esta junto a
    echo      TraductorAudios.bat en la misma carpeta.
    echo.
    pause
    exit /b 1
)

:: -- 2. Verificar o Instalar Python 3.11 --
set "PYTHON_CMD="
python --version >nul 2>&1
if not errorlevel 1 (
    for /f "tokens=1,2,3 delims=. " %%a in ('python --version 2^>^&1') do (
        if "%%b"=="3" (
            if "%%c"=="10" set "PYTHON_CMD=python"
            if "%%c"=="11" set "PYTHON_CMD=python"
        )
    )
)

if "!PYTHON_CMD!"=="" (
    if exist "%LOCALAPPDATA%\Programs\Python\Python311\python.exe" (
        set "PYTHON_CMD=%LOCALAPPDATA%\Programs\Python\Python311\python.exe"
    )
)

if "!PYTHON_CMD!"=="" (
    echo  [!] Tu version de Python es demasiado moderna o no esta instalada.
    echo  [*] TTS / pyannote necesitan Python 3.10 o 3.11 maximo.
    echo.
    echo  [*] Descargando e instalando Python 3.11.9 automaticamente...
    curl -L "https://www.python.org/ftp/python/3.11.9/python-3.11.9-amd64.exe" -o "%TEMP%\python-3.11.9-amd64.exe"
    
    if errorlevel 1 (
        echo  [!] Error descargando Python. Verifica tu conexion a internet.
        pause
        exit /b 1
    )
    
    echo  [*] Instalando Python 3.11.9 en modo silencioso y anadiendo al PATH...
    echo      ^(Esto puede tardar un par de minutos, por favor espera^).
    "%TEMP%\python-3.11.9-amd64.exe" /quiet InstallAllUsers=0 PrependPath=1 Include_test=0
    
    if errorlevel 1 (
        echo  [!] Fallo durante la instalacion automatica de Python.
        pause
        exit /b 1
    )
    
    set "PYTHON_CMD=%LOCALAPPDATA%\Programs\Python\Python311\python.exe"
    if not exist "!PYTHON_CMD!" (
        echo  [!] Se instalo Python, pero no se encuentra en la ruta habitual.
        pause
        exit /b 1
    )
    echo  [OK] Python 3.11.9 instalado exitosamente.
) else (
    for /f "tokens=2" %%v in ('"!PYTHON_CMD!" --version 2^>^&1') do echo  [OK] Python %%v compatible detectado.
)


:: -- 4. Crear entorno virtual --
if exist "%PY%" (
    echo  [OK] Entorno virtual existente
) else (
    echo  [*] Creando entorno virtual aislado en %VENV% usando Python 3.11...
    "!PYTHON_CMD!" -m venv "%VENV%"
    if errorlevel 1 (
        echo  [!] Error al crear el entorno virtual.
        echo      Prueba a borrar la carpeta venv si existe y ejecuta como Administrador.
        pause
        exit /b 1
    )
    if not exist "%PY%" (
        echo  [!] Error: el entorno virtual se creo pero no se encuentra python.exe
        echo      Ruta esperada: %PY%
        pause
        exit /b 1
    )
    echo  [*] Actualizando pip...
    "%PY%" -m pip install --upgrade pip -q
    echo  [OK] Entorno virtual 3.11 listo
)

:: -- 5. Lanzar la interfaz grafica --
echo  [OK] Iniciando interfaz grafica...
echo.
"%PY%" "%APPFILE%"

endlocal
