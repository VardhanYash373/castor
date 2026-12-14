# CASTOR

**Cryptographic Image Provenance & Tamper Detection**

> *"In a world where seeing is no longer believing, Castor makes the camera's word cryptographically binding."*

Built for CodeBlitz 2026. Current version: **v2.3.2**

---

## What It Does

Castor signs images with ECDSA P-256 and embeds an authenticity manifest in the file's XMP metadata. Anyone can later verify:

- **Origin**: who signed it, when, and the declared source type
- **Integrity**: whether a single pixel changed since signing, and which region changed
- **Key trust**: whether the image was signed with a key the verifier trusts
- **Anchoring**: whether the signature was recorded on a ledger at signing time

---

## Features

### Signing
- Accepts any image format Pillow can decode (JPEG, PNG, TIFF, WebP, BMP, GIF, ICO, PPM, and HEIC/AVIF when `pillow-heif` is installed)
- JPEG, PNG, TIFF and static WebP keep their format. Everything else is signed as a lossless PNG, because XMP cannot be written into it. Animated files are signed as a first-frame PNG with a warning
- Digital source type selector: Camera Capture, Digitised from Film, Composite, AI Generated (IPTC vocabulary)
- EXIF authenticity score (0 to 100) with flags such as "No camera metadata" or "Editing software recorded"
- Optional QR code stamped in the bottom-right corner, linking to a public signature record. It is stamped before hashing, so the signature covers it
- Batch signing: up to 25 images into one ZIP with a `report.json`
- Warns when you re-sign an image that already carries a Castor manifest

### What the signature covers
A versioned canonical payload (`payloadVersion: 2`): manifest ID, timestamp, author, schema, pixel hash, per-tile hashes, source type, key fingerprint and EXIF score. Editing any of them breaks verification. Images signed before v2.3.1 (payload v1) still verify with a warning, and `CASTOR_ALLOW_LEGACY_SIGNATURES=0` rejects them.

### Verification
| Status | Meaning |
|---|---|
| `VALID` | Pixels and signature both verified |
| `TAMPERED` | Pixels changed since signing. A 3x3 grid shows which regions changed |
| `INVALID_SIGNATURE` | Manifest was edited or forged |
| `KEY_MISMATCH` | Signed with a key that is neither the verifier's key nor a registered signer |
| `NO_MANIFEST` | Never signed, or metadata was stripped |
| `MANIFEST_CORRUPT` | Manifest damaged, incomplete, or an unsupported schema or payload version |

Verification also shows the signer's identity, source type, EXIF score, ledger confirmation, and a link to the public record.

### Named signers
- Register a signer (name, organisation, role) through the API. The server generates and holds its keypair, and only the public key is returned
- A signer can only be used by the API key that registered it
- Identity is looked up by key fingerprint, not read from the manifest, so it can't be forged by editing metadata
- Revoking a signer deletes its private key. Old images still verify, with a "signer revoked" warning
- The web UI signs with the default key only
- Signer names are claims made by whoever holds an API key. Castor does not verify that "The Hindu" is really The Hindu, so the operator issuing API keys is the one vouching

### Signature record page
Each signing creates a public record at `/r/<id>`. The QR code points there. The page shows signer, time, source type, EXIF score and ledger status. It cannot see the scanned picture, so it cannot say whether that copy was edited, and it says so. To check a file, upload it to Verify.

### Ledger anchoring
On signing, Castor anchors the SHA-256 digest of the signed payload to the ledger (best-effort, signing succeeds even if the ledger is down). Verify recomputes the digest and looks it up: "confirmed", "not found on the ledger", or "unreachable". The mock ledger is in memory, so anchors vanish on restart. Polygon Amoy is a stub.

### Input handling
- Format detected from file content (magic bytes), not the extension. A mismatch produces a warning
- Clean, specific errors for empty, truncated, corrupt and non-image files
- CMYK and other colour modes are converted to RGB for hashing, with a warning
- Per-file (20 MB) and per-request (120 MB) size limits

