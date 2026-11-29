@echo off
setlocal enabledelayedexpansion

echo =========================================================================
echo       SENTINEL AI - Local ML Microservice & Dashboard Launcher
echo =========================================================================
echo.

set "SCRIPT_DIR=%~dp0"
cd /d "%SCRIPT_DIR%"

:: 1. Locate Java Runtime
set "JAVA_EXE="
if defined JAVA_HOME (
    if exist "%JAVA_HOME%\bin\java.exe" set "JAVA_EXE=%JAVA_HOME%\bin\java.exe"
)
if "%JAVA_EXE%"=="" (
    if exist "C:\Program Files\Microsoft\jdk-17.0.20.101-hotspot\bin\java.exe" (
        set "JAVA_EXE=C:\Program Files\Microsoft\jdk-17.0.20.101-hotspot\bin\java.exe"
    ) else (
        where java >nul 2>&1
        if !ERRORLEVEL! equ 0 set "JAVA_EXE=java"
    )
)

if "%JAVA_EXE%"=="" (
    echo [ERROR] Java 17+ runtime not found!
    echo Please install OpenJDK 17 or higher and set JAVA_HOME.
    pause
    exit /b 1
)
echo [OK] Java runtime found: %JAVA_EXE%

:: 2. Locate Python Runtime & ML Directory
set "SENTINEL_ML_DIR="
if exist "%SCRIPT_DIR%..\sentinel-ml" (
    pushd "%SCRIPT_DIR%..\sentinel-ml"
    set "SENTINEL_ML_DIR=!CD!"
    popd
) else if exist "%SCRIPT_DIR%sentinel-ml" (
    pushd "%SCRIPT_DIR%sentinel-ml"
    set "SENTINEL_ML_DIR=!CD!"
    popd
)

set "PYTHON_EXE="
if defined SENTINEL_ML_DIR (
    if exist "%SENTINEL_ML_DIR%\.venv\Scripts\python.exe" (
        set "PYTHON_EXE=%SENTINEL_ML_DIR%\.venv\Scripts\python.exe"
    )
)
if "%PYTHON_EXE%"=="" (
    where python >nul 2>&1
    if !ERRORLEVEL! equ 0 set "PYTHON_EXE=python"
)

if "%PYTHON_EXE%"=="" (
    echo [WARNING] Python runtime not found on PATH or in .venv!
    echo [NOTICE] To enable Python ML Advisory features:
    if defined SENTINEL_ML_DIR (
        echo   cd "%SENTINEL_ML_DIR%"
        echo   python -m venv .venv
        echo   .venv\Scripts\pip install -r requirements.txt
    ) else (
        echo   cd sentinel-ml ^&^& python -m venv .venv ^&^& .venv\Scripts\pip install -r requirements.txt
    )
    echo The Java application will launch in Standalone Fail-Safe Mode (Rule Engine Active).
    goto LAUNCH_JAVA
)

:: Test Python dependencies
if defined SENTINEL_ML_DIR (
    "%PYTHON_EXE%" -c "import numpy, joblib" >nul 2>&1
    if !ERRORLEVEL! neq 0 (
        echo [WARNING] Python dependencies (numpy, joblib) are not installed in %PYTHON_EXE%!
        echo [NOTICE] To install required dependencies, run:
        echo   cd "%SENTINEL_ML_DIR%"
        echo   pip install -r requirements.txt
        echo The Java application will launch in Standalone Fail-Safe Mode (Rule Engine Active).
        goto LAUNCH_JAVA
    )
)
echo [OK] Python runtime found: %PYTHON_EXE%

:: 3. Check if ML Inference Service is already running on port 8000
echo [INFO] Checking if ML inference service is active on 127.0.0.1:8000...
powershell -Command "try { $res = Invoke-RestMethod -Uri 'http://127.0.0.1:8000/health' -TimeoutSec 1; if ($res.status -eq 'UP') { exit 0 } else { exit 1 } } catch { exit 2 }" >nul 2>&1
set "SVC_STATUS=%ERRORLEVEL%"

if %SVC_STATUS% equ 0 (
    echo [OK] Python ML inference service is already running on port 8000.
    goto LAUNCH_JAVA
)

:: 4. Start Python Inference Service in background
if defined SENTINEL_ML_DIR (
    echo [INFO] Starting Sentinel-Native ML Inference Microservice on 127.0.0.1:8000...
    pushd "%SENTINEL_ML_DIR%"
    set "PYTHONPATH=%SENTINEL_ML_DIR%"
    start "SENTINEL ML Inference Service" /min "%PYTHON_EXE%" src/inference/server.py --port 8000
    popd

    :: 5. Wait for Health Endpoint (up to 10 seconds)
    echo [INFO] Waiting for ML service health check...
    set "HEALTHY=0"
    for /L %%i in (1,1,10) do (
        timeout /t 1 /nobreak >nul
        powershell -Command "try { $res = Invoke-RestMethod -Uri 'http://127.0.0.1:8000/health' -TimeoutSec 1; if ($res.status -eq 'UP') { exit 0 } else { exit 1 } } catch { exit 2 }" >nul 2>&1
        if !ERRORLEVEL! equ 0 (
            set "HEALTHY=1"
            goto SVC_READY
        )
        echo   ... waiting (attempt %%i/10)
    )

    :SVC_READY
    if "!HEALTHY!"=="1" (
        echo [OK] ML Inference service is HEALTHY and ready (http://127.0.0.1:8000).
    ) else (
        echo [WARNING] ML service health check timed out.
        echo The Java application will launch in Standalone Fail-Safe Mode.
    )
) else (
    echo [WARNING] sentinel-ml directory could not be located.
    echo The Java application will launch in Standalone Fail-Safe Mode.
)

:LAUNCH_JAVA
:: 6. Build JAR if not present
if not exist "SentinelFraudDefense.jar" (
    echo [INFO] SentinelFraudDefense.jar not found. Building fat JAR now...
    call .\build-jar.bat
)

echo.
echo =========================================================================
echo   Launching SENTINEL AI Fraud Defense UI...
echo   Demo Admin Login: username 'admin' ^| password '12345' (or 'admin123')
echo   Demo User Login:  any other username (e.g. 'john_doe')
echo =========================================================================
echo.

"%JAVA_EXE%" -jar SentinelFraudDefense.jar

echo.
echo [INFO] SENTINEL AI session terminated.
pause
