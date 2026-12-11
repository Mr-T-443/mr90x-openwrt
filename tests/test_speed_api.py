import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest


CGI = Path(__file__).resolve().parents[1] / "files/www/cgi-bin/mr90x-speed"
KEY = "fixture@123"
WIFI = {
    "radio0": {
        "config": {"band": "2g"},
        "interfaces": [
            {"section": "ap_iot", "ifname": "phy0-ap0",
             "config": {"mode": "ap", "ssid": "IoT", "key": "private-fixture"}},
            {"section": "ap_private", "ifname": "phy0-ap1",
             "config": {"mode": "ap", "ssid": "Private"}},
        ],
    },
}


class SpeedApiTests(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name)
        self.config = self.root / "limits"
        self.config.write_text("ap_iot 8.192 8.192\nap_guest 8 1\n")
        (self.root / "digest").write_text(hashlib.sha256(KEY.encode()).hexdigest() + "\n")
        ubus = self.root / "ubus"
        ubus.write_text("#!/bin/sh\ncat " + str(self.root / "wifi.json") + "\n")
        ubus.chmod(0o700)
        (self.root / "wifi.json").write_text(json.dumps(WIFI))
        script = CGI.read_text()
        for before, after in (
            ("/etc/mr90x-shaping", "limits"),
            ("/etc/mr90x-speed.sha256", "digest"),
            ("/etc/.mr90x-shaping.XXXXXXXX", "update.XXXXXXXX"),
            ("/var/lock/mr90x-speed.lock", "lockfile"),
        ):
            script = script.replace(before, str(self.root / after))
        self.cgi = self.root / "cgi"
        self.cgi.write_text(script)

    def request(self, data=None, key=KEY, length=None):
        body = "" if data is None else json.dumps(data)
        env = dict(os.environ, PATH=str(self.root) + ":" + os.environ["PATH"],
                   REQUEST_METHOD="GET" if data is None else "POST",
                   HTTP_AUTHORIZATION="Bearer " + key, CONTENT_TYPE="application/json",
                   CONTENT_LENGTH=str(len(body) if length is None else length))
        result = subprocess.run(
            ["sh", self.cgi], input=body, env=env, text=True, capture_output=True, check=True
        ).stdout
        headers, response = result.split("\n\n", 1)
        return int(headers.split()[1]), json.loads(response)

    def test_auth_and_safe_profile_fields(self):
        self.assertEqual(self.request(key="wrong")[0], 401)
        code, body = self.request()
        self.assertEqual(code, 200)
        self.assertEqual(body["profiles"][0]["upload"], 8192)
        self.assertNotIn("private-fixture", str(body))

    def test_add_and_remove_limits(self):
        code, body = self.request({"id": "ap_private", "download": 9137, "upload": 512})
        self.assertEqual(code, 200)
        self.assertEqual(body["profiles"][1]["download"], 9137)
        self.assertIn("ap_private 9.137 0.512", self.config.read_text())
        code, body = self.request({"id": "ap_iot", "download": None, "upload": None})
        self.assertEqual(code, 200)
        self.assertIsNone(body["profiles"][0]["download"])
        self.assertEqual(self.config.read_text(), "ap_guest 8 1\nap_private 9.137 0.512\n")

    def test_invalid_edits_leave_config_intact(self):
        original = self.config.read_bytes()
        for profile, download, upload in (
            ("ap_iot", 9.5, 4), ("ap_iot", None, 4), ("ap_iot", 1, 1000001),
            ("ap_setup", 1, 1), ("ap_iot;false", 1, 1), ("ap_missing", 1, 1),
        ):
            with self.subTest(profile=profile, download=download, upload=upload):
                code, _ = self.request({"id": profile, "download": download, "upload": upload})
                self.assertIn(code, {400, 404})
                self.assertEqual(self.config.read_bytes(), original)
        code, _ = self.request({"id": "ap_iot", "download": 1, "upload": 1}, length=500)
        self.assertEqual(code, 400)
        self.assertEqual(self.config.read_bytes(), original)
