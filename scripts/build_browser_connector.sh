#!/usr/bin/env bash
# Build PRMA References, the browser extension (extensions/browser-connector/), for
# Chrome and Firefox.
#
#   scripts/build_browser_connector.sh          build
#   scripts/build_browser_connector.sh --sign   build, then sign the Firefox
#                                               .xpi on addons.mozilla.org
#                                               (unlisted)
#
# It is the Zotero Connector (github.com/zotero/zotero-connectors, GNU AGPL
# v3) at the commit in extensions/browser-connector/UPSTREAM, with
# extensions/browser-connector/patches/*.patch applied: papers are saved to PRMA's
# /api/ingest routes instead of desktop Zotero or zotero.org. Zotero's
# translators still find each page's metadata and PDF.
#
# Writes:
#   dist/prma-connector-chrome/       Chrome: Load unpacked (Developer mode)
#   dist/prma-connector-chrome.zip    the same, zipped to hand out
#   dist/prma-connector-chrome-store.zip   for the Chrome Web Store: the same
#                                     without the Sci-Hub buttons, which its
#                                     policy bars (scripts/chrome_store_copy.py)
#   dist/prma-connector-firefox.xpi   Firefox, unsigned (about:debugging only)
#   dist/prma-connector-firefox-signed.xpi   with --sign: installs anywhere
#
# --sign reads the AMO API key from extensions/browser-connector/amo-key (two lines:
# JWT issuer, then JWT secret; addons.mozilla.org -> Developer Hub -> Manage
# API Keys). That file is gitignored. extensions/browser-connector/VERSION is PRMA's
# build number, appended to upstream's version: bump it before signing again,
# since AMO signs each version once.
#
# Needs git, node + npm, jq, perl, python3, zip, rsvg-convert. The upstream checkout and its
# node_modules live in .build/zotero-connectors (gitignored) and are reused.
set -euo pipefail
cd "$( dirname "${BASH_SOURCE[0]}" )/.."
root=$( pwd )
sign=0
[ "${1:-}" = "--sign" ] && sign=1

for tool in git node npm jq perl python3 zip rsvg-convert; do
  command -v "$tool" >/dev/null || { echo "missing: $tool" >&2; exit 1; }
done

here="$root/extensions/browser-connector"
commit=$( tr -d '[:space:]' < "$here/UPSTREAM" )
build=$( tr -d '[:space:]' < "$here/VERSION" )
src="$root/.build/zotero-connectors"
# Releases: GitHub release prma-connector-VERSION carries the built files and
# updates.json, which signed Firefox copies check for new versions.
releases="https://github.com/8529398670/PaperReferenceManagerAddons/releases"
updates_url="$releases/latest/download/updates.json"

# 1. The upstream source at the pinned commit, clean.
if [ ! -d "$src/.git" ]; then
  mkdir -p "$root/.build"
  git clone -q https://github.com/zotero/zotero-connectors.git "$src"
fi
cd "$src"
if ! git cat-file -e "$commit^{commit}" 2>/dev/null; then
  git fetch -q origin
fi
git reset -q --hard
git clean -q -fdx -e node_modules -e build
git checkout -q --detach "$commit"
git submodule update -q --init
git submodule foreach -q 'git reset -q --hard && git clean -q -fdx'
# The version is upstream's release plus PRMA's build number, 5.0.218.1 say.
# Zotero's translator repository picks its translators by the first three
# parts (a version it does not know gets none), so they must stay upstream's.
upstream=$( git describe --tags --abbrev=0 "$commit" )
version="$upstream.$build"

