<# : batch portion
@echo off
rem This file is a batch file and a PowerShell script in one: cmd runs these
rem lines, which hand the whole file to PowerShell (to which they are a comment).
setlocal
if not "%~2"=="" (
  echo Usage: %~nx0 [https://your-prma-address] ^| uninstall
  exit /b 2
)
set "PRMA_ARG=%~1"
set "PRMA_SELF=%~f0"
powershell -NoProfile -ExecutionPolicy Bypass -Command "Invoke-Expression ([IO.File]::ReadAllText($env:PRMA_SELF))"
exit /b %errorlevel%
#>

# Installs PRMA References in everything on this Windows computer that can
# take it: the Microsoft Office add-in (Word, PowerPoint, Excel) and the
# LibreOffice extension. It asks for your PRMA's address, API key and
# reference style once, then runs each one's own install script:
#
#   extensions\microsoft-office\install_prma_office_addin.bat
#   extensions\libre-office\install_prma_libreoffice.bat
#
#   scripts\install_prma_references.bat                              asks for everything
#   scripts\install_prma_references.bat https://prma.example.org     asks for the key and style
#   scripts\install_prma_references.bat uninstall                    removes both
#
# Each script also works on its own.

$Address = [string] $env:PRMA_ARG

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent ( Split-Path -Parent $env:PRMA_SELF )
$Office = Join-Path $Root "extensions\microsoft-office\install_prma_office_addin.bat"
$Libre = Join-Path $Root "extensions\libre-office\install_prma_libreoffice.bat"

$appPaths = "HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths"
$office = @( "Winword.exe" , "Powerpnt.exe" , "Excel.exe" | Where-Object { Test-Path ( Join-Path $appPaths $_ ) } ).Count -gt 0
$libre = ( Test-Path ( Join-Path $appPaths "soffice.exe" ) ) -or
  ( Test-Path ( Join-Path $env:ProgramFiles "LibreOffice\program\soffice.exe" ) ) -or
  ( ${env:ProgramFiles(x86)} -and ( Test-Path ( Join-Path ${env:ProgramFiles(x86)} "LibreOffice\program\soffice.exe" ) ) )

if ( -not $office -and -not $libre ) {
  Write-Host "Neither Microsoft Office nor LibreOffice was found on this computer." -ForegroundColor Red
  exit 1
}
if ( $office -and $libre ) { Write-Host "Found Microsoft Office and LibreOffice." }
elseif ( $office ) { Write-Host "Found Microsoft Office." }
else { Write-Host "Found LibreOffice." }

# Runs another install script in this console, so its questions show, and
# returns its exit code.
function Run( [string] $Script , [string] $Argument ) {
  $process = Start-Process -FilePath "cmd.exe" -ArgumentList "/c `"`"$Script`" `"$Argument`"`"" -NoNewWindow -Wait -PassThru
  return $process.ExitCode
}

if ( $Address -eq "uninstall" ) {
  $status = 0
  if ( $office -and ( Run $Office "uninstall" ) -ne 0 ) { $status = 1 }
  if ( $libre -and ( Run $Libre "uninstall" ) -ne 0 ) { $status = 1 }
  exit $status
}
if ( -not $libre ) { exit ( Run $Office $Address ) }
if ( -not $office ) { exit ( Run $Libre $Address ) }

# Both: the Office script asks, writes its answers to a private file, and
# the LibreOffice script takes them from the environment instead of asking.
$answers = [IO.Path]::GetTempFileName()
try {
  Write-Host ""
  Write-Host "== Microsoft Office =="
  $env:PRMA_ANSWERS_FILE = $answers
  if ( ( Run $Office $Address ) -ne 0 ) { exit 1 }
  Remove-Item Env:PRMA_ANSWERS_FILE
  $lines = @( Get-Content -Encoding UTF8 $answers )
  if ( $lines.Count -lt 2 -or -not $lines[ 1 ] ) {
    Write-Host "The Office install gave no answers to pass on." -ForegroundColor Red
    exit 1
  }
  Write-Host ""
  Write-Host "== LibreOffice =="
  $env:PRMA_SERVER = $lines[ 0 ]
  $env:PRMA_KEY = $lines[ 1 ]
  $env:PRMA_STYLE = if ( $lines.Count -gt 2 ) { $lines[ 2 ] } else { "" }
  exit ( Run $Libre "" )
} finally {
  Remove-Item -Force -ErrorAction SilentlyContinue $answers
  Remove-Item -ErrorAction SilentlyContinue Env:PRMA_KEY
}
