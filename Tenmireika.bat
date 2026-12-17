@echo off
setlocal
pushd "%~dp0" || exit /b 1
py -3 -c "import sys; sys.exit(sys.version_info < (3, 10))" >nul 2>&1
if not errorlevel 1 (
    py -3 -X utf8 server.py --prompt --open
    goto finish
)
python -c "import sys; sys.exit(sys.version_info < (3, 10))" >nul 2>&1
if not errorlevel 1 (
    python -X utf8 server.py --prompt --open
    goto finish
)
echo Install Python 3.10 or later from https://www.python.org/downloads/windows/
echo Enable "Add Python to PATH" and run Tenmireika.bat again.
popd
pause
exit /b 1

:finish
set "result=%errorlevel%"
popd
if not "%result%"=="0" pause
exit /b %result%
