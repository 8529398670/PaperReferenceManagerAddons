#!/bin/bash
# Connects the PRMA References extension for LibreOffice (Writer, Calc and
# Impress) to your PRMA, and offers to install or update the extension.
# macOS and Linux.
#
#   ./install_prma_libreoffice.sh                              asks for everything
#   ./install_prma_libreoffice.sh https://prma.example.org     asks for the key and style
#   ./install_prma_libreoffice.sh uninstall                    forgets the saved settings
#
# It asks for your PRMA's address, an API key (PRMA -> Account -> API keys)
# and the reference style for new documents, checks them with your PRMA, and
# saves them in ~/.config/prma-references/settings.json (this user only),
# which the extension reads. Press Enter to keep what was saved last time.
#
# Then it offers to download the newest prma-references.oxt from the
# repository's releases and install it: on macOS by opening it in LibreOffice
# (press OK in LibreOffice's dialog), on Linux with unopkg. Restart LibreOffice
# afterwards.

set -u
umask 077

SETTINGS="$HOME/.config/prma-references/settings.json"
RELEASES="https://api.github.com/repos/8529398670/PaperReferenceManagerAddons/releases?per_page=50"

usage() {
  echo "Usage: $0 [https://your-prma-address] | uninstall" >&2
  exit 2
}

# JSON work: JavaScript for Automation on macOS (every Mac has it), python3
# elsewhere. Inputs come in environment variables, so the key never appears
# on a command line.
#   read     SETTINGS_FILE  -> server, key, style (one per line)
#   styles   STYLES_JSON    -> the default style id, then "id<TAB>title" lines
#   encode   S_SERVER S_KEY S_STYLE -> the settings JSON
#   release  RELEASES_JSON  -> the newest prma-libreoffice release's tag and .oxt URL
json_tool() {
  if [ "$(uname)" = "Darwin" ]; then
    MODE="$1" osascript -l JavaScript -e '
ObjC.import("Foundation");
function env( name ) { const v = $.NSProcessInfo.processInfo.environment.objectForKey( name ); return v.isNil() ? "" : ObjC.unwrap( v ); }
function run() {
  const mode = env( "MODE" );
  if ( mode === "read" ) {
    let data = {};
    try { data = JSON.parse( ObjC.unwrap( $.NSString.stringWithContentsOfFileEncodingError( env( "SETTINGS_FILE" ) , $.NSUTF8StringEncoding , null ) ) || "{}" ); } catch ( e ) { data = {}; }
    return [ data.server || "" , data.key || "" , data.style || "" ].map( String ).join( "\n" );
  }
  if ( mode === "styles" ) {
    const reply = JSON.parse( env( "STYLES_JSON" ) );
    const lines = [ String( reply.default || "" ) ];
    ( reply.styles || [] ).filter( function ( s ) { return s.ok; } ).forEach( function ( s ) { lines.push( s.id + "\t" + s.title ); } );
    return lines.join( "\n" );
  }
  if ( mode === "release" ) {
    const found = JSON.parse( env( "RELEASES_JSON" ) ).filter( function ( r ) { return !r.draft && !r.prerelease && /^prma-libreoffice-/.test( r.tag_name ); } )[ 0 ];
    const asset = found && ( found.assets || [] ).filter( function ( a ) { return /\.oxt$/.test( a.name ); } )[ 0 ];
    return asset ? found.tag_name + "\n" + asset.browser_download_url : "";
  }
  return JSON.stringify( { server: env( "S_SERVER" ) , key: env( "S_KEY" ) , style: env( "S_STYLE" ) } );
}'
  else
    MODE="$1" python3 -I -c '
import json, os, re
env = os.environ.get
mode = env("MODE")
if mode == "read":
    try:
        with open(env("SETTINGS_FILE"), encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        data = {}
    print("\n".join(str(data.get(k) or "") for k in ("server", "key", "style")))
elif mode == "styles":
    reply = json.loads(env("STYLES_JSON"))
    print(str(reply.get("default") or ""))
    for s in reply.get("styles") or []:
        if s.get("ok"):
            print(s["id"] + "\t" + s["title"])
elif mode == "release":
    for r in json.loads(env("RELEASES_JSON")):
        if r.get("draft") or r.get("prerelease") or not r.get("tag_name", "").startswith("prma-libreoffice-"):
            continue
        assets = [a for a in r.get("assets") or [] if a.get("name", "").endswith(".oxt")]
        if assets:
            print(r["tag_name"] + "\n" + assets[0]["browser_download_url"])
        break
else:
    print(json.dumps({"server": env("S_SERVER", ""), "key": env("S_KEY", ""), "style": env("S_STYLE", "")}, separators=(",", ":")))
'
  fi
}

[ $# -le 1 ] || usage

if [ "${1:-}" = "uninstall" ]; then
  if [ -f "$SETTINGS" ]; then
    rm -f "$SETTINGS" && echo "Removed $SETTINGS."
  else
    echo "No saved settings."
  fi
  echo "To remove the extension itself: LibreOffice -> Tools -> Extension Manager -> PRMA References -> Remove."
  exit 0
fi

interactive=0
[ -t 0 ] && interactive=1

saved="$(SETTINGS_FILE="$SETTINGS" json_tool read)"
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
# https anywhere, or plain http to this computer (a PRMA running here).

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
  http://localhost | http://localhost:* | http://127.0.0.1 | http://127.0.0.1:* | https://*) ;;
  http://*) echo "The address must start with https:// (plain http only for localhost)." >&2; exit 2 ;;
  *) address="https://$address" ;;
esac
server="$(printf '%s' "${address%/}" | tr '[:upper:]' '[:lower:]')"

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

tmpdir="$(mktemp -d)"
trap 'rm -rf "$tmpdir"' EXIT
# The key goes to curl in a header file, never on its command line.
printf 'Authorization: Bearer %s\n' "$key" > "$tmpdir/auth"
status="$(curl -sS --max-time 30 -H @"$tmpdir/auth" -H "Accept: application/json" -o "$tmpdir/styles.json" -w '%{http_code}' "$server/api/cite/styles")"
case "$status" in
  200) ;;
  401 | 403) echo "PRMA refused that API key. Check it under Account -> API keys." >&2; exit 1 ;;
  *) echo "Could not reach $server/api/cite/styles (HTTP $status). Check the address, and that this PRMA is running." >&2; exit 1 ;;
