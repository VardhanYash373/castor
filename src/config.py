import os

from dotenv import load_dotenv

load_dotenv()


def _int(name, default):
    try:
        return int(os.getenv(name, default))
    except (TypeError, ValueError):
        return int(default)


SECRET_KEY = os.getenv("FLASK_SECRET_KEY", "")
INSECURE_SECRETS = {"", "dev-secret", "change-me-in-production", "changeme", "secret"}
MIN_SECRET_LENGTH = 16
ALLOW_INSECURE_SECRET = os.getenv("CASTOR_ALLOW_INSECURE_SECRET", "0") == "1"

KEYS_DIR = os.path.abspath(os.getenv("CASTOR_KEYS_DIR", "keys"))
PRIVATE_KEY = os.path.join(KEYS_DIR, "private.pem")
PUBLIC_KEY = os.path.join(KEYS_DIR, "public.pem")
SIGNERS_DIR = os.path.abspath(os.getenv("CASTOR_SIGNERS_DIR", os.path.join(KEYS_DIR, "signers")))

DATA_DIR = os.path.abspath(os.getenv("CASTOR_DATA_DIR", "data"))
DB_PATH = os.path.abspath(os.getenv("CASTOR_DB_PATH", os.path.join(DATA_DIR, "castor.db")))

UPLOAD_FOLDER = os.getenv("CASTOR_UPLOAD_DIR", "/tmp/castor_uploads")
SIGNED_FOLDER = os.getenv("CASTOR_SIGNED_DIR", "/tmp/castor_signed")

PUBLIC_BASE_URL = os.getenv("PUBLIC_BASE_URL", "").strip().rstrip("/")

FILE_TTL = _int("CASTOR_FILE_TTL", 3600)
CLEANUP_INTERVAL = _int("CASTOR_CLEANUP_INTERVAL", 300)
UPLOAD_MAX_AGE = _int("CASTOR_UPLOAD_MAX_AGE", 900)
ORPHAN_GRACE = _int("CASTOR_ORPHAN_GRACE", 600)
CLEANUP_THREAD = os.getenv("CASTOR_CLEANUP_THREAD", "1") == "1"
RECORD_DAYS = _int("CASTOR_RECORD_DAYS", 365)

MAX_FILE_BYTES = _int("CASTOR_MAX_FILE_MB", 20) * 1024 * 1024
MAX_BATCH_FILES = _int("CASTOR_MAX_BATCH_FILES", 25)
MAX_REQUEST_BYTES = _int("CASTOR_MAX_REQUEST_MB", 120) * 1024 * 1024
MAX_SIGNERS_PER_KEY = _int("CASTOR_MAX_SIGNERS_PER_KEY", 20)

WEB_RATE_LIMIT = _int("CASTOR_WEB_RATE_LIMIT", 30)
API_DEFAULT_RATE_LIMIT = _int("CASTOR_API_RATE_LIMIT", 60)
RATE_WINDOW = _int("CASTOR_RATE_WINDOW", 60)

LEDGER_ANCHOR = os.getenv("CASTOR_LEDGER_ANCHOR", "1") == "1"
LEDGER_TIMEOUT = _int("CASTOR_LEDGER_TIMEOUT", 3)

ALLOW_LEGACY_SIGNATURES = os.getenv("CASTOR_ALLOW_LEGACY_SIGNATURES", "1") == "1"

TRUST_PROXY = os.getenv("CASTOR_TRUST_PROXY", "0") == "1"
