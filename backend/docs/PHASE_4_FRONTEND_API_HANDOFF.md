# Phase 4C – Frontend API Integration Handoff (Reports & Notifications)

> **Audience:** Frontend developer (React + Vite)
> **Scope:** Backend API contract and integration guidance for **Reports** and **Notifications**.
> **Backend status:** Phase 4A implemented & Phase 4B live-verified against MongoDB Atlas (114/114 tests passing, 29/29 live checks passing).

---

## 1. General API Conventions

### Base URL & Existing Client
Reuse `frontend/src/services/apiClient.js`:
- Configured via `VITE_API_BASE_URL` (e.g., `http://127.0.0.1:5000/api`).
- Falls back to relative `/api` (Vite dev proxy forwards `/api` → `http://127.0.0.1:5000`).
- Recommended new service files:
  - `frontend/src/services/reportService.js`
  - `frontend/src/services/notificationService.js`

### Authentication Header
All endpoints below require a valid, non-revoked JWT access token (stored by `apiClient.js` under `localStorage` key `jobshield_access_token`). Pass `{ auth: true }` in `apiRequest(...)`:

```http
Authorization: Bearer <access_token>
Accept: application/json
Content-Type: application/json
```

### Standard Response Envelope
**Success:**
```json
{
  "success": true,
  "message": "Human-readable status message.",
  "data": {}
}
```

**Error:**
```json
{
  "success": false,
  "error": "Bad Request | Unauthorized | Forbidden | Not Found | Conflict | Internal Server Error | Service Unavailable",
  "message": "Sanitized error description."
}
```

### Common Auth / Infrastructure Status Codes
| HTTP Code | Meaning |
| --- | --- |
| `401 Unauthorized` | Missing, invalid, expired, or revoked JWT; user not found; or fail-closed blocklist check when DB is unavailable |
| `403 Forbidden` | Inactive account, or non-admin user calling `/api/admin/reports*` |
| `500 Internal Server Error` | Unexpected server/database error (sanitized; safe to display generic message) |
| `503 Service Unavailable` | Database unavailable inside service layer |

### Pagination Format
All list endpoints return:
```json
"pagination": {
  "page": 1,
  "limit": 10,
  "total": 25,
  "total_pages": 3
}
```
- `page`: integer `>= 1` (default `1`).
- `limit`: integer `1`–`100` (endpoint-specific defaults noted below).
- When `total === 0`, `total_pages` is `0` and `items` is `[]`.

### Allowed Report Status Values (Exact Title Case)
| Status Value | Notes |
| --- | --- |
| `Pending` | Initial status assigned by backend on creation |
| `Reviewed` | Under/completed initial admin review |
| `Confirmed Scam` | Verified scam |
| `Dismissed` | Reviewed and closed without scam confirmation |

> **Important:** Status validation is **case-sensitive**. Sending `"pending"` or `"confirmed scam"` returns `400 Bad Request`. These exact strings match `REPORT_STATUS_STYLE` and `<select>` options in `AdminDashboardPage.jsx`.

### Allowed Notification `type` Values
`danger` | `warning` | `success` | `info` (matches `getTypeStyle()` in `NotificationsPage.jsx`).

---

## 2. Reports API Reference

### 2.1 Submit a Scam Report
- **Method & URL:** `POST /api/reports`
- **Auth:** Required (`@auth_required`)
- **Authorization:** Any active authenticated user (`user` or `admin`)

#### Request Body Fields
| Field | Type | Required | Constraints / Behavior |
| --- | --- | --- | --- |
| `analysis_id` | `string \| null` | No | Must be a valid MongoDB ObjectId string belonging to the authenticated user |
| `reason` | `string` | **Yes** | Non-empty trimmed string, max `250` chars |
| `details` | `string` | No | Max `2000` chars (defaults to `""`) |
| `job_title` | `string` | Conditional | **Required** when `analysis_id` is omitted; optional when linked (snapshots from analysis). Max `200` chars |
| `company_name` | `string` | No | Max `200` chars (defaults to analysis snapshot or `"Unknown Company"`) |
| `job_description` | `string` | No | Max `20000` chars (defaults to analysis snapshot or `null`) |
| `job_url` | `string` | No | Valid `http://` or `https://` URL with domain name, no spaces, max `2048` chars |

