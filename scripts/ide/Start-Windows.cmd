@echo off
setlocal DisableDelayedExpansion
set "NODE_OPTIONS="
set "NODE_PATH="
set "NODE_EXTRA_CA_CERTS="
set "NODE_TLS_REJECT_UNAUTHORIZED="
set "NODE_USE_ENV_PROXY="
set "NODE_COMPILE_CACHE="
set "NODE_REDIRECT_WARNINGS="
if "@@MODE@@"=="embedded" goto installed
"%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe" -NoLogo -NoProfile -STA -File "%~dp0Pick-IDE.ps1"
goto finished
:installed
"%~dp0..\runtime\node.exe" --use-system-ca "%~dp0Check.mjs" --guide
:finished
set "status=%errorlevel%"
if not "%status%"=="0" echo See README.md for the manual check. Do not change the execution policy.
pause
exit /b %status%
