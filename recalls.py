# SPDX-License-Identifier: GPL-3.0-only

import argparse
import calendar
import html as html_lib
import json
import logging
import os
import re
import smtplib
import sys
import tempfile
from datetime import date, timedelta
from email.message import EmailMessage
from html.parser import HTMLParser
from pathlib import Path
from urllib.error import URLError
from urllib.parse import urlencode, urljoin, urlparse
from urllib.request import Request, urlopen


ROOT = Path(__file__).resolve().parent
DEFAULTS_PATH = ROOT / "defaults.txt"
CACHE_PATH = ROOT / "_cache" / "recalls.txt"
API_URL = "https://www.federalregister.gov/api/v1/documents.json"
API_HOST = "www.federalregister.gov"
USER_AGENT = "FleetRecallDigest/1.0"
LOGGER = logging.getLogger(__name__)
AUTOMOTIVE_TERMS = re.compile(
    r"\b(vehicle|vehicles|motor vehicle|automobile|automotive|car|cars|truck|trucks|tire|tires)\b",
    re.IGNORECASE,
)
RECALL_URLS = ()
SERVICE_BULLETIN_URLS = (
    "https://static.nhtsa.gov/odi/tsbs/",
)


def load_defaults(path=DEFAULTS_PATH):
    LOGGER.info("Loading defaults from %s", path)
    try:
        with path.open("r", encoding="utf-8") as defaults_file:
            lines = defaults_file.readlines()
    except FileNotFoundError:
        LOGGER.info("Defaults file not found; continuing with environment settings")
        return

    loaded_count = 0
    for line_number, line in enumerate(lines, start=1):
        value = line.strip()
        if not value or value.startswith("#"):
            continue
        if "=" not in value:
            raise ValueError("%s:%d: expected NAME=value" % (path, line_number))

        name, default = value.split("=", 1)
        name = name.strip()
        if not re.fullmatch(r"RECALL_[A-Z0-9_]+", name):
            raise ValueError("%s:%d: invalid recall setting name" % (path, line_number))
        os.environ.setdefault(name, default.strip())
        loaded_count += 1
    LOGGER.info("Loaded %d default setting(s)", loaded_count)


def is_automotive_recall_notice(document):
    if document.get("type") != "Notice":
        return False

    text = " ".join(
        str(document.get(field, ""))
        for field in ("title", "abstract")
    )
    return "recall" in text.lower() and AUTOMOTIVE_TERMS.search(text) is not None


def fetch_page(url):
    LOGGER.info("Fetching Federal Register API page")
    request = Request(url, headers={"User-Agent": USER_AGENT})
    with urlopen(request, timeout=30) as response:
        if response.status != 200:
            raise RuntimeError("Federal Register API returned HTTP %s" % response.status)
        payload = json.loads(response.read().decode("utf-8"))
    if isinstance(payload, dict) and payload.get("count") == 0 and "results" not in payload:
        payload["results"] = []
    if not isinstance(payload, dict) or not isinstance(payload.get("results"), list):
        raise ValueError("Federal Register API returned an unexpected response")
    LOGGER.info("Received %d Federal Register result(s)", len(payload["results"]))
    return payload


def fetch_recent_notices(today):
    start_date = today - timedelta(days=1)
    query = urlencode(
        [
            ("conditions[agencies][]", "national-highway-traffic-safety-administration"),
            ("conditions[term]", "recall"),
            ("conditions[publication_date][gte]", start_date.isoformat()),
            ("conditions[publication_date][lte]", today.isoformat()),
            ("per_page", "1000"),
            ("order", "newest"),
        ]
    )
    url = API_URL + "?" + query
    notices = []

    while url:
        parsed_url = urlparse(url)
        if parsed_url.scheme != "https" or parsed_url.hostname != API_HOST:
            raise ValueError("Federal Register API returned an unexpected pagination URL")

        payload = fetch_page(url)
        for document in payload["results"]:
            if is_automotive_recall_notice(document):
                notice_id = document.get("document_number")
                title = document.get("title")
                link = document.get("html_url")
                published = document.get("publication_date")
                if all(isinstance(value, str) and value for value in (notice_id, title, link, published)):
                    notices.append(
                        {
                            "id": notice_id,
                            "date": published,
                            "title": title,
                            "url": link,
                        }
                    )

        next_url = payload.get("next_page_url")
        if next_url:
            next_parsed = urlparse(next_url)
            if next_parsed.scheme != "https" or next_parsed.hostname != API_HOST:
                raise ValueError("Federal Register API returned an unexpected pagination URL")
            url = next_url
        else:
            url = ""

    LOGGER.info("Collected %d Federal Register recall notice(s)", len(notices))
    return notices


