# SPEC.md — Niscala backend

> **Audience:** coding agents working in this repository.
> **Scope:** the FastAPI backend only. The Flutter Android app lives in a separate repository (`andinaufal120/niscala-app`) and renders what this API returns.
> **Status:** self-contained. Everything an agent needs to know about required backend behaviour is in this file. Do not look for requirements elsewhere.

Traceability IDs (`FR-xx`, `NFR-xx`, `UC-xx`, `TBD-x`, `U-x`) are stable keys shared with the project's requirements baseline (v1.1, 16-10-2026), the app repository and Jira. Use them in commit messages and PR descriptions, never in source code or test names.

Blocks between `<!-- shared:begin -->` and `<!-- shared:end -->` are identical in the app repository's `docs/SPEC.md`. Change them in both repositories together (see `CLAUDE.md`, "Shared sections").

---

## 1. Product

*Shared with niscala-app.*

<!-- shared:begin -->
Niscala ("Kelola Kost Tanpa Ribet") helps boarding-house (kos) owners and managers handle properties, rooms, tenants, rent payments and maintenance complaints in one Android app.

- Rent is paid **outside** the app (cash or bank transfer). The app records, verifies and tracks payment status. It never moves rent money.
- Two AI features set the product apart. Both are available only when the property owner has an active paid subscription (plan Basic or Pro):
    1. classification of maintenance complaints (category, urgency, suggested action);
    2. a natural-language summary of each tenant's payment pattern.
- Owners choose a plan: Gratis (1 property, 15 rooms, no AI), Basic (3 properties, unlimited rooms, AI) or Pro (unlimited properties, everything in Basic). Subscriptions are bought and renewed through Google Play Billing in the app; the backend verifies the purchase with Google.
- An AI failure never blocks saving data.
- Out of scope for v1.0: in-app rent payment, OAuth providers other than Google, iOS and web apps.
<!-- shared:end -->

## 2. Boundary of this repository

| The backend does (this repo)                                        | The app does (not this repo)                            |
|---------------------------------------------------------------------|---------------------------------------------------------|
| Store data, enforce permissions                                     | Render screens, forms, lists and states                 |
| Re-validate everything; it is the authority                         | Validate input before sending (format, required fields) |
| Compute billing dates, due dates, payment-pattern facts, risk flags | Show results the API returns                            |
| Decide subscription gating (FR-25, NFR-15) and report it            | Show subscription-gated content as the API reports it   |
| Call Gemini, retries, fallback (FR-28)                              | Show AI results or their pending/unavailable state      |
| Generate bills (FR-31), invitations, notifications                  | Pick files, share links, display QR codes               |

**Invariant:** every business rule is enforced here. The app never computes a rule-derived value locally, so if a screen needs one, the API must return it. A missing value is a contract gap: raise it in Plan mode.

## 3. Glossary

*Shared with niscala-app.*

<!-- shared:begin -->
Markdown docs use the format *Original term (English term)*. Code uses the English **code name** only.

| Term                                                | Code name                 | Meaning                                                                            |
|-----------------------------------------------------|---------------------------|------------------------------------------------------------------------------------|
| Niscala                                             | —                         | This product.                                                                      |
| Properti (Property)                                 | `Property`                | One kos location with rooms, owned by one Owner.                                   |
| Kamar (Room)                                        | `Room`                    | A rentable unit in a property. Occupancy is Terisi or Kosong.                      |
| Masa sewa (Lease)                                   | `Lease`                   | A tenant's occupancy of a room: start date, end date, rent, billing cycle, grace period. |
| Penyewa (Tenant)                                    | `Tenant`                  | A property's record of a person who rents a room; the person joins through an invitation link. One account may hold records at several properties, each with its own phone, occupation, emergency contacts and lease; the name and sign-in belong to the account.                        |
| Pemilik Kost (Owner)                                | `Owner`                   | User who owns one or more properties and holds the subscription.                   |
| Pengelola Kost (Manager)                            | `Manager`                 | Optional user assigned by an Owner to specific properties.                         |
| Admin (Admin)                                       | `Admin`                   | Internal user who manages all user accounts.                                       |
| Akun pengguna (User account)                        | `UserAccount`             | Any user's login identity: name, email, role and status. Admins manage all of them. |
| Manajemen kost (Management)                         | `management` (role group) | Owner and Manager together.                                                        |
| Rekening bank (Bank account)                        | `BankAccount`             | Optional per-property account for rent transfers: bank name, account number, account holder name. |
| Tarif dasar (Base rate)                             | `baseRate`                | A room's monthly price. Only pre-fills the rent of a new monthly lease.            |
| Tarif sewa (Rent)                                   | `rent`                    | The amount of one bill of a lease, per billing cycle. A change applies from the next bill onward. |
| Ukuran kamar (Room dimensions)                      | `lengthM`, `widthM`       | Optional, in metres. Area is length × width, for display only, never stored.       |
| Fasilitas (Facilities)                              | `facilities`              | Free-form tags on a room, normalized on save.                                      |
| Undangan (Invitation)                               | `Invitation`              | Lets a Tenant or Manager activate an account.                                      |
| Laporan keluhan (Complaint)                         | `Complaint`               | Free-text maintenance report from a Tenant.                                        |
| Klasifikasi AI (AI classification)                  | `ComplaintClassification` | Category, urgency and suggested action for a complaint, set by AI or by management (UC-36). |
| Tingkat urgensi menurut penyewa (Tenant-reported urgency) | `tenantUrgency` | Optional urgency entered by the author, separate from management and AI triage. |
| Catatan penanganan (Handling note)                  | `handlingNote`            | Note visible to the Tenant. Required when management resolves directly or reopens a complaint.                 |
| Tagihan sewa (Rent bill)                            | `RentBill`                | Rent owed for one billing period. Generated by the backend (FR-31).                |
| Pembayaran (Payment)                                | `Payment`                 | The payment record attached to a rent bill.                                        |
| Permintaan cicilan (Installment request)            | `InstallmentRequest`      | A Tenant's proposal to split a rent bill into scheduled payments.                  |
| Cicilan (Installment)                               | `Installment`             | An agreed amount and due date within the schedule for a rent bill.                 |
| Pembayaran cicilan (Installment payment)             | `InstallmentPayment`      | One off-platform transfer or cash payment credited toward an approved schedule.   |
| Siklus penagihan (Billing cycle)                    | `BillingCycle`            | Weekly, monthly, 3, 6 or 12 months. Default: monthly from the lease start date.    |
| Masa tenggang (Grace period)                        | `gracePeriodDays`         | Days after the bill date before a payment is late. Default: 0.                     |
| Jatuh tempo (Due date)                              | `dueDate`                 | Bill date + grace period. Computed by the backend.                                 |
| Ringkasan pola pembayaran (Payment-pattern summary) | `PaymentPatternSummary`   | AI-written sentence built from rule-computed payment facts.                        |
| Langganan (Subscription)                            | `Subscription`            | The Owner's paid plan that unlocks AI features and raises the property limit.     |
| Paket (Subscription plan)                           | `SubscriptionPlan`        | Gratis (`free`), Basic (`basic`) or Pro (`pro`): property and room limits, AI availability and prices. |
| Pesanan langganan (Subscription order)              | `SubscriptionOrder`       | One attempt to buy a paid plan through Google Play; tracks the purchase until it succeeds, fails or expires. |
| Sesi (Session)                                      | `Session`                 | One logged-in device of a user.                                                    |
| Notifikasi (Notification)                           | `Notification`            | In-app message about an event: bill, payment, complaint or account. Kept even when its push is off. |
| Pengaturan notifikasi (Notification settings)       | `NotificationSettings`    | Per-user push on/off switch per notification category.                             |
| Soft delete (Soft delete)                           | —                         | Marked inactive; history is kept.                                                  |
<!-- shared:end -->

The code names above are used in PEP 8 form in this repository (see `CLAUDE.md`, "Vocabulary"). Their wire form is set in §9.

## 4. Roles and permissions

*Shared with niscala-app.*

<!-- shared:begin -->
`✓` allowed · `A` only on properties assigned to the Manager · `—` not allowed

| Capability                                                   | Tenant | Owner | Manager | Admin |
|--------------------------------------------------------------|:------:|:-----:|:-------:|:-----:|
| View own room, lease, payments, complaints                   |   ✓   |   —   |    —    |   —   |
| Submit complaint, upload transfer receipt                    |   ✓   |   —   |    —    |   —   |
| Edit or withdraw own new complaint                            |   ✓   |    —    |   —   |
| Add / edit / delete property                                 |   —    |  ✓   |    —    |   —   |
| View property                                                |   —    |  ✓   |    A    |   —   |
| Add / view / edit / delete room                              |   —    |  ✓   |    A    |   —   |
| Add / view / edit / delete tenant                            |   —    |  ✓   |    A    |   —   |
| Verify/reject receipts, record cash, change payment status   |   —    |  ✓   |    A    |   —   |
| Submit, replace or withdraw an installment request for own bill | ✓ | — | — | — |
| View installment requests and payment records               | Own | ✓ | A | — |
| Approve or decline installment requests                     | — | ✓ | A, unless restricted by the Owner | — |
| Change a Manager's installment review permission              | — | ✓ | — | — |
| Verify or reject installment receipts, record cash, void installment payments | — | ✓ | A | — |
| Occupancy dashboard, filter complaints, advance, resolve or reopen complaints, classify complaints manually |   —    |  ✓   |    A    |   —   |
| Payment status of all tenants, payment-pattern view          |   —    |  ✓   |    A    |   —   |
| Add / view / edit / delete managers                          |   —    |  ✓   |    —    |   —   |
| Choose and pay for a subscription                            |   —    |  ✓   |    —    |   —   |
| View / edit / delete any user account                        |   —    |   —   |    —    |  ✓   |
| View / end own sessions, change own password                 |   ✓   |  ✓   |    ✓    |  ✓   |
| Delete own account                                           |   ✓   |  ✓   |    ✓    |  —   |
| View own notifications, change own notification settings     |   ✓   |  ✓   |    ✓    |   —   |

Each role sees only the menus it is allowed to use. The backend enforces permissions; the app hides what a role cannot do.
<!-- shared:end -->

The API checks every request against this table. `A` means the check includes the Manager's current property assignments, so a removed assignment (UC-29) or a deleted Manager (UC-30) loses access immediately. Notifications are filtered the same way for a Manager: only assigned properties.

Checks run in this order: a missing or invalid session answers `ACCESS_TOKEN_INVALID` (401); an unverified email answers `EMAIL_NOT_VERIFIED` (403); a role the endpoint does not allow answers `FORBIDDEN` (403). A property the caller may not access answers `PROPERTY_NOT_FOUND` (404), the same as a property that does not exist or was deleted, so a response never reveals that someone else's property exists. Properties are soft-deleted (they keep a deletion time) and soft-deleted properties are never accessible.

## 5. Status vocabularies

*Shared with niscala-app.*

<!-- shared:begin -->
| Entity                           | Statuses — Indonesian label (English, `codeName`)                                                                                                                                                                     |
|----------------------------------|-----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| Room occupancy                   | Terisi (Occupied, `occupied`) · Kosong (Vacant, `vacant`)                                                                                                                                                             |
| Payment                          | Belum Bayar (Unpaid, `unpaid`) · Menunggu Verifikasi (Awaiting verification, `awaitingVerification`) · Lunas (Paid, `paid`) · Ditolak (Rejected, `rejected`)                                                          |
| Installment request              | Menunggu Keputusan (Pending, `pending`) · Disetujui (Approved, `approved`) · Ditolak (Declined, `declined`) · Ditarik (Withdrawn, `withdrawn`) · Ditutup (Closed, `closed`) |
| Installment payment              | Menunggu Verifikasi (Awaiting verification, `awaitingVerification`) · Tercatat (Recorded, `recorded`) · Ditolak (Rejected, `rejected`) · Dibatalkan (Voided, `voided`) |
| Payment method                   | Transfer (Bank transfer, `transfer`) · Tunai (Cash, `cash`)                                                                                                                                                           |
| Login method                     | Google (Google, `google`) · Kata sandi (Password, `password`)                                                                                                                                                         |
| Billing cycle                    | Mingguan (Weekly, `weekly`) · Bulanan (Monthly, `monthly`) · 3 Bulan (Quarterly, `quarterly`) · 6 Bulan (Semiannual, `semiannual`) · 12 Bulan (Annual, `annual`) |
| Complaint                        | Baru (New, `new_`) · Diproses (In progress, `inProgress`) · Selesai (Done, `done`) · Ditarik (Withdrawn, `withdrawnAt`) |
| Complaint classification         | Sedang Diklasifikasi (Classifying, `classifying`) · Menunggu Klasifikasi (Awaiting classification, `awaitingClassification`) · Belum Diklasifikasi (Not classified, `notClassified`) |
| Complaint urgency                | Rendah (Low, `low`) · Sedang (Medium, `medium`) · Tinggi (High, `high`) |
| Tenant account                   | Belum Diaktifkan (Not activated, `notActivated`) · Aktif (Active, `active`)                                                                                                                                           |
| Manager account                  | Belum Diaktifkan (Not activated, `notActivated`) · Aktif (Active, `active`)                                                                                                                                           |
| User account (Admin view)        | Aktif (Active, `active`) · Nonaktif (Suspended, `inactive`) · Dihapus (Deleted, `deleted`)                                                                                                                            |
| Subscription order / transaction | Menunggu Pembayaran (Awaiting payment, `awaitingPayment`) · Berhasil (Succeeded, `succeeded`) · Gagal (Failed, `failed`) · Kedaluwarsa (Expired, `expired`)                                                           |
| Subscription                     | Gratis (Free, `free`) · Aktif (Active, `active`) |
| Subscription plan                | Gratis (Free, `free`) · Basic (Basic, `basic`) · Pro (Pro, `pro`) |
| Subscription billing period      | Bulanan (Monthly, `monthly`) · Tahunan (Yearly, `yearly`) |

Management can move a complaint from *Baru (New)* to *Diproses (In progress)*, then to *Selesai (Done)*. Direct resolution from *Baru (New)* and reopening from *Selesai (Done)* to *Diproses (In progress)* require a handling note. A Tenant can withdraw their own *Baru (New)* complaint. *Ditarik (Withdrawn)* is terminal and is carried by `withdrawnAt` alongside the existing `done` wire status.

Classification state is separate from status. *Sedang Diklasifikasi* = the complaint is saved and the AI is still working on it; it ends as a classification or as *Menunggu Klasifikasi*. *Menunggu Klasifikasi* = AI was attempted and failed or timed out. *Belum Diklasifikasi* = the Owner had no active subscription when the complaint was saved, so AI was skipped. A classified complaint has neither.

Order status maps to Google Play like this: the order starts as *Menunggu Pembayaran*; a verified purchase in state purchased makes it *Berhasil*; a purchase Google reports as pending (for example pay at a convenience store) keeps it *Menunggu Pembayaran*; a purchase Google reports as failed or canceled makes it *Gagal*; an order whose purchase never completes within its time limit becomes *Kedaluwarsa*. Subscription *Gratis* means no paid period is running; *Aktif* means a paid period is running.

A *Nonaktif* account is suspended: it cannot log in and can be reactivated. A *Dihapus* account is soft-deleted, hidden from the default account list, and can never be reactivated. *Dihapus* is shown, never set, through the edit endpoint.

`new_` is only the Dart identifier, because `new` is reserved in Dart. The wire value is `"new"`.
<!-- shared:end -->

The allowed transitions are listed with the use case that causes them in §8.

## 6. Cross-cutting API rules

These apply to every use case below. Use cases do not repeat them.

1. **Session:** every endpoint except `GET /health` and the endpoints marked *public* in §9 requires a valid session, sent as an access token (§7). A missing, expired, revoked or invalid access token gets an authentication error with the code `ACCESS_TOKEN_INVALID`, which the app can tell apart from other errors and answers by refreshing the token.
2. **Errors** carry a stable error code, the field it belongs to (for validation errors), and an English message for developers and logs. The app shows Indonesian text mapped from the code, so validation errors can be shown next to their field. Every error response is one JSON object `{"code": string, "field": string or null, "message": string}`. `field` is the camelCase path of the offending request field (`bankAccount.accountNumber`, `facilities.0`) and is null when the error is not about one field. A request with several invalid fields reports the first one. A request that fails validation answers `422` with code `VALIDATION_FAILED`; any error not raised by a use case takes its HTTP status phrase as code (`NOT_FOUND`, `METHOD_NOT_ALLOWED`, `NOT_IMPLEMENTED`); an unexpected failure answers `500` with `INTERNAL_ERROR`. Use-case codes are listed with their use case, and all of them in *Error codes* below. The OpenAPI document declares the codes of every operation (§9).
3. **Conflict:** a property, room, Tenant, Manager and user account each have an integer `version`. It is 1 when the record is created and each successful `PUT` of it raises it by one, even one that submits the current values; other changes to the record, such as a login, leave it alone. Every representation of the record, in lists and in detail, carries it. A `PUT` may send the version it was based on as the header `If-Match: "<version>"`. When that is not the current version the request is rejected with `RESOURCE_VERSION_CONFLICT` (409) and nothing is saved; the app then reloads the record. A `PUT` without the header is applied (the last write wins). A value that is not a quoted whole number answers `VALIDATION_FAILED` (422, field `ifMatch`). The check runs after the role, access and view-only checks of the use case and before its field rules, and two writes that carry the same version cannot both succeed. The five `PUT` operations declare `If-Match` as an optional header.
4. **Failure is atomic:** a request that fails saves nothing, so the user can retry. The only partial outcomes are the ones a use case states (an invitation, a notification or an AI call failing after the main save).
5. **Empty lists** are a successful response with no items, not an error.
6. **Subscription gating:** the API decides whether the Owner of the property has an active paid subscription (plan Basic or Pro, paid period running). Without one, gated content (AI classification, payment-pattern summary) is withheld, and the response says so. The rest of the response is unaffected.
7. **AI failure** (error or timeout) never blocks or rolls back saving data (policies: UC-02, UC-26).
8. **Soft delete** keeps history. Soft-deleted records are hidden from normal lists but kept for the history the use cases name. The history of a deleted Owner's account is the exception: it is deleted for good 90 days after the account was deleted (§8.5, *Retention of a deleted Owner's data*).
9. **Transport:** HTTPS only (NFR-08).
10. **Plan limits:** the Owner's plan sets the maximum number of properties and the maximum number of rooms per property (§8.3, UC-31). Adding past a limit is rejected with an error code (UC-10, UC-14). After a downgrade takes effect, the properties and rooms the Owner did not keep are **view-only**: their data, leases and tenants cannot be changed (error codes `PROPERTY_READ_ONLY`, `ROOM_READ_ONLY`), but bills are still generated and payments and complaints are still processed. Responses carry `editable` on properties and rooms so the app does not compute this.