### REST API
- `/api/v1` with API keys (`X-API-Key` or `Authorization: Bearer`)
- Keys are stored hashed and managed from the CLI
- Per-key rate limiting shared across gunicorn workers, with `X-RateLimit-*` and `Retry-After` headers
- Owner-scoped file downloads

### Web UI
- Landing page, hexagon action menu (title, Sign, Verify, Gallery as a honeycomb cluster), and Sign, Verify and Gallery pages
- Responsive: single-column layouts on phones, a zigzag hex layout in landscape and on desktop
- Gallery: session-scoped list of recently signed images with Download, Record, Verify and Remove. Entries expire with their files
- Per-IP rate limiting on web endpoints

### Storage and cleanup
- SQLite (WAL mode) for API keys, rate limits, the signed-file registry, signers and records
- Signed files expire after a TTL (1 hour default). A background cleaner removes expired files, orphans, stale uploads, old rate-limit rows and old records

### Security hardening
- The app refuses to start under gunicorn, Docker or Railway without a strong `FLASK_SECRET_KEY`
- Private keys are created with 0600 permissions
- Record pages escape all signer-supplied text

---

## Demo Flow

1. Sign an image in the web UI, pick its source type, leave the QR box ticked
2. Verify the downloaded file: Authentic, with ledger confirmation
3. Scan the QR code on the image to open the signature record
4. Change one pixel with the script below and verify: Tampered, with the changed region highlighted
5. Edit the manifest timestamp and verify: Invalid signature
6. Strip the metadata and verify: No manifest found

---

## Screenshots

### Landing
![Castor landing page](docs/screenshots/01-landing.png)

### Action Menu
Hexagon honeycomb with Sign, Verify and Gallery. On phones the cluster stacks, and on landscape and desktop it switches to a zigzag layout.

![Action menu with Sign, Verify and Gallery hexagons](docs/screenshots/02-action-menu.png)

### Sign Image
Pick a source type, optionally stamp a QR code, and sign one image or a batch.

![Sign image page](docs/screenshots/03-sign.png)

### Verify Image
Upload a signed image to check its pixels, signature, signer and ledger status.

![Verify image page](docs/screenshots/04-verify.png)

### Gallery
Session-scoped list of recently signed images with Download, Record, Verify and Remove.

![Gallery page with a signed image](docs/screenshots/05-gallery.png)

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
echo "FLASK_SECRET_KEY=$(openssl rand -hex 32)" >> .env
python -m src.crypto.keygen
python -m src.ledger.mock_server    # second terminal, or set CASTOR_LEDGER_ANCHOR=0
python -m src.web.app
# http://localhost:5000
```

`python -m src.web.app` runs without a secret (random temporary one, gallery resets on restart). Gunicorn and Docker require it. If `pillow-heif` fails to install on a very new Python, remove it from `requirements.txt`. Only HEIC and AVIF uploads are affected.

---

## REST API

```bash
python -m src.apikeys create mykey --limit 60
python -m src.apikeys list
python -m src.apikeys revoke 1
```

The key is shown once. A batch of N images costs N rate-limit units.

| Method | Route | Auth | Description |
|---|---|---|---|
| `GET` | `/api/v1/health` | none | Liveness check |
| `POST` | `/api/v1/sign` | key | `image`, optional `source_type`, `signer_id`, `stamp_qr` |
| `POST` | `/api/v1/sign/batch` | key | `images` (repeated), same options. Returns a ZIP link |
| `POST` | `/api/v1/verify` | key | `image` |
| `GET` | `/api/v1/files/<filename>` | key | Download a file you signed |
| `POST` | `/api/v1/signers` | key | JSON `name`, `organisation`, `role`. Returns the public key |
| `GET` | `/api/v1/signers` | key | List your signers |
| `DELETE` | `/api/v1/signers/<id>` | key | Revoke a signer |
| `GET` | `/api/v1/registry` | none (IP limited) | Public list of signers |
| `GET` | `/api/v1/records/<id>` | none (IP limited) | Public signature record |

`source_type` is one of `camera_capture`, `digitised_from_film`, `composite`, `ai_generated`.

```bash
KEY=ck_your_key_here

