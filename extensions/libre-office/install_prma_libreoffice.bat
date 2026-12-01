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

# Connects the PRMA References extension for LibreOffice (Writer, Calc and
# Impress) to your PRMA on Windows, and offers to install or update the
# extension.
#
#   install_prma_libreoffice.bat                              asks for everything
#   install_prma_libreoffice.bat https://prma.example.org     asks for the key and style
#   install_prma_libreoffice.bat uninstall                    forgets the saved settings
#
# It asks for your PRMA's address, an API key (PRMA -> Account -> API keys)
# and the reference style for new documents, checks them with your PRMA, and
# saves them in %APPDATA%\PRMA References\settings.json (this account only),
# which the extension reads. Press Enter to keep what was saved last time.
#
# Then it offers to download the newest prma-references.oxt from the
# repository's releases and open it, so LibreOffice installs it (press OK in
# LibreOffice's dialog). Restart LibreOffice afterwards.

$Address = [string] $env:PRMA_ARG

$ErrorActionPreference = "Stop"
$SettingsDir = Join-Path $env:APPDATA "PRMA References"
$Settings = Join-Path $SettingsDir "settings.json"
$Releases = "https://api.github.com/repos/8529398670/PaperReferenceManagerAddons/releases?per_page=50"
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12

function Fail( [string] $Message ) {
  Write-Host $Message -ForegroundColor Red
  exit 1
}

# Only this Windows account may read a file that holds the key.
function Write-Private( [string] $Path , [string] $Text ) {
  [IO.File]::WriteAllText( $Path , $Text , ( New-Object System.Text.UTF8Encoding( $false ) ) )
  $acl = New-Object System.Security.AccessControl.FileSecurity
  $acl.SetAccessRuleProtection( $true , $false )
  $me = [System.Security.Principal.WindowsIdentity]::GetCurrent().User
  $acl.AddAccessRule( ( New-Object System.Security.AccessControl.FileSystemAccessRule( $me , "FullControl" , "Allow" ) ) )
  Set-Acl -Path $Path -AclObject $acl
}

if ( $Address -eq "uninstall" ) {
  if ( Test-Path $Settings ) {
    Remove-Item $Settings -Force
    Write-Host "Removed $Settings."
  } else {
    Write-Host "No saved settings."
  }
  Write-Host "To remove the extension itself: LibreOffice -> Tools -> Extension Manager -> PRMA References -> Remove."
  exit 0
}

$saved = @{ server = ""; key = ""; style = "" }
if ( Test-Path $Settings ) {
  try {
    $data = Get-Content -Raw -Encoding UTF8 $Settings | ConvertFrom-Json
    foreach ( $name in "server" , "key" , "style" ) { if ( $data.$name ) { $saved[ $name ] = [string] $data.$name } }
  } catch { }
}

# Answers handed over by scripts\install_prma_references.bat, which asks them once
# for both add-ins: PRMA_SERVER, PRMA_KEY, PRMA_STYLE. With them, nothing is asked.
$ask = -not $env:PRMA_KEY
if ( -not $ask ) {
  if ( $env:PRMA_SERVER ) { $saved.server = $env:PRMA_SERVER }
  $saved.key = $env:PRMA_KEY
  if ( $env:PRMA_STYLE ) { $saved.style = $env:PRMA_STYLE }
}

# -- the address -----------------------------------------------------------------
# https anywhere, or plain http to this computer (a PRMA running here).

if ( -not $Address -and -not $ask ) { $Address = $saved.server }
if ( -not $Address ) {
  $prompt = if ( $saved.server ) { "PRMA address [$( $saved.server )]" } else { "PRMA address (https://...)" }
  $Address = ( Read-Host $prompt ).Trim()
  if ( -not $Address ) { $Address = $saved.server }
}
if ( -not $Address ) { Fail "Usage: install_prma_libreoffice.bat [https://your-prma-address] | uninstall" }
if ( $Address -like "http://*" -and $Address -notmatch "^http://(localhost|127\.0\.0\.1)(:[0-9]+)?/?$" ) {
  Fail "The address must start with https:// (plain http only for localhost)."
}
if ( $Address -notlike "http*://*" ) { $Address = "https://" + $Address }
$server = $Address.TrimEnd( "/" ).ToLowerInvariant()

# -- the API key -----------------------------------------------------------------