### Error codes

Every code the API returns, by HTTP status and then by code. A released code MUST NOT be renamed, removed or change meaning. *Field* is the request field of a field error; a dash means the error is about no field. The app shows its own Indonesian text for each code, and the Tenant, management and Admin flows of §8 say when each one applies.

| Code | Status | Field | Meaning |
|------|--------|-------|---------|
| `ACCESS_TOKEN_INVALID` | 401 | - | The access token is missing, malformed, expired or revoked (rule 1). |
| `GOOGLE_TOKEN_INVALID` | 401 | the Google token field | The Google ID token failed verification (signature, audience or expiry). |
| `INVALID_CREDENTIALS` | 401 | - | Wrong email or password, an unknown or deleted account, or an unknown Google identity. |
| `REFRESH_TOKEN_INVALID` | 401 | - | The refresh token is unknown, expired, already used, or its session has ended. |
| `UNAUTHORIZED` | 401 | - | Internal endpoints only: the bearer secret or token is missing or wrong. |
| `ACCOUNT_INACTIVE` | 403 | - | The account is *Nonaktif (Inactive)*. |
| `EMAIL_NOT_VERIFIED` | 403 | - | The account's email is not verified yet (§7). |
| `FORBIDDEN` | 403 | - | The caller's role may not use the endpoint. |
| `INSTALLMENT_REVIEW_FORBIDDEN` | 403 | - | The assigned Manager cannot decide installment requests for this property. |
| `NO_ACTIVE_LEASE` | 403 | - | A Tenant without an active lease submitted a complaint. |
| `PASSWORD_LOGIN_REQUIRED` | 403 | - | The current session did not start with a password login. |
| `PROPERTY_LIMIT_REACHED` | 403 | - | The Owner's plan allows no more properties. |
| `PROPERTY_READ_ONLY` | 403 | - | The property is view-only (rule 10). |
| `REAUTHENTICATION_REQUIRED` | 403 | - | The session has no recent re-authentication (§7). |
| `ROOM_LIMIT_REACHED` | 403 | - | The Owner's plan allows no more rooms in the property. |
| `ROOM_READ_ONLY` | 403 | - | The room is view-only (rule 10). |
| `COMPLAINT_NOT_FOUND` | 404 | - | The complaint does not exist or the caller cannot see it. |
| `EMAIL_CHANGE_NOT_FOUND` | 404 | - | The email-change link is unknown. |
| `INSTALLMENT_PAYMENT_NOT_FOUND` | 404 | - | The installment payment does not exist on the bill. |
| `INSTALLMENT_PLAN_NOT_FOUND` | 404 | - | The bill has no approved installment plan. |
| `INSTALLMENT_REQUEST_NOT_FOUND` | 404 | - | The installment request does not exist on the bill. |
| `INVITATION_NOT_FOUND` | 404 | - | The invitation link is unknown, or its Tenant was deleted. |
| `MANAGER_NOT_FOUND` | 404 | - | The Manager does not exist, was deleted or belongs to another Owner. |
| `NOTIFICATION_NOT_FOUND` | 404 | - | The notification does not exist or belongs to another user. |
| `NOT_FOUND` | 404 | - | No such path, or an internal endpoint that is switched off. |
| `PASSWORD_RESET_NOT_FOUND` | 404 | - | The password-reset link is unknown. |
| `PHOTO_NOT_FOUND` | 404 | - | The complaint has no photo. |
| `PROPERTY_NOT_FOUND` | 404 | `propertyId` or `propertyIds.<index>` when sent in the body | The property does not exist, was deleted or the caller cannot access it. |
| `RECEIPT_NOT_FOUND` | 404 | - | The rent bill has no receipt. |
| `RENT_BILL_NOT_FOUND` | 404 | - | The rent bill does not exist or the caller cannot see it. |
| `ROOM_NOT_FOUND` | 404 | `roomId` when sent in the body | The room does not exist, was deleted or the caller cannot access it. |
| `SESSION_NOT_FOUND` | 404 | - | The session does not exist, has ended or belongs to another user. |
| `SUBSCRIPTION_ORDER_NOT_FOUND` | 404 | - | The order does not exist or belongs to another Owner. |
| `TENANT_NOT_FOUND` | 404 | - | The Tenant does not exist, was deleted or the caller cannot access it. |
| `USER_ACCOUNT_NOT_FOUND` | 404 | - | The account does not exist or has not been activated. |
| `CANNOT_MODIFY_OWN_ACCOUNT` | 409 | - | An Admin tried to deactivate or delete their own account. |
| `COMPLAINT_NOT_NEW` | 409 | - | Only the author of a complaint in *Baru (New)* can edit, withdraw or replace its photo. |
| `COMPLAINT_STATUS_NOT_NEXT` | 409 | `status` | The transition is unavailable, a required handling note is missing, or the complaint is *Ditarik (Withdrawn)*. |
| `COMPLAINT_WITHDRAWN` | 409 | - | Management cannot classify a withdrawn complaint. |
| `EMAIL_ALREADY_REGISTERED` | 409 | `email` | The email belongs to another account. |
| `EMAIL_ALREADY_VERIFIED` | 409 | - | Verification was asked for an account whose email is already verified. |
| `EMAIL_CHANGE_EXPIRED` | 409 | - | The email-change link has expired. |
| `EMAIL_CHANGE_USED` | 409 | - | The email-change link was already used. |
| `GOOGLE_ACCOUNT_ALREADY_REGISTERED` | 409 | - | The Google identity is already linked to an account. |
| `GOOGLE_ALREADY_LINKED` | 409 | - | The account already has a linked Google identity. |
| `GOOGLE_NOT_LINKED` | 409 | - | The account has no linked Google identity. |
| `INSTALLMENT_BILL_NOT_ELIGIBLE` | 409 | - | The bill cannot accept the requested installment action. |
| `INSTALLMENT_DUE_DATE_PASSED` | 409 | - | The Tenant must update the proposed installment dates. |
| `INSTALLMENT_PAYMENT_EXCEEDS_BALANCE` | 409 | - | The payment amount exceeds the bill’s remaining balance. |
| `INSTALLMENT_PAYMENT_NOT_PENDING` | 409 | - | The transfer is no longer awaiting verification. |
| `INSTALLMENT_PAYMENT_NOT_RECORDED` | 409 | - | Only a recorded installment payment can be voided. |
| `INSTALLMENT_PLAN_ACTIVE` | 409 | - | The bill uses the installment payment actions. |
| `INSTALLMENT_REQUEST_ALREADY_PENDING` | 409 | - | The bill already has a pending installment request. |
| `INSTALLMENT_REQUEST_NOT_PENDING` | 409 | - | The request has already been closed or decided. |
| `INSTALLMENT_REQUEST_STALE` | 409 | - | The request version is no longer current. |
| `INVITATION_EXPIRED` | 409 | - | The invitation link has expired. |
| `INVITATION_ROLE_MISMATCH` | 409 | - | The caller's account cannot accept this kind of invitation. |
| `INVITATION_USED` | 409 | - | The invitation link was already used or replaced by a newer one. |
| `MANAGER_ALREADY_ACTIVE` | 409 | - | The Manager has activated their account, so there is no invitation link to regenerate. |
| `MANAGER_ALREADY_ADDED` | 409 | - | The Manager already works for the inviting Owner. |
| `OWNER_HAS_ACTIVE_LEASE` | 409 | - | The Owner has a property with an active lease. |
| `PASSWORD_ALREADY_SET` | 409 | - | The account already has a local password. |
| `PASSWORD_NOT_SET` | 409 | - | The account has no local password. |
| `PASSWORD_RESET_EXPIRED` | 409 | - | The password-reset link has expired. |
| `PASSWORD_RESET_USED` | 409 | - | The password-reset link was already used. |
| `PROPERTY_BANK_ACCOUNT_MISSING` | 409 | - | The property has no bank account for rent transfers. |
| `PROPERTY_HAS_ACTIVE_LEASE` | 409 | - | A room of the property has an active lease. |
| `PROPERTY_NAME_TAKEN` | 409 | `name` | The Owner already has a property with this name. |
| `PURCHASE_TOKEN_IN_USE` | 409 | - | The purchase token is held by another Owner. |
| `RENT_BILL_NOT_AWAITING_VERIFICATION` | 409 | - | The rent bill is not *Menunggu Verifikasi (Awaiting Verification)*. |
| `RENT_BILL_NOT_PAYABLE` | 409 | - | The rent bill is not *Belum Bayar (Unpaid)* or *Ditolak (Rejected)*. |
| `RENT_BILL_NOT_UPLOADABLE` | 409 | - | A receipt cannot be uploaded for the rent bill in its current status. |
| `RESOURCE_VERSION_CONFLICT` | 409 | - | The `If-Match` version of the edit is not the record's current version; nothing was saved (rule 3). |
| `ROOM_HAS_ACTIVE_LEASE` | 409 | - | The room has an active lease. |
| `ROOM_NOT_VACANT` | 409 | `roomId` | The room already has a Tenant. |
| `ROOM_NUMBER_TAKEN` | 409 | `number` | The property already has a room with this number. |
| `SESSION_IS_CURRENT` | 409 | - | The session to end is the caller's own. |
| `SUBSCRIPTION_AUTO_RENEWING` | 409 | - | The Owner's Google Play subscription still renews; it must be cancelled in Google Play first. |
| `SUBSCRIPTION_NOT_AN_UPGRADE` | 409 | - | The ordered plan is not higher than the current one. |
| `SUBSCRIPTION_ORDER_CLOSED` | 409 | - | The order failed or expired. |
| `TENANT_ALREADY_ACTIVE` | 409 | - | The Tenant has activated their account, so there is no invitation link to regenerate. |
| `TENANT_HAS_ACTIVE_LEASE` | 409 | - | The Tenant has an active lease. |
| `USER_ACCOUNT_DELETED` | 409 | - | The account is *Dihapus (Deleted)* and cannot be changed. |
| `COMPLAINT_CATEGORY_INVALID` | 422 | `category` | The category is not one of the complaint categories. |
| `CURRENT_PASSWORD_INCORRECT` | 422 | `currentPassword` | The current password is wrong. |
| `GOOGLE_ACCOUNT_MISMATCH` | 422 | the Google token field | The Google token belongs to another identity than the one linked to the account. |
| `GOOGLE_EMAIL_UNVERIFIED` | 422 | `idToken` | The Google account's email is not verified. |
| `INSTALLMENT_SCHEDULE_INVALID` | 422 | `installments` | The proposed amounts, dates, or total do not satisfy the schedule rules. |
| `KEPT_PROPERTIES_INVALID` | 422 | `keptPropertyIds` | The confirmed properties are not valid for the target plan. |
| `KEPT_ROOMS_INVALID` | 422 | `keptRoomIds` | The confirmed rooms are not valid for the target plan. |
| `MANAGER_NAME_NOT_EDITABLE` | 422 | `name` | The name of an *Aktif (Active)* Manager cannot be changed. |
| `NOTIFICATION_CATEGORIES_INVALID` | 422 | `items` | The settings do not hold exactly the categories of the caller's role. |
| `PASSWORD_INCORRECT` | 422 | `password` | The password is wrong. |
| `PASSWORD_TOO_COMMON` | 422 | the password field | The password breaks a password rule (§7). |
| `PASSWORD_UNCHANGED` | 422 | `newPassword` | The new password equals the current one. |
| `PHOTO_TOO_LARGE` | 422 | `file` | The photo is larger than 5 MB. |
| `PHOTO_TYPE_INVALID` | 422 | `file` | The photo is not a JPG or PNG image. |
| `PROPERTY_ADDRESS_MATCH_INVALID` | 422 | `addressPlaceId` | The selected place is unavailable, is outside Indonesia, is too broad, or does not match the address text. |
| `PURCHASE_PRODUCT_MISMATCH` | 422 | `purchaseToken` | The purchased product or base plan differs from the order. |
| `PURCHASE_TOKEN_INVALID` | 422 | `purchaseToken` | Google does not know the purchase token, or it was bought for another account. |
| `REASON_REQUIRED` | 422 | `reason` | A reason is required and was empty. |
| `RECEIPT_TOO_LARGE` | 422 | `file` | The receipt is larger than 5 MB. |
| `RECEIPT_TYPE_INVALID` | 422 | `file` | The receipt is not a JPG or PNG image. |
| `RECEIVED_ON_IN_FUTURE` | 422 | `receivedOn` | The payment date is after today in Asia/Jakarta. |
| `STATUS_UNCHANGED` | 422 | `status` | The target status equals the current one. |
| `SUBSCRIPTION_NOT_A_DOWNGRADE` | 422 | `planCode` | The target plan is not lower than the current one. |
| `TENANT_NAME_NOT_EDITABLE` | 422 | `name` | The name of an *Aktif (Active)* Tenant cannot be changed. |
| `VALIDATION_FAILED` | 422 | the first invalid field | The request failed validation (rule 2). |
| `VERIFICATION_CODE_EXPIRED` | 422 | `code` | There is no code, it expired, or 5 wrong attempts voided it. |
| `VERIFICATION_CODE_INVALID` | 422 | `code` | The code is wrong. |
| `TOO_MANY_ATTEMPTS` | 429 | - | Too many failed password changes in a row; sent with `Retry-After`. |
| `TOO_MANY_LOGIN_ATTEMPTS` | 429 | - | The email is locked after repeated failed logins; sent with `Retry-After`. |
| `VERIFICATION_CODE_TOO_SOON` | 429 | - | A new code was requested within 60 seconds of the last one; sent with `Retry-After`. |
| `INTERNAL_ERROR` | 500 | - | An unexpected failure, or a stored receipt or photo that cannot be read. |
| `JOBS_FAILED` | 500 | - | Internal endpoints only: at least one daily job failed. |
| `GOOGLE_PLAY_UNREACHABLE` | 503 | - | Google Play could not be reached, or acknowledging the purchase failed; nothing was saved. |
| `PROPERTY_ADDRESS_SEARCH_UNAVAILABLE` | 503 | - | Property address search or validation is unavailable. A manual address can still be saved. |

