@echo off
rem =====================================================================
rem  Build SelphyCP720.exe (mot file duy nhat, khong can cai Python)
rem  Ket qua: dist\SelphyCP720.exe
rem =====================================================================
setlocal
cd /d "%~dp0"
title Build SelphyCP720.exe

set "PY="
where py >nul 2>nul && set "PY=py -3"
if not defined PY (
    where python >nul 2>nul && set "PY=python"
)
if not defined PY (
    echo [!] Khong tim thay Python. Cai Python roi chay lai.
    pause & exit /b 1
)

echo [1/4] Cai thu vien va PyInstaller...
%PY% -m pip install --disable-pip-version-check -r requirements.txt || goto :fail
%PY% -m pip install --disable-pip-version-check "pyinstaller==6.14.2" || goto :fail

echo.
echo [2/4] Tao icon...
%PY% tools\make_icon.py || goto :fail

echo.
echo [3/4] Dong goi...
if exist build rmdir /s /q build
if exist dist rmdir /s /q dist
%PY% -m PyInstaller --clean --noconfirm selphy_gui.spec || goto :fail

echo.
echo [4/4] Kiem tra ket qua...
if not exist "dist\SelphyCP720.exe" goto :fail
for %%f in ("dist\SelphyCP720.exe") do echo     dist\SelphyCP720.exe  -  %%~zf bytes

echo.
echo ==========================================
echo  Xong! File chay: dist\SelphyCP720.exe
echo ==========================================
echo.
pause
exit /b 0

:fail
echo.
echo [!] Build that bai. Xem thong bao loi phia tren.
echo.
pause
exit /b 1
