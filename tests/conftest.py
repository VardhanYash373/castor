import os
import tempfile

_root = tempfile.mkdtemp(prefix="castor_test_")

os.environ["FLASK_SECRET_KEY"] = "castor-test-secret-key-0123456789"
os.environ["CASTOR_DATA_DIR"] = os.path.join(_root, "data")
os.environ["CASTOR_DB_PATH"] = os.path.join(_root, "data", "castor.db")
os.environ["CASTOR_UPLOAD_DIR"] = os.path.join(_root, "uploads")
os.environ["CASTOR_SIGNED_DIR"] = os.path.join(_root, "signed")
os.environ["CASTOR_KEYS_DIR"] = os.path.join(_root, "keys")
os.environ["CASTOR_CLEANUP_THREAD"] = "0"
os.environ["CASTOR_LEDGER_ANCHOR"] = "0"
os.environ["CASTOR_WEB_RATE_LIMIT"] = "100000"
os.environ["CASTOR_API_RATE_LIMIT"] = "100000"

from src.crypto.keygen import generate_key_pair

generate_key_pair(os.environ["CASTOR_KEYS_DIR"])
