#!/usr/bin/env bash
# unlock.sh locked.html outdir : password from env STATICRYPT_PASSWORD
set -euo pipefail
salt=$(grep -oE '"staticryptSaltUniqueVariableName":"[0-9a-f]{32}"' "$1" | grep -oE '[0-9a-f]{32}' | head -1)
npx -y staticrypt@3.5.4 "$1" --decrypt -d "$2" --config false --salt "$salt" > /dev/null 2>&1 || true
[ -s "$2/$(basename "$1")" ] || { echo "could not open: wrong password or changed format"; exit 1; }
