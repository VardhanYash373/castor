# CASTOR

**Cryptographic Image Provenance & Tamper Detection**

> *"In a world where seeing is no longer believing, Castor makes the camera's word cryptographically binding."*

Current version: **v2.2.0**

---

## What It Does

Castor signs images with ECDSA P-256 and embeds an authenticity manifest in the file's XMP metadata. Anyone can later verify:

- **Origin**: who signed it, when, and the declared source type
- **Integrity**: whether a single pixel changed since signing, and which region of the image changed
- **Key trust**: whether the image was signed with the key the verifier trusts

---

## Features

### Signing
- Accepts any image format Pillow can decode (JPEG, PNG, TIFF, WebP, BMP, GIF, ICO, PPM, and HEIC/AVIF when `pillow-heif` is installed)
- JPEG, PNG, TIFF and static WebP keep their format. Every other format is signed as a lossless PNG, because XMP cannot be written into it. Animated files are signed as a first-frame PNG with a warning
- Digital source type selector: Camera Capture, Digitised from Film, Composite, AI Generated (IPTC vocabulary)
- EXIF authenticity score (0 to 100) with flags such as "No camera metadata" or "Editing software recorded"
- The signature covers a canonical payload: pixel hash, tile hashes, source type, key fingerprint and EXIF score, so none of them can be edited without breaking verification
- Batch signing: up to 25 images into one ZIP with a `report.json`

### Verification
Distinct, specific statuses:

| Status | Meaning |
|---|---|
| `VALID` | Pixels and signature both verified |
| `TAMPERED` | Pixels changed since signing. A 3x3 grid shows which regions changed |
| `INVALID_SIGNATURE` | Manifest was edited or forged |
| `KEY_MISMATCH` | Signed with a different key than the verifier trusts |
| `NO_MANIFEST` | Never signed, or metadata was stripped |
| `MANIFEST_CORRUPT` | Manifest damaged, incomplete, or an unsupported schema version |

### Input handling
- Format detected from file content (magic bytes), not the extension. A mismatch produces a warning
- Clean, specific errors for empty, truncated, corrupt and non-image files
- CMYK and other colour modes are converted to RGB for hashing, with a warning
- Per-file size limit (20 MB default) and per-request limit

### REST API
- `/api/v1` with API keys (`X-API-Key` or `Authorization: Bearer`)
- Keys are stored hashed in SQLite and managed from the CLI
- Per-key rate limiting shared across gunicorn workers, with `X-RateLimit-*` and `Retry-After` headers
- Owner-scoped file downloads

### Web UI
- Sign (single or multi-select), Verify, and Gallery pages
- Gallery: session-scoped list of recently signed images with Download, Verify and Remove. Entries expire with their files
- Per-IP rate limiting on the web endpoints

### Storage and cleanup
- SQLite for API keys, rate limits and the signed-file registry
- Signed files expire after a TTL (1 hour default). A background cleaner removes expired files, orphaned files, stale uploads and old rate-limit rows


## Demo Flow

1. Sign an image in the web UI and pick its source type
2. Verify the downloaded file and confirm Authentic
3. Change one pixel in an editor, or with the script below
4. Verify the tampered file: Tampered, with the changed region highlighted
5. Strip the metadata and verify again: No manifest found

---

## Quick Start (Local)

```bash
git clone https://github.com/VardhanYash373/castor.git
cd castor
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
```

Install exiftool:

```bash
sudo apt install libimage-exiftool-perl      # Ubuntu / WSL2
sudo pacman -S perl-image-exiftool           # Arch
brew install exiftool                        # macOS
```

Then:

```bash
cp .env.example .env
python -m src.crypto.keygen
python -m src.web.app
# http://localhost:5000
```

If `pillow-heif` fails to install on a very new Python, remove it from `requirements.txt`. Only HEIC and AVIF uploads are affected.

---

## REST API

Create a key:

```bash
python -m src.apikeys create mykey --limit 60
python -m src.apikeys list
python -m src.apikeys revoke 1
```

The key is shown once and cannot be recovered. The limit is requests per window (60 seconds by default). A batch of N images costs N units.

| Method | Route | Description |
|---|---|---|
| `GET` | `/api/v1/health` | Liveness check, no key needed |
| `POST` | `/api/v1/sign` | Form fields: `image`, optional `source_type` |
| `POST` | `/api/v1/sign/batch` | Form fields: `images` (repeated), optional `source_type`. Returns a ZIP link |
| `POST` | `/api/v1/verify` | Form field: `image` |
| `GET` | `/api/v1/files/<filename>` | Download a file you signed. Owner only |

`source_type` is one of `camera_capture`, `digitised_from_film`, `composite`, `ai_generated`.