$prompt = if ( $saved.key ) { "API key (PRMA -> Account -> API keys) [Enter keeps the saved one]" } else { "API key (PRMA -> Account -> API keys)" }
$key = ""
if ( $ask ) {
  $secure = Read-Host $prompt -AsSecureString
  $key = [Runtime.InteropServices.Marshal]::PtrToStringBSTR( [Runtime.InteropServices.Marshal]::SecureStringToBSTR( $secure ) ).Trim()
}
if ( -not $key ) { $key = $saved.key }
if ( -not $key ) { Fail "No API key given. Make one in PRMA under Account -> API keys, then run this again." }

try {
  $reply = Invoke-RestMethod -Uri "$server/api/cite/styles" -Headers @{ Authorization = "Bearer $key"; Accept = "application/json" } -TimeoutSec 30
} catch {
  $code = 0
  if ( $_.Exception.Response ) { $code = [int] $_.Exception.Response.StatusCode }
  if ( $code -eq 401 -or $code -eq 403 ) { Fail "PRMA refused that API key. Check it under Account -> API keys." }
  Fail "Could not reach $server/api/cite/styles. Check the address, and that this PRMA is running."
}

# -- the style -----------------------------------------------------------------------

$styles = @( $reply.styles | Where-Object { $_.ok } )
$style = if ( $saved.style ) { $saved.style } else { [string] $reply.default }
if ( $ask -and $styles.Count -gt 0 ) {
  Write-Host "Reference style for new documents:"
  $pick = 0
  for ( $i = 0; $i -lt $styles.Count; $i++ ) {
    $mark = " "
    if ( $styles[ $i ].id -eq $style ) { $mark = "*"; $pick = $i + 1 }
    Write-Host ( "  {0} {1,2}) {2}" -f $mark , ( $i + 1 ) , $styles[ $i ].title )
  }
  while ( $true ) {
    $answer = if ( $pick ) { Read-Host "Number [$pick]" } else { Read-Host "Number" }
    if ( -not $answer -and $pick ) { $answer = "$pick" }
    $n = 0
    if ( [int]::TryParse( $answer , [ref] $n ) -and $n -ge 1 -and $n -le $styles.Count ) {
      $style = [string] $styles[ $n - 1 ].id
      break
    }
    Write-Host "Type a number from 1 to $( $styles.Count )."
  }
}

# -- saving ------------------------------------------------------------------------------

$json = [ordered] @{ server = $server; key = $key; style = $style } | ConvertTo-Json -Compress
New-Item -ItemType Directory -Force -Path $SettingsDir | Out-Null
Write-Private $Settings $json
Write-Host "Saved the address, key and style in $Settings"

# scripts\install_prma_references.bat reads the answers back from PRMA_ANSWERS_FILE.
if ( $env:PRMA_ANSWERS_FILE ) { Write-Private $env:PRMA_ANSWERS_FILE ( "$server`n$key`n$style`n" ) }

# -- the extension ---------------------------------------------------------------------

$answer = Read-Host "Download and install the newest PRMA References extension now? [Y/n]"
if ( $answer -match "^(n|no)$" ) {
  Write-Host "Done. LibreOffice uses these settings the next time a PRMA References command runs."
  exit 0
}
try {
  $list = Invoke-RestMethod -Uri $Releases -Headers @{ Accept = "application/vnd.github+json" } -TimeoutSec 30
} catch {
  Fail "Could not list the releases. Download prma-references.oxt from a prma-libreoffice-... release by hand."
}
$release = @( $list | Where-Object { -not $_.draft -and -not $_.prerelease -and $_.tag_name -like "prma-libreoffice-*" } ) | Select-Object -First 1
$asset = if ( $release ) { @( $release.assets | Where-Object { $_.name -like "*.oxt" } ) | Select-Object -First 1 }
if ( -not $asset ) { Fail "No PRMA References for LibreOffice release was found." }

$downloads = Join-Path $env:USERPROFILE "Downloads"
New-Item -ItemType Directory -Force -Path $downloads | Out-Null
$oxt = Join-Path $downloads "prma-references.oxt"
try {
  Invoke-WebRequest -Uri $asset.browser_download_url -OutFile $oxt -UseBasicParsing -TimeoutSec 120
} catch {
  Fail "Could not download $( $asset.browser_download_url )."
}
Write-Host "Downloaded $( $release.tag_name ) to $oxt"
try {
  Start-Process -FilePath $oxt
  Write-Host "LibreOffice is asking to install it: press OK, then restart LibreOffice."
  Write-Host "(Delete $oxt once it is installed.)"
} catch {
  Fail "Could not open it. Install $oxt from LibreOffice -> Tools -> Extension Manager -> Add."
}
