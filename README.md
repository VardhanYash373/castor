# CASTOR

**Cryptographic Image Provenance & Tamper Detection**

> *"In a world where seeing is no longer believing, Castor makes the camera's word cryptographically binding."*

Built for CodeBlitz 2026.

---

## What It Does

Castor cryptographically signs JPEG images and embeds an authenticity manifest directly into the file's XMP metadata. Anyone can later verify:

- **Origin** — who signed it and when
- **Integrity** — whether a single pixel has changed since signing
- **Anchoring** — an immutable timestamped record on a mock or on-chain ledger

---

## Demo Flow

1. Upload a clean JPEG via the web UI
2. Sign & embed manifest — downloads a signed JPEG
3. Tamper the image in any editor (paint one pixel)
4. Upload the tampered file to Verify
5. Tamper alert fires immediately

---

## Quick Start (Local)

```bash
git clone https://github.com/VardhanYash373/castor.git
cd castor
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
sudo apt install libimage-exiftool-perl   # Ubuntu/WSL2

cp .env.example .env
python -m src.crypto.keygen
python -m src.web.app
# → http://localhost:5000
```

---

## Deployment

### Option A — Docker (local)
```bash
docker compose up --build
# → http://localhost:5000
```

### Option B — Railway (live in 10 min)
```bash
npm install -g @railway/cli
railway login
railway init
railway up
# → public HTTPS URL printed on completion
```
Set `FLASK_SECRET_KEY` in the Railway dashboard environment variables.

### Option C — AWS EC2 via Terraform (free tier)
```bash
cd infra/
cp terraform.tfvars.example terraform.tfvars
# Edit terraform.tfvars — set repo_url and flask_secret_key

terraform init
terraform apply
# → prints your app URL and SSH command

# Tear down when done
terraform destroy
```

Terraform spins up a `t3.micro` EC2 instance (AWS free tier), installs Docker, clones the repo, and launches the app automatically. `terraform destroy` kills everything cleanly.

---

## Project Structure

```
castor/
├── src/
│   ├── crypto/          # Stage 1 — keygen, sign, verify
│   │   ├── keygen.py
│   │   ├── sign.py
│   │   └── verify.py
│   ├── manifest/        # Stage 2 — manifest builder + XMP embed
│   │   ├── builder.py
│   │   └── embed.py
│   ├── pipeline.py      # Stage 3 — end-to-end sign/verify pipeline
│   ├── ledger/          # Stage 4 — mock ledger API + client
│   │   ├── mock_server.py
│   │   └── client.py
│   └── web/             # Stage 5 — Flask web UI
│       └── app.py
├── infra/               # Terraform — AWS EC2 deploy
│   ├── main.tf
│   ├── variables.tf
│   ├── outputs.tf
│   ├── user_data.sh.tpl
│   └── terraform.tfvars.example
├── tests/
│   ├── test_crypto.py
│   ├── test_manifest.py
│   ├── test_ledger.py
│   └── test_pipeline.py
├── keys/                # Generated key pairs (gitignored)
├── samples/             # Sample JPEGs for testing
├── docs/
│   └── architecture.md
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
# Generate keys
python -m src.crypto.keygen

# Sign (low-level)
python -m src.crypto.sign <image.jpg> keys/private.pem

# Verify (low-level)
python -m src.crypto.verify <image.jpg> <hash> <signature> keys/public.pem

# Full pipeline
python -m src.pipeline sign   <image.jpg> keys/private.pem
python -m src.pipeline verify <image.jpg> keys/public.pem

# Mock ledger server
python -m src.ledger.mock_server

# Web UI
python -m src.web.app
```

---

## Running Tests

```bash
python -m pytest tests/ -v
```

33 tests total — 24 pure Python, 9 require `exiftool`.

---

## Tech Stack

| Layer | Tools |
| - - - | - - - |
| Language | Python 3.12 |
| Cryptography | `cryptography` — ECDSA P-256 |
| Image I/O | Pillow |
| Metadata | PyExifTool |
| Ledger | Mock Flask API / Polygon Amoy via `web3.py` |
| Web UI | Flask + Gunicorn |
| Containerisation | Docker + Docker Compose |
| Cloud deploy | Railway / AWS EC2 (Terraform) |
| Config | `python-dotenv` |
| Tests | pytest |

---