class _SourceLinkParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.links = []
        self._href = None
        self._text = []

    def handle_starttag(self, tag, attrs):
        if tag.lower() == "a":
            attributes = dict(attrs)
            self._href = attributes.get("href")
            self._text = []

    def handle_data(self, data):
        if self._href is not None:
            self._text.append(data)

    def handle_endtag(self, tag):
        if tag.lower() == "a" and self._href is not None:
            title = re.sub(r"\s+", " ", " ".join(self._text)).strip()
            self.links.append((title, self._href))
            self._href = None
            self._text = []


def _extract_entry_date(text, today):
    iso_match = re.search(r"\b(20\d{2}-\d{2}-\d{2})\b", text)
    if iso_match:
        try:
            return date.fromisoformat(iso_match.group(1)).isoformat()
        except ValueError:
            pass

    month_match = re.search(
        r"\b(January|February|March|April|May|June|July|August|September|October|November|December)"
        r"\s+(\d{1,2}),?\s+(20\d{2})\b",
        text,
        re.IGNORECASE,
    )
    if month_match:
        try:
            return date(
                int(month_match.group(3)),
                list(calendar.month_name).index(month_match.group(1).title()),
                int(month_match.group(2)),
            ).isoformat()
        except (ValueError, AttributeError):
            pass
    return today.isoformat()


def fetch_html(url):
    LOGGER.info("Fetching source page %s", url)
    request = Request(url, headers={"User-Agent": USER_AGENT})
    with urlopen(request, timeout=30) as response:
        if response.status != 200:
            raise RuntimeError("Source returned HTTP %s: %s" % (response.status, url))
        return response.read().decode("utf-8", errors="replace")


def parse_source_entries(html, source_url, today, entry_type):
    parser = _SourceLinkParser()
    parser.feed(html)
    entries = []
    seen = set()

    for title, href in parser.links:
        normalized_title = re.sub(r"\s+", " ", title).strip()
        searchable = normalized_title.lower()
        if entry_type == "service bulletin":
            matches = any(
                term in searchable
                for term in ("service bulletin", "technical service bulletin", "tsb", "field action")
            )
        else:
            matches = "recall" in searchable or "campaign" in searchable
        if not matches or not href:
            continue

        link = urljoin(source_url, href)
        if urlparse(link).scheme not in ("http", "https"):
            continue
        entry_id = "source:%s:%s" % (entry_type, link)
        if entry_id in seen:
            continue
        seen.add(entry_id)
        entries.append(
            {
                "id": entry_id,
                "date": _extract_entry_date(normalized_title, today),
                "title": "[%s] %s" % (entry_type.title(), normalized_title),
                "url": link,
            }
        )
    return entries


def fetch_recall_entries(today):
    entries = []
    for url in RECALL_URLS:
        try:
            source_entries = parse_source_entries(fetch_html(url), url, today, "recall")
            entries.extend(source_entries)
            LOGGER.info("Collected %d recall entry/entries from %s", len(source_entries), url)
        except (OSError, URLError, RuntimeError) as error:
            LOGGER.warning("Skipping recall source %s: %s", url, error)
            print("Skipping recall source %s: %s" % (url, error), file=sys.stderr)
    return entries


def fetch_service_bulletin_entries(today):
    entries = []
    for url in SERVICE_BULLETIN_URLS:
        try:
            source_entries = parse_source_entries(fetch_html(url), url, today, "service bulletin")
            entries.extend(source_entries)
            LOGGER.info(
                "Collected %d service-bulletin entry/entries from %s",
                len(source_entries),
                url,
            )
        except (OSError, URLError, RuntimeError) as error:
            LOGGER.warning("Skipping service-bulletin source %s: %s", url, error)
            print("Skipping service-bulletin source %s: %s" % (url, error), file=sys.stderr)
    return entries


def read_cache(path=CACHE_PATH):
    LOGGER.info("Reading recall cache from %s", path)
    try:
        with path.open("r", encoding="utf-8") as cache_file:
            cached = json.load(cache_file)
    except FileNotFoundError:
        LOGGER.info("Recall cache does not exist yet")
        return []

    if not isinstance(cached, list):
        raise ValueError("Recall cache must contain a JSON list")
    for item in cached:
        if not isinstance(item, dict) or not all(
            isinstance(item.get(key), str) for key in ("id", "date", "title", "url")
        ):
            raise ValueError("Recall cache contains an invalid entry")
    LOGGER.info("Loaded %d cached recall entry/entries", len(cached))
    return cached


