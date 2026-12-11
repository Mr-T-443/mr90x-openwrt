#!/usr/bin/env bash
set -euo pipefail

cd -- "$(dirname -- "$0")/.."
for script in scripts/*.sh tests/*.sh; do bash -n "$script"; done
for script in files/etc/uci-defaults/* files/usr/libexec/* files/etc/init.d/* files/etc/hotplug.d/iface/* files/www/cgi-bin/*; do
	sh -n "$script"
done
python3 -m unittest discover -s tests
bash tests/check-upstream.sh
cmp config/shaping files/etc/mr90x-shaping
