# FindIt Detective

AI-assisted campus Lost & Found platform that compares descriptions, photos, time windows, and coarse locations; ranks explainable match leads; verifies ownership using protected server-side details; routes claims to campus staff; and coordinates single-use QR pickup handoffs.

> **Core Principle:** A similarity score or AI extraction is **only a lead**. Neither AI nor similarity scoring can establish ownership or authorize item release. Staff verification and protected server-side rules govern every transition.

---

## 1. Architecture & Message Flow

### System Architecture

```mermaid
flowchart LR
  User["Student / Staff Browser (React + Vite + TypeScript)"]
  Three["Progressive 3D & Dust Canvas (Optional WebGL)"]
  User --> Three

  subgraph AuthLayer["Identity Layer"]
    FBAuth["Firebase Authentication (Production ID Tokens)"]
    DemoAuth["Demo HMAC Session Adapter (APP_ENV=demo only)"]
  end

  User -->|Bearer Token| API["FastAPI API on Cloud Run"]
  API -->|Verify ID Token| FBAuth
  API -->|Demo Mode Only| DemoAuth

  subgraph BackendCore["Backend Domain & Security"]
    Sanitize["PII Redaction & Prompt Sanitizer"]
    Media["Image Validator + EXIF Stripper (Pillow)"]
    Match["Bounded Filter + Reweighted Scorer"]
    State["Explicit Case State Machine"]
    TokenSec["HMAC-SHA256 Token Hasher & Sealer"]
  end

  API --> Sanitize
  API --> Media
  API --> Match
  API --> State
  API --> TokenSec

  subgraph GoogleServices["Google Cloud Services (Production)"]
    Firestore["Cloud Firestore (Reports, Claims, Pickups, Events)"]
    SubSecret["Firestore subcollection: private_verification (Client-Denied)"]
    GCS["Cloud Storage Private Bucket (Signed URLs)"]
    Vertex["Vertex AI Gemini (Structured Attribute Extraction)"]
    Tasks["Cloud Tasks (Idempotent Async Matching)"]
    FCM["Firebase Cloud Messaging (Optional Push)"]
  end

  API --> Firestore
  Firestore --> SubSecret
  Media --> GCS
  Sanitize --> Vertex
  API --> Tasks
  Tasks -->|OIDC POST /api/internal/tasks/process| API
  API --> FCM
```

### End-to-End Message Flow

```mermaid
sequenceDiagram
  autonumber
  actor S as Student
  actor St as Campus Staff
  participant UI as React Frontend
  participant API as FastAPI Backend
  participant AI as Vertex AI Gemini / Demo Adapter
  participant DB as Firestore / Memory Store
  participant Q as Cloud Tasks / Local Runner

  S->>UI: Submit Lost report + optional photo
  UI->>API: POST /api/reports (Bearer token + multipart)
  API->>API: Validate magic bytes/MIME/dimensions, strip EXIF, redact PII
  API->>AI: Extract bounded JSON attributes (sanitized text/image only)
  AI-->>API: ExtractedAttributes (validated via Pydantic, fallback on timeout/error)
  API->>DB: Store report + enqueue idempotent match job
  API->>Q: Enqueue match-{reportId}
  Q->>API: Process bounded search (category + status + 96h window + area radius)
  S->>UI: Review/edit attributes -> GET /api/matches/{lostId}
  API-->>S: Ranked leads with score, reasons, & privacy locks (no private data)

  S->>UI: Answer private ownership questions
  UI->>API: POST /api/claims
  API->>DB: Fetch protected expected answers (never sent to UI/AI)
  API->>API: Normalize & compare server-side, enforce 3-attempt limit
  API->>DB: Save claim (CLAIM_REVIEW) + audit event

  St->>UI: Open Staff Queue -> GET /api/claims/staff
  St->>UI: Click Approve -> POST /api/claims/{id}/decision
  API->>API: Generate cryptographic token, store HMAC-SHA256 hash + sealed token
  API->>DB: Transition to PICKUP_ARRANGED + notify student

  S->>UI: Open Pickup -> render scannable QR code + confirm receipt
  St->>UI: Verify/redeem token -> POST /api/pickups/{id}/redeem
  API->>DB: Atomic transaction (check expiry, unredeemed, HMAC match -> RETURNED)
  Note over API,DB: Subsequent replay of the same token returns 409 Conflict
```

