# JobShield AI — Faculty Demonstration Checklist (Student Guide)

Use this step-by-step checklist while presenting JobShield AI live. Every step corresponds to a working, verified feature.

## Before the Demo Starts
- [ ] Start Backend: `cd backend` → `.\venv\Scripts\python.exe run.py` (confirm `http://127.0.0.1:5000/api/health` shows `200`).
- [ ] Confirm Database: open `http://127.0.0.1:5000/api/health/db` (should return `200` when MongoDB Atlas is connected).
- [ ] Start Frontend: `cd frontend` → `npm run dev` (open `http://localhost:5173`).
- [ ] Have two accounts ready: **1 normal demo user** and **1 pre-configured demo admin** *(never display passwords or `.env` files on screen)*.

---

## Part 1 — Normal User Journey (~6–8 minutes)

1. **Landing Page (`/`)**
   - [ ] Show the project overview and explain the **Hybrid ML + Rule-Based** architecture.
   - [ ] Point out that heavy routes (Admin charts, Firebase Auth) are lazy-loaded.

2. **Registration & Login (`/register` → `/login`)**
   - [ ] Register a demo user account (or show validation rejecting weak/empty fields).
   - [ ] Demonstrate an invalid password showing a safe error message (no stack trace).
   - [ ] Log in with valid credentials and confirm redirect to `/dashboard`.
   - [ ] *(Optional, if Firebase is configured)* Demonstrate **Continue with Google**.

3. **Dashboard (`/dashboard`)**
   - [ ] Show total scans, classification breakdown (`Potentially Genuine`, `Suspicious`, `High Risk`), and recent activity.

4. **Analyze a Genuine Job (`/analyze`)**
   - [ ] Click **Try Genuine Sample** (or type title, company, salary, **Required Skills**, **Experience Requirements**, and description).
   - [ ] Click **Run Scam Analysis**.
   - [ ] On `/results/:id`, point out:
     - `0–100` risk score gauge and classification badge
     - `Hybrid ML + Rules (emscad-tfidf-v1.0)` label
     - **ML Model Score** shown separately from hybrid risk score (`confidence` kept honest / not fabricated)
     - Extracted **Skills**, **Experience**, **Employment Type**, and **Responsibilities**

5. **Analyze a Suspicious Scam Job (`/analyze`)**
   - [ ] Click **Try Scam Sample** (registration fee + crypto/wire + Telegram + suspicious `.xyz` / `bit.ly` link).
   - [ ] Click **Run Scam Analysis**.
   - [ ] Show highlighted suspicious keywords, Executive Summary, Risk Factor Breakdown chart, and verification checklist.

6. **Analyze a Job URL (`/analyze` → `Analyze Job URL` tab)**
   - [ ] Paste or click a quick test URL (e.g., `https://bit.ly/instant-remote-pay`).
   - [ ] Explain clearly that URL mode is **metadata-only** (checks protocol, domain, shorteners, TLDs, punycode — does **not** scrape external webpages).

7. **Analysis History (`/history`)**
   - [ ] Show search bar, risk-level filter, and date filter.
   - [ ] Click an earlier analysis to reopen its full result page.

8. **Report a Suspicious Job & Track It (`/results/:id` → `/reports`)**
   - [ ] Click **Report Suspicious Job**, choose a reason, add a short note, and submit.
   - [ ] Point out duplicate protection (cannot submit the same report twice — backend enforces HTTP `409`).
   - [ ] Open `/reports`, filter by status (`Pending`), and click **Details**.

9. **Notifications (`/notifications`)**
   - [ ] Show the unread badge in the sidebar and the auto-generated report submission notification.
   - [ ] Click **Mark all as read** and confirm the badge clears to `0`.

10. **Profile & Preferences (`/profile`)**
    - [ ] Update location/bio or toggle alert preferences, click **Save**, and refresh the page to prove persistence.

11. **Logout & Protection**
    - [ ] Click **Sign Out** (lands cleanly on `/`).
    - [ ] Visit `/dashboard` directly — confirm automatic redirect to `/login`.

---

## Part 2 — Admin Workflow (~3 minutes)

1. **Ordinary User Blocked**
   - [ ] While signed in as the normal user, try opening `/admin` → confirm **Admin Access Required** message (backed by HTTP `403` on backend APIs).

2. **Admin Login (`/login` → `/admin`)**
   - [ ] Sign in with the authorized demo admin account.
   - [ ] **Overview & Analytics tab:** show live scan counts, 14-day risk trend chart, and top flagged keywords.
   - [ ] **Users Management tab:** show paginated user list and search.
   - [ ] **Reported Jobs Queue tab:** locate the report submitted in Part 1, open it, update status to `Reviewed` or `Confirmed Scam`, and save a note.
   - [ ] **Model Evaluation tab:** show the offline held-out EMSCAD metrics and explain why the V1 model remains active until an independent modern benchmark dataset is available.

3. **Notification Loop Proof**
   - [ ] Log back into the normal demo user account and open `/notifications` → show the new notification created by the admin status change.

---

## Key Points to Mention to Faculty (Honesty & Rigor)
- **Hybrid Scoring:** Combines TF-IDF + Logistic Regression (`emscad-tfidf-v1.0`) with word-boundary & negation-aware rules without double-counting text signals.
- **Honest AI Metrics:** `ml_probability` is a model score (not a verified real-world fraud probability); `confidence` is intentionally `null`.
- **Security:** JWT + server-enforced sessions (`30m` idle, `8h` absolute, `2m` warning), cross-tab logout sync, strict RBAC, post-login redirect allowlist, and **`0` npm dependency vulnerabilities** (`react-router-dom@7.18.8`).
- **Known Scope Limits:** EMSCAD dataset is from 2012–2014; URL analysis is metadata-only; live multi-worker Redis/Docker and independent modern dataset validation are future deployment steps.
