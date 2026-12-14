#!/bin/bash
# Installs the PRMA References add-in in Word, PowerPoint and Excel on macOS,
# connected to your PRMA. (LibreOffice has its own script, in extensions/libre-office/.)
#
#   ./install_prma_office_addin.sh                              asks for everything
#   ./install_prma_office_addin.sh https://prma.example.org     asks for the key and style
#   ./install_prma_office_addin.sh uninstall                    removes it
#   ./install_prma_office_addin.sh clear-cache                  clears Office's add-in cache
#
# A downloaded copy may not be executable: run it as
#   bash install_prma_office_addin.sh
#
# It asks for your PRMA's address, an API key (PRMA -> Account -> API keys)
# and the reference style for new documents. Press Enter to keep the answer
# from the last install. Then it downloads the add-in's manifest from your
# PRMA (/word/manifest.xml), puts them in the add-in's page addresses, and
# saves it in each app's add-in folder (wef), readable by you alone, so Word,
# PowerPoint and Excel start out connected, and connect again if Office loses
# its storage.
#
# The address must be https: Office loads add-ins only over https. For a PRMA
# running on this Mac, use scripts/word_dev.sh sideload instead.
#
# Afterwards, quit and reopen the app. If the PRMA group is not on the Home
# tab, open Home -> Add-ins and pick PRMA References.

set -u
umask 077

NAME="prma-references.xml"
APPS=("Microsoft Word" "Microsoft PowerPoint" "Microsoft Excel")
BUNDLES=("com.microsoft.Word" "com.microsoft.Powerpoint" "com.microsoft.Excel")
WEFS=()
for bundle in "${BUNDLES[@]}"; do
  WEFS+=("$HOME/Library/Containers/$bundle/Data/Documents/wef")
done

usage() {
  echo "Usage: $0 [https://your-prma-address] | uninstall | clear-cache" >&2
  exit 2
}

# Office's add-in cache, which can keep showing an old version of the add-in
# after an update. Clearing it loses nothing: Office downloads it again, and
# the installed manifest connects the add-in again.
clear_cache() {
  for bundle in "${BUNDLES[@]}"; do
    rm -rf "$HOME/Library/Containers/$bundle/Data/Library/Application Support/Microsoft/Office/16.0/Wef/"*
  done
  rm -rf "$HOME/Library/Containers/com.Microsoft.OsfWebHost/Data/"*
  echo "Cleared Office's add-in cache."
}

# JSON work in JavaScript for Automation, which every Mac has. Inputs come
# in environment variables, so the key never appears on a command line.
#   read    SETUP_B64     -> server, key, style (one per line) from a prma_setup value
#   styles  STYLES_JSON   -> the default style id, then "id<TAB>title" lines
#   encode  S_SERVER S_KEY S_STYLE -> the settings JSON, then it as base64url
jxa() {
  MODE="$1" osascript -l JavaScript -e '
ObjC.import("Foundation");
function env( name ) { const v = $.NSProcessInfo.processInfo.environment.objectForKey( name ); return v.isNil() ? "" : ObjC.unwrap( v ); }
function run() {
  const mode = env( "MODE" );
  if ( mode === "read" ) {
    let data = {};
    try {
      let b64 = env( "SETUP_B64" ).replace( /-/g , "+" ).replace( /_/g , "/" );
      while ( b64.length % 4 ) b64 += "=";
      const bytes = $.NSData.alloc.initWithBase64EncodedStringOptions( b64 , 0 );
      data = JSON.parse( ObjC.unwrap( $.NSString.alloc.initWithDataEncoding( bytes , $.NSUTF8StringEncoding ) ) || "{}" );
    } catch ( e ) { data = {}; }
    return [ data.server || "" , data.key || "" , data.style || "" ].map( String ).join( "\n" );
  }
  if ( mode === "styles" ) {
    const reply = JSON.parse( env( "STYLES_JSON" ) );
    const lines = [ String( reply.default || "" ) ];
    ( reply.styles || [] ).filter( function ( s ) { return s.ok; } ).forEach( function ( s ) { lines.push( s.id + "\t" + s.title ); } );
    return lines.join( "\n" );
  }
  const json = JSON.stringify( { server: env( "S_SERVER" ) , key: env( "S_KEY" ) , style: env( "S_STYLE" ) } );
  const b64 = ObjC.unwrap( $.NSString.alloc.initWithUTF8String( json ).dataUsingEncoding( $.NSUTF8StringEncoding ).base64EncodedStringWithOptions( 0 ) );
  return json + "\n" + b64.replace( /\+/g , "-" ).replace( /\//g , "_" ).replace( /=+$/ , "" );
}'
}

# Office for Mac often hangs on a normal quit, so open apps are force quit,
# after asking (unsaved changes in them are lost). Without a terminal to ask
# in, they are left open.
quit_office() {
  for app in "Microsoft Word" "Microsoft PowerPoint" "Microsoft Excel"; do
    pgrep -x "$app" >/dev/null || continue
    answer=n
    if [ -t 0 ]; then
      read -r -p "$app is open. Close it now? Unsaved changes are lost. [y/N] " answer
    fi
    case "$answer" in
      y | Y | yes) pkill -9 -x "$app" && echo "Closed $app. Open it again to see the change." ;;
      *) echo "Quit and reopen $app to see the change." ;;
    esac
  done
}

