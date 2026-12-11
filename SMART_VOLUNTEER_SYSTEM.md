# Smart Volunteer Management

## Database safety and setup

The application continues to use the configured MySQL database. Set `DATABASE_URL` and a stable, random `SECRET_KEY` in the environment. Before running any migration, take and verify a database backup and confirm `DATABASE_URL` targets the intended database. Existing installations must run the additive migrations `python migrate_add_event_columns.py` (if required by the legacy schema), `.\venv\Scripts\python.exe migrate_invitation_workflow.py`, and `.\venv\Scripts\python.exe migrate_geofenced_attendance.py` once before starting the updated app. The invitation migration adds score, timestamp, and email-retry columns and creates only missing tables; the geofenced attendance migration adds event coordinates/radius and check-in/check-out timestamps. These migrations do not drop tables or delete existing records. `db.create_all()` only creates missing tables.

Automated tests override the database URI with SQLite in memory and clear only rows in that temporary test database between tests.

For a new installation, set `INITIAL_ADMIN_EMAIL` (optional) and `INITIAL_ADMIN_PASSWORD` (required, at least 12 characters) before running `python init_db.py`. Do not reuse the development credentials from older installations.

## Event tasks and assignments

The organizer enters the event's required volunteer count. Task definitions are optional; when task positions do not cover the full count, the remaining positions are automatically assigned to a general volunteer task. For tasks, use one line in the form `Task name | required skill | positions`. For example:

```text
Setup | logistics | 3
Welcome desk | communication | 2
```

Task positions cannot exceed the event's volunteer capacity. On event creation, the system scores eligible active volunteer profiles, assigns the highest-ranked candidates to compatible task slots, sends invitations only to the top candidates up to the required count, and stores all remaining eligible candidates as ranked backups. The organizer does not select or approve individuals. A repeated automatic-matching request is idempotent and does not send duplicate invitations. Ineligible profiles, unavailable volunteers, overlapping schedule assignments, and task-skill mismatches are excluded when a candidate is selected or promoted. The matching score uses fixed weights:

At dispatch time, if an existing event's task-position total is below its required headcount (for example, because an older event was edited before remaining slots were auto-created), the uncovered positions are treated as general-volunteer slots. This does not change the stored event or task data.

```text
Score = (S × 0.40) + (E × 0.25) + (A × 0.20) + (V × 0.15)
```

Each component is normalized from 0 to 100. `S` is required-skill overlap, `E` is the experience text match score, `A` is the availability match, and `V` is the present-attendance rate in historical attendance records entered by an Organizer or Administrator. `V` is 0 when there are no such verified records. The final score is clamped to 0–100 and rounded to two decimal places. Ties are resolved by better skills score, earlier event application (or earlier account creation if there is no application), then user ID. The total and component breakdown are stored on each eligible event invitation, including queued backups.

The organizer's **Finalize / Send Invitations** action submits to the existing `organizer_send_invitations` route and uses the same Flask-SQLAlchemy engine as the running app. Creating an event as `Active` or changing an existing event to `Active` starts matching automatically. Candidate invitation rows are committed before SMTP dispatch. An event must be `Active`; candidates must be active Volunteer accounts with an event-day availability match and no overlapping active assignment. Applications are not required and their status does not gate eligibility; application time is only a ranking tie-breaker. Task-skill incompatibility can prevent a queued candidate from being promoted. If no eligible profiles are found, the page displays that reason instead of reporting a successful send. The application log records event ID, event state, headcount, active/eligible candidate counts, rows created, queue size, delivery totals, and a redacted database target/configuration match; it never logs credentials, tokens, or volunteer email addresses.

An invitation expires exactly **8 hours after successful SMTP delivery**. Accepting confirms the existing assignment automatically. Volunteers can accept or decline using the secure email link without registering, applying, or logging in. Declines immediately promote the next eligible backup; `expire-invitations` marks elapsed invitations expired and promotes backups. Confirmation and expiry processing lock the event row before changing invitations, so concurrent requests cannot reserve more than the event's required count. The event records when all positions were filled, and the organizer receives an email when the count is met or no eligible queued backup remains. Delivery status, matching score, invitation status, sent time, expiry, response time, retry schedule, and sanitized delivery errors appear on the organizer's invitation page.

The organizer dashboard summarizes required volunteers, invitations sent, delivery failures, pending responses, confirmed volunteers, remaining vacancies, and queued backups for recent events. Invitations and their assignments are persisted before the SMTP batch begins; a failed individual submission is retained for retry while the remaining queued messages continue to be processed.