**In the OpenAPI document** every operation declares the error statuses it can return, each with the error object of rule 2 as its body (including `422`, which is `VALIDATION_FAILED` and the field errors of its use case, not the framework's default validation body), and an `x-error-codes` extension that lists the codes it can answer, sorted by status and then by code. The authentication, role and request-validation errors an operation can answer are included. Errors that reach no endpoint, such as an unknown path, take their HTTP status phrase as code (`NOT_FOUND`, `METHOD_NOT_ALLOWED`) and are not declared per operation. `NOT_FOUND`, `UNAUTHORIZED` and `JOBS_FAILED` also serve the internal endpoints, which are not in the OpenAPI document.

## 7. Account access

*Shared with niscala-app.*

<!-- shared:begin -->
Login and sign-up are preconditions, not use cases. All use cases assume a valid session. The account identifier is **email**.

- **Owner** signs up and logs in with Google or a local password (FR-20).
- **Tenant** activates through an invitation link shared by management. During activation the tenant completes whatever data management left empty, including email and at least 2 emergency contacts if management gave none, then chooses Google or a local password (FR-01). A person who already has a Tenant account can accept the link with that account, so one account may rent in several places.
- **Manager** activates through an invitation link shared by the Owner, enters their own email, and chooses Google or a local password; a person who already has a Manager account can accept the link with that account (FR-26).
- **Indonesian mobile numbers:** Tenant and Manager phone numbers and emergency-contact phone numbers accept `08`, `628` or `+628` followed by 8 to 11 digits after removing spaces and dashes. The API stores and returns digits starting with `08`.
- **Profile menu (FR-30):** a Google-only user can add a local password. A password user can link Google, but only after logging in with the password. The app never links accounts automatically by matching email.
- **Local password rules (NFR-11, NIST SP 800-63B Rev. 3, AAL1).** These apply only to accounts with a local password:
    - minimum 8 characters, and at least 64 accepted;
    - no composition rules and no forced periodic change;
    - a show-password toggle while typing;
    - the backend rejects common passwords (a local list), a single repeated character or an ascending/descending run, and passwords containing "niscala" or the user's email local part or name (when ≥ 4 characters). It also rate-limits failed logins. The app's strength meter is a hint only. The app shows these errors in Indonesian, mapped from the error code the API returns.
- **Sessions (FR-33, NFR-18):**
    - a user may be logged in on several devices at once;
    - a user can list their sessions and end the session of one other device or of all other devices (UC-37);
    - after a password change, the user is offered to log out all other devices (UC-38);
    - a session ends after 90 days without use, and at most 1 year after the last authentication regardless of activity; refreshing restarts the 90 days but never the 1 year (longer than the 30-day reauthentication that NIST SP 800-63B Rev. 3, AAL1 recommends, so that tenants who open the app only around due dates are not logged out between visits);
    - a session ended by the user or by Admin stops working within 15 minutes at most.
<!-- shared:end -->

Additional backend rules:

- Rate limiting of failed logins MUST NOT use a puzzle-style CAPTCHA or a "retype the code" check. The API returns an error code the app shows in Indonesian.
- Deactivating or deleting an account ends its sessions (UC-30, UC-34, UC-35).
- **Password blocklist.** Checked on registration, on adding a password and on changing a password, after lowercasing. Reject if the password:
    - is in `data/common-passwords.txt` (top 100,000 from SecLists, MIT; loaded into a set at startup);
    - is one repeated character or an ascending/descending run (`aaaaaaaa`, `12345678`, `abcdefgh`);
    - contains "niscala", or the user's email local part or name (when ≥ 4 characters).

  The error code is `PASSWORD_TOO_COMMON` (422, on the password field). A run must cover the whole password (`12345678`, not `12345679`). At sign-up the password is checked before the email is checked for duplicates.
- **Sessions.** One `sessions` row per device, holding the hashed refresh token, device name, platform, login method, `last_active_at`, `reauthenticated_at` and `revoked_at`. Revoking a session sets `revoked_at`. Access tokens live 15 minutes at most, so a revoked session stops working within 15 minutes. No IP address or location is stored. A session may hold one push token, removed with the session.
- **Tokens.** The access token is a signed JWT valid for 15 minutes at most, sent as `Authorization: Bearer <token>`, and identifies the session. The refresh token is opaque, stored hashed on the `sessions` row, and rotated on every use: the old one stops working at once. Presenting an already-rotated or revoked refresh token ends that session. Refreshing restarts the 90-day idle window and never extends the 1-year cap; a refresh after either limit fails and the session is ended. A failed refresh answers `401` with `REFRESH_TOKEN_INVALID`; the 1-year cap counts from the login that started the session. The backend also checks the session on every request, so an ended session stops working at once, not only after the access token expires. Sign-up, login, activation and refresh return both tokens in the JSON body. Every refresh token a session has rotated away from is kept (hashed) until the session ends, so reuse of any of them is detected.
- **Re-authentication.** Some changes need a recent re-authentication of the session. The caller proves they hold the account with their password or, for an account that signs in with Google, a fresh Google ID token of the linked account; the session is then marked re-authenticated for 5 minutes. Failed attempts count toward the same per-email lock as login failures. Changing a property's bank account is the only such change for now.
    - Re-authentication belongs to the session that did it; other sessions of the user are not affected. The 5 minutes count from the moment of the last successful re-authentication, and a change that needs it answers `REAUTHENTICATION_REQUIRED` (403) once they have passed.
    - With the password: a wrong password answers `PASSWORD_INCORRECT` (422, field `password`) and counts toward the lock; while the email is locked the answer is `TOO_MANY_LOGIN_ATTEMPTS` (429) even for the right password; an account without a password answers `PASSWORD_NOT_SET` (409). A successful re-authentication clears the failure count, like a successful login. The account's email must be verified first.
    - With Google: an account without a linked Google identity answers `GOOGLE_NOT_LINKED` (409); a token of another Google identity answers `GOOGLE_ACCOUNT_MISMATCH` (422, field `idToken`) and counts toward the lock; a token that fails verification answers `GOOGLE_TOKEN_INVALID` and does not count. While the email is locked the answer is `TOO_MANY_LOGIN_ATTEMPTS` (429) before the token is compared.
- **Single-use links.** Invitation links last 7 days. Password-reset links last 30 minutes. Both can be used once. Creating a new invitation link or a new reset link invalidates the previous one.
- **Email.** Emails are trimmed and compared case-insensitively. An email belongs to one account.
- **Email verification** applies only to accounts with a local password (Owner sign-up, and Tenant or Manager activation with a password). Accounts created with Google count as verified. Verification uses a 6-digit code emailed to the account, valid 10 minutes, voided after 5 wrong attempts. A new code can be requested once every 60 seconds; requesting one voids the previous. Until the code is confirmed, the account can log in and use only the endpoints needed to verify the email, read its profile and log out; every other endpoint answers `EMAIL_NOT_VERIFIED` (403). Error codes of sign-up, login and verification:
    - `EMAIL_ALREADY_REGISTERED` (409, field `email`): sign-up with an email that belongs to an account;
    - `INVALID_CREDENTIALS` (401): login with an unknown email, a wrong password or an account without a password, all answered the same way;
    - `VERIFICATION_CODE_INVALID` (422, field `code`): wrong code, counted toward the 5 attempts;
    - `VERIFICATION_CODE_EXPIRED` (422, field `code`): no code, an expired code or one voided by 5 wrong attempts;
    - `VERIFICATION_CODE_TOO_SOON` (429, with `Retry-After`): a new code requested within 60 seconds of the last one;
    - `EMAIL_ALREADY_VERIFIED` (409): verification asked for an account that is already verified.

  Codes and links are emailed through Resend as Indonesian plain text. Without the Resend settings (development) they are written to the server log instead.
- **Google.** The app obtains a Google ID token and sends it; the backend verifies signature, audience and expiry and uses the token's `sub` as the identity. One Google identity belongs to one account. Google login finds the account by that identity, never by email (§7, "never links accounts automatically"). A Google-only account that is asked for a password reset receives nothing. Unlinking Google is not offered. Accepted audiences come from `GOOGLE_CLIENT_IDS`. A token that fails verification answers `GOOGLE_TOKEN_INVALID` (401, field `idToken`). Sign-up, activation and linking need a verified Google email (`GOOGLE_EMAIL_UNVERIFIED`, 422) and refuse a Google identity already linked to an account (`GOOGLE_ACCOUNT_ALREADY_REGISTERED`, 409) or an email that belongs to an account (`EMAIL_ALREADY_REGISTERED`). An Owner who signs up with Google may send a `name` (1 to 100 characters), which becomes the account name. Without one, the name is the token's name, or the part of the email before the @, cut to 100 characters. The name is set only at sign-up; afterwards only an Admin edits it (UC-34). Google login with an unknown or deleted identity answers `INVALID_CREDENTIALS`; a *Nonaktif* account answers `ACCOUNT_INACTIVE`. Google logins are not counted as login failures.
- **Login failures.** Failed local logins are counted per email address; after 5 failures the address is locked for 15 minutes and login answers `TOO_MANY_LOGIN_ATTEMPTS` with a `Retry-After` header, even for the right password. A successful login before the limit resets the count.
    - The count is kept for any email, registered or not, so the response does not reveal whether an account exists. Emails differing only by case or surrounding spaces share a count.
    - The 5th failure still answers `INVALID_CREDENTIALS` and starts the lock; attempts during the lock answer `TOO_MANY_LOGIN_ATTEMPTS`, do not count and do not extend it. When the lock ends the count starts again from zero.
    - Failures do not age: 4 failures a month ago and 1 now still lock, until a successful login resets the count.
- **Suspended accounts.** Password login of a *Nonaktif* account answers `ACCOUNT_INACTIVE` (403), checked after the password, so a wrong password still answers `INVALID_CREDENTIALS`. A *Dihapus* account answers `INVALID_CREDENTIALS`.
- **Password length.** A new password is 8 to 128 characters; login accepts any non-empty password.
- **Password reset.** Requesting a reset answers the same way whether or not the email is registered. Completing a reset sets the new password (checked against the password rules) and ends every session of the account. Only an *Aktif* account with a local password receives the link. A repeat request within 60 seconds of the previous link sends nothing and preserves the existing link; its response stays the same. The preview and the reset answer `PASSWORD_RESET_NOT_FOUND` (404) for an unknown token or an account that is no longer eligible; `PASSWORD_RESET_USED` (409) for a used or replaced link; `PASSWORD_RESET_EXPIRED` (409) after 30 minutes; used wins over expired. A completed reset also marks the email verified and clears the failed-login count.
- **Invitation activation.** A public preview endpoint returns the details shown on the activation screen while the link is usable; used and expired links return typed errors. Activation consumes the link, creates the account, starts a session and, for a local password, requires email verification. On the password path the person types their own email, for a Tenant and a Manager alike; a Google activation uses the Google account's email. The email MUST NOT already belong to another account, except when the person accepts with an existing account (next bullet). For a Tenant whose emergency contacts are still missing, activation MUST receive 2 to 4 contacts.
    - An unknown link answers `INVITATION_NOT_FOUND` (404), also for a Tenant that was deleted. A link is `used` once it was used, was replaced by a newer link, or its Tenant is already active; otherwise `expired` after its 7 days; otherwise `valid`. `used` wins over `expired`. Activating with a `used` link answers `INVITATION_USED` and with an `expired` link `INVITATION_EXPIRED`, both 409. Both the public activation preview and the signed-in acceptance preview return details only while the link is usable. A used link answers `INVITATION_USED` (409), and an expired link answers `INVITATION_EXPIRED` (409); `used` wins when both apply.
    - The person may correct the name. When management already entered 2 to 4 emergency contacts, contacts sent at activation are ignored.
    - The email the person types is trimmed and compared case-insensitively; one that already belongs to an account answers `EMAIL_ALREADY_REGISTERED`. The password follows the password rules of this section.
    - A Manager invitation pre-fills the name the Owner entered, which the person may correct; its preview lists the properties assigned to the Manager by the inviting Owner. Activating sets the account's email and password and makes the Manager *Aktif* for that Owner. Emergency contacts do not apply to a Manager and are ignored.
- **Accepting an invitation with an existing account** needs a session. One account has one role, so an invitation for another role is refused. A logged-in Manager account may accept a Manager invitation; it keeps the assignments from other Owners and gains the new ones. Accepting consumes the link and notifies the inviting Owner. Declining is not a server action: the link stays valid until it expires.
    - Checks run in this order: the link (`INVITATION_NOT_FOUND`, `INVITATION_USED`, `INVITATION_EXPIRED`), then the role (`INVITATION_ROLE_MISMATCH`, 409), then a Manager who already works for the inviting Owner (`MANAGER_ALREADY_ADDED`, 409). On acceptance of a Tenant invitation the Tenant record moves to the accepting account and keeps its id, together with its lease and emergency contacts; the account's name stays as it is, and the record keeps the phone and occupation management entered. When the record has fewer than 2 emergency contacts, acceptance MUST receive 2 to 4. On acceptance of a Manager invitation the inviting Owner's Manager record moves to the accepting account and keeps its id, together with that Owner's property assignments; the accepting account's other assignments stay. The preview reports a blocker (`roleMismatch`) instead of an error.
- **Add a local password (profile).** For a Google-only account. The request carries a fresh Google ID token whose identity MUST be the one linked to the account. An account that already has a password answers `PASSWORD_ALREADY_SET` (409). A token that fails verification answers `GOOGLE_TOKEN_INVALID` (401, field `googleIdToken`); an account without a linked Google identity answers `GOOGLE_NOT_LINKED` (409); a token of another Google identity answers `GOOGLE_ACCOUNT_MISMATCH` (422, field `googleIdToken`). The password rules of this section apply. Adding a password does not end any session.
- **Link Google (profile).** For an account with a local password. The current session MUST come from a password login (`PASSWORD_LOGIN_REQUIRED`, 403, otherwise). A token that fails verification answers `GOOGLE_TOKEN_INVALID` (401, field `idToken`). A token whose email is unverified answers `GOOGLE_EMAIL_UNVERIFIED` (422, field `idToken`). An account that is already linked answers `GOOGLE_ALREADY_LINKED` (409); a Google identity linked to another account answers `GOOGLE_ACCOUNT_ALREADY_REGISTERED` (409). The account's email, name and password do not change.
- **Profile.** The profile is read-only for its owner; only an Admin edits an account (UC-34).
- **Links and the app.** Invitation links (`/invitations/{token}`), password-reset links (`/password-reset?token=`) and email-change links (`/email-change?token=`) are https links on `INVITATION_BASE_URL`. Its host MUST be the API host, or a host that forwards to it, because Android opens such a link in the app only when the host serves a verified Digital Asset Links file. The API serves it at `GET /.well-known/assetlinks.json`: one `delegate_permission/common.handle_all_urls` statement for the Android package named by `GOOGLE_PLAY_PACKAGE_NAME` with the signing-certificate fingerprints of `ANDROID_CERT_SHA256` (comma separated, each 32 hexadecimal bytes separated by colons; another format stops the server from starting). It answers `404` while the package or the fingerprints are not configured. When the app is not installed, or the link is opened on a computer, the browser gets a small HTML page at the same three paths. The page is in Indonesian: it says to open the link on a phone with the Niscala app and, when the package is configured, links to the app's Google Play page; after installing the app, the user opens the link again. The page does not read the token, never repeats it and says nothing about whether it is valid. It is sent with `Cache-Control: no-store` and `Referrer-Policy: no-referrer`. The file and the pages are not part of the OpenAPI document.

## 8. Server-side rules per use case

Same IDs and order as the app's use cases. Only what the backend must enforce or return is listed. Permissions follow §4; "management" means Owner, or Manager on an assigned property.

### 8.1 Tenant (Penyewa)

**UC-01 View room and lease** (FR-02) · Tenant only. Returns every active lease of the Tenant, ordered by property name and then room number, each with its Tenant record id, the room (id, number, facilities, length and width in metres, each dimension null when unset), the property (id, name, address), the lease start and end dates, the rent per billing cycle and the billing cycle; a Tenant without an active lease gets an empty list. Nothing else about the property, such as its bank account, is returned. A view-only room or property does not hide the lease.

**UC-02 Submit maintenance complaint** (FR-03, FR-04, FR-25, FR-28) · Tenant with an active lease only. The request names the room (`roomId`) of one of the Tenant's active leases; any other room answers `ROOM_NOT_FOUND` (404, field `roomId`). Rejects an empty, too-short or too-long description with a field error (10 to 2000 characters after trimming). The author may supply `tenantUrgency`, an optional concern level distinct from management or AI triage. Saving the complaint MUST NOT depend on the AI result. After saving, the complaint is *Baru* and its classification state is exactly one of:
- *Sedang Diklasifikasi*: the Owner has an active subscription and the AI is working on the complaint (see below);
- a classification (category, urgency, suggested action);
- *Menunggu Klasifikasi*: the AI was attempted and failed or timed out;
- *Belum Diklasifikasi*: the Owner had no active subscription when the complaint was saved, so the AI was skipped.

The classification runs after the complaint is saved and committed, not inside the save: the response to the Tenant shows *Sedang Diklasifikasi*, and the state then changes to the classification or to *Menunggu Klasifikasi*. One attempt, no retry, at most 10 seconds; an error, a timeout, an answer whose category is not in the category list, or a suggested action longer than 300 characters or containing a link, an HTML tag or 8 or more digits in a row (spaces, dots and dashes between digits ignored) counts as a failure. A failure never undoes or blocks the saved complaint. A Tenant without an active lease is rejected with `NO_ACTIVE_LEASE` (403). Whether the Owner has an active subscription is decided when the complaint is saved. The classifier is a Gemini model, asked once for a category from the category list, an urgency (*Rendah*, *Sedang* or *Tinggi*) and a short suggested action in Indonesian for the property manager; the model is set by `GEMINI_MODEL`. Without a configured API key no classification is attempted and the complaint ends as *Menunggu Klasifikasi*. The complaint text is sent to the model as untrusted data, apart from the instructions, and the model is told not to follow instructions inside it.

Optionally, one photo of the problem: JPG or PNG, at most 5 MB; anything else gets a field error. It is attached after the complaint is saved, and the Tenant may attach or replace it while the complaint is *Baru*. A failed upload leaves the complaint saved, and the Tenant can retry. Only the Tenant who submitted the complaint can attach it. The type is decided from the file content, and 5 MB means 5 * 1024 * 1024 bytes. Errors: `PHOTO_TYPE_INVALID` and `PHOTO_TOO_LARGE` (422, field `file`); `COMPLAINT_NOT_NEW` (409) once the complaint is no longer *Baru*.

Only the submitting Tenant may edit or withdraw a complaint while it is *Baru (New)*. An edit can change the description, set tenant-reported urgency, or clear that urgency by sending null. It preserves the complaint ID, room, original timestamp and photo. An unchanged edit leaves the edit time as it was. A description change invalidates the AI result from the previous revision. The current text is eligible for one new AI attempt under the same subscription rule. Management's manual triage is retained. An urgency-only edit does not rerun the AI.

Withdrawal records a terminal event, removes the complaint from the active queue, and keeps its photo and history under the existing access and retention rules. Edits, repeated withdrawal and photo replacement after the complaint leaves *Baru (New)* answer `COMPLAINT_NOT_NEW` (409). The complaint row serializes writes against management changes, photo replacement and background classification. A result from an older description or received after withdrawal is discarded.

**UC-03 View complaint status and history** (FR-05) · The Tenant sees their own complaints, including withdrawn history. List and detail include status, classification state, tenant-reported urgency, last edit time (`editedAt`), and withdrawal time (`withdrawnAt`) when applicable. Detail adds classification, the actual status path with time, actor (`actorId`, empty if unknown) and handling note for each entry, and whether a photo is attached. A withdrawal carries `status: done` in list, detail and history for compatibility and `event: withdrawn` in the last history entry. The Tenant and management can fetch an attached photo. A complaint without one answers `PHOTO_NOT_FOUND` (404).

**UC-04 View rent payment history and status** (FR-06) · Tenant with an active lease. Bills and payments with status, period, amount and due date (bill date + grace period). Each bill carries its days overdue: the days past its due date while it is *Belum Bayar* or *Ditolak*, otherwise 0. A bill *Menunggu Verifikasi* is not overdue. Bill detail, for the Tenant and for management, includes the status history: every status the bill has had, starting with its creation. Each entry has the time, the actor (none for the system), whether it was a manual change (UC-09), the reason (for a rejection or a manual change) and, for *Lunas*, the method.

The bill list is sorted newest period first and has no pagination. It can be filtered by Tenant, by property and by payment status, and the status filter may be given several times. A Tenant without an active lease, or filtering by another Tenant's id, gets an empty list. Each bill carries its property, whether it is the current period (`isCurrent`: its period contains today in Asia/Jakarta) and whether a receipt can be uploaded for it (`canUploadReceipt`: *Belum Bayar* or *Ditolak*, and the property has a bank account; it describes the bill, not the caller's role). A bill that does not exist or that the caller cannot see answers `RENT_BILL_NOT_FOUND` (404); a bill without a receipt answers `RECEIPT_NOT_FOUND` (404).

