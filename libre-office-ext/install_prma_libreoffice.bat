@echo off
rem Connects the PRMA References extension for LibreOffice to your PRMA on
rem Windows (address, API key and reference style), and offers to install or
rem update the extension.
rem
rem   install_prma_libreoffice.bat                              asks for everything
rem   install_prma_libreoffice.bat https://prma.example.org     asks for the key and style
rem   install_prma_libreoffice.bat uninstall                    forgets the saved settings
rem
rem The work is done by install_prma_libreoffice.ps1 next to this file (see
rem there); this only starts it, since Windows will not run a downloaded
rem PowerShell script by double-click. No administrator rights are needed.
setlocal

if not "%~2"=="" (
  echo Usage: %~nx0 [https://your-prma-address] ^| uninstall
  exit /b 2
)
if not exist "%~dp0install_prma_libreoffice.ps1" (
  echo install_prma_libreoffice.ps1 is missing. Keep it in the same folder as this file.
  exit /b 1
)
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0install_prma_libreoffice.ps1" "%~1"
exit /b %errorlevel%