The invitation row also serves as the durable email outbox; this application does not maintain a separate mail-outbox table. A failed initial send remains attached to the same invitation and token, with its attempt count and sanitized error stored. The scheduler retries eligible failed deliveries with exponential delays (1, 2, 4, then 8 minutes), up to five total attempts. A successful SMTP submission clears the retry state and only then records the invitation as `Sent` and starts its 8-hour response window. Re-running the processor does not create another invitation or retry an email before its due time.

On the organizer-only invitation page, **SMTP accepted** means the SMTP server accepted the message submission; it does not mean the message reached the recipient's inbox. No provider delivery/bounce-status integration is configured, so inbox delivery must be checked in the recipient mailbox and the SMTP provider's message logs. The page's email diagnostic shows the registered recipient address actually used in the `To` header, configured sender, and basic address/configuration checks. These full addresses are limited to the owning organizer's authenticated page and are not written to application logs or public pages; SMTP passwords and usernames are never displayed. SMTP failures show a sanitized error category and response code where available, without server response text or address details.

An organizer can retry a failed, undelivered invitation from that page. Resend operates on the existing invitation and assignment, rechecks event status, volunteer eligibility, and capacity, and does not create a duplicate record. A successful retry of an undelivered invitation sets `sent_at` and starts the eight-hour expiry window from that successful submission; a failed retry leaves the expiry unset. If SMTP already accepted the message but the recipient reports it missing, the organizer can send another copy while the invitation remains unanswered and unexpired. That copy uses the same token and assignment and preserves the original `sent_at` and `expires_at`; its email states the existing deadline. Volunteer-accepted and expired invitations cannot be resent. SMTP submission failures can be ambiguous if the connection drops after the server accepts a message, so a retry may result in a duplicate email; it still uses the same invitation and response link.

## Email and backup scheduling

The application reads SMTP settings from environment variables in `config.py`. `python-dotenv` loads the `.env` located in the project directory when the app starts, regardless of the scheduler's working directory. Configure the following values in that file (or in the web app and scheduled-task account's environment):

| Variable | Required | Description |
| --- | --- | --- |
| `SMTP_HOST` | Yes | SMTP provider host name. |
| `SMTP_PORT` | No | Submission port; defaults to `587`. Use a provider endpoint that supports STARTTLS on this port. |
| `SMTP_USERNAME` | Provider-dependent | SMTP authentication username. |
| `SMTP_PASSWORD` | Provider-dependent | SMTP authentication password/app password. Never put this value in source code, task arguments, or logs. |
| `SMTP_SENDER` | Yes | Verified sender address accepted by the provider. |
| `SMTP_USE_TLS` | No | Defaults to `true`; enables STARTTLS. |
| `PUBLIC_BASE_URL` | Yes | Canonical HTTPS site origin. Use the actual deployed hostname; invitation email links are never built from the incoming request host. A private LAN IP over HTTP is permitted only for same-Wi-Fi demonstrations. |

Example `.env` entries (replace the placeholders with values from your SMTP provider; do not commit `.env`):

```dotenv
SMTP_HOST=<provider-smtp-host>
SMTP_PORT=587
SMTP_USERNAME=<provider-smtp-username>
SMTP_PASSWORD=<provider-smtp-password-or-app-password>
SMTP_SENDER=<verified-sender-address>
SMTP_USE_TLS=true
PUBLIC_BASE_URL=https://<your-deployed-domain>
```

The workspace `.env` currently leaves `PUBLIC_BASE_URL` blank because no real deployment hostname was provided. Set it to the real, publicly reachable HTTPS origin before sending invitations to volunteers. Do not copy the placeholder literally and do not set it to `localhost` or `127.0.0.1`: those addresses refer to each recipient's own phone, not the Flask computer. The app refuses loopback URLs and public HTTP URLs. For a LAN demonstration only, set it to the Flask computer's private Wi-Fi address, such as `http://192.168.x.x:5000`, and allow that port through the computer's firewall. Connect both devices to the same Wi-Fi; a LAN address is not reachable from the public internet. For remote testing before deployment, use a temporary HTTPS tunnel and configure its HTTPS origin here. Keep `.env` readable only by the Windows account that runs the web application and scheduled task. If the task runs as a different account, configure the same values for that account or grant it protected read access to `.env`. Restart the web application after changing settings. Invitation messages include a Message-ID that is logged with the invitation ID for SMTP-provider troubleshooting. SMTP acceptance means submission only, not inbox delivery; bounces are unavailable unless the mail provider exposes a delivery-event integration.

