from contextlib import redirect_stdout
from datetime import date
from io import StringIO
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from contextlib import redirect_stdout
from io import StringIO

import recalls


class RecallNoticeTests(unittest.TestCase):
    def test_incomplete_smtp_prints_digest_without_updating_cache(self):
        output = StringIO()
        with patch.dict(os.environ, {}, clear=True):
            with patch("recalls.read_cache", return_value=[]), patch(
                "recalls.fetch_recent_notices", return_value=[]
            ), patch("recalls.write_cache") as write_cache, redirect_stdout(output):
                recalls.run()

        self.assertIn("displaying the digest locally", output.getvalue())
        self.assertIn("No new matching automotive recall notices", output.getvalue())
        write_cache.assert_not_called()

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
        self.assertIn("- Example vehicle recall (2026-12-03): https://www.federalregister.gov/documents/example", message.get_content())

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
