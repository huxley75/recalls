# Daily U.S. Automotive Recall Digest

This Python script searches the U.S. Federal Register for recent notices from
the National Highway Traffic Safety Administration (NHTSA), configured
manufacturer recall pages, and configured service-bulletin pages. It filters
for automotive recall-related notices and bulletins, and emails a daily digest.
It keeps sent notice IDs for the latest seven calendar days in
'_cache/recalls.txt'.

## License

This project is licensed under GNU GPL version 3 only. See [license.txt](license.txt).

## Important coverage note

The Federal Register is an official source, but it is **not a complete feed of
every NHTSA vehicle recall campaign**. NHTSA's public vehicle-recall API
requires a specific make, model, and model year, and does not provide an
all-vehicle daily feed. The digest combines several types of source rather than
serving as a complete recall database:

- Recent Federal Register notices published by NHTSA.
- Public recall pages published by NHTSA and major manufacturers.
- Public NHTSA and manufacturer pages that contain service-bulletin links.

Configured recall sources include NHTSA, Ford, GM, Mopar/Chrysler, Toyota,
Honda, Hyundai, Kia, Nissan, and Subaru. Configured service-bulletin sources
include NHTSA's vehicle and ODI technical-service-bulletin pages.
Do not treat this application as a substitute for checking NHTSA or the
manufacturer's lookup for vehicles in your fleet:

