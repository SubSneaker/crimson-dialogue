@echo off
rem Runs the automated tests (no game needed): the Python tests, then the browser tests that click through the page.
cd /d "%~dp0"
set PY=C:\Python312\python.exe
if not exist "%PY%" set PY=python
"%PY%" -m unittest discover -s tests -v
set PYRESULT=%ERRORLEVEL%
echo.
echo Browser tests (tests\e2e):
call tests\e2e\run_e2e.bat
set E2ERESULT=%ERRORLEVEL%
echo.
if not "%PYRESULT%"=="0" echo The Python tests FAILED.
if not "%E2ERESULT%"=="0" echo The browser tests FAILED.
if "%PYRESULT%%E2ERESULT%"=="00" echo All tests passed.
pause