> **Security note:** Client-supplied `user_id`, `role`, `reported_by`, `reporter_email`, `risk_score`, `status`, `admin_notes`, `reviewed_by`, and `reviewed_at` are **strictly ignored**.

#### Side Effects Performed by Backend
1. If `analysis_id` is supplied: verifies ownership (`user_id == jwt_identity`), snapshots `job_title`, `company_name`, `job_description`, `job_url`, and `risk_score`, and sets `reported: true` on the analysis document.
2. Creates a notification for the reporting user (`type: "info"`, `title: "Report Submitted Successfully"`, `link: "/results/<analysis_id>"` or `null` for standalone reports).

#### Request Example (Linked to an Analysis)
```json
{
  "analysis_id": "676f2a10b9fef7422a884497",
  "reason": "Upfront payment / registration fee requested",
  "details": "Recruiter messaged on Telegram asking for a $150 onboarding fee."
}
```

#### Request Example (Standalone Report, No Analysis ID)
```json
{
  "job_title": "Remote Data Entry Clerk",
  "company_name": "Example Staffing LLC",
  "job_description": "Pay $200 before starting training.",
  "job_url": "https://example.com/job-posting",
  "reason": "Phishing URL or malicious redirect",
  "details": "Link redirects to a credential capture form."
}
```

#### Success Response (`201 Created`)
*(User-facing report responses omit `user_id`, `reported_by`, `reporter_email`, `reviewed_by`, and `reviewed_at`.)*
```json
{
  "success": true,
  "message": "Report submitted successfully.",
  "data": {
    "report": {
      "id": "67701b22b9fef7422a884498",
      "analysis_id": "676f2a10b9fef7422a884497",
      "job_title": "Remote Data Entry Specialist",
      "company_name": "Apex Global Staffing Ltd",
      "job_description": "Urgent hiring! Pay a $150 registration fee...",
      "job_url": null,
      "risk_score": 70,
      "reason": "Upfront payment / registration fee requested",
      "details": "Recruiter messaged on Telegram asking for a $150 onboarding fee.",
      "status": "Pending",
      "admin_notes": "",
      "submitted_at": "2026-12-29T09:26:00+00:00",
      "updated_at": "2026-12-29T09:26:00+00:00"
    }
  }
}
```

#### Error Status Codes
- `400 Bad Request` – Invalid JSON body, missing `reason`, standalone missing `job_title`, invalid `analysis_id` format, invalid `job_url`, or field exceeds max length.
- `401 Unauthorized` – Missing/invalid/revoked JWT.
- `404 Not Found` – Referenced `analysis_id` does not exist or belongs to another user (`"Referenced analysis was not found."`).
- `409 Conflict` – User has already reported this `analysis_id` (`"You have already reported this analysis."`).

---

### 2.2 List Logged-In User's Reports
- **Method & URL:** `GET /api/reports`
- **Auth:** Required (`@auth_required`)
- **Authorization:** Returns **only** reports submitted by the authenticated user.

#### Query Parameters
| Param | Type | Default | Allowed / Notes |
| --- | --- | --- | --- |
| `page` | `int` | `1` | `>= 1` |
| `limit` | `int` | `10` | `1`–`100` |
| `status` | `string` | omitted | Optional exact Title Case status (`Pending`, `Reviewed`, `Confirmed Scam`, `Dismissed`) or `all` |

#### Success Response (`200 OK`)
```json
{
  "success": true,
  "message": "Reports retrieved successfully.",
  "data": {
    "items": [
      {
        "id": "67701b22b9fef7422a884498",
        "analysis_id": "676f2a10b9fef7422a884497",
        "job_title": "Remote Data Entry Specialist",
        "company_name": "Apex Global Staffing Ltd",
        "job_description": "Urgent hiring! Pay a $150 registration fee...",
        "job_url": null,
        "risk_score": 70,
        "reason": "Upfront payment / registration fee requested",
        "details": "Recruiter messaged on Telegram asking for a $150 onboarding fee.",
        "status": "Pending",
        "admin_notes": "",
        "submitted_at": "2026-12-29T09:26:00+00:00",
        "updated_at": "2026-12-29T09:26:00+00:00"
      }
    ],
    "pagination": {
      "page": 1,
      "limit": 10,
      "total": 1,
      "total_pages": 1
    }
  }
}
```
Items are sorted newest-first by `submitted_at`.

