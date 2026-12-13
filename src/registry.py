import os
import re
import uuid

from src import config, db
from src.crypto.keygen import (
    generate_private_key_file,
    load_public_key_from_pem,
    fingerprint_from_public_path,
)

CONTROL = re.compile(r"[\x00-\x1f\x7f]")


class RegistryError(ValueError):
    pass


class SignerNotFound(RegistryError):
    pass


def clean(value, label, required=False, limit=100):
    text = CONTROL.sub("", value or "").strip()
    if required and not text:
        raise RegistryError(f"{label} is required.")
    if len(text) > limit:
        raise RegistryError(f"{label} must be at most {limit} characters.")
    return text


def default_fingerprint():
    try:
        return fingerprint_from_public_path(config.PUBLIC_KEY)
    except OSError:
        return None


def view_of(row):
    if row is None:
        return {
            "id": None,
            "name": None,
            "organisation": "",
            "role": "",
            "registered": False,
            "revoked": False,
        }
    return {
        "id": row["id"],
        "name": row["name"],
        "organisation": row["organisation"],
        "role": row["role"],
        "registered": True,
        "revoked": bool(row["revoked_at"]),
    }


def public_view(row):
    view = view_of(row)
    view["fingerprint"] = row["fingerprint"]
    view["created_at"] = row["created_at"]
    return view


def create_signer(owner_key_id, name, organisation, role):
    name = clean(name, "Name", required=True)
    organisation = clean(organisation, "Organisation")
    role = clean(role, "Role")

    if db.count_signers(owner_key_id) >= config.MAX_SIGNERS_PER_KEY:
        raise RegistryError(
            f"An API key can register at most {config.MAX_SIGNERS_PER_KEY} active signers."
        )

    signer_id = uuid.uuid4().hex[:12]
    key_path = os.path.join(config.SIGNERS_DIR, f"{signer_id}.pem")
    fingerprint, public_pem = generate_private_key_file(key_path)

    try:
        return db.add_signer(
            owner_key_id, signer_id, name, organisation, role, fingerprint, public_pem, key_path
        )
    except Exception:
        try:
            os.remove(key_path)
        except OSError:
            pass
        raise


def revoke_signer(owner_key_id, signer_id):
    row = db.get_signer(signer_id)
    if row is None or row["owner_key_id"] != owner_key_id:
        return False
    if not db.revoke_signer(signer_id):
        return False
    try:
        os.remove(row["key_path"])
    except OSError:
        pass
    return True


def signer_for_signing(owner_key_id, signer_id):
    row = db.get_signer(signer_id)
    if (
        row is None
        or row["owner_key_id"] != owner_key_id
        or row["revoked_at"]
        or not os.path.exists(row["key_path"])
    ):
        raise SignerNotFound("Signer not found or not available to this API key.")
    return row


def resolve_key(fingerprint):
    row = db.get_signer_by_fingerprint(fingerprint)
    if row is None:
        return None
    return load_public_key_from_pem(row["public_pem"])


def identity_for(fingerprint):
    row = db.get_signer_by_fingerprint(fingerprint)
    if row is not None:
        return view_of(row)
    if fingerprint and fingerprint == default_fingerprint():
        return view_of(None)
    return None
