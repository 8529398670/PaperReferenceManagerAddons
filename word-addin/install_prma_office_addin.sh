#!/bin/bash
# Installs the PRMA References add-in in Word, PowerPoint and Excel on macOS.
#
#   ./install_prma_office_addin.sh https://prma.example.org   install from that PRMA
#   ./install_prma_office_addin.sh uninstall                   remove it
#
# It downloads the add-in's manifest from your PRMA (/word/manifest.xml) and
# saves it in each app's add-in folder (wef). The address must be https:
# Office loads add-ins only over https. For a PRMA running on this Mac, use
# scripts/word_dev.sh sideload instead, which puts an https front on it.
#
# Afterwards, quit and reopen the app. If the PRMA group is not on the Home
# tab, open Home -> Add-ins and pick PRMA References.

set -u

NAME="prma-references.xml"
WEFS=(
  "$HOME/Library/Containers/com.microsoft.Word/Data/Documents/wef"
  "$HOME/Library/Containers/com.microsoft.Powerpoint/Data/Documents/wef"
  "$HOME/Library/Containers/com.microsoft.Excel/Data/Documents/wef"
)

usage() {
  echo "Usage: $0 https://your-prma-address | uninstall" >&2
  exit 2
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

[ $# -eq 1 ] || usage

if [ "$1" = "uninstall" ]; then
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

address="$1"
case "$address" in
  http://*) echo "The address must start with https://. Office loads add-ins only over https." >&2; exit 2 ;;
  https://*) ;;
  -*) usage ;;
  *) address="https://$address" ;;
esac
address="${address%/}"
case "$address" in
  */manifest.xml) url="$address" ;;
  *) url="$address/word/manifest.xml" ;;
esac

tmp="$(mktemp)"
trap 'rm -f "$tmp"' EXIT
if ! curl -fsSL --max-time 30 "$url" -o "$tmp"; then
  echo "Could not download $url. Check the address, and that this PRMA is running." >&2
  exit 1
fi
if ! grep -q "<OfficeApp" "$tmp"; then
  echo "$url did not return an Office add-in manifest. Check the address." >&2
  exit 1
fi

for wef in "${WEFS[@]}"; do
  mkdir -p "$wef"
  cp "$tmp" "$wef/$NAME" && echo "Installed in $wef"
done

quit_office
echo "In each app, the PRMA group is on the Home tab. If it is missing, open Home -> Add-ins and pick PRMA References."
echo "Then open PRMA -> Style & Settings and paste an API key from your PRMA (Account -> API keys)."
