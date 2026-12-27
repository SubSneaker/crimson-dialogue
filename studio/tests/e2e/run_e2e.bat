@echo off
rem Clicks through the whole page in Google Chrome (headless), against a sandbox copy of the data on its own port.
rem Needs Node and Chrome; the first run installs the test tools into node_modules here (no browser is downloaded).
rem Any arguments go to Playwright, e.g.  run_e2e.bat specs\04-pickers.spec.js
cd /d "%~dp0"
if not exist node_modules\@playwright\test (
  set PLAYWRIGHT_SKIP_BROWSER_DOWNLOAD=1
  call npm install --no-audit --no-fund || exit /b 1
)
call npx playwright test %*
