#!/bin/bash
# Installs PRMA References in everything on this computer that can take it:
# the Microsoft Office add-in (Word, PowerPoint, Excel; macOS only) and the
# LibreOffice extension (macOS and Linux). It asks for your PRMA's address,
# API key and reference style once, then runs each one's own install script:
#
#   extensions/microsoft-office/install_prma_office_addin.sh
#   extensions/libre-office/install_prma_libreoffice.sh
#
#   scripts/install_prma_references.sh                              asks for everything
#   scripts/install_prma_references.sh https://prma.example.org     asks for the key and style
#   scripts/install_prma_references.sh uninstall                    removes both
#
# Each script also works on its own.

set -u
umask 077

root="$(cd "$(dirname "$0")/.." && pwd)"
OFFICE="$root/extensions/microsoft-office/install_prma_office_addin.sh"
LIBRE="$root/extensions/libre-office/install_prma_libreoffice.sh"

[ $# -le 1 ] || { echo "Usage: $0 [https://your-prma-address] | uninstall" >&2; exit 2; }

office=0
libre=0
if [ "$(uname)" = "Darwin" ]; then
  for app in "Microsoft Word" "Microsoft PowerPoint" "Microsoft Excel"; do
    [ -d "/Applications/$app.app" ] && office=1
  done
  [ -d "/Applications/LibreOffice.app" ] && libre=1
else
  { command -v soffice || command -v libreoffice; } >/dev/null 2>&1 && libre=1
fi

found=()
[ "$office" = 1 ] && found+=("Microsoft Office")
[ "$libre" = 1 ] && found+=("LibreOffice")
if [ "${#found[@]}" -eq 0 ]; then
  echo "Neither Microsoft Office nor LibreOffice was found on this computer." >&2
  exit 1
fi
if [ "${#found[@]}" -eq 2 ]; then
  echo "Found Microsoft Office and LibreOffice."
else
  echo "Found ${found[0]}."
fi

if [ "${1:-}" = "uninstall" ]; then
  status=0
  [ "$office" = 1 ] && { bash "$OFFICE" uninstall || status=1; }
  [ "$libre" = 1 ] && { bash "$LIBRE" uninstall || status=1; }
  exit "$status"
fi

if [ "$office" = 1 ] && [ "$libre" = 0 ]; then exec bash "$OFFICE" "$@"; fi
if [ "$libre" = 1 ] && [ "$office" = 0 ]; then exec bash "$LIBRE" "$@"; fi

# Both: the Office script asks, writes its answers to a private file, and
# the LibreOffice script takes them from the environment instead of asking.
answers="$(mktemp)"
trap 'rm -f "$answers"' EXIT
echo
echo "== Microsoft Office =="
PRMA_ANSWERS_FILE="$answers" bash "$OFFICE" "$@" || exit 1
server="$(sed -n 1p "$answers")"
key="$(sed -n 2p "$answers")"
style="$(sed -n 3p "$answers")"
rm -f "$answers"
[ -n "$key" ] || { echo "The Office install gave no answers to pass on." >&2; exit 1; }

echo
echo "== LibreOffice =="
PRMA_SERVER="$server" PRMA_KEY="$key" PRMA_STYLE="$style" bash "$LIBRE"
