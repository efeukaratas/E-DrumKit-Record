@echo off
cd /d "%~dp0"
if not defined SystemRoot set "SystemRoot=C:\Windows"
set "PATH=%SystemRoot%\System32;%SystemRoot%;%SystemRoot%\System32\Wbem;%SystemRoot%\System32\WindowsPowerShell\v1.0;C:\Program Files\Git\cmd;C:\Program Files\Git\bin;C:\Program Files\GitHub CLI;%LOCALAPPDATA%\Programs\Git\cmd;%PATH%"
if exist "%SystemRoot%\System32\chcp.com" "%SystemRoot%\System32\chcp.com" 65001 >nul 2>nul
title Nitro Max Kayit Studyosu - GitHub Push

echo ========================================================
echo   Nitro Max Kayit Studyosu - GitHub Repo ve Push Araci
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

set "GH_EXE="
if exist "C:\Program Files\GitHub CLI\gh.exe" set "GH_EXE=C:\Program Files\GitHub CLI\gh.exe"
if not defined GH_EXE (
    where gh >nul 2>nul && set "GH_EXE=gh"
)

if not exist ".git" (
    echo [1/3] Git deposu baslatiliyor...
    "%GIT_EXE%" init -b main
    if errorlevel 1 (
        "%GIT_EXE%" init
        "%GIT_EXE%" branch -M main
    )
) else (
    echo [1/3] Mevcut Git deposu bulundu.
)

echo [2/3] Dosyalar hazirlaniyor (.venv, Kayitlar ve .exe haric)...
"%GIT_EXE%" add .
"%GIT_EXE%" diff --cached --quiet
if errorlevel 1 (
    "%GIT_EXE%" commit -m "Initial commit: Nitro Max Kayit Studyosu"
    if errorlevel 1 goto :commit_error
) else (
    echo Eklenecek yeni degisiklik yok, mevcut commit kullanilacak.
)

echo.
if defined GH_EXE goto :use_gh
goto :use_manual_url

:use_gh
echo [3/3] GitHub CLI bulundu.
"%GH_EXE%" auth status >nul 2>nul
if errorlevel 1 (
    echo GitHub girisi yapiliyor...
    "%GH_EXE%" auth login
    if errorlevel 1 goto :gh_error
)

set "REPO_NAME=nitro-max-recorder"
set /p "INPUT_NAME=Repo adi (varsayilan: nitro-max-recorder): "
if not "%INPUT_NAME%"=="" set "REPO_NAME=%INPUT_NAME%"

set "VIS=public"
set /p "INPUT_VIS=Gorunurluk - public / private (varsayilan: public): "
if /i "%INPUT_VIS%"=="private" set "VIS=private"

"%GH_EXE%" repo create "%REPO_NAME%" --%VIS% --source=. --remote=origin --push
if errorlevel 1 goto :gh_error

echo.
echo ========================================================
echo   BASARILI! Proje GitHub'a yuklendi.
echo ========================================================
pause
exit /b 0

:use_manual_url
echo [3/3] GitHub CLI bulunamadi, manuel URL ile devam ediliyor.
echo.
echo 1. Tarayicida https://github.com/new adresine gidin.
echo 2. Repo adini yazin (ornek: nitro-max-recorder).
echo 3. README / .gitignore eklemeden "Create repository" tusuna basin.
echo 4. Olusan HTTPS URL'yi asagiya yapistirin.
echo.
set "REPO_URL="
set /p "REPO_URL=GitHub Repo URL: "
if "%REPO_URL%"=="" goto :cancel

"%GIT_EXE%" remote get-url origin >nul 2>nul
if errorlevel 1 (
    "%GIT_EXE%" remote add origin "%REPO_URL%"
) else (
    "%GIT_EXE%" remote set-url origin "%REPO_URL%"
)
"%GIT_EXE%" push -u origin main
if errorlevel 1 goto :push_error

echo.
echo ========================================================
echo   BASARILI! Proje GitHub'a yuklendi:
echo   %REPO_URL%
echo ========================================================
pause
exit /b 0

:no_git
echo [HATA] Git bulunamadi!
echo Lutfen https://git-scm.com/download/win adresinden Git yukleyin.
pause
exit /b 1

:commit_error
echo.
echo [HATA] Git commit yapilamadi. Ilk kez kullaniyorsaniz once su komutlari calistirin:
echo   git config --global user.name "Adiniz"
echo   git config --global user.email "email@adresiniz.com"
pause
exit /b 1

:gh_error
echo.
echo [HATA] GitHub CLI ile repo olusturma/push basarisiz oldu.
pause
exit /b 1

:push_error
echo.
echo [HATA] Push basarisiz oldu. Repo URL'sini ve GitHub giris izninizi kontrol edin.
pause
exit /b 1

:cancel
echo Islem iptal edildi.
pause
exit /b 0
