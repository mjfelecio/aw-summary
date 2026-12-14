import contextlib
import io
import json
import os
import socket
import tempfile
import threading
import unittest
from datetime import UTC, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

import requests
from test_aggregation import event

from aw_summary import activitywatch
from aw_summary.cli import build_report, main, parser
from aw_summary.output import render_json
from aw_summary.privacy import OTHER_SITE

NOW = datetime(2025, 3, 1, 1, tzinfo=UTC)
PRIVATE_HOST = "synthetic-host-name"
PRIVATE_TITLE = "PRIVATE draft and access token TEST_SECRET_VALUE"
PRIVATE_URL = "https://customer.example.org/private/invoice?secret=TEST_SECRET_VALUE"
BUCKETS = {
    "test.afk": {"type": "afkstatus", "hostname": PRIVATE_HOST},
    "test.window": {"type": "currentwindow", "hostname": PRIVATE_HOST},
    "aw-watcher-web-firefox_opaque": {"type": "web.tab.current", "hostname": PRIVATE_HOST},
}
FIXTURES = {
    "test.afk": [event(0, 30, status="not-afk")],
    "test.window": [
        event(0, 10, app="firefox", title=PRIVATE_TITLE),
        event(10, 20, app="PRIVATE client workspace", title=PRIVATE_TITLE),
    ],
    "aw-watcher-web-firefox_opaque": [event(0, 25, url=PRIVATE_URL, title=PRIVATE_TITLE)],
}


class Stub(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def handle_request(self):
        body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or "null")
        self.server.calls.append((self.command, self.path, body, self.headers.get("Authorization")))
        override = self.server.overrides.get(self.path)
        if override is not None:
            status, data = override
        elif self.path == "/api/0/info":
            status, data = 200, {"version": "v0.13.2", "hostname": PRIVATE_HOST}
        elif self.path == "/api/0/buckets/":
            status, data = 200, BUCKETS
        elif self.path == "/api/0/query/?cache=false":
            status, data = 200, [[FIXTURES[name] for name in sorted(BUCKETS)]]
        elif self.path.endswith("/events?limit=1"):
            name = self.path.split("/")[-2]
            status, data = 200, FIXTURES[name][-1:]
        else:
            status, data = 405, {"secret": PRIVATE_TITLE}
        self.send_response(status)
        self.send_header("Location", self.server.endpoint + "/private-redirect")
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(data if isinstance(data, bytes) else json.dumps(data).encode())

    do_GET = do_POST = do_DELETE = do_PUT = handle_request


