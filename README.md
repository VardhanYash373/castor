# CASTOR

**Cryptographic Image Provenance & Tamper Detection**

> *"In a world where seeing is no longer believing, Castor makes the camera's word cryptographically 
> binding."*

**Current release: v2.1.0 (tested and working).**

---

## What It Does

Castor cryptographically signs JPEG and PNG images and embeds an authenticity manifest in the file's XMP metadata. Anyone can later verify:

- **Origin**: which key signed it and when
- **Integrity**: whether a single pixel has changed since signing
- **Declared source**: the digital source type, covered by the signature so it cannot be edited
- **Anchoring**: a timestamped record on a mock ledger (Polygon Amoy is stubbed)

Only pixel content is hashed. Metadata edits do not break the pixel hash, but edits to signed manifest fields break the signature.

### Signed canonical payload

The signature covers a canonical payload made of:

- pixel hash
- digital source type
- tile hashes (3x3 grid)
- public key fingerprint

The payload is serialised as JSON with sorted keys and compact separators so signer and verifier produce identical bytes. Editing the source type or any tile hash in the manifest invalidates the signature.

Images signed before v2.1.0 do not verify. Re-sign them.

### Key fingerprint and KEY MISMATCH

ECDSA alone cannot distinguish a wrong key from a forged signature. The manifest stores the SHA-256 fingerprint of the signer's public key (over its DER SubjectPublicKeyInfo encoding), and that fingerprint is part of the signed payload.

| Condition | Status |
|---|---|
| Manifest fingerprint differs from the verifier's public key | `KEY_MISMATCH` |
| Fingerprint matches but signature check fails | `INVALID_SIGNATURE` |
| Signature valid but current pixels differ from the signed hash | `TAMPERED` |
| All checks pass | `VALID` |

Verification order: fingerprint, signature, then pixels.

### Formats

JPEG and PNG are both supported. CMYK images are converted to RGB before hashing, and the sign response includes a warning that the conversion happened. The UI shows the warning next to the result.

---

## Demo Flow

1. Open the web UI and click through to Sign
2. Upload a clean JPEG or PNG and sign it, which downloads a signed copy
3. Edit one pixel in any image editor and save
4. Upload the edited file to Verify
5. The tamper alert fires with expected vs. actual hash

---

## Quick Start (Local)

```bash
git clone https://github.com/VardhanYash373/castor.git
cd castor
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
sudo apt install libimage-exiftool-perl
cp .env.example .env
python -m src.crypto.keygen
python -m src.web.app
```

Open http://localhost:5000. `exiftool` is a system dependency and must be on `PATH`.

---

## Configuration

| Variable | Default | Purpose |
|---|---|---|
| `FLASK_SECRET_KEY` | `dev-secret` | Flask session secret, always override in production |
| `FLASK_PORT` | `5000` | Port for `python -m src.web.app` |
| `LEDGER_MODE` | `mock` | `mock` or `polygon` (polygon is not implemented yet) |
| `MOCK_LEDGER_URL` | `http://localhost:5001` | Mock ledger base URL |
| `MOCK_LEDGER_PORT` | `5001` | Port for `python -m src.ledger.mock_server` |

---

## Deployment

### Option A: Docker (local)

```bash
docker compose up --build
```

Serves the app on http://localhost:5000 and the mock ledger on port 5001. `./keys` is mounted so key pairs persist across restarts. If no keys exist, the entrypoint generates an ephemeral pair and warns you. Because the fingerprint is bound into every signature, losing the keys means previously signed images report `KEY_MISMATCH` against the new pair.

### Option B: Railway

```bash
npm install -g @railway/cli
railway login
railway init
railway up
```

Railway builds from the `Dockerfile` and runs `docker-entrypoint.sh`. Set `FLASK_SECRET_KEY` in the Railway dashboard. Without a persistent volume for `keys/`, keys regenerate on each deploy.

### Option C: AWS EC2 via Terraform

```bash
cd infra/
cp terraform.tfvars.example terraform.tfvars
terraform init
terraform apply
terraform destroy
```

Set `repo_url` and `flask_secret_key` in `terraform.tfvars` before applying. Terraform provisions a `t3.micro` instance, installs Docker, clones the repo and launches the app. `terraform destroy` removes everything.

