@echo off
cd /d "%~dp0"
if not defined SystemRoot set "SystemRoot=C:\Windows"
set "PATH=%SystemRoot%\System32;%SystemRoot%;%SystemRoot%\System32\Wbem;%SystemRoot%\System32\WindowsPowerShell\v1.0;C:\Program Files\Git\cmd;C:\Program Files\Git\bin;C:\Program Files\GitHub CLI;%LOCALAPPDATA%\Programs\Git\cmd;%PATH%"
if exist "%SystemRoot%\System32\chcp.com" "%SystemRoot%\System32\chcp.com" 65001 >nul 2>nul
title Nitro Max Kayit Studyosu - GitHub Push

set "DEFAULT_URL=https://github.com/efeukaratas/E-DrumKit-Record.git"

echo ========================================================
echo   GitHub Push: %DEFAULT_URL%
echo ========================================================
echo.

set "GIT_EXE="
if exist "C:\Program Files\Git\cmd\git.exe" set "GIT_EXE=C:\Program Files\Git\cmd\git.exe"
if not defined GIT_EXE if exist "C:\Program Files\Git\bin\git.exe" set "GIT_EXE=C:\Program Files\Git\bin\git.exe"
if not defined GIT_EXE if exist "%LOCALAPPDATA%\Programs\Git\cmd\git.exe" set "GIT_EXE=%LOCALAPPDATA%\Programs\Git\cmd\git.exe"
if not defined GIT_EXE (
    where git >nul 2>nul && set "GIT_EXE=git"
)
if not defined GIT_EXE goto :no_git

if not exist ".git" (
    echo [1/5] Git deposu baslatiliyor...
    "%GIT_EXE%" init -b main
    if errorlevel 1 (
        "%GIT_EXE%" init
        "%GIT_EXE%" branch -M main
    )
) else (
    echo [1/5] Mevcut Git deposu bulundu.
    "%GIT_EXE%" branch -M main
)

"%GIT_EXE%" config user.name >nul 2>nul
if errorlevel 1 call :ask_name
"%GIT_EXE%" config user.email >nul 2>nul
if errorlevel 1 call :ask_email

echo [2/5] Dosyalar hazirlaniyor (.venv, Kayitlar ve .exe haric)...
"%GIT_EXE%" add .
"%GIT_EXE%" diff --cached --quiet
if errorlevel 1 (
    "%GIT_EXE%" commit -m "Initial commit: Nitro Max Kayit Studyosu"
    if errorlevel 1 goto :commit_error
) else (
    echo Yeni degisiklik yok, mevcut commit kullanilacak.
)

echo [3/5] Uzak repo ayarlaniyor...
"%GIT_EXE%" remote get-url origin >nul 2>nul
if errorlevel 1 (
    "%GIT_EXE%" remote add origin "%DEFAULT_URL%"
) else (
    "%GIT_EXE%" remote set-url origin "%DEFAULT_URL%"
)

echo [4/5] GitHub'daki LICENSE dosyasi ile esitleniyor...
"%GIT_EXE%" fetch origin
if errorlevel 1 goto :fetch_error

"%GIT_EXE%" show-ref --verify --quiet refs/remotes/origin/main
if not errorlevel 1 (
    "%GIT_EXE%" merge origin/main --allow-unrelated-histories --no-edit
    if errorlevel 1 goto :merge_error
)

echo [5/5] GitHub'a gonderiliyor (push)...
"%GIT_EXE%" push -u origin main
if errorlevel 1 goto :push_error

echo.
echo ========================================================
echo   BASARILI! Tum dosyalar GitHub'a yuklendi:
echo   https://github.com/efeukaratas/E-DrumKit-Record
echo ========================================================
pause
exit /b 0

:no_git
echo [HATA] Git bulunamadi!
echo Lutfen https://git-scm.com/download/win adresinden Git yukleyin.
pause
exit /b 1

:ask_name
set "GIT_NAME="
set /p "GIT_NAME=Git kullanici adiniz (ornek: efeukaratas): "
if not "%GIT_NAME%"=="" "%GIT_EXE%" config user.name "%GIT_NAME%"
exit /b 0

:ask_email
set "GIT_EMAIL="
set /p "GIT_EMAIL=GitHub e-posta adresiniz: "
if not "%GIT_EMAIL%"=="" "%GIT_EXE%" config user.email "%GIT_EMAIL%"
exit /b 0

:commit_error
echo.
echo [HATA] Commit yapilamadi. Yukaridaki hata mesajini paylasin.
pause
exit /b 1

:fetch_error
echo.
echo [HATA] GitHub'a baglanilamadi. Internet baglantinizi veya repo adresini kontrol edin.
pause
exit /b 1

:merge_error
echo.
echo [HATA] GitHub'daki mevcut dosyalarla birlestirme yapilamadi. Yukaridaki mesaji paylasin.
pause
exit /b 1

:push_error
echo.
echo [HATA] Push basarisiz oldu. Acilan pencerede GitHub giris yaptiginizdan emin olun.
echo Yukaridaki hata mesajini paylasirsaniz hemen cozeyim.
pause
exit /b 1
