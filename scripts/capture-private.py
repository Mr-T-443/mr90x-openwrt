#!/usr/bin/env python3
"""Capture only selected AP, WireGuard and authentication settings into a local script."""

import argparse
import os
from pathlib import Path
import re
import shlex
import subprocess
import tempfile

APS = {
    "wifinet_2g_iot": "ap_iot", "wifinet_2g_nonet": "ap_nonet",
    "wifinet_2g_homenet": "ap_home", "wifinet_2g_privatenet": "ap_private",
    "wifinet_2g_homeserver": "ap_server", "wifinet_2g_guestnet": "ap_guest",
    "wifinet_5g_privatenet": "ap_private_5", "wifinet_5g_homeserver": "ap_server_5",
}
WG_INTERFACES = {"wg0", "wg1"}
WG_FIELDS = {"proto", "private_key", "listen_port", "addresses", "mtu", "fwmark"}
PEER_FIELDS = {"public_key", "preshared_key", "allowed_ips", "route_allowed_ips",
               "description", "endpoint_host", "endpoint_port", "persistent_keepalive"}


def read_router(host, command):
    options = ["-oBatchMode=yes", "-oStrictHostKeyChecking=yes", "-oConnectTimeout=5"]
    return subprocess.check_output(["ssh", *options, "--", host, command], text=True)


def parse_uci(source):
    sections = {}
    section = None
    for fields in map(shlex.split, source.splitlines()):
        if fields and fields[0] == "config":
            section = (fields[1], [])
            if len(fields) == 3:
                sections[fields[2]] = section
        elif fields and section is not None and fields[0] in {"option", "list"}:
            section[1].append(tuple(fields))
    return sections


def command(key, value, verb="set"):
    if not re.fullmatch(r"[a-zA-Z0-9_.]+", key) or "\n" in value or "\r" in value:
        raise ValueError("Invalid UCI field")
    return f"{verb} {key}={shlex.quote(value)}\n"


def wireless_batch(sections):
    for old, new in APS.items():
        kind, fields = sections[old if old in sections else new]
        options = {key: value for _, key, value in fields}
        if kind != "wifi-iface" or options.get("mode") != "ap" or not options.get("key"):
            raise ValueError("Expected a configured WPA access point")
        yield command(f"wireless.{new}.ssid", options["ssid"])
        yield command(f"wireless.{new}.key", options["key"])
        yield command(f"wireless.{new}.disabled", "0")
    for key in ("radio0", "radio1"):
        yield command(f"wireless.{key}.disabled", "0")
    yield command("wireless.ap_setup.disabled", "1")


def wireguard_batch(sections):
    peers = {kind[10:] for kind, _ in sections.values() if kind.startswith("wireguard_")}
    if not WG_INTERFACES <= sections.keys() or not WG_INTERFACES <= peers:
        raise ValueError("Expected both WireGuard interfaces and peers")
    for name, (kind, fields) in sections.items():
        if name in WG_INTERFACES:
            allowed = WG_FIELDS
        elif kind in {"wireguard_wg0", "wireguard_wg1"}:
            allowed = PEER_FIELDS
        else:
            continue
        yield f"delete network.{name}\n"
        yield command(f"network.{name}", kind)
        yield from network_fields(name, fields, allowed)


def network_fields(name, fields, allowed):
    for field_type, key, value in fields:
        if key in allowed:
            verb = "add_list" if field_type == "list" else "set"
            yield command(f"network.{name}.{key}", value, verb)


def make_script(wireless, vpn, auth, mqtt):
    if not auth.strip() or not mqtt.strip():
        raise ValueError("Expected existing SSH and MQTT credentials")
    # Heredoc terminators may never be supplied by router content.
    if "MR90X_AUTH" in auth.splitlines() or "MR90X_MQTT" in mqtt.splitlines():
        raise ValueError("Invalid credential file")
    return (
        "#!/bin/sh\nset -eu\numask 077\n"
        "test -f /etc/mr90x-profile-v1 || { echo 'Install the MR90X network profile first' >&2; exit 1; }\n"
        "mkdir -p /etc/mosquitto /etc/dropbear\n"
        "cat > /etc/dropbear/authorized_keys <<'MR90X_AUTH'\n" + auth.rstrip("\n") +
        "\nMR90X_AUTH\ncat > /etc/mosquitto/passwd <<'MR90X_MQTT'\n" + mqtt.rstrip("\n") +
        "\nMR90X_MQTT\nchown mosquitto:mosquitto /etc/mosquitto/passwd\n"
        "chmod 640 /etc/mosquitto/passwd\n"
        "grep -Fqx 'password_file /etc/mosquitto/passwd' /etc/mosquitto/mosquitto.conf || "
        "printf '%s\\n' 'password_file /etc/mosquitto/passwd' >> /etc/mosquitto/mosquitto.conf\n"
        "uci -q batch <<'MR90X_UCI'\n" + vpn +
        "commit network\n" + wireless +
        "commit wireless\nset firewall.wan_admin.enabled=1\ncommit firewall\n"
        "MR90X_UCI\n"
        "for rule in upstream_lan_v4 local6_input local6_forward; do\n"
        "\tif uci -q get \"firewall.$rule\" >/dev/null; then uci set \"firewall.$rule.enabled=1\"; fi\n"
        "done\nuci commit firewall\n"
        "if [ \"${1:-}\" = --apply ]; then\n"
        "\t/etc/init.d/firewall reload\n\t/etc/init.d/mosquitto restart\n"
        "\t/etc/init.d/dropbear reload\n\tifup wg0\n\tifup wg1\n\twifi down\n\twifi up\nfi\n"
    )


def write_private(destination, script):
    destination.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    if destination.parent.stat().st_mode & 0o077:
        raise ValueError("Private script directory must be owner-only")
    if destination.exists():
        raise ValueError("Destination already exists; retain it and use a new path")
    with tempfile.NamedTemporaryFile(mode="w", dir=destination.parent, delete=False) as staging:
        staging.write(script)
        os.fchmod(staging.fileno(), 0o700)
    temporary = Path(staging.name)
    try:
        os.link(temporary, destination)
    finally:
        temporary.unlink()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("host")
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    destination = args.destination.resolve()
    repo = Path(__file__).resolve().parent.parent
    if destination.is_relative_to(repo):
        parser.error("Private script must live outside the repository")
    wireless = "".join(wireless_batch(parse_uci(read_router(args.host, "uci export wireless"))))
    vpn = "".join(wireguard_batch(parse_uci(read_router(args.host, "uci export network"))))
    ssh_keys = read_router(args.host, "cat /etc/dropbear/authorized_keys")
    mqtt = read_router(args.host, "cat /etc/mosquitto/passwd")
    write_private(destination, make_script(wireless, vpn, ssh_keys, mqtt))
    print(f"Created owner-only local provisioning script at {destination}")


if __name__ == "__main__":
    main()
