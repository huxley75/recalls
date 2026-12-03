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

## Step-by-step setup and use

1. **Open PowerShell in the project folder.** For this installation:

   ```powershell
   Set-Location "D:\User Files\huxle\Documents\recalls"
   ```

2. **Check Python is available.** Run `py -3 --version`. Python 3.9 or later
   is required; no additional packages need to be installed.
3. **Configure email.** Edit the existing `RECALL_*` entries in
   `defaults.txt` as described in [Configure email](#configure-email). Keep
   the password local and do not commit the file.
4. **Test SMTP delivery.** Run `py -3 send_email.py`. This sends a test email
   to `RECALL_EMAIL_TO`; if the password is blank, the script prompts for it.
5. **Preview recall results.** Run `py -3 recalls.py --dry-run`. This fetches
   recent matching notices and prints the digest without emailing or changing
   the cache.
6. **Run the digest.** Run `py -3 recalls.py`. With complete SMTP settings, it
   emails the digest. If SMTP settings are incomplete, it prints the digest
   locally and leaves the cache unchanged.
7. **Set up daily automation** by importing
   `Daily Automotive Recall Digest.xml` as described under
   [Schedule daily at 06:00](#schedule-daily-at-0600). The task account must
   have access to the project and its email settings.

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

The project includes `Daily Automotive Recall Digest.xml`, which configures a
daily 06:00 task for `recalls.py`.

### Import using Task Scheduler

1. Make sure `defaults.txt` is configured and the project remains at the path
   referenced by the XML file.

    <Command>[PATH TO PYTHON]</Command>
    <Arguments>[PATH TO RECALLS.PY]</Arguments>
    <WorkingDirectory>[PATH TO RECALLS DIRECTORY]</WorkingDirectory>

2. Open Task Scheduler (`Win+R`, enter `taskschd.msc`).
3. Select **Import Task...** from the **Actions** pane and choose
   `Daily Automotive Recall Digest.xml` in this project folder.
4. Review the **General** tab and confirm the task is for the intended Windows
   account. The XML uses an interactive logon, so the account must be logged
   in for the task to run. If using another account or computer, select the
   correct account and verify the action's Python executable, script path, and
   **Start in** directory.
5. Confirm the trigger is daily at **06:00**, then save the task. If a task
   with the same name already exists, confirm replacement only if you intend
   to update it with these XML settings.
6. Right-click the task and choose **Run** to test it. Check **History** and
   **Last Run Result** if it fails.

The XML includes an action and working directory for this project. If Python
or the project is moved, update those values in the task before saving. For
unattended email delivery, ensure `RECALL_SMTP_PASSWORD` is available to the
task account as described above.

### Import using PowerShell

From this project folder, run:

```powershell
$xmlPath = Join-Path (Get-Location).Path "Daily Automotive Recall Digest.xml"
$xml = Get-Content -LiteralPath $xmlPath -Raw
Register-ScheduledTask -TaskName "Daily Automotive Recall Digest" -Xml $xml
```

If the task already exists and should be replaced, add `-Force` to the
`Register-ScheduledTask` command.

To remove the task later:

```powershell
Unregister-ScheduledTask -TaskName "Daily Automotive Recall Digest" -Confirm:$false
```