class CliTests(unittest.TestCase):
    def setUp(self):
        server = ThreadingHTTPServer(("127.0.0.1", 0), Stub)
        server.calls = []
        server.overrides = {}
        server.endpoint = f"http://127.0.0.1:{server.server_port}"
        self.server = server
        self.addCleanup(server.server_close)
        thread = threading.Thread(target=lambda: server.serve_forever(poll_interval=0.01))
        thread.start()
        self.addCleanup(thread.join)
        self.addCleanup(server.shutdown)
        self.enterContext(patch.object(activitywatch, "ENDPOINT", server.endpoint))
        self.config_dir = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.dict(os.environ, {"XDG_CONFIG_HOME": self.config_dir}))

    def invoke(self, *args):
        stdout = io.StringIO()
        with contextlib.redirect_stdout(stdout):
            result = main([*args, "--json"])
        return result, json.loads(stdout.getvalue())

    def test_health_and_read_only_transport(self):
        original = sorted(path.name for path in Path(self.config_dir).iterdir())
        with patch.dict(os.environ, {"HTTP_PROXY": "http://127.0.0.1:1", "NO_PROXY": ""}):
            status, health = self.invoke("--health")
            result, _ = self.invoke("--date", "2025-03-01")
        self.assertEqual((status, result), (0, 0))
        self.assertEqual(health["kind"], "health")
        posts = [call for call in self.server.calls if call[0] != "GET"]
        self.assertEqual(len(posts), 1)
        self.assertEqual(posts[0][:2], ("POST", "/api/0/query/?cache=false"))
        self.assertEqual(
            posts[0][2]["query"],
            [
                "RETURN = ["
                + ", ".join(f"query_bucket({json.dumps(name)})" for name in sorted(BUCKETS))
                + "];"
            ],
        )
        self.assertTrue(all(call[3] is None for call in self.server.calls))
        self.assertEqual(sorted(path.name for path in Path(self.config_dir).iterdir()), original)
        with requests.Session() as session:
            client = activitywatch.ReadClient(session)
            before = len(self.server.calls)
            for mutate in (
                lambda: client._post("buckets/fixture", {}),
                lambda: client.delete_bucket("fixture"),
                lambda: client.set_setting("fixture", {}),
            ):
                with self.assertRaises(activitywatch.RetrievalError):
                    mutate()
            self.assertEqual(len(self.server.calls), before)

    def test_stable_output_and_sensitive_fields(self):
        args = parser().parse_args(["--date", "2025-03-01"])
        with requests.Session() as session:
            client = activitywatch.ReadClient(session)
            report = build_report(args, client, NOW)
            self.assertEqual(render_json(report), render_json(build_report(args, client, NOW)))
        encoded = render_json(report)
        for literal in [
            PRIVATE_TITLE,
            PRIVATE_HOST,
            "TEST_SECRET_VALUE",
            "customer.example.org",
            "/private/invoice",
            "PRIVATE client workspace",
            *BUCKETS,
        ]:
            self.assertNotIn(literal, encoded)
        self.assertEqual(report["schema_version"], "1.1")
        self.assertEqual(report["devices"][0]["websites"], {OTHER_SITE: 10})
        for block in report["devices"][0]["blocks"]:
            self.assertNotIn("websites", block)
            self.assertNotIn("browser_gap_seconds", block)
        self.assertEqual(
            report["devices"][0]["applications"], {"Firefox": 10, "Other application": 20}
        )
        self.assertTrue(report["interval"]["has_unelapsed_time"])
        self.assertEqual(report["interval"]["observed_through"], NOW.isoformat())

    def test_block_websites_use_the_same_denylist_policy_as_daily_totals(self):
        default = self.invoke("--date", "2025-03-01", "--details", "--block-websites")
        path = Path(self.config_dir) / "settings.toml"
        path.write_text('blocked_domains = []\nblocked_applications = ["firefox-bin"]\n')
        enabled = self.invoke("--date", "2025-03-01", "--config", str(path), "--block-websites")
        for (status, report), domain in ((default, OTHER_SITE), (enabled, "example.org")):
            self.assertEqual(status, 0)
            device = report["devices"][0]
            block = device["blocks"][0]
            self.assertEqual(block["websites"], {domain: 10})
            self.assertEqual(block["websites"], device["websites"])
            self.assertEqual(block["browser_gap_seconds"], 0)
            encoded = render_json(report)
            for literal in [
                PRIVATE_TITLE,
                PRIVATE_HOST,
                "TEST_SECRET_VALUE",
                "customer.example.org",
                "/private/invoice",
            ]:
                self.assertNotIn(literal, encoded)
        self.assertEqual(enabled[1]["devices"][0]["applications"], {"Other application": 30})
        self.assertEqual([call[0] for call in self.server.calls], ["GET", "GET", "POST"] * 2)

    def test_block_websites_requires_json_activity_mode(self):
        for args in (["--today", "--block-websites"], ["--health", "--json", "--block-websites"]):
            with self.subTest(args=args), contextlib.redirect_stderr(io.StringIO()):
                with self.assertRaises(SystemExit) as error:
                    main(args)
                self.assertEqual(error.exception.code, 2)
        self.assertEqual(self.server.calls, [])

    def test_legacy_approval_is_grouped_with_migration_warning(self):
        path = Path(self.config_dir) / "settings.toml"
        path.write_text('approved_domains = ["customer.example.org"]\n')
        status, report = self.invoke(
            "--date", "2025-03-01", "--config", str(path), "--block-websites"
        )
        self.assertEqual(status, 0)
        self.assertEqual(report["devices"][0]["websites"], {OTHER_SITE: 10})
        self.assertIn("legacy_approved_domains_ignored", {w["code"] for w in report["warnings"]})
        self.assertNotIn("customer.example.org", render_json(report))

    def test_rejects_invalid_disclosure_config_without_leaking_values(self):
        path = Path(self.config_dir) / "settings.toml"
        for settings in (
            'approved_domains = ["example.org"]\nblocked_domains = []',
            'blocked_domains = ["https://example.org/private"]',
            'blocked_domains = "example.org"',
            "blocked_applications = [true]",
            'blocked_applications = ["SECRET_TOKEN_VALUE"]',
        ):
            with self.subTest(settings=settings):
                path.write_text(settings)
                status, report = self.invoke("--date", "2025-03-01", "--config", str(path))
                self.assertEqual(status, 2)
                self.assertEqual(report["error"]["code"], "invalid_input")
                self.assertNotIn("SECRET_TOKEN_VALUE", render_json(report))
                self.assertEqual(self.server.calls, [])

    def test_future_date_and_configuration(self):
        path = Path(self.config_dir) / "settings.toml"
        path.write_text('timezone = "Asia/Tokyo"\n')
        args = parser().parse_args(["--date", "2025-03-05", "--config", str(path)])
        with requests.Session() as session:
            report = build_report(args, activitywatch.ReadClient(session), NOW)
        self.assertEqual(report["timezone"], "Asia/Tokyo")
        self.assertIsNone(report["interval"]["observed_through"])
        self.assertIsNone(report["devices"][0]["durations"]["confirmed_active_foreground_seconds"])
        self.assertEqual([call[0] for call in self.server.calls], ["GET", "GET"])

    def test_offline_error(self):
        with socket.socket() as reserved:
            reserved.bind(("127.0.0.1", 0))
            endpoint = f"http://127.0.0.1:{reserved.getsockname()[1]}"
            with patch.object(activitywatch, "ENDPOINT", endpoint):
                status, result = self.invoke("--health")
        self.assertEqual(status, 1)
        self.assertEqual(result["status"], "error")
        self.assertEqual(result["error"]["code"], "server_unavailable")

    def test_bad_query_redirect_and_payload(self):
        for status, body, code in [
            (500, {"message": PRIVATE_TITLE}, "api_error"),
            (302, {}, "api_error"),
            (200, b"{", "invalid_response"),
            (200, [[]], "invalid_response"),
        ]:
            with self.subTest(status=status, code=code):
                self.server.calls.clear()
                self.server.overrides["/api/0/query/?cache=false"] = (status, body)
                exit_status, result = self.invoke("--date", "2025-03-01")
                self.assertEqual(exit_status, 1)
                self.assertEqual(result["error"]["code"], code)
                self.assertNotIn(PRIVATE_TITLE, render_json(result))
                self.assertEqual(len(self.server.calls), 3)
