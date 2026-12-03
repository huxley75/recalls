# SPDX-License-Identifier: GPL-3.0-only

import getpass
import os
import smtplib
import sys
from datetime import datetime
from email.message import EmailMessage

from recalls import load_defaults, send_email


def create_test_message(host, sender, recipients):
    message = EmailMessage()
    message["Subject"] = "SMTP test from the recall mailer"
    message["From"] = sender
    message["To"] = ", ".join(recipients)
    message.set_content(
        "This is a test message from the recall mailer.\n"
        "SMTP server: %s\n"
        "Sent: %s\n" % (host, datetime.now().astimezone().isoformat(timespec="seconds"))
    )
    return message


def main():
    try:
        load_defaults()
        host = os.environ.get("RECALL_SMTP_HOST", "").strip()
        sender = os.environ.get("RECALL_EMAIL_FROM", "").strip()
        recipients = [
            address.strip()
            for address in os.environ.get("RECALL_EMAIL_TO", "").split(",")
            if address.strip()
        ]
        username = os.environ.get("RECALL_SMTP_USERNAME", "").strip()
        password = os.environ.get("RECALL_SMTP_PASSWORD", "")

        if not host:
            raise ValueError("Set RECALL_SMTP_HOST in defaults.txt or the environment")
        if not sender:
            raise ValueError("Set RECALL_EMAIL_FROM in defaults.txt or the environment")
        if not recipients:
            raise ValueError("Set RECALL_EMAIL_TO in defaults.txt or the environment")
        if password and not username:
            raise ValueError("Set RECALL_SMTP_USERNAME when using SMTP authentication")
        if username and not password:
            password = getpass.getpass("SMTP password for %s: " % username)
            if not password:
                raise ValueError("An SMTP password is required for the configured username")
            os.environ["RECALL_SMTP_PASSWORD"] = password

        message = create_test_message(host, sender, recipients)
        send_email(message, recipients)
    except (EOFError, KeyError, OSError, ValueError, smtplib.SMTPException) as error:
        print("SMTP test failed: %s" % error, file=sys.stderr)
        return 1

    print("SMTP test email sent to %s." % ", ".join(recipients))
    return 0


if __name__ == "__main__":
    sys.exit(main())
