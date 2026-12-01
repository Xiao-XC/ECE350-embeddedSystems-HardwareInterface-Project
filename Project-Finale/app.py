# MVIDIA backend: HTTP API, SQLite event storage, PIN verification and email delivery.
import hashlib
import hmac
import json
import os
import secrets
import smtplib
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
from urllib.parse import urlparse


# Resolve application paths and load configuration from environment variables.
ROOT = Path(__file__).resolve().parent
DATA_DIR = Path(os.environ.get("DATA_DIR", ROOT / "data"))
DB_PATH = DATA_DIR / "security.db"
SECRET_PATH = DATA_DIR / "app_secret.key"
HOST = os.environ.get("HOST", "127.0.0.1")
PORT = int(os.environ.get("PORT", "8000"))
APP_ENV = os.environ.get("APP_ENV", "development").lower()
SIMULATION_ENABLED = os.environ.get(
    "ENABLE_SIMULATION", "true" if APP_ENV != "production" else "false"
).lower() in ("1", "true", "yes")
PIN_LIFETIME_SECONDS = int(os.environ.get("PIN_LIFETIME_SECONDS", "60"))
# Map terminal failure results to the alarm state and limit incorrect PIN attempts.
ALARM_RESULTS = ("EXPIRED", "LOCKED", "EMAIL_FAILED")
MAX_ATTEMPTS = 5


# Use UTC consistently for event timestamps and expiration calculations.
def utc_now():
    return datetime.now(timezone.utc)


# Convert timestamps to a compact UTC ISO 8601 string for the database and API.
def isoformat(value):
    return value.isoformat(timespec="seconds").replace("+00:00", "Z")


# Convert stored ISO timestamps back into datetime objects for comparison.
def parse_time(value):
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


# Use a configured secret or create a persistent local key for PIN hashing.
def get_secret():
    configured_secret = os.environ.get("APP_SECRET")
    if configured_secret:
        return configured_secret.encode("utf-8")
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    # Exclusive creation prevents simultaneous requests from overwriting an existing key.
    if not SECRET_PATH.exists():
        try:
            with SECRET_PATH.open("xb") as secret_file:
                secret_file.write(secrets.token_bytes(32))
        except FileExistsError:
            pass
    if os.name != "nt":
        os.chmod(SECRET_PATH, 0o600)
    return SECRET_PATH.read_bytes()


# Store a keyed SHA-256 digest instead of the original four-digit PIN.
def pin_digest(pin):
    return hmac.new(get_secret(), pin.encode("ascii"), hashlib.sha256).hexdigest()


# Manage database transactions and ensure every connection is closed.
@contextmanager
def connect_db():
    connection = sqlite3.connect(DB_PATH, timeout=10)
    connection.row_factory = sqlite3.Row
    try:
        with connection:
            yield connection
    finally:
        connection.close()


