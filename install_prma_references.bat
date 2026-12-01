@echo off
rem Installs PRMA References in Microsoft Office (Word, PowerPoint, Excel) and
rem LibreOffice, whichever this computer has, asking for your PRMA's address,
rem API key and reference style once.
rem
rem   install_prma_references.bat                              asks for everything
rem   install_prma_references.bat https://prma.example.org     asks for the key and style
rem   install_prma_references.bat uninstall                    removes both
rem
rem The work is done by install_prma_references.ps1 next to this file, which
rem runs microsoft-office-addin\ and libre-office-ext\'s own install scripts.
setlocal

if not "%~2"=="" (
  echo Usage: %~nx0 [https://your-prma-address] ^| uninstall
  exit /b 2
)
if not exist "%~dp0install_prma_references.ps1" (
  echo install_prma_references.ps1 is missing. Keep it in the same folder as this file.
  exit /b 1
)
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0install_prma_references.ps1" "%~1"
exit /b %errorlevel%