---

## Project Structure

```
castor/
├── src/
│   ├── crypto/
│   │   ├── formats.py
│   │   ├── keygen.py
│   │   ├── payload.py
│   │   ├── sign.py
│   │   └── verify.py
│   ├── manifest/
│   │   ├── builder.py
│   │   ├── embed.py
│   │   └── exif_score.py
│   ├── ledger/
│   │   ├── client.py
│   │   └── mock_server.py
│   ├── web/
│   │   ├── __init__.py
│   │   ├── app.py
│   │   ├── app2.py
│   │   └── staticapp.py
│   ├── pipeline.py
│   └── validation.py
├── tests/
│   ├── test_png/
│   │   └── test_png.py
│   ├── test_build_a.py
│   ├── test_crypto.py
│   ├── test_ledger.py
│   ├── test_manifest.py
│   ├── test_pipeline.py
│   ├── test_validation.py
│   └── test_web_validation.py
├── infra/
│   ├── main.tf
│   ├── outputs.tf
│   ├── terraform.tfvars.example
│   ├── user_data.sh.tpl
│   └── variables.tf
├── keys/
│   ├── private.pem
│   └── public.pem
├── samples/
│   └── anime-horizon.jpg
├── docs/
│   └── architecture.md
├── Dockerfile
├── docker-compose.yml
├── docker-entrypoint.sh
├── railway.toml
├── requirements.txt
├── .env.example
├── .dockerignore
├── .gitignore
└── README.md
```

`keys/` is generated by `python -m src.crypto.keygen` and is gitignored. `infra/` also holds `terraform.tfvars` and state files locally, all gitignored.

| Module | Role |
|---|---|
| `crypto/formats.py` | Image format detection and RGB normalisation |
| `crypto/keygen.py` | ECDSA P-256 key generation, loading and fingerprinting |
| `crypto/payload.py` | Canonical signed payload construction |
| `crypto/sign.py` | Pixel and tile hashing, payload signing |
| `crypto/verify.py` | Fingerprint, signature and pixel verification |
| `manifest/builder.py` | Manifest builder (`chain-of-trust/v2`) |
| `manifest/embed.py` | Manifest embed/read in XMP via exiftool |
| `manifest/exif_score.py` | EXIF authenticity scoring |
| `ledger/` | Mock ledger server and client with a Polygon stub |
| `pipeline.py` | End-to-end `sign_and_embed` and `verify_signed_image` |
| `validation.py` | Upload and input validation |
| `web/app.py` | Main Flask UI with `/sign`, `/verify`, `/download/<file>` |
| `web/app2.py` | Alternate UI variant (dark/orange theme) |
| `web/staticapp.py` | Alternate single-page UI variant |

---

## Manifest Schema (`chain-of-trust/v2`)

```json
{
  "schema": "chain-of-trust/v2",
  "id": "<uuid4>",
  "timestamp": "<ISO-8601 UTC>",
  "author": "chain-of-trust",
  "image": {
    "path": "<original path>",
    "digitalSourceType": "<C2PA/IPTC URI>"
  },
  "integrity": {
    "algorithm": "sha256",
    "pixelHash": "<64-char hex>",
    "tileGrid": "3x3",
    "tileHashes": ["<64-char hex>", "... 9 total"]
  },
  "signer": {
    "keyFingerprint": "<64-char hex SHA-256 of public key DER>"
  },
  "signature": {
    "algorithm": "ecdsa-p256",
    "value": "<base64 DER>"
  },
  "ledger": {
    "anchored": false,
    "txHash": null,
    "provider": null
  }
}
```

Signed fields: `pixelHash`, `digitalSourceType`, `tileHashes`, `keyFingerprint`. Not signed: `id`, `timestamp`, `author`, `image.path`, `ledger`.

---

## How Hashing Works

Images are normalised to RGB before hashing so the digest depends only on visual content:

- JPEG, including CMYK, is converted to RGB (CMYK adds a warning to the response)
- PNG with alpha is composited onto white, then converted to RGB
- PNG without alpha is converted directly to RGB
- Any other format is rejected with a clear error

