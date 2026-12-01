#!/usr/bin/env bash
# Serve the Office add-in to Word, PowerPoint and Excel on this Mac, for development.
#
#   scripts/word_dev.sh            start the HTTPS proxy (foreground; Ctrl-C stops it)
#   scripts/word_dev.sh sideload   also put the manifest where Word, PowerPoint and Excel for Mac look
#
# Word loads add-ins only over https. The local PRMA (scripts/run.sh) speaks
# http on server.port, so this puts an https front on it at
# https://localhost:25643. The first run makes a small certificate authority
# and a localhost certificate with openssl (in ~/.prma-word-dev-certs), and
# asks macOS to trust that authority in your login keychain: macOS shows its
# own password dialog, once. To undo it later, delete "PRMA Word dev CA" in
# Keychain Access.
#
# The hosted PRMA needs none of this: its /word/manifest.xml already names
# its https address. See extensions/microsoft-office/README.md.
set -euo pipefail
cd "$( dirname "${BASH_SOURCE[0]}" )/.."

PORT="${WORD_DEV_PORT:-25643}"
PRMA_PORT="$( awk '/^server:/{s=1} s && /^  port:/{print $2; exit}' config/config.yaml )"
TARGET="http://127.0.0.1:${PRMA_PORT:-25620}"
CERTS="$HOME/.prma-word-dev-certs"
WEFS=( "$HOME/Library/Containers/com.microsoft.Word/Data/Documents/wef" "$HOME/Library/Containers/com.microsoft.Powerpoint/Data/Documents/wef" "$HOME/Library/Containers/com.microsoft.Excel/Data/Documents/wef" )

command -v node >/dev/null || { echo "node is needed (brew install node)." >&2; exit 1; }

make_certs() {
  mkdir -p "$CERTS"
  chmod 700 "$CERTS"
  openssl req -x509 -newkey rsa:2048 -nodes -days 825 -subj "/CN=PRMA Word dev CA" \
    -addext "basicConstraints=critical,CA:TRUE" -addext "keyUsage=critical,keyCertSign,cRLSign" \
    -keyout "$CERTS/ca.key" -out "$CERTS/ca.crt" 2>/dev/null
  openssl req -newkey rsa:2048 -nodes -subj "/CN=localhost" -keyout "$CERTS/localhost.key" -out "$CERTS/localhost.csr" 2>/dev/null
  printf '%s\n' "basicConstraints=CA:FALSE" "keyUsage=critical,digitalSignature,keyEncipherment" \
    "extendedKeyUsage=serverAuth" "subjectAltName=DNS:localhost,IP:127.0.0.1" > "$CERTS/localhost.ext"
  openssl x509 -req -in "$CERTS/localhost.csr" -CA "$CERTS/ca.crt" -CAkey "$CERTS/ca.key" -CAcreateserial \
    -days 365 -sha256 -extfile "$CERTS/localhost.ext" -out "$CERTS/localhost.crt" 2>/dev/null
  chmod 600 "$CERTS"/*.key
}

if [[ ! -f "$CERTS/localhost.crt" || ! -f "$CERTS/localhost.key" ]]; then
  echo "Making a localhost certificate in $CERTS ..."
  make_certs
fi
if ! security find-certificate -c "PRMA Word dev CA" "$HOME/Library/Keychains/login.keychain-db" >/dev/null 2>&1; then
  echo "Asking macOS to trust the PRMA Word dev CA (a password dialog appears)..."
  security add-trusted-cert -r trustRoot -p ssl -k "$HOME/Library/Keychains/login.keychain-db" "$CERTS/ca.crt"
fi

if [[ "${1:-}" == "sideload" ]]; then
  for WEF in "${WEFS[@]}"; do mkdir -p "$WEF"; done
  # Word reads the manifest from this folder; the proxy must be running to
  # fetch it, so it is written from the template route through the proxy
  # once it is up (below).
  SIDELOAD=1
else
  SIDELOAD=0
fi

node scripts/word_dev_proxy.js "$CERTS/localhost.crt" "$CERTS/localhost.key" "$PORT" "$TARGET" &
PROXY=$!
trap 'kill $PROXY 2>/dev/null || true' EXIT INT TERM
sleep 1

if ! curl -fsS --cacert "$CERTS/ca.crt" "https://localhost:$PORT/word/manifest.xml" -o /dev/null; then
  echo "The proxy is up, but PRMA did not answer at $TARGET. Start it with scripts/run.sh." >&2
fi

if [[ "$SIDELOAD" == 1 ]]; then
  for WEF in "${WEFS[@]}"; do
    curl -fsS --cacert "$CERTS/ca.crt" "https://localhost:$PORT/word/manifest.xml" -o "$WEF/prma-word-dev.xml"
    echo "Manifest written to $WEF/prma-word-dev.xml"
  done
  echo "Quit and reopen Word, PowerPoint or Excel, then Home tab -> PRMA group (or Home -> Add-ins)."
fi

echo "Manifest: https://localhost:$PORT/word/manifest.xml"
wait $PROXY
