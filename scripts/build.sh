#!/usr/bin/env bash
set -euo pipefail

repo=$(cd -- "$(dirname -- "$0")/.." && pwd)
tag=${1:-v25.12.6}
build_parent=${BUILD_PARENT:-"$repo/.openwrt-build"}
output=${OUTPUT_DIR:-"$repo/releases/$tag"}
jobs=${JOBS:-$(nproc)}
profile=mercusys_mr90x-v1-ubi
upstream=https://github.com/openwrt/openwrt.git
release_url=https://downloads.openwrt.org/releases/${tag#v}/targets/mediatek/filogic

[[ $tag =~ ^v[0-9]+\.[0-9]+\.[0-9]+$ ]] || { echo 'Expected a stable vX.Y.Z tag' >&2; exit 1; }
[[ $jobs =~ ^[1-9][0-9]*$ ]] || { echo 'JOBS must be positive' >&2; exit 1; }
for command in git make curl python3 ccache dumpimage; do
	command -v "$command" >/dev/null
done
mkdir -p -- "$build_parent"
build_parent=$(realpath -- "$build_parent")
work=$(mktemp -d "$build_parent/${tag}.XXXXXXXX")
echo "Build worktree $work"
git clone --depth 1 --branch "$tag" "$upstream" "$work/openwrt"
cd "$work/openwrt"

curl --fail --silent --show-error --location --retry 3 "$release_url/feeds.buildinfo" -o feeds.conf
awk 'NF != 3 || $1 != "src-git" || $3 !~ /\^[[:xdigit:]]+$/ {exit 1} END {if (!NR) exit 1}' feeds.conf
./scripts/feeds update -a
./scripts/feeds install -a

if [[ -n ${DL_DIR:-} ]]; then
	mkdir -p -- "$DL_DIR"
	ln -s -- "$(realpath "$DL_DIR")" dl
fi

# Earlier 2.0.23 feed revisions contain the retired archive checksum.
mosquitto=feeds/packages/net/mosquitto/Makefile
if grep -qx 'PKG_VERSION:=2.0.23' "$mosquitto"; then
	sed -i 's/^PKG_HASH:=47d66fc98d9f8714bdc700dfe690dbe80c9fbe93c00a21b04dc61d00e1667b34$/PKG_HASH:=dc815cbd9f27db2fa7fcb06390f7ec1d65b5300827f4c1c7402e62ce9cfd5660/' "$mosquitto"
fi

cp -a -- "$repo/files" .
if [[ -n ${PRIVATE_SCRIPT:-} ]]; then
	test -x "$PRIVATE_SCRIPT"
	install -m 700 "$PRIVATE_SCRIPT" files/etc/uci-defaults/98-mr90x-private
fi
cp -- "$repo/config/target.config" .config
awk '{ print "CONFIG_PACKAGE_" $1 "=y" }' "$repo/config/packages" >> .config
make defconfig
while IFS= read -r package; do
	grep -Fqx "CONFIG_PACKAGE_${package}=y" .config || { echo "Missing config package: $package" >&2; exit 1; }
done < "$repo/config/packages"
./scripts/diffconfig.sh > "$work/diffconfig.actual"
if [[ ${CONFIG_ONLY:-0} == 1 ]]; then
	echo "Config verified at $work"
	exit 0
fi

make tools/flock/compile tools/zstd/compile -j"$jobs"
make -j"$jobs" download
make -j"$jobs" BUILD_LOG=1 || make -j1 V=s BUILD_LOG=1

mkdir -p -- "$output"
output=$(realpath "$output")
artifacts=bin/targets/mediatek/filogic
shopt -s nullglob
for suffix in squashfs-sysupgrade.itb initramfs-recovery.itb manifest; do
	matches=("$artifacts/"*"-$profile-$suffix")
	if [[ $suffix == manifest && ${#matches[@]} == 0 ]]; then
		matches=("$artifacts/"*"-$profile.manifest")
	fi
	[[ ${#matches[@]} == 1 ]] || { echo "Expected one $profile $suffix artifact" >&2; exit 1; }
	cp -- "${matches[0]}" "$output/"
done
cp -- "$work/diffconfig.actual" "$output/"
{
	printf 'Tag %s\nOpenWrt commit ' "$tag"
	git rev-parse HEAD
	printf 'Firmware configuration commit '
	git -C "$repo" rev-parse HEAD
	for feed in feeds/*/.git; do
		printf 'Feed %s ' "$(basename "$(dirname "$feed")")"
		git -C "$(dirname "$feed")" rev-parse HEAD
	done
	git -C feeds/packages diff -- net/mosquitto/Makefile
} > "$output/build-provenance.txt"
"$repo/scripts/audit.sh" "$output" "${PRIVATE_SCRIPT:+private}"