---

## 2. Data Model & Access Classification

| Collection / Path | Field Group | Visibility | Access Control |
| :--- | :--- | :--- | :--- |
| `reports/{id}` | `id`, `report_type`, `category`, `area`, `hours_ago`, `has_photo`, `state` | **Public-safe summary** (via match API) | Only returned as sanitized match leads via FastAPI |
| `reports/{id}` | `sanitized_description`, `extracted_attributes`, `location_precision`, `owner_uid` | **Owner & Staff** | Firestore rules: owner or `isStaffOrAdmin()` read; backend enforces ownership |
| `reports/{id}` | `exact_location_note`, `photo_object_key`, `photo_thumb_key` | **Private / Conditional** | Owner & staff; exact location revealed to claimant only if staff approves handoff with `reveal_exact_location=true` |
| `reports/{id}/private_verification/answers` | `expected_answers` | **Server-only** | `allow read, write: if false` in `firestore.rules`; never serialized in API responses or sent to AI |
| `claims/{id}` | `lost_report_id`, `found_report_id`, `verification_band`, `attempts_used`, `state` | **Claimant & Staff** | Claimant sees own band (`consistent`/`uncertain`); staff sees `matched_answer_count` and similarity context |
| `pickups/{id}` | `token_hash` (HMAC-SHA256), `sealed_token` (authenticated ciphertext) | **Server-only** (`sealed_token` unsealed only for active claimant) | `allow read, write: if false` in `firestore.rules`; wiped immediately upon redemption, expiry, or cancellation |
| `user_roles/{uid}` | `role` (`student`, `staff`, `admin`) | **Owner & Admin read** | `allow write: if false` in `firestore.rules`; roles cannot be self-assigned in browser |
| `case_events/{id}` | `case_id`, `event_type`, `message`, `actor_role`, `created_at` | **Scoped Owner / Staff** | Append-only server audit log; secrets/tokens redacted in logger |
| `notifications/{id}` | `title`, `body`, `read` | **Owner only** | Owner can only update the boolean `read` field; bodies never contain exact locations or private answers |

---

## 3. Threat Model

| Threat | Mitigation Implemented | Verification / Test |
| :--- | :--- | :--- |
| **Account Takeover / Role Escalation** | Production verifies Firebase ID tokens (`check_revoked=True`) and reads trusted claims/`user_roles`. Demo mode rejects `student@demo.campus` requesting `staff` persona (`403`). `firestore.rules` blocks client writes to `user_roles`. | `test_student_cannot_escalate_to_staff_or_access_staff_endpoints`, `test_production_mode_disables_demo_login`, `firestore.rules.test.mjs` |
| **False Ownership Claims** | Expected answers live in protected server storage (`private_verification`), normalized and compared on server, capped at 3 attempts per lost report, rate-limited (6/15min), and routed to staff for final human approval. | `test_claim_attempt_limit_and_pickup_expiry`, `test_private_answers_and_cross_student_isolation` |
| **Malicious File Uploads** | Magic-byte signature inspection (JPEG/PNG/WebP), MIME-signature match check, 5 MB limit, max 4096x4096 dimensions, decompression bomb cap, pixel re-encoding to strip EXIF/XMP/ICC metadata, and randomized UUID storage keys. | `test_valid_jpeg_strips_exif_and_generates_uuid_keys`, `test_rejects_svg_and_spoofed_mime`, `test_upload_validation_rejects_svg_via_api` |
| **Prompt Injection** | User descriptions are PII-redacted and wrapped as untrusted data (`<<<...>>>`) in system-instructed Vertex AI calls. Model output is parsed against a strict Pydantic schema; malformed/timeout outputs fall back safely. AI never judges ownership. | `test_vertex_adapter_valid_schema_and_low_confidence`, `test_vertex_adapter_malformed_json_falls_back_safely`, `test_vertex_adapter_timeout_falls_back_safely` |
| **Private Data Leakage** | Match cards strip `owner_uid`, `exact_location_note`, `expected_answers`, and photo URLs. Photos are served via owner/staff-checked endpoints or short-lived GCS signed URLs. Logs redact Bearer and `FD-` tokens. | `test_private_answers_and_cross_student_isolation` |
| **Spam / Brute Force** | Sliding-window rate limiting on demo login (30/5min), report creation (12/10min), and claim submissions (6/15min), plus abuse reporting queue for staff review. | `app/security/rate_limit.py`, `POST /api/matches/abuse` |
| **Insider Misuse** | Audit trail (`case_events`) records staff decisions, dismissals, abuse flags, and retention sweeps. Staff cannot retrieve claimant's sealed pickup token directly on approval (`pickup_token: null`). | `test_complete_lost_to_returned_journey_and_replay_rejection` |
| **Replayed / Expired Pickup Tokens** | Cryptographically random 128-bit `secrets.token_urlsafe(18)` tokens; only HMAC-SHA256 hashes are stored for validation. Atomic transaction (`redeem_pickup_atomically`) checks expiry, unredeemed status, and constant-time digest, returning `409 Conflict` on replay and `410 Gone` on expiry. | `test_complete_lost_to_returned_journey_and_replay_rejection`, `test_claim_attempt_limit_and_pickup_expiry` |

