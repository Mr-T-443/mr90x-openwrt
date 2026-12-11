# Mercusys MR90X v1 (UBI) OpenWrt

From-source OpenWrt firmware for the UBI variant of the MR90X v1. GitHub Actions checks the newest stable release daily at 04:17 UTC. It builds a fresh OpenWrt tree with the feed revisions published for each release, audits the resulting files, and publishes them in GitHub Releases.

## Firmware and upgrades

Select the `mercusys_mr90x-v1-ubi-squashfs-sysupgrade.itb` image for an MR90X already running the UBI OpenWrt profile. Verify `SHA256SUMS` before using the normal LuCI or CLI sysupgrade workflow. Keep a configuration backup off-router. For the first transition from a different configuration, use a clean installation and apply the local provisioning script. Subsequent upgrades can retain the configuration and managed marker. The recovery image is for the UBI bootloader's recovery procedure.

```bash
make test
make debug TAG=v25.12.6
make release TAG=v25.12.6
make audit TAG=v25.12.6
```

The custom release carries build provenance and package versions from the build, including the kernel ABI. The generic OpenWrt attended upgrade service is separate from this project's releases.

## First boot and private provisioning

Connect by Ethernet or use the temporary 2.4 GHz setup SSID `openwrt` with key `123456789`. Open `http://192.168.10.1` and set the administrator password during setup. The image sets hostname `mr90x`, with `mr90x.lan` via local DNS and `mr90x.local` via mDNS. The upstream administration exception starts disabled. Dropbear accepts SSH keys. Use LuCI to install your admin public key if you are provisioning interactively.

While your current router is still running, execute `scripts/capture-private.py root@ROUTER-IP /absolute/private/directory/provision.sh`. Store the resulting executable outside the checkout. It includes the existing AP names, Wi-Fi keys, WireGuard server and peer settings, SSH authorized keys, and Mosquitto password file. Run the script on the freshly provisioned router as root with `--apply`, or pass its absolute path as `PRIVATE_SCRIPT` to `make release` for a local private build. The provisioning step disables the setup SSID. Avoid copying a private image into a public release directory.

After provisioning, the BPI-R3 LAN can reach the router and devices behind it. Configure a route for `192.168.10.0/24` via the MR90X WAN address on the upstream router. Reserve the MR90X WAN lease on the upstream router and forward UDP 51820 and 51821 for public IPv4. For public IPv6, point the DDNS AAAA record to the reachable WireGuard endpoint and permit both UDP ports upstream. Run DDNS updates on your separate server. Keep the existing client endpoint and keys for continuity.

## Network and maintenance

All wired ports and Wi-Fi profiles share `192.168.10.0/24`. DHCPv4 leases span `192.168.10.2–192.168.10.254` for one day. Four Wi-Fi profiles retain independent download/upload limits of 24/8, 24/8, 8.192/8.192 and 8/1 Mbps. The remaining profiles and wired ports are unrestricted. IPv6 uses RA, DHCPv6 and NDP relay from the upstream router, allowing publicly addressed clients on the same upstream prefix. IPv4 routing preserves downstream client addresses when they reach the BPI-R3. MQTT uses ports 1883 and 9001. Local DNS sends outside lookups to the upstream router.

The BusyBox NTP client uses the upstream router, Google, and Cloudflare. Cron restarts it hourly at minute 5 for a fresh poll. The router reboots daily at 06:00 Asia/Kolkata.

## SSID speed limits page

Open `/speed-limits.html` and enter the management key. Each configured access point has its own download and upload settings in kbps. Choose **Unlimited** to remove both caps for that access point. Changes take effect within five seconds.

To enable the page on a fresh router, choose an 8–128 character printable key without spaces and install its SHA-256 digest in `/etc/mr90x-speed.sha256` with mode `600`. Compute the digest from the key text without a trailing newline. The editable limits and the key digest are retained by sysupgrade.
