@echo off
rem Rebuilds the line list from the game files. Run it after a game patch, with the studio closed.
cd /d "%~dp0"
set PY=C:\Python312\python.exe
if not exist "%PY%" set PY=python
"%PY%" build_index.py %*
pause