**Bill generation** (FR-31) · An eligible lease without an issued bill receives its first bill for the current period in the same transaction as a successful add or edit. The daily job at 07:00 in Asia/Jakarta creates missing bills for current periods, including the first bill of a lease whose start date was in the future when saved. It runs before the due-date reminders and overdue notices of the same run. Both paths use the active lease in every property (a view-only property included, §6 rule 10) and whatever the account status of the Tenant:
- **Period.** A lease's periods start at its start date and step by its billing cycle, as for the next bill date (UC-19). Issuance creates a bill for the period that contains today (Asia/Jakarta) when that period has none. A missed run is made up by the next one, while the period is still current. Earlier periods never get a bill: a lease saved with a start date in the past is billed from its current period on, and the rent of its earlier periods is assumed settled outside the app.
- **Amount.** The lease's rent at the moment the bill is created. It is never prorated: a period cut short by the lease end date is billed in full. A later change of the rent does not change a bill that exists (UC-20).
- **No bill.** A lease without a start date, an ended lease (UC-21) and a period that starts after the lease end date get none.
- **Content.** The bill covers the period from its start date to the day before the next period starts. It is due on the start date plus the grace period (UC-04), and starts as *Belum Bayar* with the system as the actor of the first entry of its status history.
- **Timing.** Saving an eligible lease with no issued bills creates its first current-period bill in the save transaction. A future start waits for the daily job. Editing a lease with any issued bill does not create a bill during that save.
- **Repeat runs and overlap.** A period has at most one bill. Concurrent saves and daily runs, or a repeated run, create no duplicate bill, initial status entry or notification. A failed save commits neither the lease change nor its bill.
- **Notification.** Each new bill creates a `billIssued` notification for its Tenant (UC-06). A failure to notify never undoes the bill. Push delivery occurs after the enclosing transaction commits.

**UC-05 Upload transfer receipt** (FR-07) · Allowed for any of the Tenant's payments that is *Belum Bayar* or *Ditolak*, including an overdue one from an earlier period, and only when the property has a bank account. Images only: JPG or PNG, at most 5 MB; anything else gets a field error. Returns the property's bank account and the amount to transfer for the upload screen. On success: *Menunggu Verifikasi*. 5 MB means 5 * 1024 * 1024 bytes, and the image type is decided from the file content, not the declared type. A new upload replaces the receipt and clears a previous rejection reason. Errors: `RECEIPT_TYPE_INVALID` and `RECEIPT_TOO_LARGE` (422, field `file`); `RENT_BILL_NOT_UPLOADABLE` and `PROPERTY_BANK_ACCOUNT_MISSING` (409).

**UC-40 Request rent installments** (NKMA-131) · Tenant only, for a visible unpaid bill under UC-04, including overdue bills. The proposal has at least two positive whole-rupiah amounts on distinct dates (today or later in Asia/Jakarta), summing to the outstanding balance. Management judges the number of installments and final date. One request per bill may be pending. The Tenant may replace its current proposal in one operation; earlier versions remain in history. The Tenant may withdraw it and, after withdrawal or decline, submit again if the bill remains eligible. A request awaiting a decision leaves the original bill payable and its original reminders and overdue rules in force. A declined request leaves the same terms in force. A full payment closes any pending request.

**UC-06 View notifications** (FR-08) · All roles except Admin. The caller's in-app notifications, newest first, each with a read flag, type, creation time and the facts of the event it announces, as they were when it happened (for example the payment status the notification announces, not the bill's current status). Opening one marks it read; the caller can also mark all as read. Marking an already-read notification read changes nothing. A notification is created and kept even when its push is switched off or fails, and a failure to create or push one never undoes the event that caused it.

Notification types and who receives them:

| Type                   | Recipient                                  | Created when                                                                                                                                                                  |
|------------------------|--------------------------------------------|-------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| `billIssued`           | Tenant                                     | A rent bill is created (*Bill generation* under UC-04).                                                                                                                                       |
| `dueDateReminder`      | Tenant                                     | 3 days before a bill's due date at 07:00, if the bill is still *Belum Bayar* or *Ditolak*. Not sent for a bill issued fewer than 3 days before its due date. If the 07:00 run is missed, a later run sends it before the due date.                  |
| `billOverdue`          | Tenant; Owner and Managers of the property | At 07:00 on the day after a bill's due date, if the bill is still *Belum Bayar* or *Ditolak*. Once per bill. If the 07:00 run is missed, the next run sends it while the bill is still unpaid.                                                                  |
| `paymentStatusChanged` | Tenant                                     | Management changes a payment status (UC-07, UC-08, UC-09). Carries the new status, the method for *Lunas*, and the rejection or manual-change reason.                         |
| `complaintStatusChanged` | Tenant                                   | Management moves the Tenant's complaint to a new status (UC-24). Carries the status and the handling note.                                                                    |
| `complaintSubmitted`   | Owner and Managers of the property         | A Tenant submits a complaint (UC-02). Its saved snapshot precedes classification.                                                                                           |
| `receiptUploaded`      | Owner and Managers of the property         | A Tenant uploads a transfer receipt (UC-05).                                                                                                                                  |
| `cashPaymentRecorded`  | Owner                                      | A Manager records a cash payment (UC-08). Not sent when the Owner records it.                                                                                                 |
| `tenantActivated`      | Owner and Managers of the property         | A Tenant activates their account.                                                                                                                                             |
| `managerActivated`     | Owner                                      | A Manager activates their account.                                                                                                                                            |

`complaintSubmitted` is created when the complaint is saved, before classification, so it carries no category or urgency. Under `allUrgencies` it is pushed at once. Under `highOnly` the submission push waits for an AI result with *Tinggi (High)* triage and does not send if management has set lower triage or the complaint has been withdrawn. There is at most one high-urgency push attempt for the submission across text edits. Tenant-reported urgency does not affect either push rule. An edit or withdrawal leaves existing notification snapshots intact and creates no notification. Direct resolution and reopening use the existing status-change notification with the resulting status and tenant-visible reason. Push is sent through Firebase Cloud Messaging once the event is saved, so an event that fails sends no push (message format: §9). A push is tried once, with no retries beyond the FCM client's own. A token that FCM reports as unregistered or invalid is removed from its session, and any other failure is logged. A server without FCM credentials only writes pushes to its log. Errors: `NOTIFICATION_NOT_FOUND` (404); settings whose categories are not exactly the caller's role's `NOTIFICATION_CATEGORIES_INVALID` (422, field `items`).

For installment-managed bills, the reminder and overdue jobs use the approved installment dates. They send at most one reminder and one overdue notice per installment with an unpaid amount. Payment alerts use the existing billing, overdue bill, receipt upload, account activity, and payment status settings according to the corresponding ordinary-payment event. New or revised requests notify management; approval and decline notify the Tenant. Request submissions use the existing receipt-upload push setting for management. Decisions use the Tenant's existing payment-status setting.

Only clients sending `X-Niscala-Installments: 1` see installment events in notification lists, counts, and read actions. Only sessions registering a push token with `supportsInstallments: true` receive installment push events. Ordinary notifications and the settings payload keep their existing contract.

A Manager sees only notifications about properties currently assigned to them; a removed assignment hides them immediately. Times are 07:00 in Asia/Jakarta (WIB) for every user. Retention: notifications are kept, except those about the properties of an Owner whose account was deleted more than 90 days ago, which are deleted with that Owner's data (§8.5).

**Notification settings** (UC-06) · All roles except Admin. Each user has one push on/off switch per notification category, and the settings only control **push** delivery; every notification still appears in the list (UC-06). Categories by role:

| Category            | Roles          | Covers                                                                                                                                                                              |
|---------------------|----------------|-------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| `billing`           | Tenant         | `billIssued`, `dueDateReminder`, `billOverdue`                                                                                                                                      |
| `paymentStatus`     | Tenant         | `paymentStatusChanged`                                                                                                                                                              |
| `complaintProgress` | Tenant         | `complaintStatusChanged`                                                                                                                                                            |
| `newComplaint`      | Owner, Manager | `complaintSubmitted`; has an urgency scope: `allUrgencies` (default) or `highOnly` (only complaints classified with urgency *Tinggi*; unclassified complaints are not pushed under `highOnly`) |
| `receiptUpload`     | Owner, Manager | `receiptUploaded`                                                                                                                                                                   |
| `overdueBill`       | Owner, Manager | `billOverdue`                                                                                                                                                                       |
| `accountActivity`   | Owner, Manager | `tenantActivated`; and for the Owner also `managerActivated` and `cashPaymentRecorded`                                                                                              |

Defaults: every category on, scope `allUrgencies`. A user who never saved settings gets the defaults. The save replaces the whole resource and MUST contain exactly the categories of the caller's role. Whether the Android OS allows notifications, and per-channel sound or vibration, are handled by the app and the OS and are not stored here.

**Push token.** The app registers its device push token for the current session. One token per session; registering again replaces it. The token stops being used when the session ends (UC-37). Push is sent only for notifications whose category is switched on for that user. Push is delivered through Firebase Cloud Messaging (Android only); the token is the device's FCM registration token.

### 8.2 Management (Pemilik Kost and Pengelola Kost)

Lists are limited to the properties the caller may access: all of an Owner's own, or a Manager's assigned ones.

Every payment-status change (UC-05, UC-07, UC-08, UC-09) triggers regeneration of that Tenant's payment-pattern summary (UC-26). Changes made by management (UC-07, UC-08, UC-09) notify the Tenant (FR-08).

**UC-07 Verify or reject receipt** (FR-08, FR-09) · Lists payments *Menunggu Verifikasi*. Detail returns tenant, room, period, amount and the receipt image.
- Verify: *Menunggu Verifikasi* → *Lunas*. The payment date is the date the receipt was uploaded, in Asia/Jakarta.
- Reject: requires a rejection reason; *Menunggu Verifikasi* → *Ditolak*. The Tenant may upload again (UC-05).

A bill that is not *Menunggu Verifikasi* answers `RENT_BILL_NOT_AWAITING_VERIFICATION` (409); a blank rejection reason answers `REASON_REQUIRED` (422, field `reason`).

If notifying the Tenant fails, the status change still stands.

**UC-08 Record cash payment** (FR-08, FR-10) · Management only. For a bill that is *Belum Bayar* or *Ditolak*: takes the period and the date received (an invalid date gets a field error; a date after today in Asia/Jakarta gets `RECEIVED_ON_IN_FUTURE`, 422, field `receivedOn`) → *Lunas*, method *Tunai*. A bill in any other status answers `RENT_BILL_NOT_PAYABLE` (409).

**UC-09 Change payment status manually** (FR-08, FR-11) · Target status *Belum Bayar*, *Lunas* or *Ditolak*, with a **required** reason. Rejected with a field error if the target equals the current status or the reason is empty. When the target is *Lunas*, the method (*Tunai* or *Transfer*) and the date received are also required, with the same date rule as UC-08. For any other target they MUST be absent; otherwise a field error. Errors: `STATUS_UNCHANGED` (field `status`), `REASON_REQUIRED` (field `reason`) and `RECEIVED_ON_IN_FUTURE` (field `receivedOn`), all 422. Moving a *Lunas* bill to another status clears its method and payment date; moving to *Ditolak* keeps the reason as the rejection reason.

**UC-41 Review installment requests and record installment payments** (NKMA-131) · Owners and assigned Managers can read requests and payments. An Owner can approve or decline, as can an assigned Manager whose review permission is enabled for that property. A decision names the current pending proposal version. Approval waits for a full-payment receipt to be resolved. Approval requires a revised proposal if any proposed date has passed. Approval activates a fixed schedule against the original bill.

The Tenant may upload multiple transfer receipts, each with its own amount, image and review state, subject to UC-05's bank-account and file rules. The Owner or any assigned Manager can verify or reject each receipt, record a cash amount and received date, or void a recorded payment with a reason. Transfer payment dates are receipt upload dates in Asia/Jakarta. Pending, rejected and voided entries stay in history and add no credit. Recalculate from the remaining recorded entries when a payment is voided. Each recorded payment credits the earliest unpaid amount first, carrying any remainder to later installments. An amount greater than the remaining balance is refused at verification or when recording cash. The bill is paid when the balance reaches zero, and reopens if a void leaves a balance. Use the installment actions for all payment writes on an installment-managed bill.

The original amount and due date remain on the bill. An approved bill also reports paid, remaining and overdue amounts and the next installment due date. Installment detail includes individual due dates, amounts and credits, and the payment history. Overdue days are measured from the earliest unpaid past-due installment. Pending receipts do not pause reminders or reduce arrears.

**UC-10 Add property** (FR-12, FR-21) · Owner only. Name and address required. The name MUST be unique within the Owner's account, ignoring case and surrounding spaces; a duplicate gets `PROPERTY_NAME_TAKEN` on the field `name`. The name of a deleted property can be used again. Optional bank account for rent transfers: bank name, account number, account holder name. If any bank-account field is given, all three are required.
The Owner's plan limits the number of properties (Gratis 1, Basic 3, Pro unlimited). Adding a property when the Owner already has that many (view-only ones included, deleted ones excluded) is rejected with `PROPERTY_LIMIT_REACHED` (403).

An Owner can search by address text and select an address-level match in Indonesia. Search is optional and returns the candidate's `placeId` and display address. Saving a selection sends the displayed address and its `addressPlaceId`. The backend revalidates the selected place, country, address level and exact display address on save. A stale, unsupported or mismatched selection answers `PROPERTY_ADDRESS_MATCH_INVALID` (422, field `addressPlaceId`). Provider errors or missing provider configuration answer `PROPERTY_ADDRESS_SEARCH_UNAVAILABLE` (503), while a successful search with no matches returns an empty list. A manual address is saved without provider verification when no selection is sent. The search never blocks an ordinary manual save.

**UC-11 View properties** (FR-12, FR-21) · Accessible properties, each with name, address, `addressVerified`, room count, occupied room count and assigned managers. Detail adds the vacant room count, the nullable `addressPlaceId` and the bank account, if set. Existing addresses remain usable and start unverified.