esac

# -- the style -----------------------------------------------------------------------

styles="$(STYLES_JSON="$(cat "$tmpdir/styles.json")" json_tool styles)" || { echo "PRMA's style list could not be read." >&2; exit 1; }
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

mkdir -p "$(dirname "$SETTINGS")"
S_SERVER="$server" S_KEY="$key" S_STYLE="$style" json_tool encode > "$SETTINGS"
chmod 600 "$SETTINGS"
echo "Saved the address, key and style in $SETTINGS"

# scripts/install_prma_references.sh reads the answers back from PRMA_ANSWERS_FILE.
if [ -n "${PRMA_ANSWERS_FILE:-}" ]; then
  printf '%s\n%s\n%s\n' "$server" "$key" "$style" > "$PRMA_ANSWERS_FILE"
fi

# -- the extension ---------------------------------------------------------------------

[ "$interactive" = 1 ] || exit 0
read -r -p "Download and install the newest PRMA References extension now? [Y/n] " answer
case "$answer" in n | N | no) echo "Done. LibreOffice uses these settings the next time a PRMA References command runs."; exit 0 ;; esac

if ! releases="$(curl -fsSL --max-time 30 -H "Accept: application/vnd.github+json" "$RELEASES")"; then
  echo "Could not list the releases. Download prma-references.oxt from a prma-libreoffice-... release by hand." >&2
  exit 1
fi
found="$(RELEASES_JSON="$releases" json_tool release)"
tag="$(printf '%s\n' "$found" | sed -n 1p)"
oxt_url="$(printf '%s\n' "$found" | sed -n 2p)"
[ -n "$oxt_url" ] || { echo "No PRMA References for LibreOffice release was found." >&2; exit 1; }
oxt="$tmpdir/prma-references.oxt"
curl -fsSL --max-time 120 "$oxt_url" -o "$oxt" || { echo "Could not download $oxt_url." >&2; exit 1; }
echo "Downloaded $tag."

if [ "$(uname)" = "Darwin" ]; then
  # LibreOffice copies the file when it installs it, but it is still open
  # when this script ends, so keep a copy outside the temporary folder.
  keep="$HOME/Downloads/prma-references.oxt"
  mkdir -p "$HOME/Downloads"
  cp "$oxt" "$keep"
  if open -a LibreOffice "$keep"; then
    echo "LibreOffice is asking to install it: press OK, then restart LibreOffice."
    echo "(The file is in $keep; delete it once it is installed.)"
  else
    echo "Could not open LibreOffice. Install $keep from Tools -> Extension Manager -> Add." >&2
    exit 1
  fi
else
  unopkg="$(command -v unopkg || echo /usr/lib/libreoffice/program/unopkg)"
  if [ -x "$unopkg" ] && "$unopkg" add --force --suppress-license "$oxt"; then
    echo "Installed $tag. Restart LibreOffice."
  else
    cp "$oxt" "$HOME/prma-references.oxt"
    echo "unopkg could not install it (close LibreOffice and try again), or install $HOME/prma-references.oxt from Tools -> Extension Manager -> Add." >&2
    exit 1
  fi
fi
