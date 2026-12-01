#!/usr/bin/env bash
# Build the LibreOffice extension (extensions/libre-office/) into
# dist/prma-references.oxt.
#
#   scripts/build_libreoffice_ext.sh            build it
#   scripts/build_libreoffice_ext.sh install    build it and install it into
#                                               this user's LibreOffice
#
# Or install it by hand: double-click the .oxt, or Tools -> Extension
# Manager -> Add. See extensions/libre-office/README.md.
set -euo pipefail
cd "$( dirname "${BASH_SOURCE[0]}" )/.."
out="dist/prma-references.oxt"
mkdir -p dist
rm -f "$out"
version=$( sed -n 's/.*<version value="\([^"]*\)".*/\1/p' extensions/libre-office/description.xml )
code=$( sed -n 's/^VERSION = "\(.*\)"$/\1/p' extensions/libre-office/python/pythonpath/prma_lo/core.py )
if [ "$version" != "$code" ]; then
  echo "version mismatch: description.xml says $version, core.py says $code" >&2
  exit 1
fi
( cd extensions/libre-office && zip -q -r -X "../../$out" description.xml description META-INF prma.components registry icons python \
    -x '*/__pycache__/*' '*.pyc' '*/.DS_Store' )
echo "wrote $out (version $version)"

if [ "${1:-}" = "install" ]; then
  if [ "$( uname )" = "Darwin" ]; then
    # unopkg cannot register Python components on macOS (it fails to reach
    # the office it starts), so hand the file to LibreOffice, which asks
    # before installing. Works while LibreOffice is open.
    open -a LibreOffice "$out"
    echo "LibreOffice is asking to install it; then restart LibreOffice"
  else
    unopkg="$( command -v unopkg || echo /usr/lib/libreoffice/program/unopkg )"
    "$unopkg" add --force --suppress-license "$out"
    echo "installed; start LibreOffice to use it"
  fi
fi
