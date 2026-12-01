#!/bin/bash
# Removes Adobe Acrobat's "Create and Share Adobe PDF" buttons from Word,
# PowerPoint and Excel on macOS.
#
# Acrobat installs them as startup add-ins in Office's Startup folder. This
# script moves those files into a backup folder (nothing is deleted), then
# offers to close Word, PowerPoint and Excel so they reopen without them.
#
#   ./remove_adobe_office_addins.sh            move them out
#   ./remove_adobe_office_addins.sh restore    put them back
#
# An Acrobat update may install them again; run the script again if so.

set -u

STARTUP="$HOME/Library/Group Containers/UBF8T346G9.Office/User Content.localized/Startup.localized"
BACKUP="$HOME/Library/Group Containers/UBF8T346G9.Office/Disabled Adobe add-ins"
SYSTEM_STARTUP="/Library/Application Support/Microsoft/Office365/User Content.localized/Startup.localized"
APPS="Word PowerPoint Excel"

is_adobe() {
  case "$1" in
    linkCreation.dotm | SaveAsAdobePDF.* | *Adobe* | *Acrobat*) return 0 ;;
  esac
  return 1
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

moved=0

if [ "${1:-}" = "restore" ]; then
  for app in $APPS; do
    [ -d "$BACKUP/$app" ] || continue
    for f in "$BACKUP/$app"/*; do
      [ -e "$f" ] || continue
      mkdir -p "$STARTUP/$app"
      mv "$f" "$STARTUP/$app/" && echo "Restored $app/$(basename "$f")" && moved=$((moved + 1))
    done
  done
  [ "$moved" -eq 0 ] && { echo "Nothing to restore."; exit 0; }
  quit_office
  exit 0
fi

if [ -n "${1:-}" ]; then
  echo "Usage: $0 [restore]" >&2
  exit 2
fi

for app in $APPS; do
  [ -d "$STARTUP/$app" ] || continue
  for f in "$STARTUP/$app"/*; do
    [ -e "$f" ] || continue
    name="$(basename "$f")"
    # Office's lock files start with ~$ and may drop the name's first letters
    # (~$nkCreation.dotm); they go with their add-in.
    real="${name#\~\$}"
    if ! is_adobe "$name" && ! { [ "$name" != "$real" ] && { is_adobe "$real" || [ "$real" = "nkCreation.dotm" ]; }; }; then
      continue
    fi
    mkdir -p "$BACKUP/$app"
    mv "$f" "$BACKUP/$app/" && echo "Moved out $app/$name" && moved=$((moved + 1))
  done
done

if [ -d "$SYSTEM_STARTUP" ]; then
  for app in $APPS; do
    for f in "$SYSTEM_STARTUP/$app"/*; do
      [ -e "$f" ] || continue
      is_adobe "$(basename "$f")" && echo "Also found $f (installed for all users; remove it with sudo)."
    done
  done
fi

if [ "$moved" -eq 0 ]; then
  echo "No Adobe add-ins found in $STARTUP."
  exit 0
fi

echo "Backed up to: $BACKUP"
quit_office
