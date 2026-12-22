# VerifySignature India

Validate Indian government PDF digital signatures (e-Aadhaar, state e-District certificates, DigiLocker, e-PAN) against India's official **CCA (Controller of Certifying Authorities)** trust hierarchy (`CCA India 2022`, `CCA India 2022 SPL`, and legacy CCA roots), and generate clean **display copies** with a permanent vector green tick visible on any computer or printout.

## Features
- **Cryptographic Verification (`pyHanko`)**: Checks PKCS#7 / CMS signature math, `/ByteRange` integrity (tamper detection), and X.509 certificate chains up to official `cca.gov.in` root & intermediate CAs.
- **Password-Protected PDFs**: Supports encrypted PDFs (such as e-Aadhaar) in memory.
- **Green-Tick Display Copy (`PyMuPDF`)**: Removes interactive signature widgets that show the yellow `?` (or `"Signature Not Verified"`) and stamps crisp vector green-tick verification cards so the PDF prints and renders cleanly everywhere.
- **100% In-Memory**: Uploaded PDFs and passwords are never written to disk.
- **Batch & Paste Support**: Drag-and-drop multiple PDFs up to 25 MB each, or paste copied files with `Ctrl+V`.

## Local Development

```powershell
# Activate virtual environment
.venv\Scripts\Activate.ps1

# Start server
uvicorn app.main:app --reload --port 8000
```

Open `http://127.0.0.1:8000`.

## Running Tests

```powershell
.venv\Scripts\pytest -v
```

## Refreshing CCA Certificates

To re-sync official roots and intermediate CA certificates from `cca.gov.in`:

```powershell
.venv\Scripts\python scripts/fetch_cca_certs.py
```

## Deploying on Oracle Cloud (Alongside `myspeedpost.org`)

1. Copy this directory to your Oracle Cloud VM (e.g., `/opt/signvalidate`).
2. Start the hardened, read-only container bound to localhost port `8010`:
   ```bash
   docker compose up -d --build
   ```
3. Add an Nginx virtual host using `nginx.conf.example` (`client_max_body_size 26M;`) and enable HTTPS with Certbot:
   ```bash
   sudo certbot --nginx -d yourdomain.in
   ```
