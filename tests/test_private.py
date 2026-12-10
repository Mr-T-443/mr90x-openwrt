import importlib.util
from pathlib import Path
import subprocess
import unittest


SPEC = importlib.util.spec_from_file_location(
    "capture_private", Path(__file__).resolve().parents[1] / "scripts/capture-private.py"
)
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


class CaptureTests(unittest.TestCase):
    def test_only_existing_ap_credentials_are_mapped(self):
        sections = {
            name: ("wifi-iface", [("option", "mode", "ap"), ("option", "ssid", "A B"),
                                 ("option", "key", "test'password")])
            for name in MODULE.APS
        }
        sections["mobile_fallback"] = (
            "wifi-iface", [("option", "mode", "sta"), ("option", "key", "unexpected")]
        )
        batch = "".join(MODULE.wireless_batch(sections))
        self.assertEqual(batch.count(".ssid="), 8)
        self.assertNotIn("unexpected", batch)
        self.assertIn("set wireless.ap_setup.disabled=1", batch)
        self.assertIn("set wireless.ap_home.ssid='A B'", batch)

    def test_preserve_peers_and_omit_unrelated_interfaces(self):
        source = """
config interface 'wan'
        option proto 'dhcp'
config interface 'wg0'
        option private_key 'fake-test-key'
        list addresses '10.10.0.1/24'
config wireguard_wg0 'peer0'
        list allowed_ips '10.10.0.2/32'
config interface 'wg1'
        option listen_port '51821'
config wireguard_wg1 'peer1'
        list allowed_ips '10.20.0.2/32'
"""
        batch = "".join(MODULE.wireguard_batch(MODULE.parse_uci(source)))
        self.assertIn("add_list network.peer0.allowed_ips=10.10.0.2/32", batch)
        self.assertIn("set network.wg1.listen_port=51821", batch)
        self.assertNotIn("network.wan", batch)

    def test_reject_credentials_that_escape_heredoc(self):
        with self.assertRaises(ValueError):
            MODULE.make_script("", "", "MR90X_AUTH\n", "test:fixture\n")
        with self.assertRaises(ValueError):
            MODULE.command("wireless.ap_home.key", "multi\nline")

    def test_generated_script_parses(self):
        script = MODULE.make_script("set wireless.ap_home.ssid='My test'\n",
                                    "set network.wg0=interface\n",
                                    "ssh-ed25519 fixture\n", "test:fixture\n")
        subprocess.run(["sh", "-n"], input=script, text=True, check=True)
        self.assertIn("password_file /etc/mosquitto/passwd", script)
        self.assertIn("firewall.wan_admin.enabled=1", script)
