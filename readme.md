# Daily U.S. Automotive Recall Digest

This Python script searches the U.S. Federal Register for recent notices from
the National Highway Traffic Safety Administration (NHTSA), filters for
automotive recall-related notices, and emails a daily digest. It keeps sent
notice IDs for the latest seven calendar days in '_cache/recalls.txt'

## Important coverage note

The Federal Register is an official source, but it is **not a complete feed of
every NHTSA vehicle recall campaign**. NHTSA's public vehicle-recall API
requires a specific make, model, and model year, and does not provide an
all-vehicle daily feed. This application reports matching NHTSA notices
published in the Federal Register; do not treat it as a substitute for checking
NHTSA's recall lookup for vehicles in your fleet:

- [NHTSA Recalls](https://www.nhtsa.gov/recalls)
- [NHTSA Recalls API](https://www.nhtsa.gov/nhtsa-datasets-and-apis)

The Federal Register supplies publication dates rather than publication times.
The daily search therefore covers yesterday and today by date (rather than an
exact rolling 24-hour timestamp window); the cache prevents repeat notices
from being emailed on consecutive runs.

## Requirements

- Windows 10/11 or Windows Server
- Python 3.9 or later
- Internet access to `www.federalregister.gov`
- An SMTP account that permits sending mail

The script uses only the Python standard library.

## Configure email

Both `recalls.py` and `send_email.py` load `defaults.txt` at startup. Edit the
existing `NAME=value` lines in that file; use one variable per line, without
quotes. Windows environment variables override matching values in the file.
The starter file contains the mailbox and server settings for this setup.

The supported variables are:

| Variable | Required | Example |
| --- | --- | --- |
| `RECALL_SMTP_HOST` | Yes | `mail.example.com` |
| `RECALL_SMTP_PORT` | No | `587` (default); use `465` for implicit TLS |
| `RECALL_EMAIL_FROM` | Yes | `fleet@example.com` |
| `RECALL_EMAIL_TO` | Yes | `manager@example.com` or comma-separated recipients |
| `RECALL_SMTP_USERNAME` | When authentication is used | SMTP login name |
| `RECALL_SMTP_PASSWORD` | When authentication is used | SMTP password or app password |

For example, a complete configuration has this format (replace the sample
values with the settings from your email provider):

```text
RECALL_SMTP_HOST=mail.example.com
RECALL_SMTP_PORT=587
RECALL_SMTP_USERNAME=fleet@example.com
RECALL_SMTP_PASSWORD=your-smtp-password
RECALL_EMAIL_FROM=fleet@example.com
RECALL_EMAIL_TO=manager@example.com,operations@example.com
```

The configured SMTP server advertises AUTH LOGIN/PLAIN. Set both username and
password for authenticated sending. `send_email.py` prompts for the password
if it is blank; for the unattended scheduled task, put it in `defaults.txt` or
set `RECALL_SMTP_PASSWORD` as a Windows user environment variable.

`defaults.txt` contains a password in plain text. It is excluded from Git by
`.gitignore`, but anyone with access to the Windows account or file can read
it. Restrict its Windows file permissions, do not copy credentials into this
README, and follow your organization's secret-storage policy. If storing a
password in a file is not acceptable, leave it blank and use a protected
credential store or environment-variable approach instead.

The SMTP settings in the Windows environment take precedence over the same
variables in `defaults.txt`. After changing user environment variables, sign
out and back in so Task Scheduler loads them.

## Send an SMTP test email

Run this script to send a test message to the configured recipient(s):

```powershell
py -3 send_email.py
```

It uses the settings from `defaults.txt`, prompts for the SMTP password when
needed, and reports connection or authentication errors without displaying
the password.

## Test the recall digest manually

Open PowerShell in this folder and run:

```powershell
py -3 recalls.py --dry-run
```

This fetches and prints the digest without sending email or modifying the
cache. Then run the script without `--dry-run` to send a real test email:

```powershell
py -3 recalls.py
```

If the SMTP host, sender, recipient, or required authentication settings are
missing, a normal local run prints the digest to the console instead. It does
not update the cache in this fallback mode, so notices can still be emailed
after SMTP is configured.

The first successful run may report notices from both yesterday and today.
Subsequent runs skip notice IDs already emailed. If fetching or email delivery
fails, the script exits with an error and does not update the cache, allowing
the next run to retry.

## Schedule daily at 06:00

In PowerShell, from this project folder, register a task for the current
Windows user. Replace the Python executable path if needed. Run
`py -3 -c "import sys; print(sys.executable)"` to print the interpreter path:

```powershell
$python = (py -3 -c "import sys; print(sys.executable)").Trim()
$script = (Resolve-Path .\recalls.py).Path
$action = New-ScheduledTaskAction -Execute $python -Argument "`"$script`"" -WorkingDirectory (Get-Location).Path
$trigger = New-ScheduledTaskTrigger -Daily -At 6:00AM
Register-ScheduledTask -TaskName "Daily Automotive Recall Digest" -Action $action -Trigger $trigger -Description "Email recent NHTSA automotive recall notices"
```

In Task Scheduler, review the task's **General** settings and choose whether it
should run only when the user is logged on or whether Windows should store the
account credentials to run it while logged off. Confirm the task uses the same
Windows account that has the email environment variables. Use **Run** in Task
Scheduler to test it; check **History** and the **Last Run Result** if it fails.

To remove the task later:

```powershell
Unregister-ScheduledTask -TaskName "Daily Automotive Recall Digest" -Confirm:$false
```