curl -H "X-API-Key: $KEY" -H "Content-Type: application/json" \
  -d '{"name":"Ana Rao","organisation":"The Daily","role":"Photographer"}' \
  http://localhost:5000/api/v1/signers

curl -H "X-API-Key: $KEY" -F image=@photo.png -F signer_id=<id> -F stamp_qr=1 \
  http://localhost:5000/api/v1/sign

curl -H "X-API-Key: $KEY" -o signed.png http://localhost:5000/api/v1/files/<filename>
curl -H "X-API-Key: $KEY" -F image=@signed.png http://localhost:5000/api/v1/verify
```

Exceeding the limit returns `429` with `Retry-After`. Use full paths with `@file` in curl, or it fails with error 26.

---

## Tamper Test Script

Editors usually strip metadata, so change one pixel and copy the manifest back:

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
| `FLASK_SECRET_KEY` | none | **Required** outside the dev server. 16+ random characters (`openssl rand -hex 32`) |
| `CASTOR_ALLOW_INSECURE_SECRET` | `0` | Set `1` to bypass the secret check for throwaway use |
| `PUBLIC_BASE_URL` | request host | Public site URL baked into QR codes. Set it before sharing stamped images |
| `CASTOR_KEYS_DIR` | `keys` | Location of `private.pem` and `public.pem` |
| `CASTOR_SIGNERS_DIR` | `keys/signers` | Named signer private keys |
| `CASTOR_DATA_DIR` | `data` | SQLite database location |
| `CASTOR_DB_PATH` | `data/castor.db` | Database file override |
| `CASTOR_SIGNED_DIR` | `/tmp/castor_signed` | Signed output files |
| `CASTOR_UPLOAD_DIR` | `/tmp/castor_uploads` | Temporary uploads |
| `CASTOR_FILE_TTL` | `3600` | Seconds a signed file is kept |
| `CASTOR_RECORD_DAYS` | `365` | Days a signature record is kept. `0` keeps them forever |
| `CASTOR_CLEANUP_INTERVAL` | `300` | Seconds between cleanup runs |
| `CASTOR_CLEANUP_THREAD` | `1` | `0` disables the background cleaner |
| `CASTOR_MAX_FILE_MB` | `20` | Per-file upload limit |
| `CASTOR_MAX_REQUEST_MB` | `120` | Per-request upload limit |
| `CASTOR_MAX_BATCH_FILES` | `25` | Images per batch |
| `CASTOR_MAX_SIGNERS_PER_KEY` | `20` | Active signers per API key |
| `CASTOR_WEB_RATE_LIMIT` | `30` | Web requests per window, per IP |
| `CASTOR_API_RATE_LIMIT` | `60` | Default limit for new API keys |
| `CASTOR_RATE_WINDOW` | `60` | Rate limit window in seconds |
| `CASTOR_TRUST_PROXY` | `0` | `1` behind a reverse proxy (Railway) so client IPs are correct |
| `CASTOR_LEDGER_ANCHOR` | `1` | `0` disables anchoring on sign |
| `CASTOR_LEDGER_TIMEOUT` | `3` | Ledger call timeout in seconds |
| `CASTOR_ALLOW_LEGACY_SIGNATURES` | `1` | `0` rejects v1-payload images |
| `LEDGER_MODE` | `mock` | `mock` or `polygon` (stub) |
| `MOCK_LEDGER_URL` | `http://localhost:5001` | Mock ledger address |

---

## Deployment