---

## CLI Reference

```bash
python -m src.crypto.keygen
python -m src.crypto.sign <image> keys/private.pem
python -m src.pipeline sign   <image> keys/private.pem
python -m src.pipeline verify <image> keys/public.pem
python -m src.ledger.mock_server
python -m src.web.app
```

---

## Running Tests

```bash
python -m pytest tests/ -v
```

Tests that touch XMP require `exiftool` and are skipped without it. Ledger tests start the mock server on port 5001.

---

## Tech Stack

| Layer | Tools |
|---|---|
| Language | Python 3.12+ |
| Cryptography | `cryptography` (ECDSA P-256, SHA-256) |
| Image I/O | Pillow |
| Metadata | exiftool via subprocess |
| Ledger | Mock Flask API, Polygon Amoy via `web3.py` (stub) |
| Web UI | Flask + Gunicorn |
| Containers | Docker + Docker Compose |
| Cloud deploy | Railway, AWS EC2 (Terraform) |
| Config | `python-dotenv` |
| Tests | pytest |

---

## Security

- Private keys live in `keys/`, gitignored and excluded from the Docker image via `.dockerignore`
- `.env`, `terraform.tfvars` and Terraform state are gitignored
- Uploads are stored in `/tmp/castor_uploads` and deleted after each request
- Upload size is capped at 20 MB

---

## Standards

`digitalSourceType` mirrors the C2PA / IPTC vocabulary used by Adobe, BBC and Microsoft. The architecture can be upgraded to full C2PA compliance.

See [`docs/architecture.md`](docs/architecture.md) for full system design.

---

## Known Limitations & Edge Cases

### Handled

- Wrong key is reported as `KEY_MISMATCH`, not `INVALID_SIGNATURE`
- Edits to source type or tile hashes in the manifest invalidate the signature
- CMYK JPEGs are converted to RGB with a warning
- PNG transparency is composited onto white so hashes are stable
- Unsupported formats are rejected by content, not by extension
- Uploads over 20 MB are rejected
- Temporary upload files are always cleaned up

### Open: input handling

- Corrupted or empty images surface as a generic error rather than a clean message
- Animated GIF or WebP renamed to `.jpg` is rejected, but the message is not user-friendly

### Open: signing

- Re-signing an already signed image silently overwrites its manifest and should warn
- Signing twice yields different but both-valid signatures, since the UUID and timestamp differ
- A failed signing may leave a partial output file with no cleanup
- Tools that strip XMP remove the manifest silently
- The sign pipeline does not yet call the ledger client, so anchoring is not performed during signing
- `id`, `timestamp` and `author` are not covered by the signature

### Open: verification

- Recompression by WhatsApp, Instagram or iMessage changes pixels and always reports TAMPERED
- Screenshots of signed images are reported TAMPERED
- An image with no manifest returns `INVALID_SIGNATURE` instead of a distinct `NO_MANIFEST` status
- A corrupted manifest JSON returns a parse error rather than a clean status

### Open: infrastructure

- `/tmp/castor_signed` is never cleaned and will fill the disk on a busy server
- Signed files vanish on container restart, so download links 404
- Very large images may exceed the 120 s gunicorn timeout
- There is no rate limiting on `/sign` and `/verify`
- Keys should be mounted read-only in production

---

## Roadmap

- **EXIF Authenticity Score**: score camera make, GPS, thumbnail and exposure plausibility, and flag missing EXIF as possible synthetic origin
- **DigitalSourceType Selector**: the source type is already signed, so what remains is letting the signer choose Camera Capture, Composite or AI Generated and showing it prominently on verify
- **Tamper Region Diff**: tile hashes are already signed, so what remains is comparing them on verify and showing which regions changed
- **Signed Image Gallery**: verify recently signed images in-session without re-uploading
- **QR Code on Signed Image**: link to a verify URL so a phone can check an image
- **Batch Sign**: sign multiple images and download as a zip
- **Named Signers**: tie keys to identities such as news orgs and courts via a public key registry
- **REST API**: `/api/sign` and `/api/verify` with API keys for CMS and camera integrations
- **Camera SDK**: sign at capture time on Android and iOS

---

## License

MIT
