#!/usr/bin/env bash
# Render the app icon, static/icon.svg, into every size the web app and the
# add-ons use. Run it after changing that file, misc/icons/icon-small.svg
# (the 16px drawing), extensions/browser-connector/theme/icon*.svg or
# misc/icons/ribbon/*.svg, and commit what it writes.
#
#   scripts/build_icons.sh
#
# Needs rsvg-convert (librsvg) and magick (ImageMagick).
set -euo pipefail
cd "$( dirname "${BASH_SOURCE[0]}" )/.."
for tool in rsvg-convert magick; do
  command -v "$tool" >/dev/null || { echo "missing: $tool" >&2; exit 1; }
done
master="static/icon.svg"
small="misc/icons/icon-small.svg"
work=$( mktemp -d )
trap 'rm -rf "$work"' EXIT

render() {  # render SOURCE SIZE OUTPUT
  rsvg-convert -w "$2" -h "$2" "$1" -o "$3"
}

# Square corners, for platforms that cut their own shape. A "maskable" icon may
# be cut down to a circle, so its drawing is also shrunk into the middle.
sed 's/ rx="14"/ rx="0"/' "$master" > "$work/square.svg"
sed 's/<g id="art">/<g id="art" transform="translate(32 32) scale(.78) translate(-32 -32.5)">/' \
  "$work/square.svg" > "$work/maskable.svg"

# Browsers.
render "$small" 16 "$work/16.png"
render "$master" 32 "$work/32.png"
render "$master" 48 "$work/48.png"
magick "$work/16.png" "$work/32.png" "$work/48.png" static/favicon.ico
render "$work/square.svg" 180 static/apple-touch-icon.png
render "$master" 192 static/icons/icon-192.png
render "$master" 512 static/icons/icon-512.png
# The app's own logo (app/routes/brand.py serves it as /icon.svg, the favicon
# and the home-screen icons).
render "$master" 512 static/icon.png
render "$work/maskable.svg" 512 static/icons/maskable-512.png

# Office add-in (Word, PowerPoint, Excel): PRMA References' WSU icon, the
# same as the browser connector's, and the ribbon's own drawings in WSU green.
addin="extensions/browser-connector/theme/icon.svg"
addin_small="extensions/browser-connector/theme/icon-small.svg"
render "$addin_small" 16 static/word/icons/icon-16.png
for size in 32 64 80; do render "$addin" "$size" "static/word/icons/icon-$size.png"; done
for name in bib refresh gear; do
  for size in 16 32 64 80; do render "misc/icons/ribbon/$name.svg" "$size" "static/word/icons/$name-$size.png"; done
done

# LibreOffice extension: the same drawings at LibreOffice's toolbar sizes
# (16 small, 26 large) and the Extension Manager's 64.
lo="extensions/libre-office/icons"
render "$addin_small" 16 "$lo/icon-16.png"
render "$addin" 26 "$lo/icon-26.png"
render "$addin" 64 "$lo/icon-64.png"
for name in bib refresh gear; do
  render "misc/icons/ribbon/$name.svg" 16 "$lo/$name-16.png"
  render "misc/icons/ribbon/$name.svg" 26 "$lo/$name-26.png"
done

# Zotero plugin.
for size in 48 96; do render "$master" "$size" "extensions/zotero/content/icons/icon-$size.png"; done

# Google Docs add-on: uploaded by hand to its store listing.
for size in 32 128; do render "$master" "$size" "extensions/gdocs-addon/listing/icon-$size.png"; done

echo "icons written"