- [NHTSA Recalls](https://www.nhtsa.gov/recalls)
- [NHTSA Recalls API](https://www.nhtsa.gov/nhtsa-datasets-and-apis)

The Federal Register supplies publication dates rather than publication times.
The daily search therefore covers yesterday and today by date (rather than an
exact rolling 24-hour timestamp window); the cache prevents repeat notices
from being emailed on consecutive runs.

Manufacturer and bulletin pages are HTML pages, not standardized APIs. The
script reads links from those pages, accepts recall/campaign links and
service-bulletin/technical-service-bulletin/TSB/field-action links, and uses
an ISO or written publication date found in the link text when one is available.
If no date is found, the page entry is assigned today's date. Page layouts,
navigation links, and link text can change without notice, so source URLs and
page content should be reviewed periodically.

## Requirements

- Windows 10/11 or Windows Server
- Python 3.9 or later
- Internet access to `www.federalregister.gov` and the configured recall and
  service-bulletin websites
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

Both `recalls.py` and `send_email.py` load `defaults.txt` at startup. For a new
setup, make a local copy of the template:

```powershell
Copy-Item .\defaults-EXAMPLE.txt .\defaults.txt
```

If `defaults.txt` already exists, edit it instead of overwriting it. Replace
each bracketed placeholder in the file with the real setting from your email
provider, and remove the brackets. Use one `NAME=value` variable per line,
without quotes. Windows environment variables override matching values in the
file.

The supported variables are:

| Variable | What to set |
| --- | --- |
| `RECALL_SMTP_USERNAME` | SMTP login name, often the full mailbox address |
| `RECALL_SMTP_HOST` | Outgoing SMTP server hostname supplied by your provider |
| `RECALL_EMAIL_FROM` | Sender address permitted by the SMTP account |
| `RECALL_EMAIL_TO` | One or more recipient addresses, separated by commas |
| `RECALL_SMTP_PORT` | SMTP port number; commonly `587` for STARTTLS or `465` for implicit TLS |
| `RECALL_SMTP_PASSWORD` | SMTP password or app password when authentication is required |
| `RECALL_MANUFACTURER_URLS` | Comma-separated manufacturer and NHTSA recall pages |
| `RECALL_SERVICE_BULLETIN_URLS` | Comma-separated NHTSA and manufacturer service-bulletin pages |

The template contains these variables:

```text
RECALL_SMTP_USERNAME=[USERNAME]
RECALL_SMTP_HOST=[MAIL HOST]
RECALL_EMAIL_FROM=[EMAIL SENDER]
RECALL_EMAIL_TO=[COMMA SEPARATED EMAIL RECIPIENT LIST]
RECALL_SMTP_PORT=[DEFAULT PORT]
RECALL_SMTP_PASSWORD=[PASSWORD]
RECALL_MANUFACTURER_URLS=https://www.nhtsa.gov/recalls,https://www.ford.com/support/recalls/
RECALL_SERVICE_BULLETIN_URLS=https://www.nhtsa.gov/vehicle,https://static.nhtsa.gov/odi/tsbs/
```

For example, set `RECALL_SMTP_PORT` to the numeric port given by your provider
(usually `587`); do not leave the `[DEFAULT PORT]` placeholder in place.
Separate multiple `RECALL_EMAIL_TO` addresses with commas.

## Update recall and service-bulletin sources

Source URLs are stored in `defaults.txt` in these variables:

- `RECALL_MANUFACTURER_URLS` contains recall and campaign pages.
- `RECALL_SERVICE_BULLETIN_URLS` contains service-bulletin and TSB pages.

Separate multiple URLs with commas. The script accepts HTTP or HTTPS URLs and
will reject malformed or non-web URLs. For example:

```text
RECALL_MANUFACTURER_URLS=https://example.com/recalls,https://www.nhtsa.gov/recalls
RECALL_SERVICE_BULLETIN_URLS=https://example.com/service-bulletins
```

Do not include quotes around the value. A Windows environment variable with
the same name overrides the value in `defaults.txt`.

To update a source:

1. Open `defaults.txt` and replace the changed URL or add a public recall or
   bulletin index URL.
2. Remove a source from the comma-separated list if the manufacturer or NHTSA
   page is retired.
3. Run `py -3 recalls.py --dry-run` to verify that the script can fetch and
   parse each page.
4. Review the printed links and titles for relevance. Unexpected matches may
   require removing the source or restoring the previous URL.
5. Run `py -3 -m unittest -v` after source-related code changes.

If a website moves or blocks the script, the source link may fail with an HTTP
or network error. Replacing the URL in `defaults.txt` is sufficient for normal
site moves. If the HTML structure or link wording changes, update the parsing
logic in `recalls.py` and add or adjust the matching unit test in
`test_recalls.py`.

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

## Run the automated test suite

From the project folder, run:

```powershell
py -3 -m unittest -v
```

The suite covers recall filtering and pagination, manufacturer and bulletin
link parsing, cache retention and deduplication, SMTP configuration and
sending behavior, and fallback output. Network requests and email delivery
are mocked, so the tests do not contact external sources or send email.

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

1. Configure `defaults.txt` and open PowerShell in the project folder. Get the
   local paths and account SID:

   ```powershell
   $python = (py -3 -c "import sys; print(sys.executable)").Trim()
   $script = (Resolve-Path .\recalls.py).Path
   $folder = (Get-Location).Path
   whoami /user
   ```

2. Edit `Daily Automotive Recall Digest.xml` in a text editor that preserves
   its UTF-16 encoding. Replace the bracketed placeholders with the values
   above:
   - `<Command>`: the `$python` path to `python.exe`.
   - `<Arguments>`: the `$script` path, including surrounding quotes, for
     example `"D:\path with spaces\recalls.py"`.
   - `<WorkingDirectory>`: the `$folder` path.
   - `<UserId>`: the SID shown by `whoami /user`. Alternatively, import first
     and select the account in the task's **General** tab.
   - `<StartBoundary>`: set the desired first run date and local time in ISO
     format, for example `2026-12-04T06:00:00-05:00`. The trigger repeats daily.

3. Open Task Scheduler (`Win+R`, enter `taskschd.msc`).
4. Select **Import Task...** from the **Actions** pane and choose the updated
   XML file.
5. Review the **General** tab and confirm the account. The XML uses an
   interactive logon, so that account must be logged in for the task to run.
   Confirm the trigger is daily at **06:00** and the action's program,
   arguments, and **Start in** directory are correct.
6. Save the task. If a task with the same name already exists, confirm
   replacement only if intended. Right-click the task and choose **Run** to
   test it; check **History** and **Last Run Result** if it fails.

For unattended email delivery, ensure `RECALL_SMTP_PASSWORD` is available to
the task account as described above.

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
