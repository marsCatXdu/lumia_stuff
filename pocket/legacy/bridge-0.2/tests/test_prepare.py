"""Verify private provisioning without contacting a network or using a real key."""

import base64
import datetime as dt
import hashlib
import ipaddress
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import serialization

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from pair import credentials
from prepare import build


class PrivateSetup(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.parent = Path(work.name)
        self.env = self.parent / "relay.env"
        self.ready = self.parent / "ready"
        self.ip = "8.8.8.8"
        self.text, self.android, self.lumia = credentials(self.ip)
        self.env.write_bytes(self.text.replace("\n", "\r\n").encode("ascii"))

    def test_inputs(self):
        for port in [0, 80, 443, 8008, 65536]:
            with self.subTest(port=port), self.assertRaises(ValueError):
                build(self.ip, port, self.env, self.ready)
        for ip in ["127.0.0.1", "1.1.1.1", "8.8.8.8:8443"]:
            with self.subTest(ip=ip), self.assertRaises(ValueError):
                build(ip, 8443, self.env, self.ready)
        self.assertFalse(self.ready.exists())

    def test_delivery(self):
        fingerprint, expires = build(self.ip, 8443, self.env, self.ready)
        upload = self.ready / "upload"
        self.assertEqual((upload / "relay.env").read_text(), self.text)
        self.assertEqual((upload / "port").read_text(), "8443\n")
        tag, ip, port, ca = (self.ready / "relay.txt").read_text().splitlines()
        self.assertEqual((tag, ip, port), ("PB1", self.ip, "8443"))
        der = base64.b64decode(ca, validate=True)
        self.assertEqual(hashlib.sha256(der).hexdigest().upper(), fingerprint)
        crt = x509.load_pem_x509_certificate((upload / "tls.crt").read_bytes())
        root = x509.load_der_x509_certificate(der)
        self.assertEqual(
            root.public_bytes(serialization.Encoding.PEM),
            (upload / "ca.pem").read_bytes(),
        )
        self.assertEqual(crt.issuer, root.subject)
        self.assertFalse(
            crt.extensions.get_extension_for_class(x509.BasicConstraints).value.ca
        )
        san = crt.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
        self.assertEqual(
            san.get_values_for_type(x509.IPAddress), [ipaddress.IPv4Address(self.ip)]
        )
        self.assertEqual((expires - dt.datetime.now(dt.UTC)).days, 364)
        for path in self.ready.rglob("*"):
            if path.is_file():
                data = path.read_bytes()
                if path != upload / "tls.key":
                    self.assertNotIn(b"PRIVATE KEY-----", data)
                for code in [self.android, self.lumia]:
                    for field in code.split("/")[2:4]:
                        self.assertNotIn(field.encode(), data)
        with zipfile.ZipFile(self.ready / "PocketInbox.appx") as z:
            self.assertEqual(z.read("RelayRoot.cer"), der)
            self.assertIn(b'"port": 8443', z.read("endpoint.js"))
            self.assertIn(b'ExclusiveTrust="true"', z.read("AppxManifest.xml"))
        with self.assertRaises(ValueError):
            build(self.ip, 8443, self.env, self.ready)


if __name__ == "__main__":
    unittest.main()
