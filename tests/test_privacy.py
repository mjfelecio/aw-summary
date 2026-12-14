import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from aw_summary.privacy import OTHER_APP, OTHER_SITE, Disclosure


class DisclosureTests(unittest.TestCase):
    def test_registrable_domains_and_private_tenants(self):
        policy = Disclosure(blocked_domains=())
        for url, expected in (
            ("https://private-project.example.co.uk/user?credential=synthetic", "example.co.uk"),
            ("https://tenant-id.github.io/page", "github.io"),
            ("https://account-id.blogspot.com/path", "blogspot.com"),
            ("https://private-project.city.kawasaki.jp/", "city.kawasaki.jp"),
            ("http://prefix.EXAMPLE.ORG.:8080/", "example.org"),
            ("https://child.example.technology/", "example.technology"),
        ):
            with self.subTest(url=url):
                self.assertEqual(policy.site(url), expected)

    def test_domain_exclusions_match_only_exact_names_and_subdomains(self):
        policy = Disclosure(blocked_domains=("blocked.example.org", "example.net"))
        for url, expected in (
            ("https://BLOCKED.example.org./path", OTHER_SITE),
            ("https://deep.blocked.example.org/", OTHER_SITE),
            ("https://unblocked.example.org/", "example.org"),
            ("https://blocked.example.org.example.com/", "example.com"),
            ("https://example.net", OTHER_SITE),
            ("https://sub.example.net", OTHER_SITE),
            ("https://notexample.net", "notexample.net"),
        ):
            with self.subTest(url=url):
                self.assertEqual(policy.site(url), expected)

    def test_nonpublic_and_credential_bearing_web_addresses_are_grouped(self):
        policy = Disclosure(blocked_domains=())
        for url in (
            "https://localhost/",
            "https://printer.office.corp/",
            "https://device.home.arpa/",
            "https://hidden-service.onion/",
            "http://127.0.0.1/",
            "http://[fd00::5]/",
            "http://[v1.example.org]/",
            "https://[broken",
            "https://login:credential@example.org/",
            "https://:credential@example.org/",
            "https://user@another.example.org/",
            "https://sk-syntheticpayload.com/",
            "https://co.uk/",
            "file:///home/documents/private.txt",
            "chrome://settings",
        ):
            with self.subTest(url=url):
                self.assertEqual(policy.site(url), OTHER_SITE)

    def test_unrecognized_applications_are_filtered_before_disclosure(self):
        policy = Disclosure(blocked_applications=frozenset())
        self.assertEqual(policy.application("sample-editor.EXE"), ("sample-editor", None))
        for app in (
            "Confidential Project Plan",
            "/private/documents/secret-draft.exe",
            "C:\\Documents\\contract.exe",
            "192.168.0.5",
            "localhost",
            "host.subdomain.corp",
            "Bearer synthetic-credential",
            "ghp_fixture-only",
            "sk-fixture-only",
            "akiaABCDEFGHIJKLMNOP",
            "user-token-value",
            "bf9bfb08-6c09-447c-be02-73113ae508d4",
            "U2FsdGVkX1S3eJneNYTz4AyRR22My34SDf9Eq",
        ):
            with self.subTest(app=app):
                self.assertEqual(policy.application(app), (OTHER_APP, None))
        self.assertEqual(Disclosure().application("sample-editor.EXE"), (OTHER_APP, None))
        self.assertEqual(
            policy.application("synthetic-host", "SYNTHETIC-HOST.corp"), (OTHER_APP, None)
        )
        self.assertEqual(
            policy.application("C:\\Private Folder\\firefox.EXE"), ("Firefox", "firefox")
        )

    def test_suffix_lookup_uses_no_network_or_disk_cache_on_first_call(self):
        script = """
import requests
from unittest.mock import patch
with patch.object(requests.Session, "request", side_effect=AssertionError("network")):
    from aw_summary.privacy import Disclosure
    assert Disclosure(blocked_domains=()).site("https://private.example.co.uk/") == "example.co.uk"
"""
        with tempfile.TemporaryDirectory() as root:
            env = dict(
                os.environ, TLDEXTRACT_CACHE=root, TLDEXTRACT_SUFFIX_LIST_URLS="https://example.com"
            )
            subprocess.run([sys.executable, "-c", script], env=env, check=True)
            self.assertEqual(list(Path(root).iterdir()), [])