---

## 4. Google Cloud Services & Verification Status

| Service | Feature Powered | Least-Privilege Setup & Env Vars | Fallback Behavior | Current Status |
| :--- | :--- | :--- | :--- | :--- |
| **Firebase Authentication** | User identity & ID token verification | `FIREBASE_PROJECT_ID`, `VITE_FIREBASE_*` | Signed HMAC-SHA256 demo session tokens (`APP_ENV=demo`) | Verified against **Firebase Auth Emulator** (`test_firebase_auth_emulator_id_token_verification`); **live project unverified** |
| **Cloud Firestore** | Reports, claims, pickups, events, `private_verification`, shared `FirestoreRateLimiter` | `roles/datastore.user` on backend SA; `FIRESTORE_DATABASE` | Thread-safe `InMemoryRepository` with seeded demo data | Verified `FirestoreRepository`, `FirestoreRateLimiter`, & `firestore.rules` against **Firestore Emulator**; **live project unverified** |
| **Cloud Storage** | Private raw/thumbnail images + V4 signed URLs | `roles/storage.objectAdmin` scoped to `GCS_BUCKET_NAME`; `SIGNED_URL_TTL_SECONDS=300` | `LocalMemoryMediaStorage` with Pillow EXIF stripping | Verified `storage.rules` in **Storage Emulator** & mocked signed URLs (`test_signed_gcs_urls_and_ttl_clamping`); **live bucket unverified** |
| **Vertex AI Gemini** | Bounded structured item attribute extraction | `roles/aiplatform.user`; `USE_VERTEX_AI=true`, `VERTEX_GEMINI_MODEL=gemini-2.5-flash` | Deterministic local keyword/attribute extractor | Tested with mocked client (`test_ai_adapter.py`); **unverified against live Vertex AI** |
| **Cloud Run** | Containerized FastAPI API hosting (`/healthz`, `/readyz`) | Non-root `Dockerfile`, Workload Identity ADC, Secret Manager env | Local Uvicorn ASGI server | `Dockerfile` ready; **not deployed** (no cloud deploy performed) |
| **Cloud Tasks** | Idempotent async matching job execution | `roles/cloudtasks.enqueuer` + OIDC `roles/run.invoker`; `USE_CLOUD_TASKS=true` | `LocalAsyncTaskDispatcher` with idempotency key set | Chosen over Pub/Sub for per-task HTTP OIDC targets & deduplication; **unverified live** |
| **Firebase Cloud Messaging** | Optional mobile/web push notifications | `ENABLE_FCM=true` | In-app notification feed (push honestly labeled `unavailable`) | Code implemented; **disabled/unavailable** without Firebase credentials |

