@echo off
rem Builds CrimsonDialogue.asi (the Crimson Dialogue plugin). Run from any folder; output goes to <this folder>\out.
setlocal
set HERE=%~dp0
call "C:\Program Files (x86)\Microsoft Visual Studio\2022\BuildTools\VC\Auxiliary\Build\vcvars64.bat" >nul
if errorlevel 1 exit /b 1
if not exist "%HERE%out" mkdir "%HERE%out"
pushd "%HERE%out"
set "TARGET=CrimsonDialogue.asi"
set "PACK="
rem "build.bat player" includes the exported dialogue for users without Studio.
if /I "%~1"=="player" (
    if not exist "player-alpha\conversations.json" exit /b 1
    echo 101 RCDATA "player-alpha\\conversations.json">player-dialogue.rc
    rc /nologo /fo player-dialogue.res player-dialogue.rc
    if errorlevel 1 exit /b 1
    set "TARGET=CrimsonDialogue-player.asi"
    set "PACK=player-dialogue.res"
)
cl /nologo /O2 /MT /EHa /W3 /std:c++17 /LD /I"%HERE%src" "%HERE%src\cdbanter.cpp" %PACK% /Fe:%TARGET% /link /NOLOGO user32.lib gdi32.lib kernel32.lib
set RC=%ERRORLEVEL%
popd
exit /b %RC%
