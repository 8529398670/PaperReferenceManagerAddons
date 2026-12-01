@echo off
rem Removes Adobe Acrobat's PDFMaker add-in (the "Acrobat" tab and the
rem "Create PDF" buttons) from Word, PowerPoint, Excel and Outlook on Windows.
rem
rem Acrobat registers it as a COM add-in. This script sets its LoadBehavior to
rem 0 (do not load), so nothing is uninstalled and Acrobat itself keeps working.
rem
rem   remove_adobe_office_addins.bat            turn them off
rem   remove_adobe_office_addins.bat restore    turn them back on
rem
rem Acrobat usually registers it for all users, which only an administrator can
rem change: right-click this file and choose "Run as administrator". Close the
rem Office apps first, or restart them afterwards. An Acrobat update may turn it
rem on again; run the script again if so.
setlocal EnableDelayedExpansion

set "LOAD=0"
set "VERB=Turned off"
if /i "%~1"=="restore" (
  set "LOAD=3"
  set "VERB=Turned on"
) else if not "%~1"=="" (
  echo Usage: %~nx0 [restore]
  exit /b 2
)

set FOUND=0
set DENIED=0
for %%A in (Word Excel PowerPoint Outlook) do (
  for %%R in ("HKCU\Software\Microsoft\Office\%%A\Addins" "HKLM\Software\Microsoft\Office\%%A\Addins" "HKLM\Software\WOW6432Node\Microsoft\Office\%%A\Addins") do (
    for /f "delims=" %%K in ('reg query %%R 2^>nul ^| findstr /i "PDFMaker Acrobat Adobe"') do (
      set /a FOUND+=1
      reg add "%%K" /v LoadBehavior /t REG_DWORD /d !LOAD! /f >nul 2>&1
      if errorlevel 1 (
        set /a DENIED+=1
        echo Could not change %%K
      ) else (
        echo !VERB! %%K
      )
    )
  )
)

if %FOUND%==0 (
  echo No Adobe add-ins found for Word, PowerPoint, Excel or Outlook.
  exit /b 0
)
if not %DENIED%==0 (
  echo.
  echo Some entries are registered for all users. Right-click this file and
  echo choose "Run as administrator", then run it again.
  exit /b 1
)
echo.
echo Done. Restart Word, PowerPoint, Excel and Outlook to see the change.
exit /b 0