### Option A: Docker (local)
```bash
echo "FLASK_SECRET_KEY=$(openssl rand -hex 32)" >> .env
docker compose up --build
# http://localhost:5000
```
`./keys` and `./data` are volumes, so keys, signer keys, the database and signed files survive restarts. Compose fails fast if `FLASK_SECRET_KEY` is unset. Create an API key in the container:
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
Set `FLASK_SECRET_KEY` and `PUBLIC_BASE_URL` in the dashboard. `railway.toml` already sets `CASTOR_TRUST_PROXY=1` and disables anchoring (no ledger service). Attach volumes for **both** `/app/data` and `/app/keys`, otherwise signer keys vanish on redeploy and their images stop verifying.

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
│   ├── db.py                # SQLite: keys, rate limits, files, signers, records
│   ├── ratelimit.py         # Rate limit headers and 429 responses
│   ├── service.py           # Shared sign / verify / batch / ledger-check logic
│   ├── registry.py          # Named signer registry
│   ├── cleanup.py           # TTL, orphan and record cleanup
│   ├── apikeys.py           # API key CLI
│   ├── api.py               # /api/v1 blueprint
│   ├── pipeline.py          # End-to-end sign / verify pipeline
│   ├── crypto/
│   │   ├── formats.py       # Format detection, validation, normalisation
│   │   ├── keygen.py        # Key generation and fingerprints
│   │   ├── sign.py          # Pixel and tile hashing, versioned payload signing
│   │   └── verify.py        # Verification and status logic
│   ├── manifest/
│   │   ├── builder.py       # Manifest schema v2, source types
│   │   ├── embed.py         # XMP read / write
│   │   ├── exif_score.py    # EXIF authenticity score
│   │   └── qr.py            # QR stamping
│   ├── ledger/
│   │   ├── mock_server.py
│   │   └── client.py
│   └── web/
│       ├── app.py           # Flask web UI and web routes
│       └── record_page.py   # Public signature record page
├── infra/                   # Terraform for AWS EC2
├── tests/
│   ├── conftest.py
│   ├── test_crypto.py
│   ├── test_manifest.py
│   ├── test_pipeline.py
│   ├── test_ledger.py
│   ├── test_build_a.py
│   ├── test_build_b.py
│   ├── test_build_c.py
│   ├── test_v231.py
│   └── test_png/
├── keys/                    # Key pairs and signers/ (gitignored)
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

Tests that need `exiftool` skip automatically when it isn't installed. Tests that build manifests by hand should use `manifest_from_signed` so the signed ID, timestamp, author and payload version reach the verifier.

---

## Tech Stack

| Layer | Tools |
|---|---|
| Language | Python 3.12 (Docker image) |
| Cryptography | `cryptography`: ECDSA P-256, SHA-256 |
| Image I/O | Pillow, optional `pillow-heif`, `qrcode` |
| Metadata | exiftool (XMP) |
| Database | SQLite (WAL mode) |
| Web | Flask + Gunicorn, single-file HTML/CSS/JS UI |
| Ledger | Mock Flask API (Polygon Amoy stub) |
| Containers | Docker + Docker Compose |
| Cloud | Railway / AWS EC2 (Terraform) |
| Tests | pytest |

---

## Security

- Private keys (default and signer) live under `keys/`, are gitignored, and signer keys are created with 0600 permissions. `.env`, `terraform.tfvars`, `data/` and Terraform state are gitignored too
- API keys are stored as SHA-256 hashes, shown once at creation
- The signature covers ID, timestamp, author, schema, pixel and tile hashes, source type, key fingerprint and EXIF score
- Signer identity comes from the registry by fingerprint, never from the manifest
- Gallery downloads are scoped to the browser session, API downloads to the signing key
- Uploads are processed in a temp directory and deleted straight after each request
- Set a strong `FLASK_SECRET_KEY`. The gallery cookie is forgeable otherwise

---

## Known Limitations

