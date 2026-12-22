@echo off
cd /d "%~dp0"
if not defined SystemRoot set "SystemRoot=C:\Windows"
set "PATH=%SystemRoot%\System32;%SystemRoot%;%SystemRoot%\System32\Wbem;%SystemRoot%\System32\WindowsPowerShell\v1.0;%PATH%"
if exist "%SystemRoot%\System32\chcp.com" "%SystemRoot%\System32\chcp.com" 65001 >nul 2>nul
title Nitro Max Kayit Studyosu - EXE Olusturucu

echo ========================================================
echo   Nitro Max Kayit Studyosu - Tek Dosya EXE Olusturucu
echo ========================================================
echo.

call :find_python
if not defined PY_EXE goto :no_python

echo Bulunan Python: "%PY_EXE%" %PY_ARG%

if not exist ".venv\Scripts\python.exe" (
    echo [1/4] Sanal ortam olusturuluyor...
    "%PY_EXE%" %PY_ARG% -m venv .venv
    if errorlevel 1 goto :build_error
)

echo [2/4] Gerekli kutuphaneler ve PyInstaller kuruluyor...
".venv\Scripts\python.exe" -m pip install --upgrade pip
".venv\Scripts\python.exe" -m pip install -r requirements.txt pyinstaller
if errorlevel 1 goto :build_error

echo [3/4] NitroMaxKayitStudyosu.exe derleniyor (1-2 dakika surebilir)...
".venv\Scripts\python.exe" -m PyInstaller ^
    --noconfirm ^
    --clean ^
    --onefile ^
    --windowed ^
    --name "NitroMaxKayitStudyosu" ^
    --collect-all soundfile ^
    --collect-all sounddevice ^
    --collect-all capture_system_or_process_audio ^
    --collect-all mido ^
    --hidden-import mido.backends.rtmidi ^
    --hidden-import rtmidi ^
    --hidden-import rtmidi._rtmidi ^
    main.py
if errorlevel 1 goto :build_error

echo [4/4] EXE ana klasore kopyalaniyor...
if exist "dist\NitroMaxKayitStudyosu.exe" (
    copy /Y "dist\NitroMaxKayitStudyosu.exe" "NitroMaxKayitStudyosu.exe" >nul
    echo.
    echo ========================================================
    echo   BASARILI!
    echo   Olusturulan dosya:
    echo   %~dp0NitroMaxKayitStudyosu.exe
    echo.
    echo   Artik Python gerekmeden cift tiklayip acabilirsiniz!
    echo ========================================================
) else (
    goto :build_error
)

echo.
pause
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
echo [HATA] Bilgisayarda Python 3 bulunamadi!
pause
exit /b 1

:build_error
echo.
echo [HATA] EXE olusturma sirasinda bir hata olustu. Yukaridaki ciktiyi kontrol edin.
pause
exit /b 1
