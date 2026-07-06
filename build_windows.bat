@echo off
setlocal

REM Use UTF-8 code page so Korean messages render correctly in the console.
chcp 65001 >nul

set ROOT=%~dp0
pushd "%ROOT%"
powershell -NoProfile -ExecutionPolicy Bypass -File "%ROOT%build_windows.ps1"
set RC=%ERRORLEVEL%
popd

if %RC% neq 0 (
  echo.
  echo Build failed. See PowerShell output above for the first failing step.
  exit /b %RC%
)

echo.
echo Build succeeded.
exit /b 0