---

## 5. Local Setup & Running on Windows

### Easiest One-Command Launch (Demo Mode)
From the repository root (`c:\Users\ACER\Desktop\projectt`), run:
```powershell
.\start.bat
```
(Or in PowerShell: `.\start.ps1 -Mode demo`). This checks `.venv` and `node_modules`, starts the FastAPI backend (`127.0.0.1:8000`) and Vite frontend (`http://127.0.0.1:5173`), waits for `/readyz`, and opens the app in your default browser.

### Manual Two-Terminal Setup
#### 1. Start the Backend API (Demo Mode)
```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\pip.exe install -r requirements.txt
.\.venv\Scripts\uvicorn.exe app.main:app --reload --port 8000
```
API docs: `http://127.0.0.1:8000/docs` • Health: `http://127.0.0.1:8000/healthz`

#### 2. Start the Frontend Web App
```powershell
cd frontend
npm.cmd install
npm.cmd run dev
```
Open `http://127.0.0.1:5173`. Vite proxies `/api`, `/healthz`, and `/readyz` to `http://127.0.0.1:8000`.

### Seeded Demo Accounts (Demo Mode Only — Never Real Accounts)
Password for all seeded demo accounts: `demo-only`
- **Student 1:** `student@demo.campus`
- **Student 2:** `student2@demo.campus` (test cross-student privacy isolation)
- **Campus Staff:** `staff@demo.campus`
- **Administrator:** `admin@demo.campus`

### Running Firebase Emulator & Rules Tests Locally
Requires Java 21+ (e.g., `JAVA_HOME="C:\Program Files\Android\Android Studio\jbr"`) and `rules-tests` dependencies:
```powershell
cd rules-tests
npm.cmd install
.\node_modules\.bin\firebase.cmd emulators:exec --project findit-detective-rules-test --only auth,firestore,storage "node --test firestore.rules.test.mjs storage.rules.test.mjs && ..\backend\.venv\Scripts\pytest.exe -v ..\backend\tests\test_firestore_emulator.py"
```

---

## 6. Three-Minute Judging Demo Script

1. **Sign-in & Role Enforcement (0:00–0:30):** On the login screen, demonstrate choosing **Student 1** (`student@demo.campus`) while clicking **Campus staff** — the backend rejects privilege escalation (`403`). Then sign in properly as **Student 1** (`student` persona). Point out the **Service status** chips honestly showing `Demo adapter` / `Unavailable` (no fake green live badges).
2. **Submit Lost Report & Attribute Review (0:30–1:15):** Open **Report**, select *I lost something*, category *Wallet*, description `"Black leather wallet with worn left corner, call 9988776655"`, area *Library*, precision *Area only*. Submit and show that `9988776655` was redacted, attributes were extracted (`demo_adapter`), and editable fields let the user confirm before searching.
3. **Explainable Matches & Private Claim (1:15–2:00):** Click **Confirm and find matches**. Show bounded search telemetry (e.g., searched 4 reports -> bounded candidates), plain-language match reasons, locked privacy notice, and click **Claim this item** on `F-102`. Enter a wrong answer first to show server-side attempt tracking, then enter `ticket` and `left` to route the claim to **Claim review**.
4. **Staff Approval & Scannable QR Pickup (2:00–2:45):** Sign out and sign in as **Campus Staff** (`staff@demo.campus`). Open **Staff queue**, observe `"2 of 2 private answers matched (consistent)"` and the notice that AI never authorizes release. Click **Approve handoff**. Sign back in as **Student 1**, open **Pickup**, show the **real scannable QR code** and countdown, tick *"I have the item in hand"*, and click **I received it (claimant)**.
5. **Desk Redemption & Replay Rejection (2:45–3:00):** Copy the `PK-...` ID and `FD-...` token, sign in as **Campus Staff**, open **Staff queue -> Desk token verification**, redeem the token (`RETURNED`), then submit the same token again to observe `409 Conflict: Pickup token has already been used (replay rejected)`.

