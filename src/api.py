import os
import time
import logging
from functools import wraps

from flask import Blueprint, request, jsonify, g, send_from_directory

from src import config, db, service, ratelimit, registry
from src.crypto.formats import ImageError
from src.manifest.builder import source_type_from_key

log = logging.getLogger("castor.api")

bp = Blueprint("api", __name__, url_prefix="/api/v1")

TRUE_VALUES = {"1", "true", "yes", "on"}


def fail(message, status):
    return jsonify({"error": message}), status


def _token():
    token = request.headers.get("X-API-Key", "").strip()
    if token:
        return token
    header = request.headers.get("Authorization", "")
    if header.lower().startswith("bearer "):
        return header[7:].strip()
    return ""


def require_key(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        token = _token()
        if not token:
            return fail("Missing API key. Send it in the X-API-Key header.", 401)
        key = db.authenticate(token)
        if key is None:
            return fail("Invalid or revoked API key.", 401)
        g.api_key = key
        return fn(*args, **kwargs)

    return wrapper


def charge(cost=1):
    info = ratelimit.check(f"key:{g.api_key['id']}", g.api_key["rate_limit"], cost)
    g.rate_info = info
    if not info["allowed"]:
        return ratelimit.deny(info)
    return None


def ip_gate():
    info = ratelimit.check(f"ip:{request.remote_addr}", config.WEB_RATE_LIMIT, 1)
    if info["allowed"]:
        return None
    return ratelimit.deny(info)


@bp.after_request
def attach_rate_headers(resp):
    info = getattr(g, "rate_info", None)
    if info is not None:
        ratelimit.add_headers(resp, info)
    return resp


def _source_type():
    return source_type_from_key(request.form.get("source_type", "camera_capture"))


def _flag(name):
    return request.form.get(name, "").strip().lower() in TRUE_VALUES


def _signer():
    signer_id = request.form.get("signer_id", "").strip()
    if not signer_id:
        return None
    return registry.signer_for_signing(g.api_key["id"], signer_id)


@bp.get("/health")
def health():
    return jsonify({"status": "ok"})


@bp.post("/sign")
@require_key
def sign():
    denied = charge(1)
    if denied:
        return denied

    f = request.files.get("image")
    if f is None or not f.filename:
        return fail("No image uploaded. Send the file in the 'image' form field.", 400)

    try:
        source_type = _source_type()
    except ValueError as exc:
        return fail(str(exc), 400)

    try:
        signer = _signer()
    except registry.SignerNotFound as exc:
        return fail(str(exc), 404)

    try:
        payload = service.sign_upload(
            f,
            source_type,
            "key",
            str(g.api_key["id"]),
            signer=signer,
            stamp_qr=_flag("stamp_qr"),
            base_url=service.public_base(),
        )
    except ImageError as exc:
        return fail(str(exc), 400)
    except Exception:
        log.exception("api sign failed")
        return fail("The image could not be signed because of a server error.", 500)

    payload["download_url"] = f"/api/v1/files/{payload['filename']}"
    return jsonify(payload), 201


@bp.post("/sign/batch")
@require_key
def sign_batch():
    files = [f for f in request.files.getlist("images") if f and f.filename]
    if not files:
        return fail("No images uploaded. Send the files in the 'images' form field.", 400)
    if len(files) > config.MAX_BATCH_FILES:
        return fail(f"A batch can hold at most {config.MAX_BATCH_FILES} images.", 400)

    denied = charge(len(files))
    if denied:
        return denied

    try:
        source_type = _source_type()
    except ValueError as exc:
        return fail(str(exc), 400)

    try:
        signer = _signer()
    except registry.SignerNotFound as exc:
        return fail(str(exc), 404)

    try:
        outcome = service.sign_batch(
            files,
            source_type,
            "key",
            str(g.api_key["id"]),
            signer=signer,
            stamp_qr=_flag("stamp_qr"),
            base_url=service.public_base(),
        )
    except Exception:
        log.exception("api batch failed")
        return fail("The batch could not be completed because of a server error.", 500)

    if not outcome["signed"]:
        return jsonify(outcome), 400

    outcome["download_url"] = f"/api/v1/files/{outcome['zip']}"
    return jsonify(outcome), 201


@bp.post("/verify")
@require_key
def verify():
    denied = charge(1)
    if denied:
        return denied

    f = request.files.get("image")
    if f is None or not f.filename:
        return fail("No image uploaded. Send the file in the 'image' form field.", 400)

    try:
        return jsonify(service.verify_upload(f))
    except ImageError as exc:
        return fail(str(exc), 400)
    except Exception:
        log.exception("api verify failed")
        return fail("The image could not be verified because of a server error.", 500)


@bp.get("/files/<filename>")
@require_key
def files(filename):
    row = db.get_file_by_name(filename)
    if (
        row is None
        or row["owner_type"] != "key"
        or row["owner_id"] != str(g.api_key["id"])
        or row["expires_at"] <= time.time()
    ):
        return fail("File not found or expired.", 404)
    if not os.path.exists(os.path.join(config.SIGNED_FOLDER, row["filename"])):
        return fail("File not found or expired.", 404)
    return send_from_directory(config.SIGNED_FOLDER, row["filename"], as_attachment=True)


@bp.post("/signers")
@require_key
def create_signer():
    denied = charge(1)
    if denied:
        return denied

    data = request.get_json(silent=True)
    body = data if isinstance(data, dict) else request.form

    try:
        row = registry.create_signer(
            g.api_key["id"],
            body.get("name"),
            body.get("organisation"),
            body.get("role"),
        )
    except registry.RegistryError as exc:
        return fail(str(exc), 400)
    except Exception:
        log.exception("signer creation failed")
        return fail("The signer could not be created because of a server error.", 500)

    view = registry.public_view(row)
    view["public_key"] = row["public_pem"]
    return jsonify(view), 201


@bp.get("/signers")
@require_key
def list_signers():
    denied = charge(1)
    if denied:
        return denied
    rows = db.list_signers(g.api_key["id"])
    return jsonify({"signers": [registry.public_view(r) for r in rows]})


@bp.delete("/signers/<signer_id>")
@require_key
def revoke_signer(signer_id):
    denied = charge(1)
    if denied:
        return denied
    if not registry.revoke_signer(g.api_key["id"], signer_id):
        return fail("Signer not found or already revoked.", 404)
    return jsonify({"status": "revoked", "id": signer_id})


@bp.get("/registry")
def public_registry():
    denied = ip_gate()
    if denied:
        return denied
    rows = db.list_signers()
    return jsonify({"signers": [registry.public_view(r) for r in rows]})


@bp.get("/records/<manifest_id>")
def record(manifest_id):
    denied = ip_gate()
    if denied:
        return denied
    view = service.record_view(manifest_id)
    if view is None:
        return fail("Record not found.", 404)
    return jsonify(view)