- **Recompression:** WhatsApp, Instagram and iMessage recompress images, and screenshots change pixels. Both always verify as Tampered. This is expected today (see the roadmap)
- **Metadata stripping:** Tools that strip XMP remove the manifest, so the image verifies as No manifest found
- **QR is part of the image:** A stamped QR changes pixels in the corner by design. JPEGs are re-encoded at quality 95 when stamped, and images under 240 px on the short side skip the QR
- **Signer names are claims:** Nothing verifies real-world identity. The operator issuing API keys vouches
- **Ledger:** The mock ledger is in memory, so anchors vanish on restart. Polygon Amoy is a stub, so there is no durable external proof yet. Batches make one ledger call per image
- **Signer keys at rest:** Signer private keys are plain PEM files. Anyone with shell access to the container can read them. Mount `keys/` read-only where possible
- **Pre-v2.3.1 images:** They verify with a warning that timestamp, ID and author are not protected
- **Pre-v2.0.0 images:** Schema v1 reports Manifest unreadable
- **Large batches:** Gunicorn's 120s timeout can be exceeded by many large images. Raise `--timeout` in `docker-entrypoint.sh`
- **Rate limits on Railway:** Without `CASTOR_TRUST_PROXY=1`, every visitor appears as one IP
- **Docs:** `docs/architecture.md` still describes v1

---

## Roadmap

### Next patches (v2.3.x)
- Encrypt signer private keys at rest with a master key from an environment variable
- Set an explicit Pillow pixel limit and move large batches to a background job with a progress endpoint
- Wire up Polygon Amoy anchoring (needs a wallet and RPC URL), storing the tx hash on the record
- GitHub Actions running pytest with exiftool installed
- Non-root Docker user and a container healthcheck
- Rewrite `docs/architecture.md` for v2.3

### AI image detection (planned, next feature)
- **SynthID-style AI watermark detector:** check uploads for invisible AI-generation watermarks and show an "AI-generated: detected / not detected / unknown" result beside the signature check
- **Honest scope:** detection depends on what detectors are accessible. SynthID detection for images is operated by Google, so the plan is an adapter interface with pluggable detector backends, not a model Castor trains itself. A negative result will read "not detected", never "authentic", because most generators don't watermark at all
- **Cross-checks:** flag images signed as "Camera Capture" that carry an AI watermark, and show the detector result on the record page and API response
- **Fallbacks:** also read C2PA and IPTC AI-generated markers already embedded in files

### v2.4.0
- **Recompression-tolerant verify:** perceptual hash with a separate "recompressed copy, visually matches signed original" status and similarity score, clearly distinct from VALID
- **Verify against a record:** upload an image to its record page and compare against the stored hash, recovering files whose metadata was stripped
- **Published public keys and an offline verifier:** `/.well-known` key publishing, a standalone verify script that needs only a public key, key rotation with a trusted key set
- **RFC 3161 trusted timestamps:** provable "signed no later than" without a blockchain
- **Provenance chain:** link the parent manifest when a signed image is edited and re-signed (similar to C2PA ingredients)
- **Tamper heatmap overlay** with an adaptive grid instead of the fixed 3x3
- **API maturity:** key scopes (sign-only or verify-only), an OpenAPI page, per-key usage stats, webhooks

### Later
- **C2PA interoperability:** read and write real C2PA manifests so Content Credentials show up in Verify
- **Postgres** once the app runs on more than one container
- **Camera SDK:** sign at capture time on Android and iOS

### Done
DigitalSourceType selector, EXIF authenticity score, tile diff on tamper, NO MANIFEST / KEY MISMATCH / MANIFEST CORRUPT statuses, magic-byte checks and clean errors, all-format support, REST API with keys and rate limiting, SQLite, batch sign, `/tmp` cleanup, signed image gallery, QR on signed images, named signers, signature record page, signed timestamp/ID/author, ledger anchoring (mock), secret key guard, re-sign warning, responsive hex-menu UI.

---

## Standards

`digitalSourceType` mirrors the **C2PA / IPTC vocabulary** used by Adobe, BBC and Microsoft. The architecture is upgradeable to full C2PA compliance.

See [`docs/architecture.md`](docs/architecture.md) for system design and deployment diagrams (v1, pending rewrite).

## License

MIT