[ $# -le 1 ] || usage

if [ "${1:-}" = "uninstall" ]; then
  removed=0
  for wef in "${WEFS[@]}"; do
    if [ -f "$wef/$NAME" ]; then
      rm -f "$wef/$NAME" && echo "Removed $wef/$NAME" && removed=1
    fi
  done
  [ "$removed" = 1 ] || { echo "PRMA References is not installed."; exit 0; }
  quit_office
  exit 0
fi

if [ "${1:-}" = "clear-cache" ]; then
  for app in "${APPS[@]}"; do
    if pgrep -x "$app" >/dev/null; then
      echo "Quit $app first (Office keeps the cache open), then run this again." >&2
      exit 1
    fi
  done
  clear_cache
  exit 0
fi

# The apps to install in: an app's sandbox folder exists once it has been
# opened. The folder is not made here: macOS makes it on first launch, and one
# made by hand can stop the app from starting.
targets=()
for i in "${!BUNDLES[@]}"; do
  if [ -d "$HOME/Library/Containers/${BUNDLES[$i]}" ]; then
    targets+=("${WEFS[$i]}")
  elif [ -d "/Applications/${APPS[$i]}.app" ]; then
    echo "${APPS[$i]} has not been opened on this Mac yet. Open it once, quit it, then run this again to add PRMA to it too."
  fi
done
if [ "${#targets[@]}" -eq 0 ]; then
  echo "No Word, PowerPoint or Excel found that has been opened on this Mac. Install Microsoft Office, open Word once, then run this again." >&2
  exit 1
fi

interactive=0
[ -t 0 ] && interactive=1

# The answers from the last install, read back from an installed manifest.
previous=""
for wef in "${WEFS[@]}"; do
  [ -f "$wef/$NAME" ] || continue
  previous="$(sed -n 's/.*prma_setup=\([A-Za-z0-9_-]*\).*/\1/p' "$wef/$NAME" | head -n 1)"
  [ -n "$previous" ] && break
done
saved="$(SETUP_B64="$previous" jxa read)"
saved_server="$(printf '%s\n' "$saved" | sed -n 1p)"
saved_key="$(printf '%s\n' "$saved" | sed -n 2p)"
saved_style="$(printf '%s\n' "$saved" | sed -n 3p)"

# Answers handed over by scripts/install_prma_references.sh, which asks them once for
# both add-ins: PRMA_SERVER, PRMA_KEY, PRMA_STYLE. With them, nothing is asked.
ask="$interactive"
if [ -n "${PRMA_KEY:-}" ]; then
  ask=0
  saved_server="${PRMA_SERVER:-$saved_server}"
  saved_key="$PRMA_KEY"
  saved_style="${PRMA_STYLE:-$saved_style}"
fi

# -- the address -----------------------------------------------------------------

address="${1:-}"
case "$address" in -*) usage ;; esac
if [ -z "$address" ]; then
  if [ "$ask" = 1 ]; then
    if [ -n "$saved_server" ]; then
      read -r -p "PRMA address [$saved_server]: " address
    else
      read -r -p "PRMA address (https://...): " address
    fi
  fi
  address="${address:-$saved_server}"
fi
[ -n "$address" ] || usage
case "$address" in
  http://*) echo "The address must start with https://. Office loads add-ins only over https." >&2; exit 2 ;;
  https://*) ;;
  *) address="https://$address" ;;
esac
address="${address%/}"
case "$address" in
  */manifest.xml) url="$address"; server="${address%/word/manifest.xml}" ;;
  *) url="$address/word/manifest.xml"; server="$address" ;;
esac
server="$(printf '%s' "$server" | tr '[:upper:]' '[:lower:]')"

