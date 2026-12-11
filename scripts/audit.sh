#!/usr/bin/env bash
set -euo pipefail

repo=$(cd -- "$(dirname -- "$0")/.." && pwd)
mode=${2:-public}
cd -- "${1:?Release directory required}"
shopt -s nullglob
upgrade=(*-mercusys_mr90x-v1-ubi-squashfs-sysupgrade.itb)
recovery=(*-mercusys_mr90x-v1-ubi-initramfs-recovery.itb)
manifest=(*-mercusys_mr90x-v1-ubi.manifest)
[[ ${#upgrade[@]} == 1 && ${#recovery[@]} == 1 && ${#manifest[@]} == 1 ]]
scratch=$(mktemp -d)
trap 'rm -rf -- "$scratch"' EXIT

fit_index() {
	awk -v name="$1" '$1 == "Image" && $3 == "(" name ")" {print $2}' "$2"
}

dumpimage -l "${upgrade[0]}" > "$scratch/upgrade.txt"
dumpimage -l "${recovery[0]}" > "$scratch/recovery.txt"
for artifact in "$scratch/upgrade.txt" "$scratch/recovery.txt"; do
	grep -Fq 'mercusys_mr90x-v1-ubi device tree blob' "$artifact"
done
index=$(fit_index rootfs-1 "$scratch/upgrade.txt")
[[ $index =~ ^[0-9]+$ ]]
dumpimage -T flat_dt -p "$index" -o "$scratch/rootfs" "${upgrade[0]}"
index=$(fit_index fdt-1 "$scratch/upgrade.txt")
[[ $index =~ ^[0-9]+$ ]]
dumpimage -T flat_dt -p "$index" -o "$scratch/board.dtb" "${upgrade[0]}"
fdtget -t s "$scratch/board.dtb" / compatible | grep -Fwq 'mercusys,mr90x-v1-ubi'
unsquashfs -ll "$scratch/rootfs" > "$scratch/root.list"

while IFS= read -r package; do
	case "$package" in
		libgcc) pattern='libgcc[0-9]*' ;;
		libustream-mbedtls) pattern='libustream-mbedtls[0-9]*' ;;
		*) pattern=$package ;;
	esac
	grep -Eq "^${pattern}[[:space:]]" "${manifest[0]}" || { echo "Missing package $package" >&2; exit 1; }
done < "$repo/config/packages"

for file in etc/uci-defaults/90-mr90x-network etc/mr90x-shaping usr/libexec/mr90x-wireless usr/libexec/mr90x-shaper usr/libexec/mr90x-maintenance etc/mosquitto/mosquitto.conf www/speed-limits.html www/cgi-bin/mr90x-speed; do
	unsquashfs -cat "$scratch/rootfs" "$file" | cmp -- "$repo/files/$file" -
done

if [[ $mode == public ]]; then
	if grep -Eq 'squashfs-root/(etc/(mosquitto/passwd|dropbear/authorized_keys|wireguard/|mr90x-speed\.sha256)|etc/uci-defaults/98-mr90x-private)' "$scratch/root.list"; then
		echo 'Private material found in public image' >&2
		exit 1
	fi
else
	grep -Fq 'squashfs-root/etc/uci-defaults/98-mr90x-private' "$scratch/root.list"
fi
sha256sum "${upgrade[0]}" "${recovery[0]}" "${manifest[0]}" build-provenance.txt diffconfig.actual > SHA256SUMS
sha256sum -c SHA256SUMS