def keep_last_week(entries, today):
    cutoff = today - timedelta(days=6)
    retained = {}
    for entry in entries:
        try:
            published = date.fromisoformat(entry["date"])
        except (KeyError, TypeError, ValueError):
            continue
        if cutoff <= published <= today:
            retained[entry["id"]] = entry
    return sorted(retained.values(), key=lambda item: (item["date"], item["id"]))


def write_cache(entries, path=CACHE_PATH):
    LOGGER.info("Writing %d recall entry/entries to cache %s", len(entries), path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary_path = None
    try:
        with tempfile.NamedTemporaryFile(
            "w",
            encoding="utf-8",
            dir=str(path.parent),
            delete=False,
            newline="\n",
        ) as temporary_file:
            json.dump(entries, temporary_file, ensure_ascii=False, indent=2)
            temporary_file.write("\n")
            temporary_path = temporary_file.name
        os.replace(temporary_path, path)
        LOGGER.info("Recall cache updated")
    finally:
        if temporary_path and os.path.exists(temporary_path):
            os.unlink(temporary_path)


def create_message(new_notices, today, start_date):
    message = EmailMessage()
    message["Subject"] = "Daily Fleet Safety & Service Report - %s" % today.isoformat()
    sender = os.environ.get("RECALL_EMAIL_FROM")
    if sender:
        message["From"] = sender
    recipients = [
        address.strip()
        for address in os.environ.get("RECALL_EMAIL_TO", "").split(",")
        if address.strip()
    ]
    if recipients:
        message["To"] = ", ".join(recipients)

    recall_entries = [
        notice for notice in new_notices
        if "[service bulletin]" not in notice["title"].lower()
    ]
    bulletin_entries = [
        notice for notice in new_notices
        if "[service bulletin]" in notice["title"].lower()
    ]

    lines = [
        "Daily Fleet Safety & Service Report",
        "%s - Automated daily digest" % (
            today.strftime("%A, %B") + " " + str(today.day)
        ),
        "Publication dates checked: %s through %s" % (start_date.isoformat(), today.isoformat()),
        "",
    ]
    if new_notices:
        lines.append("%d new item(s):" % len(new_notices))
        lines.append("")
        for notice in new_notices:
            lines.append("- %s (%s): %s" % (notice["title"], notice["date"], notice["url"]))
    else:
        lines.append("No new matching automotive recall notices were published in this window.")
    lines.extend(
        [
            "",
            "General sources:",
            "- U.S. Federal Register/NHTSA notices: https://www.federalregister.gov/",
            "- NHTSA ODI service-bulletin archive: https://static.nhtsa.gov/odi/tsbs/",
        ]
    )
    message.set_content("\n".join(lines))

    html_cards = []
    for notice in recall_entries:
        title = re.sub(r"^\[Recall\]\s*", "", notice["title"], flags=re.IGNORECASE)
        html_cards.append(
            """
            <tr><td style="border:1px solid #dfe3e8;border-radius:8px;padding:18px 16px 16px;">
              <div style="margin-bottom:10px;">
                <span style="background:#fff0ef;color:#d94a3a;border-radius:14px;padding:5px 10px;font-size:13px;">Safety recall</span>
              </div>
              <div style="font-size:16px;font-weight:700;color:#20262d;">
                <a href="%s" style="color:#20262d;text-decoration:none;">%s</a>
              </div>
              <div style="margin-top:12px;font-size:14px;line-height:1.5;color:#3c4650;">
                Review the current recall and affected vehicle information.
              </div>
              <div style="margin-top:12px;font-size:12px;color:#66727d;">Publication date: %s</div>
              <div style="margin-top:6px;font-size:12px;"><a href="%s" style="color:#1a73a8;">View specific recall source</a></div>
            </td></tr>
            """
            % (
                html_lib.escape(notice["url"], quote=True),
                html_lib.escape(title),
                html_lib.escape(notice["date"]),
                html_lib.escape(notice["url"], quote=True),
            )
        )

    for notice in bulletin_entries:
        title = re.sub(r"^\[Service Bulletin\]\s*", "", notice["title"], flags=re.IGNORECASE)
        html_cards.append(
            """
            <tr><td style="border:1px solid #dfe3e8;border-radius:8px;padding:18px 16px 16px;">
              <div style="margin-bottom:10px;">
                <span style="background:#fff0ef;color:#d94a3a;border-radius:14px;padding:5px 10px;font-size:13px;">Service bulletin</span>
              </div>
              <div style="font-size:16px;font-weight:700;color:#20262d;">
                <a href="%s" style="color:#20262d;text-decoration:none;">%s</a>
              </div>
              <div style="margin-top:12px;font-size:14px;line-height:1.5;color:#3c4650;">
                Updated diagnostic and repair procedure for an identified vehicle issue.
              </div>
              <div style="margin-top:12px;font-size:12px;color:#66727d;">Publication date: %s</div>
              <div style="margin-top:6px;font-size:12px;"><a href="%s" style="color:#1a73a8;">View specific bulletin source</a></div>
            </td></tr>
            """
            % (
                html_lib.escape(notice["url"], quote=True),
                html_lib.escape(title),
                html_lib.escape(notice["date"]),
                html_lib.escape(notice["url"], quote=True),
            )
        )

    if not html_cards:
        html_cards.append(
            """
            <tr><td style="border:1px solid #dfe3e8;border-radius:8px;padding:18px 16px;">
              <div style="font-size:14px;color:#66727d;">No new matching recalls or service bulletins were published in this window.</div>
            </td></tr>
            """
        )

    generic_source_urls = [
        "https://www.federalregister.gov/",
    ]
    generic_source_urls.extend(RECALL_URLS)
    generic_source_urls.extend(SERVICE_BULLETIN_URLS)
    footer_links = []
    seen_footer_urls = set()
    for source_url in generic_source_urls:
        if source_url in seen_footer_urls:
            continue
        seen_footer_urls.add(source_url)
        parsed_source = urlparse(source_url)
        label = parsed_source.netloc or source_url
        footer_links.append(
            '<a href="%s" style="color:#66727d;text-decoration:underline;">%s</a>'
            % (html_lib.escape(source_url, quote=True), html_lib.escape(label))
        )
    footer_html = " &nbsp;&middot;&nbsp; ".join(footer_links)

    html = """\
<!doctype html>
<html>
  <body style="margin:0;padding:24px;background:#f2f4f7;font-family:Arial,'Segoe UI',sans-serif;color:#20262d;">
    <table role="presentation" width="100%%" cellspacing="0" cellpadding="0" style="max-width:680px;margin:0 auto;background:#ffffff;border:1px solid #e1e5ea;border-radius:8px;">
      <tr><td style="padding:18px 20px 14px;border-bottom:1px solid #e1e5ea;">
        <table role="presentation" width="100%%" cellspacing="0" cellpadding="0">
          <tr>
            <td>
              <div style="font-size:20px;font-weight:700;">Daily Fleet Safety &amp; Service Report</div>
              <div style="margin-top:6px;font-size:13px;color:#66727d;">%s &middot; Automated daily digest</div>
            </td>
            <td align="right" valign="top"><span style="display:inline-block;background:#edf4ff;color:#1a73a8;border-radius:14px;padding:6px 12px;font-size:12px;">Daily digest</span></td>
          </tr>
        </table>
      </td></tr>
      <tr><td style="padding:16px 20px 18px;">
        <table role="presentation" width="100%%" cellspacing="10" cellpadding="0" style="table-layout:fixed;">
          <tr>
            <td width="33%%" style="background:#fafbfc;border:1px solid #edf0f3;border-radius:8px;padding:18px 12px;">
              <div style="font-size:24px;font-weight:700;color:#d94a3a;">%d</div><div style="margin-top:16px;font-size:13px;">New recalls</div>
            </td>
            <td width="33%%" style="background:#fafbfc;border:1px solid #edf0f3;border-radius:8px;padding:18px 12px;">
              <div style="font-size:24px;font-weight:700;">%d</div><div style="margin-top:16px;font-size:13px;">New service notices</div>
            </td>
            <td width="33%%" style="background:#fafbfc;border:1px solid #edf0f3;border-radius:8px;padding:18px 12px;">
              <div style="font-size:24px;font-weight:700;">%d</div><div style="margin-top:16px;font-size:13px;">Fleet matches</div>
            </td>
          </tr>
        </table>
      </td></tr>
      <tr><td style="padding:0 20px 20px;">
        <table role="presentation" width="100%%" cellspacing="0" cellpadding="0">
          %s
        </table>
      </td></tr>
      <tr><td style="padding:12px 20px;border-top:1px solid #e1e5ea;font-size:11px;line-height:1.6;color:#66727d;">
        General sources: %s
      </td></tr>
    </table>
  </body>
</html>
""" % (
        html_lib.escape(today.strftime("%A, %B") + " " + str(today.day)),
        len(recall_entries),
        len(bulletin_entries),
        len(new_notices),
        "".join(html_cards),
        footer_html,
    )
    message.add_alternative(html, subtype="html")
    return message, recipients


def smtp_is_configured():
    username = os.environ.get("RECALL_SMTP_USERNAME")
    password = os.environ.get("RECALL_SMTP_PASSWORD")
    recipients = os.environ.get("RECALL_EMAIL_TO", "").strip()
    return bool(
        os.environ.get("RECALL_SMTP_HOST", "").strip()
        and os.environ.get("RECALL_EMAIL_FROM", "").strip()
        and recipients
        and bool(username) == bool(password)
    )


def send_email(message, recipients):
    host = os.environ["RECALL_SMTP_HOST"]
    port = int(os.environ.get("RECALL_SMTP_PORT", "587"))
    username = os.environ.get("RECALL_SMTP_USERNAME")
    password = os.environ.get("RECALL_SMTP_PASSWORD")
    if bool(username) != bool(password):
        raise ValueError("Set both RECALL_SMTP_USERNAME and RECALL_SMTP_PASSWORD, or neither")

    LOGGER.info("Connecting to SMTP server on port %d", port)
    if port == 465:
        with smtplib.SMTP_SSL(host, port, timeout=30) as server:
            if username:
                LOGGER.info("Authenticating with SMTP server")
                server.login(username, password)
            server.send_message(message, to_addrs=recipients)
    else:
        with smtplib.SMTP(host, port, timeout=30) as server:
            server.ehlo()
            server.starttls()
            server.ehlo()
            if username:
                LOGGER.info("Authenticating with SMTP server")
                server.login(username, password)
            server.send_message(message, to_addrs=recipients)
    LOGGER.info("Email sent to %d recipient(s)", len(recipients))


def run(dry_run=False):
    LOGGER.info("Starting recall digest workflow (dry_run=%s)", dry_run)
    today = date.today()
    start_date = today - timedelta(days=1)
    cached = read_cache()
    retained_cache = keep_last_week(cached, today)
    known_ids = {item["id"] for item in retained_cache}
    LOGGER.info("Retained %d cached entry/entries from the past week", len(retained_cache))

    recent_notices = fetch_recent_notices(today)
    recent_notices += fetch_recall_entries(today)
    recent_notices += fetch_service_bulletin_entries(today)
    recent_notices = keep_last_week(recent_notices, today)
    new_notices = sorted(
        (notice for notice in recent_notices if notice["id"] not in known_ids),
        key=lambda item: (item["date"], item["title"].casefold()),
    )
    LOGGER.info(
        "Found %d recent entry/entries, including %d new item(s)",
        len(recent_notices),
        len(new_notices),
    )
    message, recipients = create_message(new_notices, today, start_date)
    LOGGER.info("Created digest message for %d recipient(s)", len(recipients))
    plain_part = message.get_body(preferencelist=("plain",))
    plain_text = plain_part.get_content() if plain_part else message.get_content()

    if dry_run:
        LOGGER.info("Dry run complete; email and cache updates were skipped")
        print(plain_text, end="")
        return

    if not smtp_is_configured():
        LOGGER.info("SMTP is not fully configured; displaying digest locally")
        print("SMTP is not fully configured; displaying the digest locally instead of emailing it.")
        print(plain_text, end="")
        return

    send_email(message, recipients)
    updated_cache = keep_last_week(retained_cache + recent_notices, today)
    write_cache(updated_cache)
    print("Sent daily recall digest to %d recipient(s)." % len(recipients))
    LOGGER.info("Recall digest workflow completed")


def configure_logging():
    for handler in LOGGER.handlers[:]:
        LOGGER.removeHandler(handler)
        handler.close()

    LOGGER.setLevel(logging.INFO)
    log_handler = logging.FileHandler(ROOT / "output.log", mode="w", encoding="utf-8")
    log_handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    LOGGER.addHandler(log_handler)


class _LoggingArgumentParser(argparse.ArgumentParser):
    def error(self, message):
        LOGGER.error("Command-line argument error: %s", message)
        super().error(message)


def main():
    configure_logging()
    LOGGER.info("Starting recall digest script")
    parser = _LoggingArgumentParser(
        description="Email a daily digest of recent U.S. automotive recall notices."
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Fetch and print the digest without sending email or changing the cache.",
    )
    try:
        arguments = parser.parse_args()
    except SystemExit as error:
        if error.code:
            LOGGER.error("Command-line argument parsing failed with exit code %s", error.code)
        else:
            LOGGER.info("Help requested; exiting")
        raise
    LOGGER.info("Command-line arguments parsed")
    try:
        load_defaults()
        run(dry_run=arguments.dry_run)
    except Exception as error:
        LOGGER.exception("Recall digest failed")
        print("Recall digest failed: %s" % error, file=sys.stderr)
        return 1
    LOGGER.info("Recall digest script completed successfully")
    return 0


if __name__ == "__main__":
    sys.exit(main())