#### Error Status Codes
- `400 Bad Request` – Invalid `page`, `limit`, or `status`.
- `401 Unauthorized` – Missing/invalid/revoked JWT.

---

### 2.3 Get a Single User Report
- **Method & URL:** `GET /api/reports/<report_id>`
- **Auth:** Required (`@auth_required`)
- **Authorization:** Report must belong to the authenticated user.

#### Path Parameter
- `report_id`: MongoDB ObjectId string.

#### Success Response (`200 OK`)
```json
{
  "success": true,
  "message": "Report retrieved successfully.",
  "data": {
    "report": {
      "id": "67701b22b9fef7422a884498",
      "analysis_id": "676f2a10b9fef7422a884497",
      "job_title": "Remote Data Entry Specialist",
      "company_name": "Apex Global Staffing Ltd",
      "job_description": "Urgent hiring! Pay a $150 registration fee...",
      "job_url": null,
      "risk_score": 70,
      "reason": "Upfront payment / registration fee requested",
      "details": "Recruiter messaged on Telegram asking for a $150 onboarding fee.",
      "status": "Pending",
      "admin_notes": "",
      "submitted_at": "2026-12-29T09:26:00+00:00",
      "updated_at": "2026-12-29T09:26:00+00:00"
    }
  }
}
```

#### Error Status Codes
- `401 Unauthorized` – Missing/invalid/revoked JWT.
- `404 Not Found` – Invalid ID format, report does not exist, or report belongs to another user (`"Report not found."`).

---

### 2.4 Admin Report Queue
- **Method & URL:** `GET /api/admin/reports`
- **Auth:** Required
- **Authorization:** **Admin only** (`@role_required("admin")` checked against authoritative MongoDB `users.role`).

#### Query Parameters
| Param | Type | Default | Allowed / Notes |
| --- | --- | --- | --- |
| `page` | `int` | `1` | `>= 1` |
| `limit` | `int` | `20` | `1`–`100` |
| `status` | `string` | omitted | Exact Title Case status or `all` |
| `q` | `string` | `""` | Case-insensitive literal search (regex-escaped) across `job_title`, `company_name`, `reason`, `reported_by`, and `reporter_email`. Max `120` chars |

#### Success Response (`200 OK`)
*(Includes admin fields: `reported_by`, `reporter_email`, `reviewed_by`, `reviewed_at`.)*
```json
{
  "success": true,
  "message": "Reports retrieved successfully.",
  "data": {
    "items": [
      {
        "id": "67701b22b9fef7422a884498",
        "analysis_id": "676f2a10b9fef7422a884497",
        "job_title": "Remote Data Entry Specialist",
        "company_name": "Apex Global Staffing Ltd",
        "job_description": "Urgent hiring! Pay a $150 registration fee...",
        "job_url": null,
        "risk_score": 70,
        "reason": "Upfront payment / registration fee requested",
        "details": "Recruiter messaged on Telegram asking for a $150 onboarding fee.",
        "status": "Pending",
        "admin_notes": "",
        "submitted_at": "2026-12-29T09:26:00+00:00",
        "updated_at": "2026-12-29T09:26:00+00:00",
        "reported_by": "Sample User",
        "reporter_email": "user@example.com",
        "reviewed_by": null,
        "reviewed_at": null
      }
    ],
    "pagination": {
      "page": 1,
      "limit": 20,
      "total": 1,
      "total_pages": 1
    }
  }
}
```

#### Error Status Codes
- `400 Bad Request` – Invalid `page`, `limit`, `status`, or `q` exceeding `120` chars.
- `401 Unauthorized` – Missing/invalid/revoked JWT.
- `403 Forbidden` – Authenticated user does not have `role: "admin"` in the database.

---

### 2.5 Admin Report Status / Notes Update
- **Method & URL:** `PATCH /api/admin/reports/<report_id>`
- **Auth:** Required
- **Authorization:** **Admin only** (`@role_required("admin")`)

#### Request Body Fields
At least one of `status` or `admin_notes` must be provided.