# 2. PRMA's changes.
for patch in "$here"/patches/*.patch; do
  git apply --whitespace=nowarn "$patch"
done

# PRMA's icon in place of Zotero's: the extension's own icons here, the
# toolbar's after the build.
render() {  # render SIZE OUTPUT
  # PRMA's icon in WSU green and gold (extensions/browser-connector/theme/),
  # the same drawing as static/icon.svg.
  local art="$root/extensions/browser-connector/theme/icon.svg"
  if [ "$1" -le 16 ]; then art="$root/extensions/browser-connector/theme/icon-small.svg"; fi
  rsvg-convert -w "$1" -h "$1" "$art" -o "$2"
}
for size in 16 32 64 128; do render "$size" "icons/Icon-$size.png"; done

# 3. Build.
if [ ! -d node_modules ] || [ package-lock.json -nt node_modules ]; then
  npm ci --no-audit --no-fund >/dev/null
fi
./build.sh -p b -v "$version" >/dev/null

# Only the English strings are PRMA's; other languages would say "Zotero".
for dir in build/manifestv3 build/firefox; do
  find "$dir/_locales" -mindepth 1 -maxdepth 1 -type d ! -name en -exec rm -rf {} +
  cp "$src/COPYING" "$dir/COPYING"
  # The toolbar button always shows PRMA's icon, whatever was found on the page
  # (its tooltip still says). Only the saving, saved and failed icons stay.
  for icon in "$dir"/images/toolbar/*.png; do
    case "${icon##*/}" in
      loading[.@]*|tick[.@]*|cross[.@]*) ;;
      *@16.png) render 16 "$icon" ;;
      *@48.png) render 48 "$icon" ;;
      *) render 32 "$icon" ;;
    esac
  done
  # Zotero's "Z", shown on the button when saving is unavailable.
  render 16 "$dir/images/zotero-z-16px.png"
  render 32 "$dir/images/zotero-z-32px.png"
  render 32 "$dir/images/zotero-z-32px-offline.png"
  # Zotero's app icon, shown in the extension's dialogs on pages.
  for app in "$dir"/images/zotero-app-*.png; do render 128 "$app"; done
  # PRMA's look (WSU green and gold) on the extension's own screens: each
  # extensions/browser-connector/theme/NAME.css goes after upstream's NAME/NAME.css (or
  # preferences/NAME.css), so its rules win without patching upstream's CSS.
  for theme in "$root"/extensions/browser-connector/theme/*.css; do
    name=$( basename "$theme" .css )
    target="$dir/$name/$name.css"
    [ "$name" = preferences ] && target="$dir/preferences/preferences.css"
    [ -f "$target" ] || { echo "theme: no $target for $theme" >&2; exit 1; }
    printf '\n' >> "$target"
    cat "$theme" >> "$target"
  done
  # The Google Docs, Slides and Sheets button and shortcut for PRMA's add-on: the
  # same file as extensions/userscripts/prma-docs.user.js, so no userscript manager is
  # needed. Its userscript header is only comments here.
  cp "$root/extensions/userscripts/prma-docs.user.js" "$dir/prma-docs.js"
  jq '.content_scripts += [{ "matches": ["https://docs.google.com/document/*", "https://docs.google.com/presentation/*", "https://docs.google.com/spreadsheets/*"], "js": ["prma-docs.js"], "run_at": "document_idle" }]' \
    "$dir/manifest.json" > "$dir/manifest.json.new"
  mv "$dir/manifest.json.new" "$dir/manifest.json"
  # The Sci-Hub / library-proxy DOI buttons and the saved/not-saved highlighting:
  # the same file as extensions/userscripts/doi-button.user.js, after prma-gm-shim.js,
  # which stands in for the userscript manager's GM.* calls. Its background half
  # (prma-gm-background.js) makes the PRMA requests and keeps the address and
  # key in the extension's own prma.url / prma.key settings. Every http(s) page,
  # top frame only (the script's @noframes); the script decides where it acts.
  cp "$root/extensions/browser-connector/prma-gm-shim.js" "$dir/prma-gm-shim.js"
  cp "$root/extensions/userscripts/doi-button.user.js" "$dir/prma-doi-button.js"
  cp "$root/extensions/browser-connector/prma-gm-background.js" "$dir/prma-gm-background.js"
  jq '.content_scripts += [{ "matches": ["http://*/*", "https://*/*"], "js": ["prma-gm-shim.js", "prma-doi-button.js", "prma-missing-bridge.js"], "run_at": "document_idle", "all_frames": false }]' \
    "$dir/manifest.json" > "$dir/manifest.json.new"
  mv "$dir/manifest.json.new" "$dir/manifest.json"
  # The Get missing PDFs page, its background half, and the bridge PRMA's
  # Import screen opens it through.
  cp "$root"/extensions/browser-connector/missing/* "$dir/"
  if jq -e '.background.service_worker' "$dir/manifest.json" >/dev/null; then
    # Chrome (MV3): the service worker imports its scripts from a list.
    perl -0pi -e 's/("background\.js")(\s*\];)/$1,\n\t\t"prma-gm-background.js",\n\t\t"prma-missing-background.js"$2/' "$dir/background-worker.js"
    grep -q '"prma-gm-background.js"' "$dir/background-worker.js" \
      || { echo "could not add prma-gm-background.js to $dir/background-worker.js" >&2; exit 1; }
  else
    # Firefox (MV2): background scripts are listed in the manifest. The
    # update_url makes installed copies update themselves from the latest
    # GitHub release's updates.json (written by --sign below).
    jq --arg u "$updates_url" '.background.scripts += ["prma-gm-background.js", "prma-missing-background.js"] | .browser_specific_settings.gecko.update_url = $u' \
      "$dir/manifest.json" > "$dir/manifest.json.new"
    mv "$dir/manifest.json.new" "$dir/manifest.json"
    # Clean-ups for AMO's validator, Firefox (MV2) only:
    # - upstream aliases browser.action to browserAction at runtime, which the
    #   validator cannot follow; name browserAction directly.
    perl -pi -e 's/\bbrowser\.action\./browser.browserAction./g' \
      "$dir/background.js" "$dir/saveWithoutProgressWindow.js"
    ! grep -q 'browser\.action\.' "$dir/background.js" "$dir/saveWithoutProgressWindow.js" \
      || { echo "browser.action. still used in $dir" >&2; exit 1; }
    # - the Google Docs content scripts are no longer injected (the patch
    #   removes them from the manifest); only the background api.js is loaded.
    rm -f "$dir"/zotero-google-docs-integration/{client,clientAppsScript,document,googleDocs,kixAddZoteroMenu,ui}.js
    # - the offscreen-document manager is Chrome MV3 only; nothing loads it here.
    grep -rq "offscreenManager" "$dir/manifest.json" "$dir"/*.html 2>/dev/null \
      || rm -f "$dir/background/offscreenManager.js"
    # - utilities (a submodule the patch does not cover) unescapes HTML via
    #   innerHTML; an inert DOMParser document gives the same text.
    perl -0pi -e 's/node\.innerHTML = str;\n(\s*)return node\.textContent/node = new DOMParser().parseFromString(str, "text\/html").body;\n$1return node.textContent/; s/node\.innerHTML = str;\n(\s*)return \("textContent" in node/node = new DOMParser().parseFromString(str, "text\/html").body;\n$1return ("textContent" in node/' \
      "$dir/utilities/utilities.js"
    ! grep -q 'node\.innerHTML = str' "$dir/utilities/utilities.js" \
      || { echo "could not replace innerHTML in $dir/utilities/utilities.js" >&2; exit 1; }
  fi
done

# 4. Package.
dist="$root/dist"
mkdir -p "$dist"
rm -rf "$dist/prma-connector-chrome" "$dist/prma-connector-chrome.zip" "$dist/prma-connector-chrome-store.zip" "$dist/prma-connector-firefox.xpi"
cp -R build/manifestv3 "$dist/prma-connector-chrome"
( cd "$dist/prma-connector-chrome" && zip -q -r -X "$dist/prma-connector-chrome.zip" . )
store="$root/.build/chrome-store"
rm -rf "$store"
cp -R build/manifestv3 "$store"
python3 "$root/scripts/chrome_store_copy.py" "$store"
( cd "$store" && zip -q -r -X "$dist/prma-connector-chrome-store.zip" . )
( cd build/firefox && zip -q -r -X "$dist/prma-connector-firefox.xpi" . )
echo "wrote dist/prma-connector-chrome/, dist/prma-connector-chrome.zip, dist/prma-connector-chrome-store.zip and dist/prma-connector-firefox.xpi (version $version, Zotero Connector ${commit:0:10})"

# 5. Optional: sign the Firefox build (unlisted, so it is not public).
if [ "$sign" = 1 ]; then
  keyfile="$here/amo-key"
  [ -f "$keyfile" ] || { echo "missing $keyfile: line 1 JWT issuer, line 2 JWT secret" >&2; exit 1; }
  issuer=$( sed -n 1p "$keyfile" | tr -d '[:space:]' )
  secret=$( sed -n 2p "$keyfile" | tr -d '[:space:]' )
  out="$root/.build/signed"
  rm -rf "$out"
  npx --yes web-ext@8 sign --channel=unlisted --source-dir build/firefox \
    --artifacts-dir "$out" --api-key "$issuer" --api-secret "$secret"
  signed=$( ls "$out"/*.xpi | head -1 )
  cp "$signed" "$dist/prma-connector-firefox-signed.xpi"
  # For the release: Firefox fetches this from the latest release and installs
  # the newer signed .xpi it names.
  # strict_min_version lets older Firefox skip an update it could not install.
  id=$( jq -r '.browser_specific_settings.gecko.id' build/firefox/manifest.json )
  min=$( jq -r '.browser_specific_settings.gecko.strict_min_version' build/firefox/manifest.json )
  jq -n --arg id "$id" --arg v "$version" --arg min "$min" \
    --arg link "$releases/download/prma-connector-$version/prma-connector-firefox-signed.xpi" \
    '{ addons: { ($id): { updates: [ { version: $v, update_link: $link,
       browser_specific_settings: { gecko: { strict_min_version: $min } } } ] } } }' > "$dist/updates.json"
  echo "wrote dist/prma-connector-firefox-signed.xpi and dist/updates.json (release tag prma-connector-$version)"
fi