```bash
KEY=ck_your_key_here

curl -H "X-API-Key: $KEY" -F image=@photo.png -F source_type=composite \
  http://localhost:5000/api/v1/sign

curl -H "X-API-Key: $KEY" -F images=@a.png -F images=@b.bmp \
  http://localhost:5000/api/v1/sign/batch

curl -H "X-API-Key: $KEY" -o signed.png \
  http://localhost:5000/api/v1/files/<filename>

curl -H "X-API-Key: $KEY" -F image=@signed.png \
  http://localhost:5000/api/v1/verify
```

Exceeding the limit returns `429` with a `Retry-After` header.

---

## Tamper Test Script

Editors usually strip metadata, so to test tile detection, change one pixel and copy the manifest back:

```bash
python -c "
from PIL import Image
im = Image.open('signed.png').convert('RGB')
im.putpixel((290, 290), (255, 0, 0))
im.save('tampered.png')
"
exiftool -TagsFromFile signed.png -XMP:All -overwrite_original tampered.png
```

Verifying `tampered.png` highlights only the bottom-right tile.

---

## Configuration

All settings are environment variables, read in `src/config.py`.

| Variable | Default | Purpose |
|---|---|---|
| `FLASK_SECRET_KEY` | `dev-secret` | Signs the gallery session cookie. Set a real value in production |
| `CASTOR_KEYS_DIR` | `keys` | Location of `private.pem` and `public.pem` |
| `CASTOR_DATA_DIR` | `data` | SQLite database location |
| `CASTOR_DB_PATH` | `data/castor.db` | Database file override |
| `CASTOR_SIGNED_DIR` | `/tmp/castor_signed` | Signed output files |
| `CASTOR_UPLOAD_DIR` | `/tmp/castor_uploads` | Temporary uploads |
| `CASTOR_FILE_TTL` | `3600` | Seconds a signed file is kept |
| `CASTOR_CLEANUP_INTERVAL` | `300` | Seconds between cleanup runs |
| `CASTOR_CLEANUP_THREAD` | `1` | Set `0` to disable the background cleaner |
| `CASTOR_MAX_FILE_MB` | `20` | Per-file upload limit |
| `CASTOR_MAX_REQUEST_MB` | `120` | Per-request upload limit |
| `CASTOR_MAX_BATCH_FILES` | `25` | Images per batch |
| `CASTOR_WEB_RATE_LIMIT` | `30` | Web requests per window, per IP |
| `CASTOR_API_RATE_LIMIT` | `60` | Default limit for new API keys |
| `CASTOR_RATE_WINDOW` | `60` | Rate limit window in seconds |
| `CASTOR_TRUST_PROXY` | `0` | Set `1` behind a reverse proxy (Railway) so client IPs are correct |
| `LEDGER_MODE` | `mock` | `mock` or `polygon` |
| `MOCK_LEDGER_URL` | `http://localhost:5001` | Mock ledger address |

---

## Deployment

### Option A: Docker (local)
```bash
docker compose up --build
# http://localhost:5000
```
`./keys` and `./data` are mounted as volumes, so keys, the database and signed files survive restarts. Create an API key inside the container:
```bash
docker compose exec castor python -m src.apikeys create mykey
```

### Option B: Railway
```bash
npm install -g @railway/cli
railway login
railway init
railway up
```
Set `FLASK_SECRET_KEY` in the Railway dashboard. `CASTOR_TRUST_PROXY=1` is already set in `railway.toml`. Attach a volume for `/app/data` if you want the database and gallery to persist across deploys.

### Option C: AWS EC2 via Terraform (free tier)
```bash
cd infra/
cp terraform.tfvars.example terraform.tfvars
terraform init
terraform apply
terraform destroy
```
Terraform creates a `t3.micro` instance, installs Docker, clones the repo and starts the app.

---

## Project Structure

```
castor/
├── src/
│   ├── config.py            # Environment-driven settings
│   ├── db.py                # SQLite: API keys, rate limits, file registry
│   ├── ratelimit.py         # Rate limit headers and 429 responses
│   ├── service.py           # Shared sign / verify / batch logic
│   ├── cleanup.py           # TTL and orphan cleanup
│   ├── apikeys.py           # API key CLI
│   ├── api.py               # /api/v1 blueprint
│   ├── pipeline.py          # End-to-end sign / verify pipeline
│   ├── crypto/
│   │   ├── formats.py       # Format detection, validation, normalisation
│   │   ├── keygen.py        # Key generation and fingerprints
│   │   ├── sign.py          # Pixel and tile hashing, payload signing
│   │   └── verify.py        # Verification and status logic
│   ├── manifest/
│   │   ├── builder.py       # Manifest schema v2, source types
│   │   ├── embed.py         # XMP read / write
│   │   └── exif_score.py    # EXIF authenticity score
│   ├── ledger/
│   │   ├── mock_server.py
│   │   └── client.py
│   └── web/
│       └── app.py           # Flask web UI and web routes
├── infra/                   # Terraform for AWS EC2
├── tests/
│   ├── conftest.py
│   ├── test_crypto.py
│   ├── test_manifest.py
│   ├── test_pipeline.py
│   ├── test_ledger.py
│   ├── test_build_a.py
│   └── test_build_b.py
├── keys/                    # Generated key pairs (gitignored)
├── data/                    # SQLite database (gitignored)
├── docs/architecture.md
├── Dockerfile
├── docker-compose.yml
├── docker-entrypoint.sh
├── railway.toml
├── .env.example
├── requirements.txt
└── README.md
```

