@echo off
rem Builds the world map pictures (data\map\tiles, data\map\tiles_abyss), data\map\map.json and
rem data\map\labels.json from the game files. Takes several minutes; the game does not need to run.
rem Re-run after a game patch. Add --no-tiles to rebuild only map.json and labels.json.
cd /d "%~dp0"
set PY=C:\Python312\python.exe
if not exist "%PY%" set PY=python
"%PY%" build_map.py %*
pause