| Field | Type | Constraints / Behavior |
| --- | --- | --- |
| `status` | `string` | Optional. Must match exact Title Case: `Pending`, `Reviewed`, `Confirmed Scam`, or `Dismissed` |
| `admin_notes` | `string \| null` | Optional. Max `2000` chars (`null` is stored as `""`) |

#### Side Effects on Status Change
When `status` changes to a different value than currently stored:
- Backend sets `reviewed_by` (admin's user ID) and `reviewed_at` (UTC timestamp).
- Backend automatically creates a notification for the reporting user:
  | New Status | Notification `type` | Notification `title` |
  | --- | --- | --- |
  | `Confirmed Scam` | `danger` | `Report Confirmed as Scam` |
  | `Reviewed` | `info` | `Report Reviewed` |
  | `Dismissed` | `success` | `Report Dismissed` |
  | `Pending` | `info` | `Report Status Updated` |
- Updating **only** `admin_notes` (or sending the same `status`) does **not** create a notification.

#### Request Example
```json
{
  "status": "Confirmed Scam",
  "admin_notes": "Verified domain mismatch and confirmed upfront fee solicitation."
}
```

#### Success Response (`200 OK`)
```json
{
  "success": true,
  "message": "Report updated successfully.",
  "data": {
    "report": {
      "id": "67701b22b9fef7422a884498",
      "analysis_id": "676f2a10b9fef7422a884497",
      "job_title": "Remote Data Entry Specialist",
      "company_name": "Apex Global Staffing Ltd",
      "job_description": "Urgent hiring! Pay a $150 registration fee...",
      "job_url": null,
      "risk_score": 70,
      "reason": "Upfront payment / registration fee requested",
      "details": "Recruiter messaged on Telegram asking for a $150 onboarding fee.",
      "status": "Confirmed Scam",
      "admin_notes": "Verified domain mismatch and confirmed upfront fee solicitation.",
      "submitted_at": "2026-12-29T09:26:00+00:00",
      "updated_at": "2026-12-29T09:30:00+00:00",
      "reported_by": "Sample User",
      "reporter_email": "user@example.com",
      "reviewed_by": "676e0100b9fef7422a884401",
      "reviewed_at": "2026-12-29T09:30:00+00:00"
    }
  }
}
```

#### Error Status Codes
- `400 Bad Request` – Invalid JSON body, neither `status` nor `admin_notes` provided, non-exact/invalid `status`, or `admin_notes` over `2000` chars.
- `401 Unauthorized` – Missing/invalid/revoked JWT.
- `403 Forbidden` – Non-admin user.
- `404 Not Found` – Invalid `report_id` or report not found.

---

## 3. Notifications API Reference

All notification endpoints require `@auth_required` and operate strictly on the authenticated user's notifications. `user_id` is never returned in API responses.

### 3.1 List Notifications (All or Unread)
- **Method & URL:**
  - All notifications: `GET /api/notifications?filter=all&page=1&limit=20`
  - Unread only: `GET /api/notifications?filter=unread&page=1&limit=20`
- **Auth:** Required (`@auth_required`)
- **Authorization:** Logged-in user only.

#### Query Parameters
| Param | Type | Default | Allowed / Notes |
| --- | --- | --- | --- |
| `filter` | `string` | `"all"` | `"all"` or `"unread"` (case-insensitive) |
| `page` | `int` | `1` | `>= 1` |
| `limit` | `int` | `20` | `1`–`100` |

#### Success Response (`200 OK`)
*(Note: `unread_count` always reflects the user's total unread notifications across all pages, even when filtered.)*
```json
{
  "success": true,
  "message": "Notifications retrieved successfully.",
  "data": {
    "items": [
      {
        "id": "67701c11b9fef7422a88449c",
        "type": "danger",
        "title": "Report Confirmed as Scam",
        "message": "Your report for \"Remote Data Entry Specialist\" (Apex Global Staffing Ltd) has been confirmed as a scam by our review team.",
        "link": "/results/676f2a10b9fef7422a884497",
        "read": false,
        "read_at": null,
        "created_at": "2026-12-29T09:30:00+00:00"
      }
    ],
    "unread_count": 1,
    "pagination": {
      "page": 1,
      "limit": 20,
      "total": 1,
      "total_pages": 1
    }
  }
}
```
Items are sorted newest-first by `created_at`.

#### Error Status Codes
- `400 Bad Request` – Invalid `filter`, `page`, or `limit`.
- `401 Unauthorized` – Missing/invalid/revoked JWT.

---

### 3.2 Get Unread Notification Count
- **Method & URL:** `GET /api/notifications/unread-count`
- **Auth:** Required (`@auth_required`)
- **Authorization:** Logged-in user only.

#### Success Response (`200 OK`)
```json
{
  "success": true,
  "message": "Unread notification count retrieved successfully.",
  "data": {
    "unread_count": 3
  }
}
```

#### Error Status Codes
- `401 Unauthorized` – Missing/invalid/revoked JWT.

---

### 3.3 Mark One Notification as Read
- **Method & URL:** `PATCH /api/notifications/<notification_id>/read`
- **Auth:** Required (`@auth_required`)
- **Authorization:** Notification must belong to the authenticated user.
- **Behavior:** Idempotent—calling again on an already-read notification returns `200 OK` without overwriting `read_at`.

#### Success Response (`200 OK`)
```json
{
  "success": true,
  "message": "Notification marked as read.",
  "data": {
    "notification": {
      "id": "67701c11b9fef7422a88449c",
      "type": "danger",
      "title": "Report Confirmed as Scam",
      "message": "Your report for \"Remote Data Entry Specialist\" (Apex Global Staffing Ltd) has been confirmed as a scam by our review team.",
      "link": "/results/676f2a10b9fef7422a884497",
      "read": true,
      "read_at": "2026-12-29T09:32:00+00:00",
      "created_at": "2026-12-29T09:30:00+00:00"
    }
  }
}
```

#### Error Status Codes
- `401 Unauthorized` – Missing/invalid/revoked JWT.
- `404 Not Found` – Invalid ID format, notification does not exist, or belongs to another user (`"Notification not found."`).

---

### 3.4 Mark All Notifications as Read
- **Method & URL:** `POST /api/notifications/read-all`
- **Auth:** Required (`@auth_required`)
- **Authorization:** Updates **only** the authenticated user's unread notifications.

#### Success Response (`200 OK`)
```json
{
  "success": true,
  "message": "All notifications marked as read.",
  "data": {
    "modified_count": 2,
    "unread_count": 0
  }
}
```

#### Error Status Codes
- `401 Unauthorized` – Missing/invalid/revoked JWT.

---

### 3.5 Delete a Notification
- **Method & URL:** `DELETE /api/notifications/<notification_id>`
- **Auth:** Required (`@auth_required`)
- **Authorization:** Notification must belong to the authenticated user.

#### Success Response (`200 OK`)
```json
{
  "success": true,
  "message": "Notification deleted successfully.",
  "data": {
    "id": "67701c11b9fef7422a88449c"
  }
}
```

#### Error Status Codes
- `401 Unauthorized` – Missing/invalid/revoked JWT.
- `404 Not Found` – Invalid ID format, notification does not exist, or belongs to another user (`"Notification not found."`).

---

## 4. Field Mapping: Backend (`snake_case`) ↔ Frontend Mock (`camelCase`)

Verified directly against `INITIAL_REPORTS` and `INITIAL_NOTIFICATIONS` in `frontend/src/data/mockData.js`.

### Report Mapping
| Backend Field | Frontend Mock Field | Availability |
| --- | --- | --- |
| `id` | `id` | User & Admin |
| `analysis_id` | `scanId` | User & Admin (`null` for standalone reports) |
| `job_title` | `jobTitle` | User & Admin |
| `company_name` | `companyName` | User & Admin |
| `job_description` | *(new optional field)* | User & Admin (`string \| null`) |
| `job_url` | *(new optional field)* | User & Admin (`string \| null`) |
| `risk_score` | `riskScore` | User & Admin (`number \| null` for standalone) |
| `reason` | `reason` | User & Admin |
| `details` | `details` | User & Admin |
| `status` | `status` | User & Admin (exact Title Case) |
| `admin_notes` | `adminNotes` | User & Admin |
| `submitted_at` | `submittedAt` | User & Admin (ISO 8601 UTC) |
| `updated_at` | *(new field)* | User & Admin (ISO 8601 UTC) |
| `reported_by` | `reportedBy` | **Admin endpoints only** |
| `reporter_email` | `reporterEmail` | **Admin endpoints only** |
| `reviewed_by` | *(new field)* | **Admin endpoints only** |
| `reviewed_at` | *(new field)* | **Admin endpoints only** |

### Notification Mapping
| Backend Field | Frontend Mock Field | Notes |
| --- | --- | --- |
| `id` | `id` | String ObjectId |
| `type` | `type` | `danger`, `warning`, `success`, `info` |
| `title` | `title` | String |
| `message` | `message` | String |
| `link` | `link` | Relative path string or `null` (hide "Open details" when `null`) |
| `read` | `read` | Boolean |
| `read_at` | *(new field)* | ISO 8601 UTC string or `null` |
| `created_at` | `createdAt` | ISO 8601 UTC string |

---

## 5. Important Integration Guidance

### 5.1 Admin Report Review MUST Use Snapshotted Report Details
- `GET /api/analyses/<analysis_id>` remains **strictly owner-scoped**. An admin attempting to open another user's analysis URL (`/results/<scanId>`) will receive **`404 Not Found`**.
- When building the admin queue in `AdminDashboardPage.jsx`, render job details directly from the report snapshot returned by `GET /api/admin/reports` (`job_title`, `company_name`, `job_description`, `job_url`, `risk_score`, `reason`, `details`, `reported_by`, `reporter_email`) instead of linking admins to `/results/<scanId>`.

### 5.2 Notification Unread Count Synchronization
- On login / session restore, fetch `GET /api/notifications/unread-count` to populate the sidebar/topbar badge in `AppLayout.jsx`.
- Clear `reports` and `notifications` state (and reset `unreadCount` to `0`) immediately on logout or account switch so data from User A never appears briefly for User B.
- After submitting a report (`POST /api/reports`), refresh unread count (or notifications) because the backend auto-creates an `"info"` notification.
- After `PATCH /api/notifications/<id>/read`, decrement `unreadCount` (or re-fetch `unread-count`).
- After `POST /api/notifications/read-all`, set `unreadCount = 0` directly from `data.unread_count`.
- After `DELETE /api/notifications/<id>`, refresh unread count if the deleted item was unread.
- Note: High-risk job analyses do **not** automatically create notifications.

### 5.3 Fix Hardcoded Clock in `formatRelativeTime`
In `frontend/src/utils/theme.js` (line 84), `formatRelativeTime()` currently uses a hardcoded timestamp (`new Date('2026-12-28T15:25:00+05:30').getTime()`). Replace it with `Date.now()` when wiring live backend notifications so relative times (`2m ago`, `1h ago`) render accurately.

### 5.4 Loading, Duplicate Submission, and Error Handling
- Disable the **Submit Report** button while `POST /api/reports` is in flight to prevent duplicate requests.
- Disable the **Report Suspicious Job** button (or show "Already Reported") when `analysis.reported === true`, and handle `409 Conflict` gracefully if returned.
- Show clear inline errors for `400` validation failures, `403` forbidden access, `404` missing/unauthorized records, and `500`/`503` server issues using `err.message` from `ApiError`.
- `apiClient.js` already clears the token and triggers the unauthorized handler on `401`.
- Use backend `pagination` metadata (`page`, `limit`, `total`, `total_pages`) rather than slicing all records client-side.

---

## 6. Recommended Minimal Service Shape

```javascript
// frontend/src/services/reportService.js (sketch — implement in frontend)
// - submitReport(payload)        -> POST /reports
// - getMyReports(params)         -> GET /reports?page=&limit=&status=
// - getReportById(id)            -> GET /reports/:id
// - getAdminReports(params)      -> GET /admin/reports?page=&limit=&status=&q=
// - updateAdminReport(id, body)  -> PATCH /admin/reports/:id

// frontend/src/services/notificationService.js (sketch — implement in frontend)
// - getNotifications(params)     -> GET /notifications?filter=&page=&limit=
// - getUnreadCount()             -> GET /notifications/unread-count
// - markNotificationRead(id)     -> PATCH /notifications/:id/read
// - markAllNotificationsRead()   -> POST /notifications/read-all
// - deleteNotification(id)       -> DELETE /notifications/:id
```