---

## CLI Reference

```bash
python -m src.crypto.keygen
python -m src.crypto.sign <image> keys/private.pem
python -m src.crypto.verify <image> keys/public.pem

python -m src.pipeline sign   <image> keys/private.pem [camera_capture|digitised_from_film|composite|ai_generated]
python -m src.pipeline verify <image> keys/public.pem

python -m src.apikeys create <name> [--limit N]
python -m src.apikeys list
python -m src.apikeys revoke <id>

python -m src.cleanup
python -m src.ledger.mock_server
python -m src.web.app
```

---

## Running Tests

```bash
python -m pytest tests/ -v
```

Tests that need `exiftool` are skipped automatically when it is not installed. `tests/test_ledger.py` starts the mock ledger on port 5001 by itself.

---

## Tech Stack

| Layer | Tools |
|---|---|
| Language | Python 3.12 (Docker image) |
| Cryptography | `cryptography`: ECDSA P-256, SHA-256 |
| Image I/O | Pillow, optional `pillow-heif` |
| Metadata | exiftool (XMP) |
| Database | SQLite (WAL mode) |
| Web | Flask + Gunicorn |
| Ledger | Mock Flask API (Polygon Amoy stub) |
| Containers | Docker + Docker Compose |
| Cloud | Railway / AWS EC2 (Terraform) |
| Tests | pytest |

---

## Security

- Private keys live in `keys/` and are gitignored. `.env`, `terraform.tfvars`, `data/` and Terraform state are gitignored too
- API keys are stored as SHA-256 hashes. The plaintext is shown once at creation
- The signature covers pixel hash, tile hashes, source type, key fingerprint and EXIF score
- Gallery downloads are scoped to the browser session. API downloads are scoped to the key that signed the file
- Uploads are processed in a temp directory and deleted straight after each request
- Set a strong `FLASK_SECRET_KEY` outside local development

---

## Known Limitations

- **Recompression:** WhatsApp, Instagram and iMessage recompress images, and screenshots change pixels. Both always verify as Tampered. This is expected behaviour
- **Metadata stripping:** Tools that strip XMP remove the manifest, so the image verifies as No manifest found
- **Schema change:** Images signed before v2.0.0 use schema v1 and report Manifest unreadable
- **Re-signing:** Signing an already signed image replaces its manifest without warning, and each signature is unique (new ID and timestamp)
- **Ledger:** The mock ledger server and client exist, but signing does not anchor yet. The UI shows "Not anchored". Polygon Amoy is a stub
- **Private key in container:** Anyone with shell access to the container can read `keys/private.pem`. Mount it read-only in production
- **Gunicorn timeout:** The default is 120 seconds. Very large batches may need a higher `--timeout` in `docker-entrypoint.sh`
- **Rate limit on Railway:** Without `CASTOR_TRUST_PROXY=1`, every visitor appears as one IP

---

## Roadmap

Planned next:

- **QR code on signed image:** a corner QR linking to a record page for the signed image, so a phone can check signer, time and ledger status
- **Named signers:** tie key pairs to identities (name, organisation, role). The verifier shows "Signed by: ..." from a registry

Later:

- **Ledger anchoring:** wire the ledger client into signing and show the transaction on the manifest
- **Camera SDK:** sign at capture time on Android and iOS

Done: DigitalSourceType selector, EXIF authenticity score, tile diff on tamper, NO MANIFEST and KEY MISMATCH statuses, magic-byte checks and clean errors, REST API with keys and rate limiting, batch sign, `/tmp` cleanup, signed image gallery.

---

## Standards

`digitalSourceType` mirrors the **C2PA / IPTC vocabulary** used by Adobe, BBC and Microsoft. The architecture is upgradeable to full C2PA compliance.

See [`docs/architecture.md`](docs/architecture.md) for the system design and deployment diagrams. That file still describes v1, so it needs updating separately.

## License

MIT
