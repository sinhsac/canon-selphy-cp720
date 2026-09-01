@echo off
rem =====================================================================
rem  SELPHY CP720 - Chuan bi anh in
rem  Mo giao dien. Tu tim Python va tu cai thu vien con thieu.
rem =====================================================================
setlocal
cd /d "%~dp0"
title SELPHY CP720 - Chuan bi anh in

rem --- 1. Neu da co ban exe thi dung luon, khong can Python ---
if exist "dist\SelphyCP720.exe" (
    start "" "dist\SelphyCP720.exe"
    exit /b 0
)
if exist "SelphyCP720.exe" (
    start "" "SelphyCP720.exe"
    exit /b 0
)

rem --- 2. Tim Python ---
set "PY="
where py >nul 2>nul && set "PY=py -3"
if not defined PY (
    where python >nul 2>nul && set "PY=python"
)
if not defined PY (
    echo.
    echo  [!] Khong tim thay Python tren may.
    echo      Tai tai https://www.python.org/downloads/  ^(nho tick "Add python.exe to PATH"^)
    echo.
    pause
    exit /b 1
)

rem --- 3. Kiem tra thu vien, thieu thi cai ---
%PY% -c "import customtkinter, PIL, piexif" >nul 2>nul
if errorlevel 1 (
    echo.
    echo  Dang cai thu vien can thiet, chi lam mot lan...
    echo.
    %PY% -m pip install --disable-pip-version-check -r requirements.txt
    if errorlevel 1 (
        echo.
        echo  [!] Cai thu vien that bai. Thu chay lai bang quyen Administrator.
        echo.
        pause
        exit /b 1
    )
)

rem --- 4. Chay GUI bang pythonw de khong hien cua so console ---
set "PYW="
for /f "usebackq delims=" %%i in (`%PY% -c "import sys,os;print(os.path.join(os.path.dirname(sys.executable),'pythonw.exe'))"`) do set "PYW=%%i"

if defined PYW if exist "%PYW%" (
    start "" "%PYW%" "selphy_gui.py"
    exit /b 0
)

rem Khong co pythonw thi chay thuong, giu console de con thay loi
%PY% "selphy_gui.py"
if errorlevel 1 pause
exit /b 0