**UC-12 Edit property** (FR-12) · Owner only. Edits name, address and bank account. Rejected with `PROPERTY_READ_ONLY` while the property is view-only (§6 rule 10). Changing the bank account (adding, replacing or removing it) needs a recent re-authentication of the session (§7); otherwise the request is rejected with `REAUTHENTICATION_REQUIRED` and nothing is saved. Editing the name or address does not, and neither does sending the bank account unchanged. Checks run in this order: role, access, view-only, version (§6 rule 3), re-authentication, name already taken (the property's own name never counts). A newly selected match follows the same verification as adding a property (UC-10), after those checks. A changed manual address clears the verification. Sending the unchanged address without a selected place ID preserves any existing verification, including for old clients.

**UC-13 Delete property** (FR-12) · Owner only. Rejected with `PROPERTY_HAS_ACTIVE_LEASE` (409) if any room of the property has an active lease, a view-only property included; nothing is deleted. On success the property's rooms and manager assignments are removed too. A view-only property can still be deleted, which frees a place under the plan limit.

**UC-14 Add room** (FR-12) · Fields:
- room number: required, trimmed, MUST be unique within the property ignoring case and surrounding spaces (`ROOM_NUMBER_TAKEN`, field `number`); the number of a deleted room can be used again;
- base rate: required, per month, greater than 0;
- `lengthM` and `widthM`: optional, in metres, each 0 < x ≤ 20 with at most 2 decimals. Both or neither, otherwise a field error on the dimension that is missing. Area is not stored;
- facilities: free-form tags. On save each tag is trimmed, lowercased and has repeated spaces collapsed; duplicates are dropped and empty tags are ignored. At most 30 characters per tag and 15 tags per room, counted after this normalization; going over either gives a field error on `facilities`. They are stored as one text-array column on the room.

The Owner's plan limits the number of rooms per property (Gratis 15, Basic and Pro unlimited). Adding a room when the property already has that many (view-only ones included, deleted ones excluded) is rejected with `ROOM_LIMIT_REACHED` (403). The limit is the plan of the property's Owner, also when a Manager adds the room. Adding to a view-only property is rejected with `PROPERTY_READ_ONLY`. Checks run in this order: role, property access, view-only, field rules, room number taken, room limit.

A suggestions endpoint returns the distinct facility tags already used on rooms of the same Owner (not deleted ones), sorted alphabetically. A Manager gets the tags of the property Owner's rooms, including properties not assigned to them.

**UC-15 View rooms** (FR-12) · The list is in natural order of the room number ("2" before "10"). A room that does not exist, was deleted or belongs to a property the caller cannot access answers `ROOM_NOT_FOUND` (404). Each room with number, base rate, occupancy, dimensions and facilities, plus, if occupied, the Tenant's name and the lease end date. Detail adds the Tenant's phone number, the lease start date and that lease's rent.

**UC-16 Edit room** (FR-12) · Same fields and rules as UC-14. Changing the base rate never changes the rent of existing leases. Rejected with `ROOM_READ_ONLY` (or `PROPERTY_READ_ONLY` for a view-only property) while the room is view-only. Checks run in this order: role, room access, property view-only, room view-only, version (§6 rule 3), field rules, room number taken (the room's own number never counts). A room is `editable` only when neither it nor its property is view-only.

**UC-17 Delete room** (FR-12) · Rejected with `ROOM_HAS_ACTIVE_LEASE` (409) if the room has an active lease, view-only or not. A view-only room, or a room of a view-only property, can still be deleted, which frees a place under the plan limit. Rooms are soft-deleted.

**UC-18 Add tenant** (FR-13) · Required: a room that is *Kosong*, name, phone number. Optional: occupation, emergency contacts, lease dates, billing cycle (default monthly from the lease start date), grace period (default 0), rent.
- Phone number: MUST be an Indonesian mobile number: after removing spaces and dashes, `08`, `628` or `+628` followed by 8 to 11 digits. Stored and returned as digits starting with `08`.
- Emergency contacts: 2 to 4, each with name, relationship and phone (same phone rule). Management may leave them empty while the account is *Belum Diaktifkan*; the Tenant then completes them during activation, which is rejected until there are 2 to 4 (§7). Exactly 1 contact is rejected with a field error.
- Rent: per billing cycle (the amount of one bill), greater than 0. If omitted on a monthly lease, it is set to the room's base rate; other cycles require it.
- Email is not set here; the Tenant fills it in during activation.
- Rejected with `ROOM_READ_ONLY` (or `PROPERTY_READ_ONLY` for a view-only property) while the room is view-only.
- A lease end date before the start date is a field error on `lease.endDate`; a missing rent on a non-monthly lease is a field error on `lease.rent`; a phone number that fails the rule is a field error on that phone field.
- A room that already has a Tenant is rejected with `ROOM_NOT_VACANT` (409, field `roomId`); a room that is not in the property or was deleted answers `ROOM_NOT_FOUND`.
- Checks run in this order: role, property access, property view-only, room, field rules. Owner, and Manager on an assigned property, may add Tenants.

On save the room becomes *Terisi* and an invitation link is created and returned. An eligible lease gets its first current-period bill in the same transaction (*Bill generation* under UC-04). If link creation fails, the Tenant is still saved, the response carries no invitation, and the link can be regenerated (UC-20).

**UC-19 View tenants** (FR-13) · Each Tenant with room number, name, account status, billing cycle and lease end date, plus the invitation expiry while the account is *Belum Diaktifkan*. Detail adds phone, email (once set), occupation, emergency contacts, the lease (dates, rent, billing cycle, grace period, next bill date) and, while the account is *Belum Diaktifkan*, the invitation: when it was created, when it expires, whether it has expired and, if not, its link.
- The list holds the Tenants with an active lease, ordered by room number in natural order, then name. A Tenant that does not exist, was deleted or belongs to a property the caller cannot access answers `TENANT_NOT_FOUND` (404).
- The **next bill date** is the first start of a billing period strictly after today (date in Asia/Jakarta). Periods start at the lease start date and step by the billing cycle (weekly: 7 days; monthly, quarterly, semiannual, annual: 1, 3, 6, 12 months), always counted from the start date so the day of the month is kept and clamped to the last day of a shorter month. It is empty when the lease has no start date or the result would fall after the lease end date. This is a future period boundary for display; the first current-period bill may already have been issued on save (*Bill generation* under UC-04).
- An invitation link is made of a random token. Only its hash is used to find it; the token itself is stored encrypted so the link can be shown again while the invitation is unused, not expired and not replaced.

**UC-20 Edit tenant** (FR-13) · Editable: name (only while the Tenant is not *Aktif*; a different name for an *Aktif* Tenant answers `TENANT_NAME_NOT_EDITABLE`, 422, field `name`, because the name belongs to the person's account), phone, occupation, emergency contacts, lease dates, rent, billing cycle, grace period; the same rules as UC-18 apply, and an *Aktif* Tenant's emergency contacts cannot be emptied. The room cannot be changed here. Rejects a lease end date before the start date. A rent or billing-cycle change applies **from the next bill onward**. A previously unbilled eligible lease gets its first current-period bill in the same transaction (*Bill generation* under UC-04). Rejected with `ROOM_READ_ONLY` (or `PROPERTY_READ_ONLY` for a view-only property) while the room is view-only.
Regenerate invitation link, for an unused or expired invitation (links last 7 days, §7): creates a new link and invalidates the old one. If regeneration fails, the old link stays valid. While an invitation is unused and not expired, its link can be shown again, so the backend keeps it in a form it can return (encrypted, not only hashed).
Checks run in this order: role, tenant access (`TENANT_NOT_FOUND`), property view-only, room view-only, version (§6 rule 3), field rules. Emptying the emergency contacts of an *Aktif* Tenant is a field error on `emergencyContacts`. Regenerating the link for an *Aktif* Tenant answers `TENANT_ALREADY_ACTIVE` (409). Regenerating is allowed while the room or property is view-only, since it changes no tenant data.

**UC-21 Delete tenant** (FR-13) · Soft delete of this Tenant record: the lease ends and the room becomes *Kosong*. Account access is revoked only when the account has no other live Tenant record. Payment and complaint history is kept. Rejected with `ROOM_READ_ONLY` (or `PROPERTY_READ_ONLY` for a view-only property) while the room is view-only.
Checks run in this order: role, tenant access (`TENANT_NOT_FOUND`), property view-only, room view-only. Deleting invalidates any unused invitation link of the record. When it was the account's last live Tenant record, it also ends every session of the Tenant and the Tenant's login answers `INVALID_CREDENTIALS`, as for an unknown email; otherwise the account keeps working for its other records.

**UC-22 Occupancy dashboard** (FR-14) · Per accessible property: room count, occupied count, vacant count, occupancy percentage and each room's number and occupancy, plus a summary across all accessible properties. All figures are computed here; the app computes none of them.
- A room is *Terisi* when it has an active lease, otherwise *Kosong* (§5).
- Occupancy percentage = occupied rooms ÷ rooms × 100, rounded to the nearest whole number (halves round up). It is 0 when there are no rooms. The summary percentage is computed from the summed counts, never as an average of the properties' percentages.
- Properties are ordered by name and rooms by room number (natural order, so "2" comes before "10").
- No accessible property gives a summary of zeros and an empty `items` list, not an error.
- Subscription state does not change this response.
- Owner, and Manager on assigned properties, only. View-only properties are included. Deleted rooms and properties are not counted.

**UC-23 Complaint list with AI classification** (FR-15, FR-25) · Complaints across accessible properties, sorted by urgency (high, medium, low, then complaints without a visible classification), then newest first. A complaint that does not exist or that the caller cannot see answers `COMPLAINT_NOT_FOUND` (404). Includes category, urgency and suggested action when available; otherwise the classification state. Without an active subscription, AI classification results are withheld (§6 rule 6); manual classifications (UC-36) are not. A withheld AI result is flagged as withheld, so the app can tell it apart from an unclassified complaint. A manual classification also returns who set it and the original AI result for that text, if any. The original AI result is withheld like any AI result. Optional `propertyId`, `urgency`, and `status` filters intersect with the caller's access. Urgency matches the visible triage and does not use tenant-reported urgency or expose withheld AI. The status filter accepts `new`, `inProgress`, `done` and `withdrawn`, with `done` matching resolved complaints and `withdrawn` matching withdrawn history. An omitted status filter includes all accessible history.

**UC-24 Change complaint status** (FR-16) · Owner, and Manager on an assigned property, only. The ordinary transitions are *Baru (New)* to *Diproses (In progress)* and *Diproses (In progress)* to *Selesai (Done)*. Management can also resolve a *Baru (New)* complaint directly as *Selesai (Done)* or reopen a *Selesai (Done)* complaint as *Diproses (In progress)*. Both require a nonblank, tenant-visible handling note after trimming. Ordinary transitions accept an optional handling note and store blank notes as none. Invalid transitions, missing required notes, repeats, and all transitions from *Ditarik (Withdrawn)* answer `COMPLAINT_STATUS_NOT_NEXT` (409, field `status`). Operations are allowed on a view-only property.

Each transition records the actual status, actor, time and handling note in history and creates one status-change notification for the Tenant (UC-06). Reopening preserves existing history. Tenant edit and withdrawal remain unavailable after reopening.

**UC-36 Classify complaint manually** (FR-32) · Management sets category and urgency on a complaint whose classification state is *Menunggu Klasifikasi* or *Belum Diklasifikasi*, or corrects an AI classification. The category MUST be one of the complaint categories, which an endpoint returns: *Listrik (Electricity)*, *Air (Water)*, *Bangunan (Building)*, *Perabot (Furniture)*, *Kebersihan (Cleanliness)*, *Keamanan (Security)*, *Internet (Internet)*, *AC/Pendingin (Air conditioning)* and *Lainnya (Other)*, in that order. The values are served and stored in Indonesian as written.
- Stored: the original AI result (if any), the manual values, the actor and the timestamp.
- An AI result that arrives after a manual classification is stored only as the original AI result when it still matches the current text revision and the complaint is not withdrawn. Manual values are preserved.
- No active subscription is required; this is not an AI feature.
- Submitting the current values changes nothing.
- Owner, and Manager on an assigned property. Allowed in every classification state, including *Sedang Diklasifikasi (Classifying)*. A withdrawn complaint answers `COMPLAINT_WITHDRAWN` (409). A category not in the list answers `COMPLAINT_CATEGORY_INVALID` (422, field `category`). Submitting the values already shown changes nothing.

**UC-25 Payment status of all tenants** (FR-17) · For a property and a date (default: today): each Tenant with room and the bill whose period contains that date, with its amount and payment status, or none. Each Tenant's payment history is the list of their bills. Only Tenants with an active lease in the property are listed, ordered by room number (natural order), then name. A property the caller cannot access answers `PROPERTY_NOT_FOUND` (404).

**UC-26 Payment-pattern summary** (FR-18, FR-19, FR-25, FR-28) · For every Tenant with an active lease in the property (ordered as in UC-25):
- rule-computed facts over the Tenant's **counted bills**: the last 6 bills, by due date, that are *Lunas* or overdue (UC-04). A counted bill is **late** if it was paid after its due date or is overdue.
    - on-time count and counted-bill count (e.g. 4 of 6);
    - average days late: the mean days late of the late counted bills, rounded to the nearest whole day. A bill paid late counts the days from its due date to its payment date; an overdue bill counts its days overdue so far. 0 if there are none;
    - arrears: the total amount of all the Tenant's overdue bills.
- an at-risk flag: at least 2 late counted bills, or any bill more than 7 days overdue;
- a bill paid exactly on its due date is on time, and an average that falls exactly halfway between two whole days rounds up;
- the stored AI summary, or none yet.

An installment-managed bill still occupies one place in the last-six history. An overdue or fully paid installment bill uses the worst installment lateness. Arrears include only unpaid amounts past their approved due dates. The two-late-bill threshold still counts bills; the seven-day rule uses the oldest unpaid installment. Approval, payment recording and voiding invalidate and refresh the stored summary when the relevant inputs change.

Without an active subscription, facts and flags are returned and the summary is withheld (flagged as withheld when one is stored). Reading this data never triggers AI generation. A payment-status change (UC-05, UC-07, UC-08, UC-09) removes the Tenant's stored summary. After the change is saved and committed, a new summary is generated if the Owner has an active subscription then: one Gemini request (model `GEMINI_MODEL`), no retry, at most 10 seconds, given the facts above and each counted bill's due date, status and days late, and no names or free text. It asks for one or two Indonesian sentences for management. An error, a timeout, an empty answer, or one over 500 characters or containing a link or an HTML tag counts as a failure and leaves no summary. A result computed from facts that changed while it ran is discarded. Without a configured API key no summary is generated.

### 8.3 Owner only (Pemilik Kost)

For each Manager-property assignment, the Owner can read and change whether that Manager can approve or decline installment requests. New and previously existing assignments default to allowed. An edit that keeps an assignment preserves the setting. Removing the assignment revokes access immediately. A restriction leaves request reading and installment payment actions available.

**UC-27 Add manager** (FR-22) · Owner only. Required: name (the Manager's full name, which pre-fills the account until the Manager activates and may be corrected then), phone (WhatsApp) and at least one property; every property MUST belong to the Owner (`PROPERTY_NOT_FOUND`, 404, field `propertyIds.<index>`, otherwise; a property listed twice is a field error on `propertyIds`). Optional: a nickname, this Owner's own name for the Manager; the app shows the nickname when set, otherwise the name. Nickname and phone are kept per Owner; the name belongs to the Manager's account, shared by every Owner the Manager works for.
- Phone number: the same rule as UC-18 (Indonesian mobile number, `08`, `628` or `+628` followed by 8 to 11 digits after removing spaces and dashes; stored and returned as digits starting with `08`).
- Email is not set here and nothing is emailed; the Manager types their own email during activation (§7), so a Manager's email is empty until then.

The account is created as *Belum Diaktifkan* and an invitation link is created and returned: single use, expiring 7 days after creation (§7). The Owner shares the link (copy, WhatsApp or QR). The response returns the Manager with the invitation.

**UC-28 View managers** (FR-22) · Owner only. Each Manager with name, phone, email (once set), assigned properties (id, name, address) and account status; the list can be limited to one property. Detail adds, while the account is not *Aktif*, the invitation: when it was created, when it expires, whether it has expired and, if not, its link. While an invitation is unused and not expired its link can be shown again, so the backend keeps it in a form it can return (as for UC-20). The list is ordered by nickname, or by name when there is none, ignoring case. Only this Owner's assigned properties are listed. A Manager that does not exist, was deleted or belongs to another Owner answers `MANAGER_NOT_FOUND` (404).

**UC-29 Edit manager** (FR-22) · Owner only. Replaces name, nickname, phone (same rule as UC-27) and assigned properties, keeping at least one property. Access to removed properties is revoked at once; assignments from other Owners are not touched. Email is not edited here. The name can be changed only while the Manager is not *Aktif*; a different name for an *Aktif* Manager answers `MANAGER_NAME_NOT_EDITABLE` (422, field `name`). Checks run in this order: role, Manager access (`MANAGER_NOT_FOUND`), version (§6 rule 3), field rules.
Regenerate invitation link: only for a Manager that is not yet *Aktif*; it creates a new link and invalidates the old one, and for an expired invitation it renews it. For an *Aktif* Manager it is rejected with `MANAGER_ALREADY_ACTIVE` (409).

**UC-30 Delete manager** (FR-22) · Owner only. Revokes this Owner's property assignments for the Manager and keeps the Manager's account. When no other Owner has a live record for the Manager, the account's sessions end and, because every record of the account is deleted, its login answers `INVALID_CREDENTIALS`. The Manager's action history is kept.

**UC-31 Choose subscription plan** (FR-23, FR-25) · Owner only. Returns the plans and the current subscription.
- Plans (server data, so prices and limits can change without an app release): Gratis (1 property, 15 rooms per property, no AI features, free), Basic (3 properties, unlimited rooms, AI features, Rp49.000 per month or Rp490.000 per year), Pro (unlimited properties, unlimited rooms, AI features, Rp129.000 per month or Rp1.290.000 per year). Each paid price carries its Google Play product id and base plan id.
- Current subscription: plan, status (*Gratis* or *Aktif*), billing period and end date while *Aktif*, whether it renews automatically, the number of properties in use, the open order *Menunggu Pembayaran* if any, and the scheduled downgrade if any. The end date is the last day of the paid period in Asia/Jakarta; a scheduled downgrade takes effect the day after.
- **Upgrade or first purchase:** confirming a paid plan and billing period creates an order *Menunggu Pembayaran*. Only a plan higher than the current one is accepted (`SUBSCRIPTION_NOT_AN_UPGRADE`, 409, otherwise). A new order expires any earlier open order of the Owner. An order expires 3 days after it was created. Every order of an Owner carries the same obfuscated account id, which the app passes to Google Play Billing. An order of another Owner, or an unknown one, answers `SUBSCRIPTION_ORDER_NOT_FOUND` (404).
- **Downgrade** (to Basic from Pro, or to Gratis): takes effect at the end of the paid period; until then the current plan stays fully active. The renewal itself is stopped or changed in Google Play. Before that, the Owner confirms which properties stay editable: exactly the target plan's limit, or all of them if the Owner has fewer (`KEPT_PROPERTIES_INVALID`). For Gratis the Owner also confirms which rooms of the kept property stay editable: exactly 15, or all if it has fewer (`KEPT_ROOMS_INVALID`). The confirmation is stored as the scheduled downgrade and can be replaced or cancelled. Only a plan lower than the current one is accepted, and only while a paid period runs (`SUBSCRIPTION_NOT_A_DOWNGRADE`, 422, field `planCode`). Kept properties must be the Owner's own live properties without duplicates (`KEPT_PROPERTIES_INVALID`, 422, field `keptPropertyIds`). Kept rooms must be live rooms of the kept property without duplicates, and empty unless the target is Gratis (`KEPT_ROOMS_INVALID`, 422, field `keptRoomIds`). Checks run in this order: role, downgrade, kept properties, kept rooms. Cancelling when nothing is scheduled succeeds. A daily job applies the downgrade once the paid period has ended; a confirmation counts only when its plan is the plan then in effect, otherwise the default below applies. Confirmed properties and rooms that were deleted by then are skipped, and the places they leave free are filled by the default below. At the end of the period, everything not kept becomes view-only (§6 rule 10). If the Owner made no confirmation, the backend keeps the earliest-created properties and, for Gratis, the occupied rooms first, then the lowest room numbers. Upgrading again, by purchase or by the development grant, makes every property and room editable again and removes the scheduled downgrade.

**UC-32 Pay for subscription** (FR-24, FR-25, FR-27) · Owner only. Payment runs through Google Play Billing. The app performs the purchase on the device and sends the purchase token for the order; the backend never charges money itself. For development, a command grants an Owner a paid period (`niscala-api grant-subscription`, see `README.md`); it is not an API endpoint and is not part of the contract.

The Owner's **effective plan** is the stored paid plan while its period has not ended (the end time is strictly in the future), otherwise Gratis. The plan limits and AI availability of UC-31 are read from it.
- The backend verifies the token with the Google Play Developer API, checks that the purchased product matches the order and that the token is not already used by another Owner, acknowledges the purchase, and sets the subscription from Google's data (plan, billing period, end date, renewal). Checks run in this order: role, the order (`SUBSCRIPTION_ORDER_NOT_FOUND`), a failed or expired order (`SUBSCRIPTION_ORDER_CLOSED`, 409; a succeeded order sent the same token is returned as it is), a token held by another Owner (`PURCHASE_TOKEN_IN_USE`, 409), then Google's answer: a token Google does not know, or one bought for another account id, is `PURCHASE_TOKEN_INVALID` (422, field `purchaseToken`), and a product or base plan that differs from the order is `PURCHASE_PRODUCT_MISMATCH` (422, field `purchaseToken`). A successful purchase makes every property and room editable again (UC-31).
- *Berhasil* (purchase completed) → the order is *Berhasil* and the subscription is *Aktif* at once;
- pending at Google (for example pay at a convenience store) → stays *Menunggu Pembayaran* and can be re-checked by sending the token again; verification is idempotent. Once its token was sent, the order no longer expires by time;
- *Gagal* (Google reports the purchase failed or canceled) or *Kedaluwarsa* (the purchase never completed in time) → the Owner may pay again with a new order.
- A purchase cancelled by the Owner in the Google Play sheet never reaches the backend; its order stays *Menunggu Pembayaran* until it expires or a new order replaces it.
- If Google Play is unreachable, or acknowledging the purchase fails, return an error (`GOOGLE_PLAY_UNREACHABLE`, 503); nothing is saved and the token can be sent again.
- Renewal, cancellation, refunds and plan changes happen in Google Play. The backend reflects them from Google's data. Google Play sends real-time developer notifications through Cloud Pub/Sub to an internal endpoint that is not part of the contract and is authenticated by Pub/Sub's signed OIDC token. Each notification makes the backend fetch the purchase from Google and update the subscription; a refund or revocation ends the paid period at once. Purchases are tied to the Owner by the obfuscated account id of the order. A daily job fetches again every subscription whose paid period ended up to 3 days ago or ends within a day, to recover missed notifications.

### 8.4 Admin

**UC-33 View user accounts** (FR-29) · Admin only. All accounts of every role, each with name, email, role (*Penyewa*, *Pemilik Kost*, *Pengelola Kost*, *Admin*) and status. Search by email (case-insensitive, matches any part of the current email) and filter by role; no match is an empty result. *Dihapus* accounts are hidden unless the caller asks for them. Detail adds the registration time, the login methods, the last login time, any pending email change and what the account is linked to: the properties an Owner owns or a Manager is assigned to, the number of active leases, and for a Tenant each active lease (property, room and lease end date). Accounts that have not been activated yet are not listed.

**UC-34 Edit user account** (FR-29) · Admin only. Changes name, email and status. The email MUST be unique among all accounts, deleted ones included; a duplicate gets a field error. The status is *Aktif* or *Nonaktif*; a *Nonaktif* account can be set back to *Aktif* at any time.
- Deactivating ends the account's sessions (they stop working within 15 minutes, §7). A deactivated account cannot log in. Its data and bills continue as before.
- An Admin cannot deactivate their own account (`CANNOT_MODIFY_OWN_ACCOUNT`). Editing their own name or email, and any action on other Admins, is allowed.
- An email change does not take effect at once. The backend sends a single-use verification link to the new address and a notice to the current one. The link is valid for 7 days. Until the link is confirmed the account keeps logging in with the current email, and the response carries the new address as the pending email with its expiry. Confirming the link replaces the email and clears the pending one. The link is confirmed with `POST /auth/email-changes`. An unknown token answers `EMAIL_CHANGE_NOT_FOUND` (404); a used or replaced one `EMAIL_CHANGE_USED` (409); one past its 7 days `EMAIL_CHANGE_EXPIRED` (409); used wins over expired. An email taken by another account in the meantime answers `EMAIL_ALREADY_REGISTERED`.
- Submitting the current email while a change is pending cancels the pending change.
- Submitting the current values changes no data; the version still rises (§6 rule 3).
- A *Dihapus* account cannot be edited.
- Errors: unknown or not-activated account `USER_ACCOUNT_NOT_FOUND` (404); *Dihapus* account `USER_ACCOUNT_DELETED` (409); a stale `If-Match` `RESOURCE_VERSION_CONFLICT` (409, checked right after those two); `CANNOT_MODIFY_OWN_ACCOUNT` (409); duplicate email `EMAIL_ALREADY_REGISTERED` (409, field `email`).

**UC-35 Delete user account** (FR-29) · Admin only. Soft delete that ends the account's sessions and cannot be undone from the app. An Admin cannot delete their own account (`CANNOT_MODIFY_OWN_ACCOUNT`); other Admins can be deleted. Rejected, each with its own error code, if the account is:
- an Owner with a property that has an active lease (`OWNER_HAS_ACTIVE_LEASE`);
- a Tenant with an active lease (`TENANT_HAS_ACTIVE_LEASE`).

Deleting an Owner archives their properties, rooms and the Managers' assignments to them (hidden and read-only; the history is kept for 90 days, §8.5). Deleting a Manager revokes their assignments. Payment and complaint history is kept in every case, and for an Owner until the purge in §8.5. An account already deleted through UC-21 or UC-30 is also *Dihapus* here. Deleting an already deleted account is rejected (`USER_ACCOUNT_DELETED`). Archiving is the same soft delete as UC-13. Deleting a Manager also deletes their Manager record at every Owner; deleting a Tenant also deletes the tenant record, as UC-21 does. An Owner whose Google Play subscription still renews is also rejected (`SUBSCRIPTION_AUTO_RENEWING`, 409), checked after the lease checks. The account's personal data is erased as in UC-39. `OWNER_HAS_ACTIVE_LEASE`, `TENANT_HAS_ACTIVE_LEASE` and `SUBSCRIPTION_AUTO_RENEWING` answer 409, `USER_ACCOUNT_NOT_FOUND` 404.

### 8.5 All roles

**UC-37 Manage active sessions** (FR-33, NFR-18) · Lists the caller's active sessions (not ended, not past the idle or 1-year limit (§7)), most recently active first. Each has device name, platform, login method (`google` or `password`) and last activity, and flags the current one (the session of the request). The platform is free text sent by the app at login (for example "Android 14"); the backend stores it as given and never branches on it. The caller can end the session of one other device or of all other devices. The current session is not ended here; it ends through normal logout.
- Ending a session sets its `revoked_at`; it stops working within 15 minutes (§7).
- Ending one session: a session that does not exist, is already ended, or belongs to another user gets the same not-found error (error code `SESSION_NOT_FOUND`). The current session gets `SESSION_IS_CURRENT`.
- Ending all other sessions with none to end is a success. Both end calls respond with no body.
- Available to every role and only on the caller's own sessions.
- `SESSION_NOT_FOUND` answers 404 and `SESSION_IS_CURRENT` 409. Since the session is checked on every request (§7), an ended session stops working at once.

**UC-38 Change password** (FR-33, NFR-11) · Takes the current password and a new one. The new password is checked against the §7 rules; the confirmation field is app-only. Errors, each with its error code and the field it belongs to:
- wrong current password: `CURRENT_PASSWORD_INCORRECT` (field `currentPassword`);
- new password shorter than 8 or longer than 128 characters: field error on `newPassword`;
- blocklisted (§7): `PASSWORD_TOO_COMMON`;
- same as the current password: `PASSWORD_UNCHANGED`;
- account has no local password (Google only): `PASSWORD_NOT_SET`; the user adds one from the profile menu first (§7);
- too many failed attempts: `TOO_MANY_ATTEMPTS`.

The current session stays logged in. The response says whether the user has other active sessions (`hasOtherSessions`), so the app can offer to end them (UC-37). Ending them is a separate call.

Checks run in this order: no password (`PASSWORD_NOT_SET`, 409), lock (`TOO_MANY_ATTEMPTS`, 429 with `Retry-After`), current password (`CURRENT_PASSWORD_INCORRECT`, 422), unchanged (`PASSWORD_UNCHANGED`, 422, field `newPassword`), blocklist (`PASSWORD_TOO_COMMON`, 422, field `newPassword`). A wrong current password counts toward the same per-email lock as failed logins (§7), and a successful change clears it.

**UC-39 Delete own account** (Google Play account deletion) · Tenant, Owner and Manager. An Admin answers `FORBIDDEN`. The caller's account is deleted as in UC-35 and its personal data is erased (below). It cannot be undone, and the response has no body (204). Checks run in this order: role, an Owner whose properties have an active lease (`OWNER_HAS_ACTIVE_LEASE`, 409), a Tenant with an active lease (`TENANT_HAS_ACTIVE_LEASE`, 409), an Owner whose Google Play subscription still renews (`SUBSCRIPTION_AUTO_RENEWING`, 409), recent re-authentication (`REAUTHENTICATION_REQUIRED`, 403, §7). The refusals come before re-authentication so nobody re-authenticates only to be refused. A refusal saves nothing.

**Erasure of personal data** (UC-35 and UC-39) · Done in the same transaction as the deletion.
- The account name becomes `Deleted account`. Email, password hash, Google identity and Google email are cleared, so the email address can be registered again and the Google identity can be linked to another account.
- The account's sessions end and their device names and push tokens are cleared. Pending email changes, password-reset links, email-verification codes, login-failure records and the account's notifications are deleted.
- Tenant records of the account: phone and occupation are emptied, emergency contacts and payment-pattern summaries are deleted.
- Manager records of the account: phone and nickname are emptied.
- The bank account of an Owner's deleted properties is cleared.
- Kept at deletion, because they are the Owner's records or purchase records: bills and their status history, transfer receipts, complaints and their photos, subscription orders. They no longer name a person. The Owner's records are deleted 90 days later (below); subscription orders stay.

**Retention of a deleted Owner's data** (UC-35 and UC-39) · A daily job deletes for good everything an Owner account owns once the account has been deleted for more than 90 days. The 90 days run from the deletion time of the account.
- Deleted: the Owner's properties and rooms, leases, bills with their status history and receipts (the stored files too), complaints with their status history and photos, payment-pattern summaries, invitations, the Tenant records and Manager records of the Owner, the notifications about the Owner's properties for every recipient, the Owner's subscription and scheduled downgrade, and the Owner's notification settings.
- Installment requests, their revisions, installment payments and receipt files follow the bill's retention. Purge their records before deleting the parent bill and delete their files only after the transaction commits.
- Kept: the Owner's account row with its erased data, the subscription orders (they are Niscala's purchase records), and everything of other Owners. The accounts of Tenants and Managers are never deleted by the purge, nor are their records at other Owners; their sessions are not ended.
- The Owner's own bookkeeping is the Owner's responsibility. Until an export exists, an Owner who wants their records asks the developer by email within the 90 days.
- The job runs in one transaction: when it fails nothing is deleted, the daily job answer is 500, and the next day it tries again. An Owner already purged is not touched again, so a repeated run is harmless. Stored files are deleted only after the commit.

## 9. API contract

This repository owns the contract. The OpenAPI document FastAPI generates from the code is the source; the app generates a Dart client from it and never hand-edits it. A breaking change (removed or renamed path, field or enum value, changed type) is released together with an app PR.

Conventions:

- Field names are the glossary code names (§3) in camelCase.
- Enum values are the §5 codeNames, except Baru, whose value is `new`.
- Dates are `YYYY-MM-DD`; timestamps are ISO 8601 in UTC with `Z`.
- Money is an integer number of rupiah.
- Room dimensions are JSON numbers.
- IDs are UUID strings.
- A list response is an object with an `items` array, so pagination or totals can be added without a breaking change.
- An edit is a `PUT` of the full resource.
- Role values are the lower-case code names: `tenant`, `owner`, `manager`, `admin`.
- A query parameter that filters a list is optional; omitting it means no filter.
- Authentication: an HTTP bearer scheme named `bearerAuth` (JWT access token) is declared on every operation except `GET /health` and the endpoints marked *public* below.
- Besides the operations below, the server answers the Digital Asset Links file and the link pages of §7 (*Links and the app*); they are not in the OpenAPI document.
- Properties, rooms, Tenants, Managers and user accounts carry a `version`, and their `PUT` operations take an optional `If-Match` header (§6 rule 3).
- Error responses have the shape in §6 rule 2. Every operation declares the error statuses it can return and lists its codes in the `x-error-codes` extension (§6, *Error codes*).

Endpoints:

| Method   | Path                                            | Purpose                                                   | Used by                                                   |
|----------|-------------------------------------------------|-----------------------------------------------------------|-----------------------------------------------------------|
| `GET`    | `/health`                                       | Confirms the API is up and its database connection works. | Walking skeleton (NKMA-6): the app displays the response. |
| `GET`    | `/property-addresses/search`                    | Search Indonesian address-level matches by `q` (Owner only). | UC-10, UC-12                                         |
| `POST`   | `/properties`                                   | Add property.                                             | UC-10                                                     |
| `GET`    | `/properties`                                   | List accessible properties.                               | UC-11                                                     |
| `GET`    | `/properties/{propertyId}`                      | Property detail.                                          | UC-11                                                     |
| `PUT`    | `/properties/{propertyId}`                      | Edit property.                                            | UC-12                                                     |
| `DELETE` | `/properties/{propertyId}`                      | Delete property.                                          | UC-13                                                     |
| `POST`   | `/properties/{propertyId}/rooms`                | Add room.                                                 | UC-14                                                     |
| `GET`    | `/properties/{propertyId}/rooms`                | List the property's rooms.                                | UC-15                                                     |
| `GET`    | `/properties/{propertyId}/facility-suggestions` | Facility tags already used on rooms of the property's Owner. | UC-14, UC-16                                           |
| `GET`    | `/rooms/{roomId}`                               | Room detail.                                              | UC-15                                                     |
| `PUT`    | `/rooms/{roomId}`                               | Edit room.                                                | UC-16                                                     |
| `DELETE` | `/rooms/{roomId}`                               | Delete room.                                              | UC-17                                                     |
| `POST`   | `/properties/{propertyId}/tenants`              | Add tenant; issue the first bill when eligible and return the invitation link.                  | UC-18                                                     |
| `GET`    | `/properties/{propertyId}/tenants`              | List the property's tenants.                              | UC-19                                                     |
| `GET`    | `/tenants/{tenantId}`                           | Tenant detail.                                            | UC-19                                                     |
| `PUT`    | `/tenants/{tenantId}`                           | Edit tenant and issue its first bill when eligible and unbilled.                                              | UC-20                                                     |
| `DELETE` | `/tenants/{tenantId}`                           | Delete tenant.                                            | UC-21                                                     |
| `POST`   | `/tenants/{tenantId}/invitation`                | Regenerate the invitation link.                           | UC-20                                                     |
| `POST`   | `/managers`                                     | Add manager; returns the invitation link.                 | UC-27                                                     |
| `GET`    | `/managers`                                     | List the Owner's managers, optionally by `propertyId`.    | UC-28                                                     |
| `GET`    | `/managers/{managerId}`                         | Manager detail with the invitation while not active.      | UC-28                                                     |
| `PUT`    | `/managers/{managerId}`                         | Edit manager.                                             | UC-29                                                     |
| `DELETE` | `/managers/{managerId}`                         | Delete manager.                                           | UC-30                                                     |
| `POST`   | `/managers/{managerId}/invitation`              | Regenerate the invitation link (not yet active only).     | UC-29                                                     |
| `POST`   | `/complaints`                                   | Submit a complaint with optional tenant-reported urgency. | UC-02                                                 |
| `GET`    | `/complaints`                                   | List scoped complaints with optional `propertyId`, `urgency` and `status` filters. | UC-03, UC-23                         |
| `GET`    | `/complaints/{complaintId}`                     | Complaint detail with its status history.                 | UC-03, UC-23                                              |
| `PATCH`  | `/complaints/{complaintId}`                     | Edit the author’s new complaint description or tenant-reported urgency. | UC-02                                               |
| `POST`   | `/complaints/{complaintId}/withdrawals`        | Withdraw the author’s new complaint and return its retained detail. | UC-02                                                  |
| `POST`   | `/complaints/{complaintId}/status-changes`      | Advance, resolve directly or reopen a complaint.          | UC-24                                                     |
| `PUT`    | `/complaints/{complaintId}/classification`      | Set or correct the category and urgency manually.         | UC-36                                                     |
| `PUT`    | `/complaints/{complaintId}/photo`               | Attach or replace the complaint photo (multipart, JPG or PNG, at most 5 MB). | UC-02                                  |
| `GET`    | `/complaints/{complaintId}/photo`               | The complaint photo.                                      | UC-03, UC-23                                              |
| `GET`    | `/complaint-categories`                         | The allowed complaint categories.                         | UC-36                                                     |
| `GET`    | `/me/leases`                                    | The calling Tenant's active leases with their rooms and properties. | UC-01                                           |
| `GET`    | `/rent-bills`                                   | List rent bills (Tenant: own; management: accessible properties), optionally by `tenantId` and `paymentStatus`. | UC-04, UC-07, UC-25 |
| `GET`    | `/rent-bills/{rentBillId}`                      | Rent bill detail with the property's bank account.        | UC-04, UC-05, UC-07                                       |
| `PUT`    | `/rent-bills/{rentBillId}/receipt`              | Upload a transfer receipt (multipart, JPG or PNG, at most 5 MB). | UC-05                                              |
| `GET`    | `/rent-bills/{rentBillId}/receipt`              | The receipt image.                                        | UC-07                                                     |
| `POST`   | `/rent-bills/{rentBillId}/verification`         | Verify a receipt.                                         | UC-07                                                     |
| `POST`   | `/rent-bills/{rentBillId}/rejection`            | Reject a receipt, with a required reason.                 | UC-07                                                     |
| `POST`   | `/rent-bills/{rentBillId}/cash-payment`         | Record a cash payment.                                    | UC-08                                                     |
| `POST`   | `/rent-bills/{rentBillId}/status-changes`       | Change the payment status manually, with a required reason. | UC-09                                                   |
| `GET`    | `/properties/{propertyId}/payment-overview`     | Each Tenant's bill covering a date (`date`, default today). | UC-25                                                   |
| `GET`    | `/properties/{propertyId}/payment-patterns`     | Each Tenant's payment-pattern facts, at-risk flag and AI summary. | UC-26                                             |
| `POST`   | `/auth/register`                                | Public. Owner sign-up with a local password; starts a session. | FR-20                                                     |
| `POST`   | `/auth/register/google`                         | Public. Owner sign-up with Google; starts a session.      | FR-20                                                     |
| `POST`   | `/auth/login`                                   | Public. Log in with email and password; starts a session. | FR-20, FR-26, FR-01                                       |
| `POST`   | `/auth/login/google`                            | Public. Log in with Google; starts a session.             | FR-20, FR-26, FR-01                                       |
| `POST`   | `/auth/refresh`                                 | Public. Exchange a refresh token for a new token pair.    | NFR-18                                                    |
| `POST`   | `/auth/logout`                                  | End the current session.                                  | FR-33                                                     |
| `POST`   | `/auth/email-verification`                      | Send, or resend, the email verification code.             | FR-20, FR-26, FR-01                                       |
| `POST`   | `/auth/email-verification/confirmation`         | Confirm the email with the 6-digit code.                  | FR-20, FR-26, FR-01                                       |
| `POST`   | `/auth/password-reset-requests`                 | Public. Email a password-reset link.                      | NFR-11                                                    |
| `POST`   | `/auth/password-reset-previews`                 | Public. Check a reset link and return the account email.  | NFR-11                                                    |
| `POST`   | `/auth/password-resets`                         | Public. Set a new password with a reset link; ends all sessions. | NFR-11                                                    |
| `POST`   | `/auth/email-changes`                           | Public. Confirm an Admin-initiated email change with the link token. | UC-34                                                     |
| `POST`   | `/invitations/previews`                         | Public. Return details for a usable invitation; used and expired links answer typed 409 errors. | FR-01, FR-26                                              |
| `POST`   | `/invitations/activations/password`             | Public. Activate an invitation with a local password; starts a session. | FR-01, FR-26                                              |
| `POST`   | `/invitations/activations/google`               | Public. Activate an invitation with Google; starts a session. | FR-01, FR-26                                              |
| `POST`   | `/invitations/acceptance-previews`              | Check whether the caller's account can accept a usable invitation; used and expired links answer typed 409 errors. | FR-01, FR-26                                              |
| `POST`   | `/invitations/acceptances`                      | Accept an invitation with the caller's existing account.  | FR-01, FR-26                                              |
| `GET`    | `/me`                                           | The caller's account and sign-in methods.                 | FR-30                                                     |
| `POST`   | `/me/local-password`                            | Add a local password to a Google account.                 | FR-30                                                     |
| `POST`   | `/me/google-link`                               | Link a Google account to a password account.              | FR-30                                                     |
| `GET`    | `/me/sessions`                                  | List the caller's active sessions; the current one is flagged. | UC-37                                                     |
| `DELETE` | `/me/sessions/{sessionId}`                      | End the session of one other device.                      | UC-37                                                     |
| `DELETE` | `/me/sessions`                                  | End the sessions of all other devices.                    | UC-37                                                     |
| `POST`   | `/me/password-changes`                          | Change the caller's password; says whether other sessions exist. | UC-38                                                     |
| `GET`    | `/occupancy-dashboard`                          | Occupancy figures per accessible property and across all of them. | UC-22                                                     |
| `GET`    | `/notifications`                                | List the caller's notifications, newest first, with the unread count. | UC-06                                                     |
| `POST`   | `/notifications/{notificationId}/read`          | Mark one notification read; returns it.                   | UC-06                                                     |
| `POST`   | `/notifications/read-all`                       | Mark all of the caller's notifications read.              | UC-06                                                     |
| `GET`    | `/me/notification-settings`                     | The caller's push settings, one entry per category of their role. | UC-06                                                     |
| `PUT`    | `/me/notification-settings`                     | Replace the caller's push settings.                       | UC-06                                                     |
| `DELETE` | `/me`                                           | Delete the caller's own account.                          | UC-39                                                     |
| `PUT`    | `/me/push-token`                                | Register the current session's device push token.         | UC-06                                                     |
| `GET`    | `/user-accounts`                                | List user accounts, optionally by `email` (substring), `role` and `includeDeleted` (default false). Admin only. | UC-33      |
| `GET`    | `/user-accounts/{userAccountId}`                | User account detail. Admin only.                          | UC-33                                                     |
| `PUT`    | `/user-accounts/{userAccountId}`                | Edit name, email and status. A new email stays pending until verified. Admin only. | UC-34                            |
| `DELETE` | `/user-accounts/{userAccountId}`                | Soft-delete an account. Admin only.                       | UC-35                                                     |
| `GET`    | `/subscription-plans`                                  | The available plans with limits, AI availability and prices.   | UC-31 |
| `GET`    | `/subscription`                                        | The Owner's current subscription.                              | UC-31 |
| `POST`   | `/subscription/orders`                                 | Create an order for a paid plan and billing period.            | UC-31 |
| `GET`    | `/subscription/orders/{orderId}`                       | An order with its status.                                      | UC-32 |
| `POST`   | `/subscription/orders/{orderId}/purchase-verification` | Verify the Google Play purchase token of an order.             | UC-32 |
| `PUT`    | `/subscription/scheduled-downgrade`                    | Confirm a downgrade and the properties and rooms that stay editable. | UC-31 |
| `DELETE` | `/subscription/scheduled-downgrade`                    | Cancel the scheduled downgrade.                                | UC-31 |
| `POST`   | `/me/reauthentication/password`                        | Re-authenticate the current session with the password.         | UC-12 |
| `POST`   | `/me/reauthentication/google`                          | Re-authenticate the current session with a Google ID token.    | UC-12 |

Every endpoint listed above is implemented.

`GET /health` runs `SELECT 1` on the database. It answers `200 {"status": "ok"}` when that works and `503 {"status": "unavailable"}` when it fails. The 503 body is an exception to §6 rule 2: it has no error code, so a monitor or the app can read both outcomes with one schema.

Property and room responses carry `editable` (false while view-only after a downgrade, §6 rule 10).

### Rent installments

| Method | Path | Behavior |
|--------|------|----------|
| GET | `/installment-requests` | Management's pending request queue, with tenant name, room number and property name for each visible request. Per-bill request history does not include queue context. |
| GET, POST | `/rent-bills/{rentBillId}/installment-requests` | List request history or submit a proposal. |
| PUT | `/rent-bills/{rentBillId}/installment-requests/{requestId}` | Replace the current pending proposal. |
| POST | `/rent-bills/{rentBillId}/installment-requests/{requestId}/withdrawal` | Withdraw a pending proposal. |
| POST | `/rent-bills/{rentBillId}/installment-requests/{requestId}/approval` | Approve a pending proposal. |
| POST | `/rent-bills/{rentBillId}/installment-requests/{requestId}/decline` | Decline a pending proposal. |
| GET, PUT | `/managers/{managerId}/properties/{propertyId}/installment-review-permission` | Read or set the assignment's `canDecide` flag. |
| GET | `/rent-bills/{rentBillId}/installment-plan` | Read the schedule, balances, and payment history. |
| POST | `/rent-bills/{rentBillId}/installment-payments/receipts` | Upload one receipt and its amount as multipart. |
| POST | `/rent-bills/{rentBillId}/installment-payments/cash` | Record a cash amount and date received. |
| GET | `/rent-bills/{rentBillId}/installment-payments/{paymentId}/receipt` | Read a transfer receipt image. |
| POST | `/rent-bills/{rentBillId}/installment-payments/{paymentId}/verification` | Verify a pending transfer. |
| POST | `/rent-bills/{rentBillId}/installment-payments/{paymentId}/rejection` | Reject a pending transfer with a reason. |
| POST | `/rent-bills/{rentBillId}/installment-payments/{paymentId}/void` | Void a recorded payment with a reason. |

The request lists use `items`. A request returns its bill id, status, current version, current installments, revision history, and the caller's `canDecide` capability. The bill request list returns the caller's `canSubmit` capability. A replacement, withdrawal, approval, or decline names the expected version in its body. Bill lists and detail include `installmentPlan` only for bills with an approved schedule. That summary contains `paidAmount`, `remainingAmount`, `overdueAmount`, and `nextDueDate`. The legacy `canUploadReceipt` is false for those bills. The plan detail exposes its own `canUploadReceipt` and `canRecordCash` capabilities and the schedule and payment history. Rent bill statuses keep their existing wire values.

### Push message

*Shared with niscala-app.*

<!-- shared:begin -->
A push is a Firebase Cloud Messaging message to the device's FCM registration token (Android only), sent for a notification (UC-06) after the event that caused it is saved.

- It has high priority and carries Android localization keys instead of text: `notification_<type>_title` and `notification_<type>_body`, where `<type>` is the notification type codeName (`notification_receiptUploaded_title`). The Android system shows the Indonesian text from the app's string resources, also when the app is not running. The API sends no title or body text.
- Its data has two string entries: `notificationId` (the UUID of the notification in `GET /notifications`) and `type` (the notification type codeName). The app opens the notification with them.
- The app MUST provide a title and a body string for every notification type, including the types the API does not create yet.
<!-- shared:end -->

## 10. Undecided — do not implement by assumption

When work touches one of these items, stop and raise it in Plan mode. Items that also affect the app are listed in its `docs/SPEC.md` §10 with the same ID.

| ID    | Item                                                                                                                             | Affects                   |
|-------|----------------------------------------------------------------------------------------------------------------------------------|---------------------------|

## 11. Changelog

| Date       | Change                                                                                                                    | Decided in |
|------------|---------------------------------------------------------------------------------------------------------------------------|------------|
| 13-12-2026 | Indonesian mobile phone input accepts `+628` in addition to `08` and `628`; the API stores and returns digits starting with `08`. | NKMA-8 |
| 15-10-2026 | Initial version, derived from the app's `docs/SPEC.md` and requirements baseline v1.1 (11-10-2026). Shared blocks marked. | NKMA-14    |
| 15-10-2026 | U-9 partly decided: API messages are English with error codes; the app maps codes to Indonesian.                          | NKMA-14    |
| 16-10-2026 | SRS v1.1 revision: Owner-only property writes and per-property bank account; room base rate, dimensions, facilities; rent per lease; complaint status split from classification state, one-step flow, urgency values, handling note, manual classification (UC-36); receipt JPG/PNG up to 5 MB; sessions (UC-37, UC-38); password blocklist. U-2 decided; U-10, U-14 narrowed; U-16, U-19, U-21 added. | NKMA-96 |
| 16-10-2026 | U-10 decided: camelCase fields, codeName enum values, ISO 8601 dates, integer rupiah, UUID ids, wrapped lists, full-resource `PUT`. UC-10, UC-11, UC-14, UC-15 extended; property and room endpoints added to §9. | NKMA-7 |
| 17-10-2026 | U-21 decided: rent is per billing cycle; base rate pre-fills monthly leases only. Billing cycle values added to §5. Activation requires 2 to 4 emergency contacts (§7). UC-18 to UC-20 extended with phone format, occupation, emergency contacts, list and detail fields and invitation re-sharing; tenant endpoints added to §9. | NKMA-8 |
| 17-10-2026 | U-3 decided: complaint description at least 10 characters. U-16 narrowed: categories are server data from an endpoint. Withheld AI classification flagged on the wire. Complaint endpoints added to §9. | NKMA-16 |
| 17-10-2026 | UC-25 period defined as the bill covering a date. Lease and rent-bill endpoints added to §9. | NKMA-8 |
| 17-10-2026 | Optional complaint photo added (UC-02, UC-03). Manual classifications return the actor and the original AI result (UC-23). Complaint photo endpoints added to §9. | NKMA-16 |
| 17-10-2026 | U-7 decided: payment-pattern facts and at-risk threshold (UC-26). Bills carry days overdue and a status history; a manual *Lunas* takes a method and a date; payment dates cannot be after today. Payment-pattern endpoint added to §9. | NKMA-8 |
| 17-10-2026 | UC-26 average days late includes overdue counted bills. §9 lists the payment-pattern endpoint as not implemented. | NKMA-8 |
| 17-10-2026 | U-13 decided: invitation links last 7 days, password-reset links 30 minutes, both single-use. U-14 decided: JWT access token (15 minutes), opaque rotating refresh token, bearer transport, both in JSON bodies. Email verification by 6-digit code for local-password accounts, gating other endpoints until confirmed. Failed logins lock an email for 15 minutes after 5 failures. Passwords are 8 to 128 characters. Invitation activation takes the person's own email for Tenant and Manager; an existing Manager account may accept a Manager invitation. U-4 extended to password-reset links. Account-access endpoints added to §9. | NKMA-15 |
| 17-10-2026 | UC-37 and UC-38 detailed: session list fields and order, not-found and current-session errors, password change errors and `hasOtherSessions`. Login method values added to §5. Session and password endpoints added to §9. | NKMA-15 |
| 17-10-2026 | Manager use cases UC-27 to UC-30 detailed: managers are added with name, phone and properties and join through a shared invitation link (nothing is emailed); statuses reduced to *Belum Diaktifkan* and *Aktif*; an existing Manager account can accept; invitation regeneration; delete revokes this Owner's assignments and keeps the account. Manager endpoints added to §9. | NKMA-7 |
| 17-10-2026 | UC-22 extended: room count, occupancy percentage rule (whole number, halves up, 0 without rooms, summary from summed counts), ordering and empty result. Occupancy-dashboard endpoint added to §9. | NKMA-7 |
| 17-10-2026 | U-12 decided: due-date reminder 3 days before the due date at 07:00 Asia/Jakarta. UC-06 extended to Owner and Manager, with notification types, recipients and creation rules; notification settings (push on/off per category, urgency scope for new complaints) and push token added under UC-06. Notification endpoints added to §9. Push provider decided: Firebase Cloud Messaging. U-23 added for the remaining push delivery questions. | NKMA-63 |
| 17-10-2026 | Admin account management (UC-33 to UC-35) defined: *Nonaktif* is a reversible suspension, *Dihapus* status added to the Admin account vocabulary, deleted accounts hidden from the default list, delete also rejected for a Tenant with an active lease, an Admin cannot deactivate or delete their own account, an Admin email change stays pending until the new email is verified (link single use, 7 days). `UserAccount` added to the glossary. User-account endpoints added to §9. | NKMA-18 |
| 17-10-2026 | Subscription decided: plans Gratis, Basic and Pro with limits and prices; billing through Google Play Billing with server-side purchase verification; downgrades at period end with kept properties and rooms; property and room limits added to UC-10 and UC-14; order statuses mapped to Google Play. TBD-3 narrowed, U-11 decided. Subscription endpoints added to §9. | NKMA-17 |
| 18-10-2026 | Session lifetime relaxed: a session ends after 90 days without use or 1 year after the last authentication, instead of a fixed 30 days, so that users are not forced to log in about once a month. | NKMA-15 |
| 18-10-2026 | Re-authentication added: changing a property's bank account needs the session to have re-authenticated with the password or Google within the last 5 minutes. Re-authentication endpoints added to §9. | NKMA-15 |
| 18-10-2026 | U-9 narrowed: every error is a single object `{code, field, message}`; validation failures are `VALIDATION_FAILED` on the first invalid field. The code list and OpenAPI declaration stay open. | NKMA-19 |
| 18-10-2026 | U-19 decided: facility tags are stored as a text-array column on the room. | NKMA-20 |
| 18-10-2026 | Token handling implemented: failed refresh answers `REFRESH_TOKEN_INVALID`; the 1-year cap counts from login; the session is checked on every request so ending it takes effect at once. Refresh, logout and profile endpoints marked implemented in §9. | NKMA-30 |
| 18-10-2026 | Owner sign-up, login and email verification implemented: error codes listed in §7, verification code emailed through a sender that only logs it for now. Endpoints marked implemented in §9. | NKMA-31 |
| 18-10-2026 | Password blocklist and login rate limit implemented: runs must cover the whole password, the password is checked before the duplicate email, the failed-login count is kept per email whether or not an account exists, and the 5th failure starts the lock. | NKMA-34 |
| 18-10-2026 | Access guard defined: order of the 401, email-not-verified and forbidden checks; a property the caller cannot access answers `PROPERTY_NOT_FOUND` like a missing one; properties are soft-deleted. | NKMA-36 |
| 18-10-2026 | Effective plan defined (paid plan while its period runs, else Gratis); a development command grants a paid period until Google Play billing exists. | NKMA-76 |
| 18-10-2026 | Re-authentication with the password implemented: per session, valid 5 minutes, shares the failed-login lock, error codes `PASSWORD_INCORRECT`, `PASSWORD_NOT_SET` and `REAUTHENTICATION_REQUIRED`. | NKMA-15 |
| 18-10-2026 | Property endpoints (UC-10 to UC-13) implemented: names are unique ignoring case and surrounding spaces and reusable after deletion, `PROPERTY_NAME_TAKEN`, `PROPERTY_LIMIT_REACHED` answers 403, order of the edit checks, an unchanged bank account needs no re-authentication. Property endpoints marked implemented in §9. | NKMA-37 |
| 18-10-2026 | Room endpoints (UC-14 to UC-17) implemented: room numbers unique ignoring case and reusable after deletion, normalization and limits of facility tags, `ROOM_NUMBER_TAKEN`, `ROOM_LIMIT_REACHED` answers 403, `ROOM_NOT_FOUND`, natural order of room numbers, order of the checks, rooms are soft-deleted, property room counts are real and deleting a property deletes its rooms. | NKMA-41 |
| 18-10-2026 | Adding and viewing Tenants (UC-18, UC-19) implemented: `ROOM_NOT_VACANT`, `TENANT_NOT_FOUND`, order of the checks, field errors of the lease, invitation links stored hashed and encrypted, the next bill date rule (display value only; U-6 stays undecided). Endpoints marked implemented in §9. | NKMA-52 |
| 18-10-2026 | Leases wired into rooms and properties: a room is occupied while it has an active lease, property occupied counts follow, and deleting a room or a property with an active lease answers `ROOM_HAS_ACTIVE_LEASE` or `PROPERTY_HAS_ACTIVE_LEASE`. | NKMA-42 |
| 18-10-2026 | Tenant invitation preview and password activation implemented: link states (a replaced link counts as used), `INVITATION_NOT_FOUND`, `INVITATION_USED`, `INVITATION_EXPIRED`, contacts sent at activation ignored when management already entered them, name may be corrected. Endpoints marked implemented in §9. | NKMA-33 |
| 18-10-2026 | Complaint submission and viewing implemented. New classification state *Sedang Diklasifikasi* (`classifying`): the complaint is saved first and classified afterwards. U-8 decided for complaint classification (one attempt, 10 seconds, after the save; failure leaves *Menunggu Klasifikasi*); U-8 stays open for the payment-pattern summary. `NO_ACTIVE_LEASE`, `COMPLAINT_NOT_FOUND`, management list order. Complaint categories are a placeholder list (U-16 stays open). | NKMA-64 |
| 18-10-2026 | Gemini complaint classifier implemented: one request asking for a category from the list, an urgency and a short suggested action in Indonesian; any failure or invalid answer leaves *Menunggu Klasifikasi*; no API key means no attempt. | NKMA-67 |
| 19-10-2026 | Reuse detection covers every rotated refresh token of a session, not only the latest; the hashes are deleted when the session ends. | NKMA-30 |
| 23-10-2026 | Rent bill endpoints implemented. UC-04 to UC-09 extended: list filters (property, repeated payment status), sort order, `isCurrent` and `canUploadReceipt`, receipt size and type rules, Asia/Jakarta dates, field clearing and error codes. | NKMA-8 |
| 23-10-2026 | UC-05: a receipt can be uploaded for any *Belum Bayar* or *Ditolak* bill, not only the current period's; `canUploadReceipt` no longer depends on the period. | NKMA-58 |
| 23-10-2026 | Editing a Tenant and regenerating the invitation link (UC-20) implemented: order of the checks, an *Aktif* Tenant keeps its emergency contacts, `TENANT_ALREADY_ACTIVE`, regeneration allowed while view-only. Endpoints marked implemented in §9. | NKMA-51 |
| 24-10-2026 | Deleting a Tenant (UC-21) implemented: order of the checks, sessions ended and unused invitation links invalidated, a deleted Tenant's login answers `INVALID_CREDENTIALS`. Endpoint marked implemented in §9. | NKMA-55 |
| 24-10-2026 | Viewing the Tenant's own room and lease (UC-01) implemented and extended: the response now carries the property (id, name, address), the rent, the billing cycle and the room's length and width, so the app screen needs no second call. Additive contract change. Endpoint marked implemented in §9. | NKMA-56 |
| 27-10-2026 | Occupancy dashboard (UC-22) implemented: Owner and Manager only, view-only properties included, deleted rooms and properties not counted. Endpoint marked implemented in §9. | NKMA-45 |
| 27-10-2026 | Changing a complaint's status (UC-24) implemented: Owner and Manager only, `COMPLAINT_STATUS_NOT_NEXT` for any target that is not the next status, blank handling note stored as none, allowed on view-only properties. Endpoint marked implemented in §9. | NKMA-66 |
| 27-10-2026 | Manual complaint classification (UC-36) implemented: Owner and Manager only, in every status and classification state, `COMPLAINT_CATEGORY_INVALID` for a category outside the list, an unchanged classification stays as it was, a manual classification is never withheld and carries the original AI result when the Owner is subscribed. Endpoint marked implemented in §9. | NKMA-99 |
| 27-10-2026 | Listing and ending the caller's own sessions (UC-37) implemented: every role with a verified email, expired sessions are not listed or endable, `SESSION_NOT_FOUND` (404) and `SESSION_IS_CURRENT` (409), ending a session takes effect at once. Endpoints marked implemented in §9. | NKMA-100 |
| 27-10-2026 | Changing the caller's password (UC-38) implemented: order of the checks, a wrong current password shares the failed-login lock of the email and is answered `CURRENT_PASSWORD_INCORRECT`, a locked email `TOO_MANY_ATTEMPTS`, `hasOtherSessions` counts other active sessions, no session is ended. Endpoint marked implemented in §9. | NKMA-101 |
| 27-10-2026 | Managers (UC-27 to UC-30) implemented. A Manager's name is the full name of the shared login account; the nickname and phone are kept per Owner (`nickname` added, optional, additive). Errors `MANAGER_NOT_FOUND`, `MANAGER_NAME_NOT_EDITABLE`, `MANAGER_ALREADY_ACTIVE`. Deleting the last record of a Manager account ends its sessions and refuses its login. Endpoints marked implemented in §9. | NKMA-46 |
| 27-10-2026 | Manager invitations implemented: the preview and the password activation accept Manager links, and an existing Manager account can accept a Manager invitation (previewed with a blocker, refused with `INVITATION_ROLE_MISMATCH`, `TENANT_HAS_ACTIVE_LEASE` or `MANAGER_ALREADY_ADDED`). Accepting a Tenant invitation is not built. Endpoints marked implemented in §9. | NKMA-102 |
| 29-10-2026 | Admin account management (UC-33 to UC-35) implemented. A *Nonaktif* account that logs in with the right password answers `ACCOUNT_INACTIVE` (403). New public endpoint `POST /auth/email-changes` confirms an email change (additive), with `EMAIL_CHANGE_NOT_FOUND`, `EMAIL_CHANGE_USED` and `EMAIL_CHANGE_EXPIRED`. Errors `USER_ACCOUNT_NOT_FOUND`, `USER_ACCOUNT_DELETED`, `CANNOT_MODIFY_OWN_ACCOUNT`, `OWNER_HAS_ACTIVE_LEASE`. Endpoints marked implemented in §9. | NKMA-81 |
| 29-10-2026 | Password reset implemented: only an *Aktif* account with a local password receives the link; errors `PASSWORD_RESET_NOT_FOUND`, `PASSWORD_RESET_USED` and `PASSWORD_RESET_EXPIRED`; a completed reset marks the email verified and clears the failed-login count. Endpoints marked implemented in §9. | NKMA-103 |
| 29-10-2026 | Notifications (UC-06) implemented for the events that exist: payment status changes, receipt uploads, cash payments recorded by a Manager, complaint status changes, new complaints, and Tenant and Manager activation. `complaintSubmitted` is created at submission; only its push waits for the classification under `highOnly`. Bill-issued, due-date and overdue notifications are not built. Push goes through a sender that only logs. `NOTIFICATION_NOT_FOUND` and `NOTIFICATION_CATEGORIES_INVALID` added. Endpoints marked implemented in §9. | NKMA-104 |
| 01-11-2026 | Complaint classification hardened against prompt injection: the description is capped at 2000 characters; the complaint is sent apart from the instructions; a suggested action over 300 characters or with a link, an HTML tag or 8 or more digits in a row (spaces, dots and dashes between digits ignored) counts as a failure. | NKMA-105 |
| 02-11-2026 | U-23 decided: push goes through Firebase Cloud Messaging after the event is saved, is tried once, and a token FCM reports as unregistered or invalid is removed from its session. Push message format added to §9 (shared): high priority, localization keys `notification_<type>_title` and `_body`, and data `notificationId` and `type`. | NKMA-106 |
| 02-11-2026 | Payment status of all tenants (UC-25) implemented: Tenants with an active lease, by room number then name; the bill whose period contains the date, or none. Endpoint marked implemented in §9. | NKMA-62 |
| 02-11-2026 | Payment-pattern facts and at-risk flag (UC-26) implemented for Tenants with an active lease; the summary is none until generation is built. Endpoint marked implemented in §9. | NKMA-74 |
| 02-11-2026 | U-8 decided: payment-pattern summaries are cleared by a payment-status change and regenerated after commit when the Owner is subscribed (one attempt, 10 s, facts and counted bills only, 500-character answer without links or HTML); a failure leaves none. Removed from §10. | NKMA-72 |
| 03-11-2026 | U-1 decided: `/health` answers `200 {status: ok}`, or `503 {status: unavailable}` when the database check fails (no error code, an exception to §6 rule 2). Removed from §10. | NKMA-22 |
| 07-11-2026 | UC-24: the stale note that `complaintStatusChanged` is not built is removed; the Tenant has been notified since in-app notifications were built. | NKMA-109 |
| 07-11-2026 | Complaint photo implemented (UC-02, UC-03): only the submitting Tenant attaches it while the complaint is *Baru*; `PHOTO_TYPE_INVALID`, `PHOTO_TOO_LARGE`, `COMPLAINT_NOT_NEW` and `PHOTO_NOT_FOUND` added. Endpoints marked implemented in §9. | NKMA-107 |
| 08-11-2026 | Google sign-up, login, invitation activation and re-authentication implemented. Identity is the token's sub; login never finds an account by email. New codes `GOOGLE_TOKEN_INVALID`, `GOOGLE_EMAIL_UNVERIFIED`, `GOOGLE_ACCOUNT_ALREADY_REGISTERED`, `GOOGLE_NOT_LINKED` and `GOOGLE_ACCOUNT_MISMATCH`. Endpoints marked implemented in §9. | NKMA-32 |
| 08-11-2026 | Google sign-up takes an optional `name`; without one the token's name or the email prefix is used, cut to 100 characters. | NKMA-32 |
| 08-11-2026 | Profile sign-in methods implemented: a Google account adds a local password with a fresh token of its linked identity, and a password account links Google from a password session. New codes `PASSWORD_ALREADY_SET`, `GOOGLE_ALREADY_LINKED`; `PASSWORD_LOGIN_REQUIRED` is 403. Endpoints marked implemented in §9. | NKMA-35 |
| 08-11-2026 | Linking Google needs a verified Google email: an unverified one answers `GOOGLE_EMAIL_UNVERIFIED` (422, field `idToken`), as at sign-up and activation. | NKMA-35 |
| 09-11-2026 | Due-date reminders and overdue notices implemented (UC-06); a missed 07:00 run is caught up by a later run, still once per bill. | NKMA-112 |
| 09-11-2026 | One Tenant account may rent in several places: a Tenant record per tenancy (the record id stays the tenant id), `GET /me/leases` replaces `GET /me/lease`, a complaint names its room (`roomId`), a Tenant invitation can be accepted with an existing Tenant account, the Tenant name is editable only before activation (`TENANT_NAME_NOT_EDITABLE`), deleting a Tenant record ends access only with the last record, and the Admin account detail lists `tenancies`. | NKMA-108 |
| 10-11-2026 | Subscription plans, subscription and downgrade endpoints (UC-31) specified: order expiry after 3 days, one obfuscated account id per Owner, `SUBSCRIPTION_NOT_AN_UPGRADE`, `SUBSCRIPTION_NOT_A_DOWNGRADE`, `SUBSCRIPTION_ORDER_NOT_FOUND`, order of the downgrade checks, a daily job that applies downgrades, and an upgrade restoring editability. | NKMA-77 |
| 11-11-2026 | UC-31: when a scheduled downgrade is applied, confirmed properties and rooms that were deleted meanwhile are skipped and the places they leave free are filled by the default choice, so an Owner is never left with fewer editable places than the plan allows. | NKMA-77 |
| 11-11-2026 | TBD-3 decided and UC-32 specified: purchase verification with its check order and error codes, real-time developer notifications through Cloud Pub/Sub with an OIDC-authenticated internal endpoint, a daily re-check of subscriptions near their end, and a pending order that keeps its token no longer expiring by time. Removed from §10. | NKMA-78 |
| 11-11-2026 | U-16 decided: the complaint categories are *Listrik*, *Air*, *Bangunan*, *Perabot*, *Kebersihan*, *Keamanan*, *Internet* and *Lainnya*, as served by `GET /complaint-categories`. Removed from §10. | NKMA-114 |
| 11-11-2026 | U-6 decided: the daily job creates the bill of the period containing today, at the lease rent and without proration, with no bills for earlier periods; each new bill creates a `billIssued` notification. Removed from §10. | NKMA-115 |
| 12-11-2026 | U-9 decided: the complete list of error codes is in §6 (*Error codes*); every operation declares its error statuses with the error object as body, and an `x-error-codes` extension with its codes, in the OpenAPI document. Removed from §10. | NKMA-116 |
| 12-11-2026 | U-15 decided: property, room, Tenant, Manager and user account carry a `version` raised by each successful `PUT`; `PUT` takes an optional `If-Match` header and a stale one answers `RESOURCE_VERSION_CONFLICT` (409); without it the last write wins. Removed from §10. | NKMA-117 |
| 12-11-2026 | U-4 decided: invitation, password-reset and email-change links are https links on the API host that open the app through Android App Links; the API serves the Digital Asset Links file and an Indonesian page that points to Google Play when the app is not installed. Removed from §10. | NKMA-118 |
| 17-11-2026 | Email delivery decided: Resend sends verification codes, password-reset links, email-change links and notices as Indonesian plain text; without its settings they go to the server log. | NKMA-119 |
| 17-11-2026 | §9: removed the not-implemented note and the list of implemented endpoints, since every listed endpoint is implemented. | NKMA-120 |
| 18-11-2026 | UC-39 Delete own account added for Google Play: Tenant, Owner and Manager delete their own account after a recent re-authentication, `DELETE /me`. Deleting an account (UC-35 or UC-39) erases its personal data and keeps the Owner's bills, receipts and complaints without the name. An Owner whose Google Play subscription still renews is refused (`SUBSCRIPTION_AUTO_RENEWING`). Permission row added to §4. | NKMA-121 |
| 20-11-2026 | Retention of a deleted Owner's data: a daily job deletes an Owner's records for good 90 days after the account was deleted (§8.5); subscription orders and the erased account row stay. §6 rule 8 and the notification retention note name the exception. | NKMA-122 |
| 10-12-2026 | Added installment requests, approval permissions per Manager assignment, fixed schedules, individual payments and corrections, installment reminders and bill-based lateness, and compatibility rules for older Android clients. | NKMA-131 |
| 13-12-2026 | Issue an eligible lease's first current-period bill on add or edit, retain daily generation for later periods and future starts, and notify after issuance. | NKMA-115 |
| 13-12-2026 | Password-reset requests use a 60-second per-account delivery cooldown without revealing account existence or replacing an outstanding link. | NKMA-103 |
| 13-12-2026 | Invitation previews now return details only for usable links; used and expired links return their typed 409 errors. | NKMA-33 |
| 13-12-2026 | The management installment request queue includes tenant, room and property names from its authorized scope. | NKMA-131 |
| 13-12-2026 | Added tenant complaint edits and withdrawals, management direct resolution and reopening, status actors, distinct tenant urgency, scoped filters and AC/Pendingin while retaining the older status contract. | NKMA-16 |
| 13-12-2026 | UC-10, UC-11 and UC-12 add optional property address verification, a manual fallback and an additive API contract. | NKMA-7 |
