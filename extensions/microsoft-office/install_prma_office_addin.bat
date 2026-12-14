<# : batch portion
@echo off
rem This file is a batch file and a PowerShell script in one: cmd runs these
rem lines, which hand the whole file to PowerShell (to which they are a comment).
setlocal
if not "%~2"=="" (
  echo Usage: %~nx0 [https://your-prma-address] ^| uninstall ^| clear-cache
  exit /b 2
)
set "PRMA_ARG=%~1"
set "PRMA_SELF=%~f0"
powershell -NoProfile -ExecutionPolicy Bypass -Command "Invoke-Expression ([IO.File]::ReadAllText($env:PRMA_SELF))"
set "PRMA_RC=%errorlevel%"
rem Opened by double-click (cmd /c "...this file..."): keep the window open
rem so the result can be read.
echo %cmdcmdline% | find /i "%~nx0" >nul && pause
exit /b %PRMA_RC%
#>

# Installs the PRMA References add-in in Word, PowerPoint and Excel on Windows,
# connected to your PRMA. (LibreOffice has its own script, in extensions\libre-office\.)
#
#   install_prma_office_addin.bat                              asks for everything
#   install_prma_office_addin.bat https://prma.example.org     asks for the key and style
#   install_prma_office_addin.bat uninstall                    removes it
#   install_prma_office_addin.bat clear-cache                  clears Office's add-in cache
#
# It asks for your PRMA's address, an API key (PRMA -> Account -> API keys)
# and the reference style for new documents. Press Enter to keep the answer
# from the last install. Then it downloads the add-in's manifest from your
# PRMA (/word/manifest.xml), puts them in the add-in's page addresses, saves
# it in %LOCALAPPDATA%\PRMA References (readable by you alone) and registers
# it as a developer add-in for this Windows account
# (HKCU\Software\Microsoft\Office\16.0\WEF\Developer), the way Microsoft's own
# add-in tools sideload one. No administrator rights are needed.
#
# The address must be https: Office loads add-ins only over https.

$Address = [string] $env:PRMA_ARG

$ErrorActionPreference = "Stop"
$Dir = Join-Path $env:LOCALAPPDATA "PRMA References"
$Manifest = Join-Path $Dir "prma-references.xml"
$RegKey = "HKCU:\Software\Microsoft\Office\16.0\WEF\Developer"
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12

function Fail( [string] $Message ) {
  Write-Host $Message -ForegroundColor Red
  exit 1
}

# Only this Windows account may read a file that holds the key.
function Protect( [string] $Path ) {
  $acl = New-Object System.Security.AccessControl.FileSecurity
  $acl.SetAccessRuleProtection( $true , $false )
  $me = [System.Security.Principal.WindowsIdentity]::GetCurrent().User
  $acl.AddAccessRule( ( New-Object System.Security.AccessControl.FileSystemAccessRule( $me , "FullControl" , "Allow" ) ) )
  Set-Acl -Path $Path -AclObject $acl
}

function Write-Private( [string] $Path , [string] $Text ) {
  [IO.File]::WriteAllText( $Path , $Text , ( New-Object System.Text.UTF8Encoding( $false ) ) )
  Protect $Path
}

if ( $Address -eq "uninstall" ) {
  if ( Test-Path $RegKey ) { Remove-ItemProperty -Path $RegKey -Name $Manifest -ErrorAction SilentlyContinue }
  if ( Test-Path $Manifest ) { Remove-Item $Manifest -Force }
  Write-Host "PRMA References removed. Restart Word, PowerPoint and Excel."
  exit 0
}

# Office's add-in cache, which can keep showing an old version of the add-in
# after an update. Clearing it loses nothing: Office downloads it again, and
# the installed manifest connects the add-in again.
if ( $Address -eq "clear-cache" ) {
  $open = @( Get-Process WINWORD , POWERPNT , EXCEL -ErrorAction SilentlyContinue | ForEach-Object { $_.ProcessName } | Sort-Object -Unique )
  if ( $open.Count ) { Fail ( "Close " + ( $open -join ", " ) + " first (Office keeps the cache open), then run this again." ) }
  $caches = @(
    ( Join-Path $env:LOCALAPPDATA "Microsoft\Office\16.0\Wef" ) ,
    ( Join-Path $env:LOCALAPPDATA "Packages\Microsoft.Win32WebViewHost_cw5n1h2txyewy\AC\#!123\INetCache" )
  )
  foreach ( $cache in $caches ) {
    if ( Test-Path -LiteralPath $cache ) {
      Get-ChildItem -LiteralPath $cache -Force | Remove-Item -Recurse -Force -ErrorAction SilentlyContinue
    }
  }
  Write-Host "Cleared Office's add-in cache."
  exit 0
}

$saved = @{ server = ""; key = ""; style = "" }
# The answers from the last install, read back from the installed manifest.
if ( Test-Path $Manifest ) {
  try {
    $found = [regex]::Match( ( Get-Content -Raw -Encoding UTF8 $Manifest ) , "prma_setup=([A-Za-z0-9_-]+)" )
    $b64 = $found.Groups[ 1 ].Value.Replace( "-" , "+" ).Replace( "_" , "/" )
    while ( $b64.Length % 4 ) { $b64 += "=" }
    $data = [Text.Encoding]::UTF8.GetString( [Convert]::FromBase64String( $b64 ) ) | ConvertFrom-Json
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

if ( -not $Address -and -not $ask ) { $Address = $saved.server }
if ( -not $Address ) {
  $prompt = if ( $saved.server ) { "PRMA address [$( $saved.server )]" } else { "PRMA address (https://...)" }
  $Address = ( Read-Host $prompt ).Trim()
  if ( -not $Address ) { $Address = $saved.server }
}
if ( -not $Address ) { Fail "Usage: install_prma_office_addin.bat [https://your-prma-address] | uninstall | clear-cache" }
if ( $Address -like "http://*" ) { Fail "The address must start with https://. Office loads add-ins only over https." }
if ( $Address -notlike "https://*" ) { $Address = "https://" + $Address }
$Address = $Address.TrimEnd( "/" )
if ( $Address -like "*/word/manifest.xml" ) {
  $url = $Address
  $server = $Address.Substring( 0 , $Address.Length - "/word/manifest.xml".Length )
} else {
  $url = "$Address/word/manifest.xml"
  $server = $Address
}
$server = $server.ToLowerInvariant()

try {
  # Read as bytes and decode as UTF-8: without a charset in Content-Type,
  # Windows PowerShell would decode the text as Latin-1.
  $bytes = ( Invoke-WebRequest -Uri $url -UseBasicParsing -TimeoutSec 30 ).RawContentStream.ToArray()
} catch {
  Fail "Could not download $url. Check the address, and that this PRMA is running."
}
$xml = [Text.Encoding]::UTF8.GetString( $bytes ).TrimStart( [char] 0xFEFF )
if ( $xml -notmatch "<OfficeApp" ) { Fail "$url did not return an Office add-in manifest. Check the address." }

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
  Fail "Could not reach $server/api/cite/styles."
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

# scripts\install_prma_references.bat reads the answers back from PRMA_ANSWERS_FILE.
if ( $env:PRMA_ANSWERS_FILE ) { Write-Private $env:PRMA_ANSWERS_FILE ( "$server`n$key`n$style`n" ) }

$setup = [Convert]::ToBase64String( [Text.Encoding]::UTF8.GetBytes( $json ) ).TrimEnd( "=" ).Replace( "+" , "-" ).Replace( "/" , "_" )
# Only the pages Office loads get the setup, not SupportUrl (which opens in a browser).
$lines = $xml -split "`r?`n" | ForEach-Object {
  if ( $_ -match "SourceLocation|bt:Url" ) { $_ -replace '(/word/(pane|commands)\.html)"' , "`$1?prma_setup=$setup`"" } else { $_ }
}
$installed = $lines -join "`r`n"
if ( $installed -notmatch "prma_setup=" ) { Fail "This PRMA's manifest has an unexpected shape; the connection was not added to it." }

New-Item -ItemType Directory -Force -Path $Dir | Out-Null
Write-Private $Manifest $installed
if ( -not ( Test-Path $RegKey ) ) { New-Item -Path $RegKey -Force | Out-Null }
New-ItemProperty -Path $RegKey -Name $Manifest -Value $Manifest -PropertyType String -Force | Out-Null

Write-Host "Installed: $Manifest"
$open = @( Get-Process WINWORD , POWERPNT , EXCEL -ErrorAction SilentlyContinue | ForEach-Object { $_.ProcessName } | Sort-Object -Unique )
if ( $open.Count ) { Write-Host ( "Open now: " + ( $open -join ", " ) + ". Close and reopen them to load PRMA." ) -ForegroundColor Yellow }
Write-Host "Restart Word, PowerPoint or Excel. The PRMA group is on the Home tab; if it is"
Write-Host "missing, look under Insert -> My Add-ins -> Developer Add-ins."
Write-Host "Word, PowerPoint and Excel now use this address, key and style."
