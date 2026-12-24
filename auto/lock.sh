#!/usr/bin/env bash
# lock.sh plain.html outdir : password from env STATICRYPT_PASSWORD
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
[ -n "${STATICRYPT_PASSWORD:-}" ] || { echo "no page password"; exit 1; }
# the salt is public (it is inside every locked page); keeping it fixed keeps "remember me" working
npx -y staticrypt@3.5.4 "$1" -d "$2" --short --remember 30 --config false --salt "$(cat "$here/salt.txt")" \
  --template-title "晨间简报 · Morning Brief" --template-instructions "输入密码查看 · Enter the password to view" \
  --template-button "打开 · Open" --template-placeholder "密码 · Password" --template-remember "记住我 30 天 · Remember me for 30 days" \
  --template-error "密码错误 · Wrong password" --template-color-primary "#1f3a5f" --template-color-secondary "#f6f3ec" > /dev/null
[ -s "$2/index.html" ] && grep -q staticrypt "$2/index.html" || { echo "no locked page was made"; exit 1; }
for probe in 覆盖名单行情速览 window.__DATA__; do
  if grep -qF "$probe" "$2/index.html"; then echo "page is not locked"; exit 1; fi
done
echo "locked page: $(wc -c < "$2/index.html") bytes"