The existing Flask CLI command is **`expire-invitations`**. From the project directory, its exact invocation is:

```powershell
.\venv\Scripts\python.exe -m flask --app app expire-invitations
```

It expires unanswered invitations whose deadline has passed, promotes and emails eligible queued backups for newly vacant positions, and retries due invitation email deliveries. Expired invitations are changed from `Sent` to `Expired`, and promoted queue entries become `Sent` after successful SMTP delivery, so repeated runs do not expire or create duplicate invitation records. The 8-hour window is fixed by the workflow and is not configurable through an environment variable.

### Windows Task Scheduler

Use the included `scripts\expire-invitations.ps1` wrapper. It resolves the project directory relative to the script, runs the existing command with this project's virtual environment, sets the project as the working directory, and appends command output and errors to `instance\logs\expire-invitations.log`. Schedule the wrapper every five minutes (the application enforces the 8-hour deadline; the schedule interval controls how soon after that deadline a backup is sent). A run after a Flask restart recovers due expirations and retries from the database.

1. Make sure `venv\Scripts\python.exe` exists and the web app and task use the same `DATABASE_URL`, `SECRET_KEY`, SMTP settings, and `.env` file.
2. Open **Task Scheduler** and choose **Create Task**. Set the task to run as the Windows account that can read the project, virtual environment, `.env`, and database configuration. Choose **Run whether user is logged on or not** if appropriate for the deployment.
3. Add a trigger that repeats every **5 minutes** indefinitely (any interval from 5 to 15 minutes is supported).
4. Add an action to start `powershell.exe`. Set **Add arguments** to:

   ```text
   -NoProfile -ExecutionPolicy Bypass    -File "<project-folder>\scripts\expire-invitations.ps1"
   ```

   Set **Start in** to:

   ```text
   <project-folder>
   ```

5. In task **Settings**, enable **Run task as soon as possible after a scheduled start is missed** and set **If the task is already running** to **Do not start a new instance**. This prevents overlapping scheduler runs.
6. Save the task, run it once with **Run**, and inspect `instance\logs\expire-invitations.log`. The command prints expired and promoted counts, plus successful and failed retry counts. A nonzero exit code or exception is logged as an error.

The task is not registered automatically by Flask; this Windows Task Scheduler setup must be completed on the host running the app.

To verify SMTP delivery, create an event with an eligible volunteer and confirm the invitation status is `Sent`, the delivery status is `Sent`, the registered volunteer email is the recipient, and the recorded `sent_at` and `expires_at` differ by exactly 8 hours. Check the recipient's inbox/spam folder and SMTP provider logs. If sending fails, inspect the organizer invitation page for the sanitized error and next retry time, and inspect the scheduler log after the due retry. The organizer page should list the remaining eligible profiles as `Queued` in score rank order with their score breakdown. To verify replacement, decline an invitation or set its expiry to a past time in the isolated test database, run the CLI command, and confirm the next still-eligible queued volunteer becomes `Sent`. Repeating the command must not create another invitation or re-invite a previously sent volunteer. The automated test suite uses in-memory SQLite and does not use production data.

## Attendance and photo privacy

## Two QR attendance methods

Organizers open an event's **Attendance Management** page to generate and display an event QR code, scan individual volunteer codes, review attendance history, and export the event attendance CSV. Generating a replacement event code revokes older event tokens. Event tokens are random, stored only as SHA-256 digests, and expire two days after the event end time. The QR link is built from `PUBLIC_BASE_URL`; generation is refused if the configured URL is missing or unsafe.

Organizers configure the event venue latitude/longitude and select a 100 m, 200 m, or 500 m attendance radius when creating or editing an event. Coordinates can be entered or filled from the organizer's device while at the venue. Existing events may leave GPS unset, but event-QR attendance is unavailable until an organizer configures a valid location and radius.

Volunteers have visible dashboard actions for **Scan Attendance**, **My Volunteer QR Code**, **My Assigned Events**, and **My Attendance**. Scanning the event QR verifies the signed-in volunteer's confirmed assignment and token on the server, obtains a fresh browser GPS position for each action, and independently verifies check-in and check-out using the event's Haversine distance. The server requires valid coordinate values, calculates distance itself, rejects out-of-radius attempts, and reports the distance without retaining volunteer coordinates. Check-in and check-out timestamps are saved on the existing attendance row; a repeated check-in or check-out is rejected. Legacy event-QR attendance rows remain identifiable through the existing audit history. The alternative volunteer QR is a random, hashed, 15-minute bearer token with no volunteer ID in its payload. The organizer scanner derives volunteer identity from the token, checks its expiry/revocation and confirmed assignment to the event being scanned, and never accepts a browser-submitted volunteer ID. Regenerating a volunteer code revokes older codes; volunteers can also explicitly revoke their active code. A unique database constraint on attendance assignment rows prevents duplicate attendance records. Manual organizer attendance and administrator corrections create audit entries with actor, event, volunteer, prior/new status, action, and timestamp. Administrators can review and correct attendance from the event monitor.

