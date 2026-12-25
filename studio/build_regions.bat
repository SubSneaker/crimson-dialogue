@echo off
rem Builds the outlines of the game's places (data\map\regions.json and regions.bin) from the game's own
rem region map, for the map previews next to the place pickers. About half a minute; the game does not need
rem to run. Run build_map.bat first (once). Re-run after a game patch.
cd /d "%~dp0"
set PY=C:\Python312\python.exe
if not exist "%PY%" set PY=python
"%PY%" build_regions.py %*
pause