tmpdir="$(mktemp -d)"
trap 'rm -rf "$tmpdir"' EXIT
if ! curl -fsSL --max-time 30 "$url" -o "$tmpdir/manifest.xml"; then
  echo "Could not download $url. Check the address, and that this PRMA is running." >&2
  exit 1
fi
if ! grep -q "<OfficeApp" "$tmpdir/manifest.xml"; then
  echo "$url did not return an Office add-in manifest. Check the address." >&2
  exit 1
fi

# -- the API key -----------------------------------------------------------------

key=""
if [ "$ask" = 1 ]; then
  if [ -n "$saved_key" ]; then
    read -r -s -p "API key (PRMA -> Account -> API keys) [Enter keeps the saved one]: " key
  else
    read -r -s -p "API key (PRMA -> Account -> API keys): " key
  fi
  echo
fi
key="$(printf '%s' "${key:-$saved_key}" | tr -d '[:space:]')"
if [ -z "$key" ]; then
  echo "No API key given. Make one in PRMA under Account -> API keys, then run this again." >&2
  exit 1
fi

# The key goes to curl in a header file, never on its command line.
printf 'Authorization: Bearer %s\n' "$key" > "$tmpdir/auth"
status="$(curl -sS --max-time 30 -H @"$tmpdir/auth" -H "Accept: application/json" -o "$tmpdir/styles.json" -w '%{http_code}' "$server/api/cite/styles")"
case "$status" in
  200) ;;
  401 | 403) echo "PRMA refused that API key. Check it under Account -> API keys." >&2; exit 1 ;;
  *) echo "Could not reach $server/api/cite/styles (HTTP $status)." >&2; exit 1 ;;
esac

# -- the style -----------------------------------------------------------------------

styles="$(STYLES_JSON="$(cat "$tmpdir/styles.json")" jxa styles)" || { echo "PRMA's style list could not be read." >&2; exit 1; }
server_default="$(printf '%s\n' "$styles" | sed -n 1p)"
ids=()
titles=()
while IFS=$'\t' read -r id title; do
  [ -n "$id" ] || continue
  ids+=("$id")
  titles+=("$title")
done < <(printf '%s\n' "$styles" | sed 1d)

style="${saved_style:-$server_default}"
if [ "$ask" = 1 ] && [ "${#ids[@]}" -gt 0 ]; then
  echo "Reference style for new documents:"
  pick=""
  for i in "${!ids[@]}"; do
    mark=" "
    if [ "${ids[$i]}" = "$style" ]; then mark="*"; pick=$((i + 1)); fi
    printf '  %s %2d) %s\n' "$mark" $((i + 1)) "${titles[$i]}"
  done
  while :; do
    if [ -n "$pick" ]; then
      read -r -p "Number [$pick]: " answer
      answer="${answer:-$pick}"
    else
      read -r -p "Number: " answer
    fi
    if [[ "$answer" =~ ^[0-9]+$ ]] && [ "$answer" -ge 1 ] && [ "$answer" -le "${#ids[@]}" ]; then
      style="${ids[$((answer - 1))]}"
      break
    fi
    echo "Type a number from 1 to ${#ids[@]}."
  done
fi

# -- saving ------------------------------------------------------------------------------

encoded="$(S_SERVER="$server" S_KEY="$key" S_STYLE="$style" jxa encode)"
setup="$(printf '%s\n' "$encoded" | sed -n 2p)"

# scripts/install_prma_references.sh reads the answers back from PRMA_ANSWERS_FILE.
if [ -n "${PRMA_ANSWERS_FILE:-}" ]; then
  printf '%s\n%s\n%s\n' "$server" "$key" "$style" > "$PRMA_ANSWERS_FILE"
fi

# Only the pages Office loads get the setup, not SupportUrl (which opens in a
# browser). base64url has no characters sed or XML treat specially.
sed -E "/SourceLocation|bt:Url/ s#(/word/(pane|commands)\.html)\"#\1?prma_setup=$setup\"#" "$tmpdir/manifest.xml" > "$tmpdir/installed.xml"
if ! grep -q "prma_setup=" "$tmpdir/installed.xml"; then
  echo "This PRMA's manifest has an unexpected shape; the connection was not added to it." >&2
  exit 1
fi

for wef in "${targets[@]}"; do
  mkdir -p "$wef"
  cp "$tmpdir/installed.xml" "$wef/$NAME" && chmod 600 "$wef/$NAME" && echo "Installed in $wef"
done

quit_office
echo "In each app, the PRMA group is on the Home tab. If it is missing, open Home -> Add-ins and pick PRMA References."
echo "Each app it was installed in now uses this address, key and style."