The camera scanner uses the browser's `BarcodeDetector` API when available and a pinned `jsQR` decoder fallback for camera frames and QR image uploads. QR decoding runs in the browser; scan images are not uploaded to the decoder CDN. It requests camera permission only after the user presses **Start camera**, defaults to the rear camera, and offers camera selection and a 10 MB-limited image upload. Browser location is requested only after an event attendance QR is scanned, and is requested again for check-out; location is not collected for organizer scans of volunteer QR codes. Recent Android Chrome and desktop Chrome/Edge are supported when the `jsQR` fallback script can load. If the browser lacks both decoders, or the CDN is blocked, the scanner reports that clearly. Camera and GPS browser APIs require HTTPS (or a browser-trusted localhost origin); LAN HTTP is not a secure context. The QR scanner performs authenticated, CSRF-protected POST requests. Photo verification remains optional and does not block a confirmed volunteer's QR attendance.

GPS verification is an attendance-location check, not continuous tracking or a proof of identity. Browser coordinates can be inaccurate or spoofed, and the Haversine calculation does not prevent GPS spoofing. Do not describe this feature as spoof-proof. The application stores only the attendance action timestamps, not the volunteer's submitted coordinates.

Attendance timestamps continue to be stored as UTC, preserving existing records and database conventions. The web interface renders timestamps in `Asia/Kolkata`. Run the additive migration once before deploying the new QR features:

```powershell
.\venv\Scripts\python.exe migrate_qr_attendance.py
```

The QR migration creates only missing `volunteer_qr_tokens` and `attendance_audit` tables and adds nullable `event_qr_tokens.revoked_at` if needed. Then run the additive geofenced attendance migration:

```powershell
.\venv\Scripts\python.exe migrate_geofenced_attendance.py
```

It adds nullable `events.gps_latitude`, `events.gps_longitude`, and `events.attendance_radius_m` columns plus nullable `attendance.check_in_at` and `attendance.check_out_at` columns. It is safe to rerun and does not drop tables, delete records, or store GPS coordinates in attendance rows. Back up the database and verify the configured target before running it. Organizers must update existing events with GPS coordinates and a radius before those events can use the event QR scanner.

Organizer attendance reports include event totals and per-task required, assigned, confirmed, vacant, present, absent, and attendance-percentage values; the CSV export contains both summary and task rows. Event addresses remain organizer-entered text; geofence coordinates are entered or obtained separately and are not fabricated.

### Run the application and enable mobile camera access

From the project directory in PowerShell, install the pinned dependencies (including Windows timezone data), apply the additive QR migration to the intended database, and start the Flask development server for local testing:

```powershell
.\venv\Scripts\python.exe -m pip install -r requirements.txt
.\venv\Scripts\python.exe migrate_qr_attendance.py
.\venv\Scripts\python.exe migrate_geofenced_attendance.py
.\venv\Scripts\python.exe -m flask --app app run --host 0.0.0.0 --port 5000
```

The Flask development server is for local testing, not production hosting. In production, run the app with a production WSGI server behind HTTPS, configure a valid TLS certificate, and set `PUBLIC_BASE_URL` in `.env` to the exact reachable HTTPS origin. No domain is preconfigured in this workspace. For remote testing, a secure HTTPS tunnel can temporarily provide the origin; for same-Wi-Fi invitation demonstrations, the computer's private LAN IP is reachable only by devices on that network and does not provide camera access over HTTP on Android. Use HTTPS for the scanner camera. After changing `.env`, restart the application.

Profile and live verification photos are stored under `PRIVATE_UPLOAD_FOLDER` (default `instance/private_uploads`), outside the public static directory, with random server-generated names and image decoding/size checks. Volunteers must explicitly consent before submitting a live photo. Organizers can only view photos attached to verification requests for their own events. The workflow is manual and does not perform facial recognition. Set restrictive filesystem permissions and include the private upload directory in the deployment's protected backup policy.
