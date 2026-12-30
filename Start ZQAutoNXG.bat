@echo off
setlocal
title ZQAutoNXG
cd /d "%~dp0"

if not exist "start.py" (
  echo.
  echo   Please take the whole ZQAutoNXG folder out of the ZIP file first.
  echo   Right-click the ZIP file, choose "Extract All", then open the new folder
  echo   and double-click "Start ZQAutoNXG" there.
  echo.
  pause
  exit /b 1
)

set "PY="
call :try py -3
call :try python
call :try python3
for /d %%D in ("%LocalAppData%\Programs\Python\Python3*") do call :try "%%~D\python.exe"
if not defined PY goto missing

%PY% start.py %*
if errorlevel 1 (
  echo.
  echo   ZQAutoNXG has stopped. The lines above say why.
  echo.
  pause
  exit /b 1
)
exit /b 0

:try
if defined PY exit /b 0
%* -c "import sys; sys.exit(sys.version_info < (3, 11))" >nul 2>&1
if errorlevel 1 exit /b 0
set PY=%*
exit /b 0

:missing
echo.
echo   ZQAutoNXG needs Python 3.11 or newer. Python is free.
echo.
echo   1. Press a key now. The Python website opens.
echo   2. Download Python and install it.
echo      Tick "Add python.exe to PATH" if the installer shows that box.
echo   3. Double-click "Start ZQAutoNXG" again.
echo.
pause
start "" https://www.python.org/downloads/
exit /b 1
