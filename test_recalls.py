# SPDX-License-Identifier: GPL-3.0-only

import json
import os
import smtplib
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from datetime import date
from email.message import EmailMessage
from io import StringIO
from pathlib import Path
from urllib.parse import parse_qs, urlparse
from unittest.mock import patch

import recalls
import send_email


class FixedDate(date):
    @classmethod
    def today(cls):
        return cls(2026, 1, 2)


class RecallNoticeTests(unittest.TestCase):
    def test_fetch_recent_notices_filters_and_follows_pagination(self):
        pages = [
            {
                "results": [
                    {
                        "type": "Notice",
                        "document_number": "2026-00001",
                        "publication_date": "2026-01-02",
                        "title": "Vehicle recall notice",
                        "html_url": "https://www.federalregister.gov/documents/1",
                    },
                    {
                        "type": "Proposed Rule",
                        "document_number": "2026-00002",
                        "publication_date": "2026-01-02",
                        "title": "Vehicle recall reporting",
                        "html_url": "https://www.federalregister.gov/documents/2",
                    },
                    {
                        "type": "Notice",
                        "document_number": "2026-00003",
                        "publication_date": "2026-01-02",
                        "title": "Kitchen appliance recall",
                        "html_url": "https://www.federalregister.gov/documents/3",
                    },
                ],
                "next_page_url": "https://www.federalregister.gov/api/v1/documents.json?page=2",
            },
            {
                "results": [
                    {
                        "type": "Notice",
                        "document_number": "2026-00004",
                        "publication_date": "2026-01-01",
                        "title": "Truck recall notice",
                        "html_url": "https://www.federalregister.gov/documents/4",
                    }
                ]
            },
        ]
        with patch("recalls.fetch_page", side_effect=pages) as fetch_page:
            notices = recalls.fetch_recent_notices(date(2026, 1, 2))

        self.assertEqual([notice["id"] for notice in notices], ["2026-00001", "2026-00004"])
        self.assertEqual(len(fetch_page.call_args_list), 2)
        query = parse_qs(urlparse(fetch_page.call_args_list[0].args[0]).query)
        self.assertEqual(
            query["conditions[agencies][]"],
            ["national-highway-traffic-safety-administration"],
        )
        self.assertEqual(query["conditions[publication_date][gte]"], ["2026-01-01"])
        self.assertEqual(query["conditions[publication_date][lte]"], ["2026-01-02"])

    def test_fetch_recent_notices_rejects_external_pagination_url(self):
        with patch(
            "recalls.fetch_page",
            return_value={
                "results": [],
                "next_page_url": "https://example.com/unsafe-page",
            },
        ):
            with self.assertRaisesRegex(ValueError, "pagination URL"):
                recalls.fetch_recent_notices(date(2026, 1, 2))

    def test_smtp_sender_prompts_for_password_without_sending_in_test(self):
        with patch.dict(
            os.environ,
            {
                "RECALL_SMTP_HOST": "smtp.example.com",
                "RECALL_SMTP_USERNAME": "fleet@example.com",
                "RECALL_EMAIL_FROM": "fleet@example.com",
                "RECALL_EMAIL_TO": "manager@example.com",
                "RECALL_SMTP_PASSWORD": "",
            },
            clear=True,
        ), patch("send_email.load_defaults"), patch(
            "send_email.getpass.getpass", return_value="test-password"
        ), patch("send_email.send_email") as send:
            self.assertEqual(send_email.main(), 0)
            self.assertEqual(os.environ["RECALL_SMTP_PASSWORD"], "test-password")

        message, recipients = send.call_args.args
        self.assertEqual(message["Subject"], "SMTP test from the recall mailer")
        self.assertEqual(recipients, ["manager@example.com"])

    def test_incomplete_smtp_prints_digest_without_updating_cache(self):
        output = StringIO()
        with patch.dict(os.environ, {}, clear=True):
            with patch("recalls.read_cache", return_value=[]), patch(
                "recalls.fetch_recent_notices", return_value=[]
            ), patch(
                "recalls.fetch_recall_entries", return_value=[]
            ), patch(
                "recalls.fetch_service_bulletin_entries", return_value=[]
            ), patch("recalls.write_cache") as write_cache, redirect_stdout(output):
                recalls.run()

        self.assertIn("displaying the digest locally", output.getvalue())
        self.assertIn("No new matching automotive recall notices", output.getvalue())
        write_cache.assert_not_called()

    def test_main_overwrites_log_and_records_fatal_errors(self):
        with tempfile.TemporaryDirectory() as directory:
            log_path = Path(directory) / "output.log"
            log_path.write_text("stale log entry\n", encoding="utf-8")
            try:
                with patch("recalls.ROOT", Path(directory)), patch(
                    "recalls.load_defaults"
                ), patch("recalls.run", side_effect=RuntimeError("test failure")), patch(
                    "sys.argv", ["recalls.py"]
                ), redirect_stderr(StringIO()):
                    self.assertEqual(recalls.main(), 1)

                log_content = log_path.read_text(encoding="utf-8")
                self.assertNotIn("stale log entry", log_content)
                self.assertIn("Starting recall digest script", log_content)
                self.assertIn("Recall digest failed", log_content)
                self.assertIn("RuntimeError: test failure", log_content)
            finally:
                for handler in recalls.LOGGER.handlers[:]:
                    recalls.LOGGER.removeHandler(handler)
                    handler.close()

    def test_defaults_load_and_environment_values_take_precedence(self):
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", delete=False) as defaults_file:
            defaults_file.write("RECALL_EMAIL_TO=default@example.com\n")
            defaults_file.write("RECALL_EMAIL_FROM=default@example.com\n")
            path = Path(defaults_file.name)

        try:
            with patch.dict(os.environ, {"RECALL_EMAIL_TO": "override@example.com"}, clear=False):
                os.environ.pop("RECALL_EMAIL_FROM", None)
                recalls.load_defaults(path)
                self.assertEqual(os.environ["RECALL_EMAIL_TO"], "override@example.com")
                self.assertEqual(os.environ["RECALL_EMAIL_FROM"], "default@example.com")
        finally:
            path.unlink()

    def test_digest_lists_each_recall_title_and_link_on_one_line(self):
        notice = {
            "id": "2026-12345",
            "date": "2026-12-03",
            "title": "Example vehicle recall",
            "url": "https://www.federalregister.gov/documents/example",
        }
        with patch.dict(
            os.environ,
            {"RECALL_EMAIL_FROM": "fleet@example.com", "RECALL_EMAIL_TO": "manager@example.com"},
        ):
            message, recipients = recalls.create_message([notice], date(2026, 12, 3), date(2026, 12, 2))

        self.assertEqual(recipients, ["manager@example.com"])
        plain_part = message.get_body(preferencelist=("plain",))
        self.assertIn("- Example vehicle recall (2026-12-03): https://www.federalregister.gov/documents/example", plain_part.get_content())
        html_part = message.get_body(preferencelist=("html",))
        self.assertIsNotNone(html_part)
        self.assertIn("Daily Fleet Safety &amp; Service Report", html_part.get_content())
        self.assertIn("New recalls", html_part.get_content())
        self.assertIn("Example vehicle recall", html_part.get_content())
        self.assertIn("href=\"https://www.federalregister.gov/documents/example\"", html_part.get_content())
        self.assertIn("View specific recall source", html_part.get_content())
        self.assertIn("General sources:", html_part.get_content())
        self.assertIn("style=\"padding:12px 20px;border-top:1px solid #e1e5ea;font-size:11px", html_part.get_content())

    def test_digest_omits_sources_that_returned_forbidden(self):
        blocked_urls = (
            "https://www.nhtsa.gov/recalls",
            "https://www.nhtsa.gov/vehicle",
        )
        self.assertFalse(any(url in recalls.RECALL_URLS for url in blocked_urls))
        self.assertFalse(any(url in recalls.SERVICE_BULLETIN_URLS for url in blocked_urls))

        message, _ = recalls.create_message([], date(2026, 12, 3), date(2026, 12, 2))
        plain_part = message.get_body(preferencelist=("plain",))
        html_part = message.get_body(preferencelist=("html",))
        for url in blocked_urls:
            self.assertNotIn(url, plain_part.get_content())
            self.assertNotIn(url, html_part.get_content())

    def test_empty_federal_register_response_is_valid(self):
        class Response:
            status = 200

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def read(self):
                return json.dumps({"count": 0}).encode("utf-8")

        with patch("recalls.urlopen", return_value=Response()):
            self.assertEqual(
                recalls.fetch_page("https://www.federalregister.gov/api/v1/documents.json"),
                {"count": 0, "results": []},
            )

    def test_cache_round_trip(self):
        entries = [
            {
                "id": "2026-00001",
                "date": "2026-01-02",
                "title": "Vehicle recall",
                "url": "https://www.federalregister.gov/documents/1",
            }
        ]
        with tempfile.TemporaryDirectory() as directory:
            cache_path = Path(directory) / "recalls.txt"
            recalls.write_cache(entries, cache_path)

            self.assertEqual(recalls.read_cache(cache_path), entries)

    def test_run_emails_only_new_notices_then_updates_cache(self):
        cached_notice = {
            "id": "already-sent",
            "date": "2026-01-01",
            "title": "Previously emailed vehicle recall",
            "url": "https://www.federalregister.gov/documents/old",
        }
        new_notice = {
            "id": "new-notice",
            "date": "2026-01-02",
            "title": "New truck recall",
            "url": "https://www.federalregister.gov/documents/new",
        }
        environment = {
            "RECALL_SMTP_HOST": "smtp.example.com",
            "RECALL_SMTP_USERNAME": "fleet@example.com",
            "RECALL_SMTP_PASSWORD": "test-password",
            "RECALL_EMAIL_FROM": "fleet@example.com",
            "RECALL_EMAIL_TO": "manager@example.com",
        }
        with patch.dict(os.environ, environment, clear=True), patch(
            "recalls.date", FixedDate
        ), patch("recalls.read_cache", return_value=[cached_notice]), patch(
            "recalls.fetch_recent_notices", return_value=[cached_notice, new_notice]
        ), patch(
            "recalls.fetch_recall_entries", return_value=[]
        ), patch(
            "recalls.fetch_service_bulletin_entries", return_value=[]
        ), patch("recalls.send_email") as send, patch(
            "recalls.write_cache"
        ) as write_cache, redirect_stdout(StringIO()):
            recalls.run()

        message, recipients = send.call_args.args
        self.assertEqual(recipients, ["manager@example.com"])
        plain_part = message.get_body(preferencelist=("plain",))
        self.assertIn("New truck recall", plain_part.get_content())
        self.assertNotIn("Previously emailed vehicle recall", plain_part.get_content())
        cached_after_send = write_cache.call_args.args[0]
        self.assertEqual([entry["id"] for entry in cached_after_send], ["already-sent", "new-notice"])

    def test_run_does_not_update_cache_when_email_fails(self):
        new_notice = {
            "id": "new-notice",
            "date": "2026-01-02",
            "title": "New truck recall",
            "url": "https://www.federalregister.gov/documents/new",
        }
        environment = {
            "RECALL_SMTP_HOST": "smtp.example.com",
            "RECALL_SMTP_USERNAME": "fleet@example.com",
            "RECALL_SMTP_PASSWORD": "test-password",
            "RECALL_EMAIL_FROM": "fleet@example.com",
            "RECALL_EMAIL_TO": "manager@example.com",
        }
        with patch.dict(os.environ, environment, clear=True), patch(
            "recalls.date", FixedDate
        ), patch("recalls.read_cache", return_value=[]), patch(
            "recalls.fetch_recent_notices", return_value=[new_notice]
        ), patch(
            "recalls.fetch_recall_entries", return_value=[]
        ), patch(
            "recalls.fetch_service_bulletin_entries", return_value=[]
        ), patch(
            "recalls.send_email", side_effect=smtplib.SMTPException("delivery failed")
        ), patch("recalls.write_cache") as write_cache:
            with self.assertRaisesRegex(smtplib.SMTPException, "delivery failed"):
                recalls.run()

        write_cache.assert_not_called()

    def test_send_email_uses_starttls_and_authentication(self):
        message = EmailMessage()
        message["Subject"] = "Test"
        with patch.dict(
            os.environ,
            {
                "RECALL_SMTP_HOST": "smtp.example.com",
                "RECALL_SMTP_PORT": "587",
                "RECALL_SMTP_USERNAME": "fleet@example.com",
                "RECALL_SMTP_PASSWORD": "test-password",
            },
            clear=True,
        ), patch("recalls.smtplib.SMTP") as smtp:
            server = smtp.return_value.__enter__.return_value
            recalls.send_email(message, ["manager@example.com"])

        smtp.assert_called_once_with("smtp.example.com", 587, timeout=30)
        server.starttls.assert_called_once_with()
        server.login.assert_called_once_with("fleet@example.com", "test-password")
        server.send_message.assert_called_once_with(message, to_addrs=["manager@example.com"])

    def test_send_email_uses_ssl_on_port_465(self):
        message = EmailMessage()
        message["Subject"] = "Test"
        with patch.dict(
            os.environ,
            {
                "RECALL_SMTP_HOST": "smtp.example.com",
                "RECALL_SMTP_PORT": "465",
            },
            clear=True,
        ), patch("recalls.smtplib.SMTP_SSL") as smtp_ssl:
            server = smtp_ssl.return_value.__enter__.return_value
            recalls.send_email(message, ["manager@example.com"])

        smtp_ssl.assert_called_once_with("smtp.example.com", 465, timeout=30)
        server.starttls.assert_not_called()
        server.send_message.assert_called_once_with(message, to_addrs=["manager@example.com"])

    def test_only_automotive_recall_notices_match(self):
        self.assertTrue(
            recalls.is_automotive_recall_notice(
                {
                    "type": "Notice",
                    "title": "Vehicle recall notice",
                    "abstract": "A safety issue was identified.",
                }
            )
        )
        self.assertFalse(
            recalls.is_automotive_recall_notice(
                {
                    "type": "Proposed Rule",
                    "title": "Vehicle recall reporting",
                    "abstract": "A proposed change.",
                }
            )
        )
        self.assertFalse(
            recalls.is_automotive_recall_notice(
                {
                    "type": "Notice",
                    "title": "Consumer product recall",
                    "abstract": "A household item is affected.",
                }
            )
        )

    def test_parse_recall_and_service_bulletin_links(self):
        html = """
        <html><body>
          <a href="/recalls/123">Vehicle Recall Campaign 123</a>
          <a href="/bulletins/456">Technical Service Bulletin 456</a>
          <a href="/about">About the manufacturer</a>
        </body></html>
        """

        recall_entries = recalls.parse_source_entries(
            html,
            "https://example.com/recalls",
            date(2026, 12, 3),
            "recall",
        )
        bulletin_entries = recalls.parse_source_entries(
            html,
            "https://example.com/recalls",
            date(2026, 12, 3),
            "service bulletin",
        )

        self.assertEqual(len(recall_entries), 1)
        self.assertEqual(recall_entries[0]["title"], "[Recall] Vehicle Recall Campaign 123")
        self.assertEqual(recall_entries[0]["url"], "https://example.com/recalls/123")
        self.assertEqual(len(bulletin_entries), 1)
        self.assertIn("Technical Service Bulletin", bulletin_entries[0]["title"])

    def test_recall_and_bulletin_sources_use_only_generic_nhtsa_urls(self):
        with patch.dict(
            os.environ,
            {
                "RECALL_MANUFACTURER_URLS": "https://blocked.example.com/recalls",
                "RECALL_SERVICE_BULLETIN_URLS": "https://manufacturer.example.com/tsbs",
            },
            clear=True,
        ), patch("recalls.fetch_html", return_value="") as fetch_html:
            self.assertEqual(
                recalls.fetch_recall_entries(date(2026, 12, 3)),
                [],
            )
            self.assertEqual(
                recalls.fetch_service_bulletin_entries(date(2026, 12, 3)),
                [],
            )

        self.assertEqual(
            [call.args[0] for call in fetch_html.call_args_list],
            list(recalls.RECALL_URLS + recalls.SERVICE_BULLETIN_URLS),
        )

    def test_cache_keeps_only_last_seven_days_and_deduplicates(self):
        entries = [
            {"id": "old", "date": "2026-11-26", "title": "Old", "url": "https://example.com/old"},
            {"id": "recent", "date": "2026-11-27", "title": "Recent", "url": "https://example.com/recent"},
            {"id": "recent", "date": "2026-11-27", "title": "Recent duplicate", "url": "https://example.com/recent"},
            {"id": "future", "date": "2026-12-04", "title": "Future", "url": "https://example.com/future"},
        ]

        retained = recalls.keep_last_week(entries, date(2026, 12, 3))

        self.assertEqual([entry["id"] for entry in retained], ["recent"])
        self.assertEqual(retained[0]["title"], "Recent duplicate")


if __name__ == "__main__":
    unittest.main()
