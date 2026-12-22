# ProductGuard — AI-Powered Fake Product Detection with Blockchain-Based Verification System

> **VTU Major Project Phase-II (`BIS786`)** · Department of Information Science & Engineering · M S Engineering College, Bengaluru

ProductGuard is a full-stack anti-counterfeiting web platform that combines **deep-learning visual verification**, **multi-modal image similarity**, and **Ethereum smart-contract SHA-256 hash & ownership tracking** in a single lightweight application.

---

## Table of Contents

- [Key Features](#key-features)
- [System Architecture](#system-architecture)
- [Tech Stack](#tech-stack)
- [Repository Structure](#repository-structure)
- [Model Evaluation Results](#model-evaluation-results)
- [Smart Contract Specification](#smart-contract-specification)
- [Verification Decision Logic](#verification-decision-logic)
- [Local Setup & Run Instructions](#local-setup--run-instructions)
- [End-to-End Test Summary](#end-to-end-test-summary)
- [Demo Accounts (Local Prototype)](#demo-accounts-local-prototype)
- [Limitations & Future Scope](#limitations--future-scope)
- [Project Team](#project-team)

---

## Key Features

- **Role-Based Web Portals:** Dedicated dashboards for **Manufacturer**, **Seller**, **Consumer**, and **Admin**.
- **QR Code Registration:** Generates a unique QR code per product serial number pointing directly to `/verify/<serial_no>`.
- **Dual-Stage AI Verification:**
  - Fine-tuned **MobileNetV2 CNN** (`AI/predict.py`) with ImageNet normalization, white-background alpha compositing, and **3-crop Test-Time Augmentation (TTA)** returning real model probability.
  - **Hybrid Visual Comparison** (`AI/compare.py`) fusing multi-scale MobileNetV2 **Cosine Similarity (`0.60`)**, foreground **HSV Color Histogram (`0.25`)**, and **SSIM (`0.15`)**.
- **On-Chain SHA-256 Image Hash Integrity:** Computes the SHA-256 hash of every registered product image, stores it on the **Ethereum (`ProductVerification`)** smart contract, and checks uploaded verification images via `verifyImageHash()`.
- **Immutable Supply-Chain History:** Tracks **Manufacturer → Seller → Consumer** transfers in both SQLite (`ownership_history`) and on-chain smart-contract state.
- **Persistence & Logout Isolation:** All product records, image hashes, and ownership history persist in SQLite and Ethereum across logout/login cycles and browser restarts; logging out only clears Flask session keys.
- **Graceful Offline Fallback:** If local Ganache is unreachable, AI verification continues to work while transparently displaying that on-chain hash verification is offline.

---

## System Architecture

```text
+-----------------------------------------------------------------------+
|                    1. PRESENTATION LAYER (Web UI)                     |
|   [Manufacturer Portal]  [Seller Portal]  [Consumer Portal]  [Admin]  |
+-----------------------------------------------------------------------+
                                   |
                              HTTP / REST
                                   v
+-----------------------------------------------------------------------+
|                 2. APPLICATION LAYER (Python Flask)                   |
|   Auth & Sessions  |  Product Registration  |  QR Generator (qrcode)  |
|   Ownership Flow   |  SHA-256 Hash Engine   |  Verification Router    |
+-----------------------------------------------------------------------+
        |                           |                           |
        v                           v                           v
+------------------+    +------------------------+    +-----------------+
| 3A. AI ENGINE    |    | 3B. BLOCKCHAIN LAYER   |    | 3C. DATABASE    |
| MobileNetV2 CNN  |    | Solidity ^0.8.19       |    | SQLite          |
| (3-Crop TTA)     |    | ProductVerification    |    | (database.db)   |
| Cosine + HSV     |    | Contract (Web3.py on   |    | Users, Products,|
| + SSIM Matching  |    | Ganache 127.0.0.1:7545)|    | History, Hash   |
+------------------+    +------------------------+    +-----------------+
        |                           |                           |
        +-------------+-------------+-------------+-------------+
                      v                           v
          [AI Verdict + Sim. %]      [Hash Match / Mismatch + History]
```

---

## Tech Stack

| Layer | Technologies |
|---|---|
| **Backend / Web** | Python 3.12, Flask (`app.py`), `gunicorn`, HTML/CSS/JS |
| **Database** | SQLite (`database.db`) |
| **AI & Vision** | PyTorch (`torch`), `torchvision` (MobileNetV2), OpenCV (`opencv-python-headless`), `scikit-image` (SSIM), Pillow, NumPy |
| **Blockchain** | Ethereum (local **Ganache** RPC `http://127.0.0.1:7545`), Solidity `^0.8.19`, `web3.py`, `py-solc-x` (`solc 0.8.19`) |
| **QR & Hashing** | `qrcode`, Python `hashlib` (SHA-256) |

---

## Repository Structure

```text
AI-POWERED-FAKE-PRODUCT-DETECTION/
├── app.py                        # Main Flask server, routes, auth & verification logic
├── database.db                   # SQLite database (users, products, image_hash, history)
├── fake_product_model.pt         # Fine-tuned MobileNetV2 model weights
├── requirements.txt              # Python dependencies
├── AI/
│   ├── __init__.py
│   ├── model.py                  # FakeProductCNN + white-bg RGBA helper + normalization
│   ├── train_cnn.py              # Two-stage transfer-learning & evaluation pipeline
│   ├── predict.py                # 3-crop TTA inference returning real probability
│   ├── compare.py                # Multi-scale Cosine + HSV + SSIM image comparison
│   ├── prepare_dataset.py        # Dataset preparation script (Kaggle fake-brand-data)
│   ├── model_meta.json           # Model architecture, normalization & threshold metadata
│   ├── evaluation_report.json    # Saved classification report & confusion matrix
│   └── dataset/                  # train/{fake,genuine} and test/{fake,genuine}
├── Blockchain/
│   ├── __init__.py
│   ├── contract.sol              # Solidity ^0.8.19 ProductVerification smart contract
│   ├── deploy.py                 # Compiles, deploys & syncs SQLite products + hashes
│   ├── blockchain.py             # Web3.py wrapper & SHA-256 image hashing helpers
│   └── contract_info.json        # Deployed contract address and ABI
├── templates/                    # Jinja2 HTML templates (all 4 role portals + verify)
└── static/
    ├── product_images/           # Registered manufacturer reference images
    ├── qr_codes/                 # Generated product QR codes
    └── uploaded_images/          # Consumer verification uploads
```

---

## Model Evaluation Results

Evaluated on the **100% untouched held-out test set** (`AI/dataset/test/`, `n = 313`: `142` fake, `171` genuine) using **3-crop TTA** at `threshold = 0.50` *(early stopping used an internal `1,056 / 185` stratified split of the cleaned `1,241`-image training set)*.

| Metric | Original Baseline (Frozen) | **Fine-Tuned MobileNetV2** | Improvement |
|---|---:|---:|---:|
| **Accuracy** | `63.58%` | **`79.87%`** | **`+16.29%`** |
| **Fake — Precision** | `70.59%` | **`78.01%`** | `+7.42%` |
| **Fake — Recall** | `33.80%` | **`77.46%`** | **`+43.66%`** |
| **Fake — F1-Score** | `45.71%` | **`77.74%`** | **`+32.03%`** |
| **Genuine — Precision** | `61.63%` | **`81.40%`** | **`+19.77%`** |
| **Genuine — Recall** | `88.30%` | **`81.87%`** | `-6.43%` (balanced) |
| **Genuine — F1-Score** | `72.60%` | **`81.63%`** | `+9.03%` |
| **Macro Avg F1** | `59.16%` | **`79.69%`** | **`+20.53%`** |
| **Weighted Avg F1** | `60.41%` | **`79.87%`** | **`+19.46%`** |

**Confusion Matrix** *(rows = actual `[fake, genuine]`, cols = predicted `[fake, genuine]`)*:

```text
Actual Fake    : [ 110,   32 ]
Actual Genuine : [  31,  140 ]
```

- **Full logs:** [`AI/evaluation_report.json`](AI/evaluation_report.json)
- **Warm CPU inference latency:** `~0.91 s` end-to-end (AI prediction + comparison + blockchain check).

> **Note:** *Confidence* shown on an individual verification report (e.g., `95–99%`) measures the model's certainty for **one single uploaded image**, while *Accuracy (`79.87%`)* measures overall correctness across all **313 unseen test images**.

---

## Smart Contract Specification

File: [`Blockchain/contract.sol`](Blockchain/contract.sol) · Solidity `^0.8.19` · Contract: `ProductVerification`

Each registered serial number maps to:
```solidity
struct Product {
    string serialNo;
    string manufacturer;
    string seller;
    string consumer;
    string imageHash;   // Lowercase SHA-256 hex digest of registered reference image
    bool exists;
}
```

| Function | Purpose |
|---|---|
| `registerProduct(serialNo, manufacturer, imageHash)` | Registers product + SHA-256 image hash (rejects empty fields & duplicates) |
| `assignSeller(serialNo, seller)` | Assigns authorized seller (requires registered product) |
| `assignConsumer(serialNo, consumer)` | Transfers custody to consumer (requires registered product) |
| `verifyProduct(serialNo)` | Returns `(manufacturer, seller, consumer, imageHash, exists)` |
| `verifyImageHash(serialNo, uploadedHash)` | Compares hashes via `keccak256` and returns `(matched, storedHash, exists)` |

Events emitted: `ProductRegistered`, `SellerAssigned`, `ConsumerAssigned`.

---

## Verification Decision Logic

1. **AI Classification & Visual Similarity (`app.py`):**
   - `prediction == "genuine"` AND `similarity >= 85%` → **`GENUINE PRODUCT`**
   - `similarity < 60%`, OR (`prediction == "fake"` AND `similarity < 85%`), OR (`prediction == "fake"` AND `confidence >= 75%`) → **`FAKE PRODUCT`**
   - Otherwise → **`MANUAL INSPECTION REQUIRED`**
2. **On-Chain Image Hash Check (`verifyImageHash()`):**
   - `uploaded_hash == registered_hash` → **`IMAGE HASH MATCH`**
   - `uploaded_hash != registered_hash` → **`IMAGE HASH MISMATCH – POSSIBLE TAMPERING`**
   - *Important:* Exact SHA-256 matching only confirms byte-identical files. Resized, compressed, cropped, or newly captured photos of genuine products change the hash, so hash mismatch is always displayed **alongside** the AI visual verdict rather than treating every mismatch as proof of counterfeiting.

---

## Local Setup & Run Instructions

### Prerequisites
- **Python 3.12** (recommended)
- **Ganache Desktop** configured to listen on `http://127.0.0.1:7545`

### 1. Clone & Install Dependencies

```powershell
git clone https://github.com/nandan260/AI-POWERED-FAKE-PRODUCT-DETECTION.git
cd AI-POWERED-FAKE-PRODUCT-DETECTION

python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

*(On Linux/macOS, activate with `source .venv/bin/activate`.)*

### 2. Start Local Ganache Blockchain
1. Open **Ganache Desktop** and start a workspace on **`http://127.0.0.1:7545`**.
2. Compile, deploy the contract, and sync existing SQLite products (including SHA-256 hashes):

```powershell
python Blockchain\deploy.py
```

### 3. Run the Web Application

```powershell
python app.py
```

Open **`http://127.0.0.1:5000`** in your browser.

### 4. *(Optional)* Retrain the AI Model

```powershell
python AI\train_cnn.py
```

Re-trains MobileNetV2, saves `fake_product_model.pt` and `AI/model_meta.json`, and outputs the complete evaluation report to `AI/evaluation_report.json`.

---

## End-to-End Test Summary

All 9 core scenarios were verified against the live Flask app, SQLite, fine-tuned MobileNetV2, and Ganache smart contract:

| # | Test Scenario | Observed Result | Status |
|---|---|---|---|
| 1 | Genuine product + original image (`#1001`) | `IMAGE HASH MATCH` · `100.0%` sim. · `GENUINE PRODUCT` (`0.91 s`) | PASS |
| 2 | Genuine product + modified JPEG/resized copy | `HASH MISMATCH` · `99.25%` sim. · `GENUINE PRODUCT` | PASS |
| 3 | Fake image (`fake_117.png`) + serial `#1001` | `HASH MISMATCH` · `47.1%` sim. · `FAKE PRODUCT` | PASS |
| 4 | Unregistered serial (`#999999999`) | HTTP `404` (`Product Not Found`) · on-chain `exists = false` | PASS |
| 5 | Manufacturer logout & re-login | Protected routes redirect `302`; records & hash persist | PASS |
| 6 | Seller logout & re-login | Protected routes redirect `302`; inventory persists | PASS |
| 7 | Consumer logout & re-login | Dashboard stays blocked even after `/verify-image`; records persist | PASS |
| 8 | Direct `verifyImageHash()` match & mismatch | `IMAGE HASH MATCH` vs `IMAGE HASH MISMATCH – POSSIBLE TAMPERING` | PASS |
| 9 | Ownership history after logout & re-login | `/history/1001` & `/ledger` preserve full chain | PASS |

---

## Demo Accounts (Local Prototype)

| Role | Email / Username | Password |
|---|---|---|
| **Manufacturer (`NIKE`)** | `nike123@gmail.com` | `nike1234` |
| **Seller (`ABC ELECTRONICS`)** | `abc123@gmail.com` | `abc1234` |
| **Consumer (`NANDAN`)** | `nandan123@gmail.com` | `nandan1234` |
| **Admin** | `admin` | `admin123` |

> *These are local academic demo accounts only — do not reuse in production deployments.*

---

## Limitations & Future Scope

### Current Limitations
1. **Limited & Noisy AI Dataset (`79.9%` Accuracy):** Small multi-brand Kaggle set (`1,241` cleaned train images) containing web/YouTube thumbnails and conflicting labels.
2. **Exact SHA-256 Sensitivity:** Re-saving, resizing, or taking a new photo changes the hash even for a genuine item.
3. **Physical-to-Digital Gap (QR Cloning):** Blockchain prevents digital tampering, but cannot physically prevent copying a printed QR code onto a fake box.
4. **Local Prototype Setup:** Runs on single-node Ganache RPC, SQLite (plain-text demo passwords, hardcoded Flask `secret_key`), and CPU-only inference.

### Planned Future Scope
- Curate a larger (`10,000+` images/class) brand-specific close-up dataset and train stronger backbones (e.g., EfficientNet / ConvNeXt) on GPU.
- Add **perceptual image hashing (`pHash`)** alongside SHA-256 to tolerate harmless compression/resizing.
- Integrate encrypted **NFC/RFID tags** or tamper-evident holograms to close the QR cloning gap.
- Add password hashing (`bcrypt` / `werkzeug.security`), environment-based secrets, per-role blockchain wallet signing, and deploy on a public testnet / consortium network with a dedicated mobile app.

---

## Project Team

- **Guide:** Dr Naga Raju M (Professor, Dept. of ISE, MSEC)
- **Adarsh Ishwar Naik** (`1ME23IS001`)
- **Mallikarjun** (`1ME23IS020`)
- **Nandan S** (`1ME23IS024`)
- **Rethvik N** (`1ME23IS034`)

*Academic project developed for VTU Major Project Phase-II (`BIS786`), M S Engineering College, Bengaluru.*
