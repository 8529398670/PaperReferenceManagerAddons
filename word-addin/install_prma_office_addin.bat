@echo off
rem Installs the PRMA References add-in in Word, PowerPoint and Excel on Windows.
rem
rem   install_prma_office_addin.bat https://prma.example.org   install from that PRMA
rem   install_prma_office_addin.bat uninstall                   remove it
rem
rem It downloads the add-in's manifest from your PRMA (/word/manifest.xml) into
rem %LOCALAPPDATA%\PRMA References and registers it as a developer add-in for
rem this Windows account (HKCU\Software\Microsoft\Office\16.0\WEF\Developer),
rem the same way Microsoft's own add-in tools sideload one. No administrator
rem rights are needed. The address must be https: Office loads add-ins only
rem over https. Needs Windows 10 or later (for curl) and Office 2016 or later.
rem
rem Afterwards, restart Word, PowerPoint or Excel. If the PRMA group is not on
rem the Home tab, look under Insert -> My Add-ins -> Developer Add-ins.
setlocal

set "DIR=%LOCALAPPDATA%\PRMA References"
set "MANIFEST=%DIR%\prma-references.xml"
set "KEY=HKCU\Software\Microsoft\Office\16.0\WEF\Developer"

if "%~1"=="" goto usage
if not "%~2"=="" goto usage
if /i "%~1"=="uninstall" goto uninstall

set "ADDR=%~1"
if /i "%ADDR:~0,7%"=="http://" (
  echo The address must start with https://. Office loads add-ins only over https.
  exit /b 2
)
if /i not "%ADDR:~0,8%"=="https://" set "ADDR=https://%ADDR%"
if "%ADDR:~-1%"=="/" set "ADDR=%ADDR:~0,-1%"
set "URL=%ADDR%/word/manifest.xml"
if /i "%ADDR:~-12%"=="manifest.xml" set "URL=%ADDR%"

where curl >nul 2>&1 || (
  echo curl is missing. It comes with Windows 10 and later.
  exit /b 1
)
if not exist "%DIR%" mkdir "%DIR%"
curl -fsSL --max-time 30 "%URL%" -o "%MANIFEST%.new"
if errorlevel 1 (
  echo Could not download %URL%. Check the address, and that this PRMA is running.
  del "%MANIFEST%.new" >nul 2>&1
  exit /b 1
)
findstr /c:"<OfficeApp" "%MANIFEST%.new" >nul
if errorlevel 1 (
  echo %URL% did not return an Office add-in manifest. Check the address.
  del "%MANIFEST%.new" >nul 2>&1
  exit /b 1
)
move /y "%MANIFEST%.new" "%MANIFEST%" >nul
reg add "%KEY%" /v "%MANIFEST%" /t REG_SZ /d "%MANIFEST%" /f >nul
if errorlevel 1 (
  echo Could not register the add-in in %KEY%.
  exit /b 1
)
echo Installed: %MANIFEST%
echo Restart Word, PowerPoint or Excel. The PRMA group is on the Home tab; if it is
echo missing, look under Insert -^> My Add-ins -^> Developer Add-ins.
echo Then open PRMA -^> Style ^& Settings and paste an API key from your PRMA
echo (Account -^> API keys).
exit /b 0

:uninstall
reg delete "%KEY%" /v "%MANIFEST%" /f >nul 2>&1
if exist "%MANIFEST%" del "%MANIFEST%"
echo PRMA References removed. Restart Word, PowerPoint and Excel.
exit /b 0

:usage
echo Usage: %~nx0 https://your-prma-address ^| uninstall
exit /b 2
