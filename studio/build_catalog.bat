@echo off
rem Builds the game catalogue (quests, places, knowledge with English names) in a few seconds.
rem Safe to run while the studio is running; conversations are not touched.
cd /d "%~dp0"
set PY=C:\Python312\python.exe
if not exist "%PY%" set PY=python
"%PY%" build_catalog.py %*
pause