## Security

- Private keys live in `keys/` — gitignored, never committed
- `.env` and `terraform.tfvars` — gitignored, never committed
- Terraform state files — gitignored (may contain sensitive output values)
- Images are processed in `/tmp` and deleted after each request

---

## Standards

`digitalSourceType` mirrors **C2PA / IPTC vocabulary** used by Adobe, BBC, and Microsoft. Architecture is production-upgradeable to full C2PA compliance with zero friction.

See [`docs/architecture.md`](docs/architecture.md) for full system design and deployment diagrams.

---

## Edge-Cases

### Input / File Handling 
#### - JPEG with wrong extension — file named .png but is actually a JPEG, or vice versa. Should validate by magic bytes not just extension.
#### - Corrupted JPEG — Pillow will throw, needs graceful error message not a 500.
- Extremely large file — no file size limit currently, could OOM the container or timeout gunicorn's 120s.
- Empty file — 0 bytes uploaded, will crash Pillow.
- Animated GIF or WebP disguised as JPEG — magic bytes check would catch this.
#### - CMYK JPEG — some camera JPEGs are CMYK not RGB, Pillow converts but silently changes pixel values, hash would differ on re-verify

### Signing Edge Cases

- Same image signed twice — produces two different signatures (UUID, timestamp differ) — both valid but confusing. Not a bug, just worth knowing
- Image already signed — signing a signed image overwrites the manifest silently. Should warn the user
- Signing fails but file is partially written — the signed output exists but is corrupt. No cleanup currently
- EXIF stripping — some tools strip all metadata including XMP on save. The manifest disappears silently. Should document this

### Verification Edge Cases

- Image re-saved by WhatsApp/Instagram/iMessage — these platforms recompress JPEGs, changing pixel data, always triggers TAMPERED. Expected behaviour but users won't understand why.
- Screenshot of a signed image — pixels change, TAMPERED fires. Correct but surprising.
#### - Unsigned image uploaded to verify — currently returns INVALID_SIGNATURE which is confusing. Should say NO MANIFEST FOUND as a distinct status.
- Manifest JSON corrupted in XMP — partial exiftool write, returns a parse error not a clean status.
- Wrong public key — returns INVALID_SIGNATURE, could be clearer — KEY MISMATCH.

### Infrastructure

#### - /tmp fills up — signed files accumulate in /tmp/castor_signed and never get cleaned up. On a busy server this fills the disk.
- Concurrent sign requests — two users signing simultaneously, UUID prevents collision but worth confirming.
- Container restart loses /tmp — signed files for download disappear, download link 404s.
- gunicorn timeout on large images — 120s is generous but a 50MB RAW-converted JPEG could exceed it.

### Security 

- Private key readable inside container — anyone who gets a shell can read keys/private.pem. Should be mounted read-only.
- No rate limiting — someone could hamme /sign to exhaust CPU or disk.

## RoadMap For Upcoming Features

### EXIF Authenticity Score 
- read camera EXIF on upload, score it: camera make/ model present? GPS? Thumbnail? Shutter speed physically plausible? Show a trust score on the manifest panel. Flag missing EXIF as ⚠ No camera metadata — possible synthetic origin

### DigitalSourceType Selector on Sign

- Let the signer declare: Camera Capture/ Composite/ AI Generated. Embed in manifest. Verifier displays it prominently.

### Manifest Diff On Temper

- When tampered, show which region of the image changed (divide into a 3x3 grid, hash each tile, show which tiles differ). Right now its just says "tampered" with no indication of where.

### Signed Image Gallery 

- Remember recently signed images in the session so you can verify them without re-uploading.

### QR code on signed imgae

- Embed a QR in the corner of the signed JPEG that links to a verify URL. Anyone with a phone can scan and verify without the app.

### Batch Sign 

- Sign Multiple JPEGs at once, download as a zip.

### Named Signers

- Tie a key pair to identity (name, organisation, role). Manifest shows "Signed by: XYZ, The Hindu, Photojournalists, news orgs, courts, register their public keys. Verifier checks against registry.

### REST API 

- Expose /api/sign and /api/verify with API keys. Let news orgs, camera, and CMS platforms integrate directly

### Camera SDK

- Sign at capture time on Android/iOS. The moment the shutter fires, the image is signed before it ever leaves the device.

## License

MIT
