#!/usr/bin/env bash
set -euo pipefail

root=$(cd -- "$(dirname -- "$0")/.." && pwd)
fixture=$(mktemp -d)
trap 'unlink "$fixture/uci-marker"; unlink "$fixture/guard"; unlink "$fixture/ip"; unlink "$fixture/jq"; unlink "$fixture/nft"; rmdir "$fixture"' EXIT
touch "$fixture/uci-marker"
sed "s|/etc/mr90x-profile-v1|$fixture/uci-marker|" "$root/files/usr/libexec/mr90x-upstream-ipv6" > "$fixture/guard"
cat > "$fixture/ip" <<'SH'
#!/bin/sh
cat <<'JSON'
[{"dst":"default"},{"dst":"2001:db8:1::/64"},{"dst":"2001:db8:1::/64"},
 {"dst":"fda1:beef::/64"},{"dst":"2001:db8:2::/64","gateway":"fe80::1"},
 {"dst":"bad } syntax"}]
JSON
SH
cat > "$fixture/jq" <<'SH'
#!/bin/sh
case "$*" in *'test('*|*'match('*) exit 100 ;; esac
exec "$REAL_JQ" "$@"
SH
cat > "$fixture/nft" <<'SH'
#!/bin/sh
cat
SH
chmod +x "$fixture/ip" "$fixture/jq" "$fixture/nft"
REAL_JQ=$(command -v jq) PATH="$fixture:$PATH" sh "$fixture/guard" | diff -u - <(
	printf '%s\n' 'flush set inet fw4 mr90x_upstream_ipv6' \
		'add element inet fw4 mr90x_upstream_ipv6 { 2001:db8:1::/64, fda1:beef::/64 }'
)
