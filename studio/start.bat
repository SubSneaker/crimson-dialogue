@echo off
rem Starts Crimson Dialogue Studio and opens it in your browser. Close this window to stop it.
cd /d "%~dp0"
set PY=C:\Python312\python.exe
if not exist "%PY%" set PY=python
if not exist "data\studio.db" (
  echo No line list yet - building it from the game files first, this takes about a minute...
  "%PY%" build_index.py
)
if not exist "data\catalog.db" (
  echo No game catalogue yet - building it first, this takes a few seconds...
  "%PY%" build_catalog.py
)
"%PY%" studio.py %*
pause
