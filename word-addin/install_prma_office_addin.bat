@echo off
rem Installs the PRMA References add-in in Word, PowerPoint and Excel on Windows,
rem and saves the PRMA address, API key and reference style for them and for
rem the LibreOffice extension.
rem
rem   install_prma_office_addin.bat                              asks for everything
rem   install_prma_office_addin.bat https://prma.example.org     asks for the key and style
rem   install_prma_office_addin.bat uninstall                    removes it
rem
rem The work is done by install_prma_office_addin.ps1 next to this file (see
rem there); this only starts it, since Windows will not run a downloaded
rem PowerShell script by double-click. Needs Windows 10 or later and Office
rem 2016 or later. No administrator rights are needed.
setlocal

if not "%~2"=="" (
  echo Usage: %~nx0 [https://your-prma-address] ^| uninstall
  exit /b 2
)
if not exist "%~dp0install_prma_office_addin.ps1" (
  echo install_prma_office_addin.ps1 is missing. Keep it in the same folder as this file.
  exit /b 1
)
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0install_prma_office_addin.ps1" "%~1"
exit /b %errorlevel%