# Initialize persistent event storage and enable SQLite write-ahead logging.
def initialize_db():
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    get_secret()
    with connect_db() as connection:
        connection.execute("PRAGMA journal_mode = WAL")
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                pin_hash TEXT NOT NULL,
                status TEXT NOT NULL,
                created_at TEXT NOT NULL,
                expires_at TEXT NOT NULL,
                verified_at TEXT,
                attempts INTEGER NOT NULL DEFAULT 0,
                email_status TEXT NOT NULL DEFAULT 'PENDING',
                response_ms INTEGER
            )
            """
        )


# Build and send a verification email using the configured provider.
def send_alert_email(pin, expires_at):
    recipient = os.environ.get("ALERT_EMAIL")
    if not recipient:
        raise RuntimeError("Set ALERT_EMAIL to the Gmail address that should receive PINs.")

    subject = "Security verification code"
    text = (
        "A security sensor was triggered.\n\n"
        f"Your verification code is {pin}.\n"
        f"It expires at {expires_at}.\n\n"
        "If you did not expect this alert, do not share the code."
    )
    # Prefer the Resend HTTPS API when an API key is configured.
    resend_key = os.environ.get("RESEND_API_KEY")
    if resend_key:
        sender = os.environ.get("RESEND_FROM", "Security Verification <onboarding@resend.dev>")
        payload = json.dumps(
            {"from": sender, "to": [recipient], "subject": subject, "text": text}
        ).encode("utf-8")
        request = Request(
            "https://api.resend.com/emails",
            data=payload,
            headers={
                "Authorization": f"Bearer {resend_key}",
                "Content-Type": "application/json",
            },
            method="POST",
        )
        # Translate provider failures into application errors for the trigger endpoint.
        try:
            with urlopen(request, timeout=15) as response:
                if response.status >= 300:
                    raise RuntimeError(f"Email provider returned HTTP {response.status}.")
        except HTTPError as error:
            raise RuntimeError(f"Email provider returned HTTP {error.code}.") from error
        except URLError as error:
            raise RuntimeError(f"Could not reach the email provider: {error.reason}.") from error
        return

    # Otherwise use SMTP with credentials supplied through environment variables.
    smtp_host = os.environ.get("SMTP_HOST")
    if smtp_host:
        message = EmailMessage()
        message["Subject"] = subject
        message["From"] = os.environ.get("SMTP_FROM", os.environ.get("SMTP_USER", ""))
        message["To"] = recipient
        message.set_content(text)
        smtp_port = int(os.environ.get("SMTP_PORT", "587"))
        # Port 465 uses implicit TLS; other configured ports use STARTTLS.
        if smtp_port == 465:
            with smtplib.SMTP_SSL(smtp_host, smtp_port, timeout=15) as client:
                if os.environ.get("SMTP_USER"):
                    client.login(os.environ["SMTP_USER"], os.environ.get("SMTP_PASSWORD", ""))
                client.send_message(message)
        else:
            with smtplib.SMTP(smtp_host, smtp_port, timeout=15) as client:
                client.starttls()
                if os.environ.get("SMTP_USER"):
                    client.login(os.environ["SMTP_USER"], os.environ.get("SMTP_PASSWORD", ""))
                client.send_message(message)
        return

    raise RuntimeError("Configure RESEND_API_KEY or SMTP_HOST to send verification emails.")


# Mark an expired pending event before returning its current status.
def expire_pending(connection, event):
    if event and event["status"] == "PENDING" and parse_time(event["expires_at"]) <= utc_now():
        connection.execute("UPDATE events SET status = 'EXPIRED' WHERE id = ?", (event["id"],))
        return "EXPIRED"
    return event["status"] if event else None


# Create a new verification event and send a randomly generated four-digit PIN.
def create_trigger():
    created = utc_now()
    expires = created + timedelta(seconds=PIN_LIFETIME_SECONDS)
    pin = f"{secrets.randbelow(10000):04d}"
    # Serialize event creation so competing triggers cannot create overlapping requests.
    with connect_db() as connection:
        connection.execute("BEGIN IMMEDIATE")
        latest = connection.execute("SELECT * FROM events ORDER BY id DESC LIMIT 1").fetchone()
        current_status = expire_pending(connection, latest)
        # Reject a new trigger while a previous event still requires verification or reset.
        if current_status in ("PENDING", "VERIFIED", *ALARM_RESULTS):
            connection.rollback()
            raise ValueError("A verification is already active. Reset the system before triggering again.")
        cursor = connection.execute(
            """
            INSERT INTO events (pin_hash, status, created_at, expires_at)
            VALUES (?, 'PENDING', ?, ?)
            """,
            (pin_digest(pin), isoformat(created), isoformat(expires)),
        )
        event_id = cursor.lastrowid

    # Send email after inserting the event; record a delivery failure if sending raises an error.
    try:
        send_alert_email(pin, isoformat(expires))
    except Exception as error:
        with connect_db() as connection:
            connection.execute(
                "UPDATE events SET status = CASE WHEN status = 'PENDING' THEN 'EMAIL_FAILED' ELSE status END, email_status = 'FAILED' WHERE id = ?",
                (event_id,),
            )
        raise RuntimeError(str(error)) from error

    # Record successful delivery and return the pending event metadata.
    with connect_db() as connection:
        connection.execute("UPDATE events SET email_status = 'SENT' WHERE id = ?", (event_id,))
    return {"id": event_id, "status": "PENDING", "timestamp": isoformat(created),
            "expiresAt": isoformat(expires)}


# Expose the latest event as the current system state.
def get_status():
    with connect_db() as connection:
        connection.execute("BEGIN IMMEDIATE")
        event = connection.execute("SELECT * FROM events ORDER BY id DESC LIMIT 1").fetchone()
        resulting_status = expire_pending(connection, event)
        if not event:
            return {"status": "IDLE", "timestamp": None}
        # Return remaining time from the server clock so the browser need not share the Pi clock.
        if resulting_status == "PENDING":
            return {
                "status": "PENDING",
                "timestamp": event["created_at"],
                "expiresAt": event["expires_at"],
                "remainingSeconds": max(
                    0,
                    (parse_time(event["expires_at"]) - utc_now()).total_seconds()
                ),

                "id": event["id"],
                "attemptsRemaining": max(0, MAX_ATTEMPTS - event["attempts"]),
            }
        if resulting_status == "VERIFIED":
            return {"status": "VERIFIED", "timestamp": event["verified_at"], "id": event["id"]}
        # Map failed or expired events to ALARM and completed resets to IDLE.
        return {
            "status": "ALARM" if resulting_status in ALARM_RESULTS else "IDLE",
            "timestamp": event["created_at"],
            "lastResult": resulting_status,
            "id": event["id"],
        }


# Validate a submitted PIN against the latest active event.
def verify_pin(pin):
    with connect_db() as connection:
        connection.execute("BEGIN IMMEDIATE")
        event = connection.execute("SELECT * FROM events ORDER BY id DESC LIMIT 1").fetchone()
        status = expire_pending(connection, event)
        # Reject missing, expired or otherwise inactive verification events.
        if not event or status != "PENDING":
            connection.commit()
            return {"ok": False, "reason": "EXPIRED", "message": "There is no active code."}

        # Compare PIN digests and count failed attempts; lock after the maximum.
        if not hmac.compare_digest(pin_digest(pin), event["pin_hash"]):
            attempts = event["attempts"] + 1
            locked = attempts >= MAX_ATTEMPTS
            connection.execute(
                "UPDATE events SET attempts = ?, status = ? WHERE id = ?",
                (attempts, "LOCKED" if locked else "PENDING", event["id"]),
            )
            connection.commit()
            return {
                "ok": False,
                "reason": "LOCKED" if locked else "INVALID",
                "message": "Too many incorrect attempts." if locked else "Incorrect code. Try again.",
                "attemptsRemaining": max(0, MAX_ATTEMPTS - attempts),
            }

        # Record a successful verification and the elapsed response time.
        verified_at = utc_now()
        response_ms = max(0, int((verified_at - parse_time(event["created_at"])).total_seconds() * 1000))
        connection.execute(
            """
            UPDATE events SET status = 'VERIFIED', verified_at = ?, response_ms = ?
            WHERE id = ?
            """,
            (isoformat(verified_at), response_ms, event["id"]),
        )
        connection.commit()
        return {"ok": True, "status": "VERIFIED", "timestamp": isoformat(verified_at)}


# Reset only the matching eligible event, with alarm resets allowed only by designated callers.
def reset_system(event_id=None, allow_alarm=False):
    with connect_db() as connection:
        connection.execute("BEGIN IMMEDIATE")
        event = connection.execute("SELECT * FROM events ORDER BY id DESC LIMIT 1").fetchone()
        if not event or (event_id is not None and event["id"] != event_id) or (event["status"] != "VERIFIED" and not (allow_alarm and event["status"] in ALARM_RESULTS)):
            connection.rollback()
            raise ValueError("No matching event is eligible for this reset.")
        connection.execute("UPDATE events SET status = 'RESET' WHERE id = ?", (event["id"],))


# Return the latest twenty events for the dashboard activity table.
def history():
    with connect_db() as connection:
        rows = connection.execute(
            """
            SELECT id, status, created_at, verified_at, response_ms, email_status
            FROM events ORDER BY id DESC LIMIT 20
            """
        ).fetchall()
    return [
        {
            "id": row["id"],
            "status": row["status"],
            "timestamp": row["created_at"],
            "verifiedAt": row["verified_at"],
            "responseMs": row["response_ms"],
            "emailStatus": row["email_status"],
        }
        for row in rows
    ]


# Handle HTTP requests for the API and the three public web assets.
class Handler(BaseHTTPRequestHandler):
    server_version = "SecureVerify/1.0"

    # Print HTTP request logs with timestamps.
    def log_message(self, format_string, *args):
        print(f"[{self.log_date_time_string()}] {format_string % args}")

    # Serialize API responses as JSON and prevent response caching.
    def send_json(self, status_code, body):
        payload = json.dumps(body).encode("utf-8")
        self.send_response(status_code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(payload)

    # Validate JSON request size and require an object before using its contents.
    def read_json(self):
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if length < 1 or length > 4096:
                raise ValueError
            body = json.loads(self.rfile.read(length))
            if not isinstance(body, dict):
                raise ValueError
            return body
        except (ValueError, json.JSONDecodeError):
            self.send_json(400, {"error": "A valid JSON object is required."})
            return None

    # Check the Pi bearer token using a constant-time comparison.
    def authorized_pi(self):
        token = os.environ.get("PI_API_TOKEN")
        if not token:
            return False
        supplied = self.headers.get("Authorization", "")
        prefix = "Bearer "
        return supplied.startswith(prefix) and supplied[len(prefix):].isascii() and hmac.compare_digest(
            supplied[len(prefix):], token
        )

    # Route read-only requests and serve the dashboard files.
    def do_GET(self):
        self.path = urlparse(self.path).path
        if self.path == "/api/status":
            self.send_json(200, get_status())
        elif self.path == "/api/history":
            self.send_json(200, {"events": history()})
        elif self.path == "/api/config":
            self.send_json(200, {"simulationEnabled": SIMULATION_ENABLED})
        elif self.path == "/" or self.path == "/index.html":
            self.serve_file("index.html", "text/html; charset=utf-8")
        elif self.path == "/styles.css":
            self.serve_file("styles.css", "text/css; charset=utf-8")
        elif self.path == "/app.js":
            self.serve_file("app.js", "text/javascript; charset=utf-8")
        else:
            self.send_json(404, {"error": "Not found."})

    # Route state-changing requests and validate their permissions and inputs.
    def do_POST(self):
        self.path = urlparse(self.path).path
        # Physical triggers require the shared Raspberry Pi token.
        if self.path == "/api/trigger":
            if not self.authorized_pi():
                self.send_json(401, {"error": "A valid Raspberry Pi bearer token is required."})
                return
        # Simulation triggers are available only when enabled in configuration.
        elif self.path == "/api/simulate":
            if not SIMULATION_ENABLED:
                self.send_json(404, {"error": "Simulation is disabled."})
                return
        # Validate the four-digit format before checking the submitted PIN.
        elif self.path == "/api/verify":
            body = self.read_json()
            if body is None:
                return
            pin = body.get("pin")
            if not isinstance(pin, str) or len(pin) != 4 or not pin.isascii() or not pin.isdigit():
                self.send_json(400, {"error": "Enter a four-digit code."})
                return
            result = verify_pin(pin)
            self.send_json(200 if result["ok"] else 400, result)
            return
        # Acknowledgement and owner reset require the hardware token and matching event ID.
        elif self.path in ("/api/ack", "/api/owner-reset"):
            if not self.authorized_pi():
                self.send_json(401, {"error": "Hardware token required."})
                return
            body = self.read_json()
            if body is None:
                return
            if type(body.get("id")) is not int:
                self.send_json(400, {"error": "Event ID required."})
                return
            try:
                reset_system(body["id"], allow_alarm=self.path == "/api/owner-reset")
            except ValueError as error:
                self.send_json(409, {"error": str(error)})
                return
            self.send_json(200, {"status": "IDLE"})
            return
        # The dashboard reset is a demonstration-only route, not production authentication.
        elif self.path == "/api/reset":
            if not SIMULATION_ENABLED or self.headers.get("X-Requested-With") != "SentinelDashboard":
                self.send_json(403, {"error": "A dashboard request is required."})
                return
            try:
                reset_system(allow_alarm=True)
            except ValueError as error:
                self.send_json(409, {"error": str(error)})
                return
            self.send_json(200, {"status": "IDLE"})
            return
        else:
            self.send_json(404, {"error": "Not found."})
            return

        # Both trigger routes use the same event creation and email delivery logic.
        if self.path in ("/api/trigger", "/api/simulate"):
            if self.headers.get("Content-Length", "0") not in ("0", ""):
                body = self.read_json()
                if body is None:
                    return
            try:
                result = create_trigger()
            except ValueError as error:
                self.send_json(409, {"error": str(error)})
            except RuntimeError as error:
                self.send_json(502, {"error": str(error)})
            else:
                self.send_json(201, result)

    # Serve the selected static asset from the public directory.
    def serve_file(self, name, content_type):
        file_path = ROOT / "public" / name
        try:
            content = file_path.read_bytes()
        except OSError:
            self.send_json(404, {"error": "Static file not found."})
            return
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(content)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(content)


# Initialize storage and start the threaded HTTP server.
if __name__ == "__main__":
    initialize_db()
    server = ThreadingHTTPServer((HOST, PORT), Handler)
    print(f"MVIDIA Automatic Security System listening on http://{HOST}:{PORT}")
    print("Set PI_API_TOKEN and ALERT_EMAIL, then configure Resend or SMTP for email delivery.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down.")
        server.server_close()
