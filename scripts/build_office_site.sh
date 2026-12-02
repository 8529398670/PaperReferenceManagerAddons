#!/usr/bin/env bash
# Copy the Office add-in into the Firebase site for the Microsoft store (see
# scripts/build_office_site.py). firebase.json runs this before each deploy.
#
#   scripts/build_office_site.sh [--origin https://prma-references.web.app]
set -euo pipefail
cd "$( dirname "${BASH_SOURCE[0]}" )/.."
python=.venv/bin/python
[ -x "$python" ] || python=python3
"$python" scripts/build_office_site.py "$@"