---

## 7. Production Deployment Instructions (Cloud Run + Firebase)

1. Provision a GCP project with Firebase enabled, Firestore in Native mode, a private GCS bucket (`GCS_BUCKET_NAME`), Vertex AI API, Cloud Tasks queue (`findit-matching-queue`), and Secret Manager secrets for `PICKUP_TOKEN_HMAC_SECRET` and `DEMO_AUTH_SECRET`.
2. Deploy rules and indexes:
   ```bash
   firebase deploy --only firestore:rules,firestore:indexes,storage
   ```
3. Build and deploy the backend container to Cloud Run (using Workload Identity / least-privilege service account with `roles/datastore.user`, `roles/storage.objectAdmin`, `roles/aiplatform.user`, `roles/cloudtasks.enqueuer`):
   ```bash
   gcloud run deploy findit-detective-api \
     --source backend \
     --region us-central1 \
     --set-env-vars APP_ENV=production,GCP_PROJECT_ID=YOUR_PROJECT_ID,FIREBASE_PROJECT_ID=YOUR_PROJECT_ID,GCS_BUCKET_NAME=YOUR_BUCKET,USE_VERTEX_AI=true,USE_CLOUD_TASKS=true \
     --set-secrets PICKUP_TOKEN_HMAC_SECRET=pickup-hmac:latest,DEMO_AUTH_SECRET=demo-secret:latest
   ```
4. Build the frontend with `VITE_APP_ENV=production`, `VITE_API_BASE_URL`, and `VITE_FIREBASE_*` environment variables, and serve from Firebase Hosting or Cloud Storage + CDN.

---

## 8. Benchmark, Bundle Sizes & Limitations

### Candidate-Search Benchmark (`backend/scripts/benchmark_matching.py`)
- **Environment:** Python 3.14.7, Windows 11 AMD64, 50 iterations per scale, bounded by category/status/96h/area (cap=50).
- **Local deterministic extractor (separate from search):** `p50=0.007 ms`, `p95=0.014 ms`.
- **Bounded in-memory search latency:** 500 reports -> `p50=0.653 ms`, `p95=1.168 ms`; 2,000 reports -> `p50=1.204 ms`, `p95=2.046 ms`; 5,000 reports -> `p50=1.384 ms`, `p95=2.518 ms`; 10,000 reports -> `p50=1.232 ms`, `p95=1.923 ms`.
- **Firestore Emulator bounded-query latency (`1,000` seeded docs, local gRPC `127.0.0.1:8080`, `limit 50`, NOT live Cloud Firestore):** `p50=45.015 ms`, `p95=102.656 ms`.

### Frontend Bundle Optimization (`npm.cmd run build`)
- **Before:** `dist/assets/index-*.js` was `821.26 kB` (`213.20 kB` gzip) with Vite's >500 kB chunk warning.
- **After:** Initial entry `dist/assets/index-*.js` is `169.58 kB` (`55.15 kB` gzip) — a **79.4% reduction** with zero >500 kB warnings, achieved by lazy-loading route views, dynamically loading Firebase Auth only in production, and replacing the 688 kB `three` dependency with a lightweight perspective canvas tunnel preserving the visual design.

### Limitations & Known Gaps
- Live Google Cloud integrations (Firebase Auth, Firestore, GCS, Vertex AI Gemini, Cloud Tasks, FCM) were **not** verified against live cloud projects because no GCP/Firebase credentials or `gcloud` CLI are configured in this workspace; Auth, Firestore, and Storage were verified locally against the **Firebase Emulator Suite**.
- NVDA screen reader is not installed on this machine, so screen-reader audio output was not manually listened to; automated `axe-core` WCAG 2.2 AA scans, keyboard navigation, `aria-live` updates, 320px width, and 200% zoom were verified in live Google Chrome via Playwright.
#   F I N D I T - D E T E C T I V E  
 