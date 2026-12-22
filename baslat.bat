@echo off
cd /d "%~dp0"
if not defined SystemRoot set "SystemRoot=C:\Windows"
set "PATH=%SystemRoot%\System32;%SystemRoot%;%SystemRoot%\System32\Wbem;%SystemRoot%\System32\WindowsPowerShell\v1.0;%PATH%"
if exist "%SystemRoot%\System32\chcp.com" "%SystemRoot%\System32\chcp.com" 65001 >nul 2>nul
title Nitro Max Kayit Studyosu

echo ==============================================
echo   Nitro Max Kayit Studyosu - Baslatiliyor...
echo ==============================================

call :find_python
if not defined PY_EXE goto :no_python

echo Bulunan Python: "%PY_EXE%" %PY_ARG%

if not exist ".venv\Scripts\python.exe" (
    echo [1/2] Sanal ortam olusturuluyor...
    "%PY_EXE%" %PY_ARG% -m venv .venv
    if errorlevel 1 goto :venv_error
)

".venv\Scripts\python.exe" -c "import numpy, soundfile, sounddevice, mido, rtmidi, capture_system_or_process_audio" >nul 2>nul
if errorlevel 1 (
    echo [2/2] Gerekli kutuphaneler yukleniyor...
    ".venv\Scripts\python.exe" -m pip install --upgrade pip
    ".venv\Scripts\python.exe" -m pip install -r requirements.txt
    if errorlevel 1 goto :pip_error
)

echo Uygulama aciliyor...
".venv\Scripts\python.exe" main.py
if errorlevel 1 (
    echo.
    echo Uygulama bir hata ile kapandi.
    pause
)
exit /b 0

:find_python
set "PY_EXE="
set "PY_ARG="
for %%V in (311 312 313 310 314) do (
    call :try_py "%LOCALAPPDATA%\Programs\Python\Python%%V\python.exe"
    call :try_py "C:\Python%%V\python.exe"
    call :try_py "C:\Program Files\Python%%V\python.exe"
    call :try_py "C:\Program Files (x86)\Python%%V\python.exe"
)
call :try_py "%USERPROFILE%\miniconda3\python.exe"
call :try_py "%USERPROFILE%\anaconda3\python.exe"
if not defined PY_EXE if exist "%SystemRoot%\py.exe" (
    set "PY_EXE=%SystemRoot%\py.exe"
    set "PY_ARG=-3"
)
if not defined PY_EXE if exist "%LOCALAPPDATA%\Programs\Python\Launcher\py.exe" (
    set "PY_EXE=%LOCALAPPDATA%\Programs\Python\Launcher\py.exe"
    set "PY_ARG=-3"
)
if not defined PY_EXE (
    for %%V in (3.11 3.12 3.13 3.10 3.14) do (
        call :check_reg "HKCU\Software\Python\PythonCore\%%V\InstallPath"
        call :check_reg "HKLM\Software\Python\PythonCore\%%V\InstallPath"
    )
)
if not defined PY_EXE (
    where python >nul 2>nul && set "PY_EXE=python"
)
exit /b 0

:try_py
if defined PY_EXE exit /b 0
if exist %1 set "PY_EXE=%~1"
exit /b 0

:check_reg
if defined PY_EXE exit /b 0
set "REG_VAL="
for /f "tokens=2,*" %%A in ('"%SystemRoot%\System32\reg.exe" query %~1 /v ExecutablePath 2^>nul') do set "REG_VAL=%%B"
if defined REG_VAL if exist "%REG_VAL%" (
    set "PY_EXE=%REG_VAL%"
    exit /b 0
)
for /f "tokens=2,*" %%A in ('"%SystemRoot%\System32\reg.exe" query %~1 /ve 2^>nul') do set "REG_VAL=%%B"
if defined REG_VAL if exist "%REG_VAL%python.exe" set "PY_EXE=%REG_VAL%python.exe"
exit /b 0

:no_python
echo.
echo [HATA] Bilgisayarda Python 3 bulunamadi!
echo Lutfen python.exe konumunuzu kontrol edin veya python.org uzerinden yukleyin.
pause
exit /b 1

:venv_error
echo.
echo [HATA] Sanal ortam olusturulamadi.
pause
exit /b 1

:pip_error
echo.
echo [HATA] Kutuphaneler yuklenemedi. Internet baglantinizi kontrol edin.
pause
exit /b 1
