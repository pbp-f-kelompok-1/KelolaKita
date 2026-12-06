# Accounts API contract

Namespace: `/api/v1/accounts/`. All eight routes below are implemented.

| Method | Path | Status | Purpose | Success |
| --- | --- | --- | --- | --- |
| GET | `csrf/` | Implemented | Set CSRF cookie and return a masked token | 200 |
| POST | `register/` | Implemented | Create ordinary user and profile, then sign in | 201 |
| POST | `login/` | Implemented | Sign in | 200 |
| POST | `logout/` | Implemented | Invalidate current session | 204 |
| GET | `me/` | Implemented | Read own account | 200 |
| PATCH | `me/` | Implemented | Update own allowed fields | 200 |
| POST | `me/password/` | Implemented | Change own password | 204 |
| POST | `me/deactivate/` | Implemented | Deactivate own account and end its sessions | 204 |

## JSON representation

Successful registration and login return an `account` object and a separate `csrf_token`. GET and PATCH `me/` return `{"account": {...}}` with this same account shape, without a `csrf_token` field:

```json
{
  "account": {
    "id": 42,
    "username": "rayna",
    "first_name": "Rayna",
    "last_name": "Kayla",
    "email": "rayna@example.com",
    "full_name": "Rayna Kayla",
    "is_active": true,
    "profile": {
      "role": "user",
      "points": 0,
      "phone_number": "",
      "address": "",
      "avatar_url": "",
      "updated_at": "2026-12-05T10:30:00+07:00"
    }
  }
}
```

`id`, `username`, `full_name`, `is_active`, `role`, `points`, and `updated_at` are read only in profile updates. Role values are exactly `user`, `manager`, and `partner`. Optional contact fields use empty strings when unset; `updated_at` is an ISO 8601 timestamp with timezone. A missing profile returns HTTP 500 with `{"code":"account_integrity_error","detail":"Account data is unavailable."}`; GET does not create one. GET and PATCH select `request.user`, never a client supplied account ID.

## Requests and validation

Registration requires all fields:

```json
{"username":"rayna","first_name":"Rayna","last_name":"Kayla","email":"rayna@example.com","password":"SandiKuat!2026","password_confirmation":"SandiKuat!2026"}
```

`GET csrf/` returns `{"csrf_token":"<64-character masked token>"}` and sets the `csrftoken` cookie without creating a login session. Send that token in `X-CSRFToken` with the cookie on registration and login. Both success responses wrap the account shape above and include a new `csrf_token` string:

```json
{"account":{"id":42,"username":"rayna","first_name":"Rayna","last_name":"Kayla","email":"rayna@example.com","full_name":"Rayna Kayla","is_active":true,"profile":{"role":"user","points":0,"phone_number":"","address":"","avatar_url":"","updated_at":"2026-12-05T10:30:00+07:00"}},"csrf_token":"<fresh masked token>"}
```

Login requires `username` and `password`; optional `remember_me` is a JSON boolean, default `false`:

```json
{"username":"rayna","password":"SandiKuat!2026","remember_me":false}
```

Registration follows the existing website and establishes a session. It uses Django's configured session lifetime (currently two weeks). Login follows the website login policy: `remember_me: false` expires at browser close, and `true` uses 14 days. An already authenticated session cannot register or log in as another account: HTTP 409 `already_authenticated`. The client should log out first.

Logout requires the authenticated session and current CSRF token. It returns HTTP 204 with an empty body, flushes the current server session, and leaves other users' sessions untouched. Anonymous, expired, and repeated logout requests return HTTP 403 `authentication_required`. Flutter must clear its locally stored session and CSRF credentials after successful logout and bootstrap again before another unsafe request.

### Password change

`POST me/password/` requires the authenticated Django session, current CSRF cookie, `X-CSRFToken` header, and `Content-Type: application/json`. It changes only the signed-in account. Send exactly these fields:

```json
{"current_password":"SandiKuat!2026","new_password":"SandiBaru!2026","new_password_confirmation":"SandiBaru!2026"}
```

All three fields are required, string-only, and write-only. Password whitespace is preserved. The current password must match, the new password must differ, confirmation must match, and the new password must pass Django's configured validators using the current user. Unknown fields and client-supplied account IDs are rejected. Success is HTTP 204 with no body. Incorrect current password returns HTTP 400, for example `{"code":"validation_error","errors":{"current_password":["Current password is incorrect."]}}`. Weak passwords and confirmation failures use the same field-keyed `validation_error` structure. Anonymous or expired sessions receive HTTP 403 `authentication_required`; missing or invalid CSRF credentials on an authenticated request receive HTTP 403 `csrf_failed`.

Django's password hasher stores the new password. A conditional database update prevents a request validated against an older hash from overwriting a newer password change; a stale request receives a `current_password` validation error. The current session remains authenticated through `update_session_auth_hash()`, which rotates its session key. Other sessions with the previous authentication hash lose authenticated access when used; this endpoint does not delete all their stored session rows. The CSRF cookie is unchanged, and the existing token remains usable. Browser-close or 14-day remember-me expiry remains unchanged. Future login with the old password fails; the new password succeeds. Other users' sessions are unaffected.

For Flutter, send the current cookies and CSRF header, replace the stored session cookie with the updated response cookie, and keep the user signed in after confirmed HTTP 204. Never persist or log passwords. Disable duplicate submissions, then clear password fields after confirmed success. Treat transport failure as an uncertain outcome: do not assume the password changed, and check account/session state before retrying. Handle expired sessions through the existing `authentication_required` flow.

### Account deactivation

`POST me/deactivate/` requires the authenticated Django session, current CSRF cookie, `X-CSRFToken` header, and `Content-Type: application/json`. It acts only on the signed-in account. Send exactly:

```json
{"current_password":"SandiKuat!2026","confirm":true}
```

Both fields are required. `current_password` is a string, write only, and preserves whitespace. `confirm` must be the JSON boolean `true`; a string or number is rejected. Unknown fields, including account IDs, are rejected. Incorrect current password, missing confirmation, and malformed fields return HTTP 400 `validation_error` with field-keyed errors. Anonymous, expired, inactive, and repeated requests return HTTP 403 `authentication_required`; missing or invalid CSRF on an authenticated request returns HTTP 403 `csrf_failed`. Success returns HTTP 204 with an empty body and no account or credential data.

Self-service closure is limited to an ordinary account with profile role `user`. Managers, partners, staff, and superusers receive HTTP 403 `account_closure_not_allowed`. A missing profile returns the existing HTTP 500 `account_integrity_error`. An account with a `Pemeriksaan` submission in `Menunggu` or a submission linked to a `Penjadwalan` dated today or later receives HTTP 409 `account_closure_blocked`. The request does not cancel, unlink, or delete those records. The eligibility check examines only submissions owned by the signed-in user. The request rechecks password and policy while locking the User and Profile rows where supported; a conditional credential update rejects a stale password hash.

On success, the account remains in the database with `is_active=false`. Its Profile, points, contact details, submissions, photo references, and schedule links remain stored; this is deactivation, not erasure. Django logout flushes the current session. The password is rehashed with a fresh salt, preserving the same password for a controlled future reactivation while invalidating prior session authentication hashes, including after reactivation. Other active sessions lose authenticated access when used; their stored session rows are not explicitly deleted. Other users' sessions are unaffected. Login for an inactive account returns the same generic `invalid_credentials` response as other credential failures. Reactivation requires an administrative process outside this API.

Flutter should show the retention and eligibility consequences before confirmation, send the current cookies and CSRF header, prevent duplicate submissions, and clear the password input after a confirmed result. After HTTP 204, clear locally stored session and CSRF credentials, private account caches, and account-specific drafts, then enter the guest state and notify other modules that the session ended. Never persist or log the password. If transport fails, the outcome is uncertain; check `GET me/` before deciding whether to retry. A 403 authentication response after that check means the account may be deactivated or the session may have expired; do not infer the reason from that response alone.

**Policy decision before production:** `Penjadwalan` has a date but no completion or cancellation state, so the implemented rule blocks today's and future schedules but cannot identify unresolved past schedules. `Pemeriksaan` uses `Menunggu` as the pending indicator; other categories do not independently prove a case is complete. The owning teams must agree on closure eligibility, retention and media handling, reactivation authority, and any cleanup or notification workflow. Concurrent schedule or submission creation by another module is not serialized by this endpoint's User/Profile locks. These are operational limitations of the current policy, not guarantees of completed cross-module work.

Username uses Django's Unicode username validator, a 150 character limit, and database uniqueness. Names are required and limited to 150 characters. Email is required, valid, limited to 254 characters, trimmed and lowercased; an existing email is rejected case insensitively. Passwords must match and pass configured Django password validators. Password values are write only and absent from responses. Unknown fields, including `role`, `points`, `is_staff`, and `is_superuser`, are rejected. Username uniqueness is also handled at database write time. Case insensitive email uniqueness is currently an application check, not a database guarantee against concurrent writers.

GET `me/` requires the Django session cookie and no request body. Anonymous, expired, or inactive sessions receive HTTP 403 `{"code":"authentication_required","detail":"Authentication required."}`. The response is private JSON with `Cache-Control: no-store`. To restore a session after restarting Flutter, persist the session cookie in the native cookie store and call GET `me/`; credentials need not be sent again while the session remains valid.

PATCH `me/` requires the session cookie, current CSRF cookie, `X-CSRFToken` header, and `Content-Type: application/json`. It accepts any subset of `first_name`, `last_name`, `email`, `phone_number`, `address`, and `avatar_url`:

```json
{"first_name":"Rayna","phone_number":"08123456789","avatar_url":"https://example.com/avatar.png"}
```

Omitted values remain unchanged. An empty `{}` PATCH returns 200 with the unchanged account and does not update `updated_at`. Names and email cannot be blank. Phone and address may be cleared with `""`; avatar may also be cleared with `""`. Phone is limited to 20 characters. Avatar must otherwise be an HTTP(S) URL of at most 200 characters; validation does not fetch it. Existing email can be retained; email is trimmed and lowercased. User and profile writes are atomic. Unknown or protected fields are rejected, including `id`, `user_id`, `username`, `password`, nested `profile`, `role`, `points`, `is_active`, `updated_at`, and administrative flags. Query parameters do not select a different account.

For example, `PATCH {"first_name":"Rayna","phone_number":"08123456789"}` returns HTTP 200 with the updated `account` envelope shown above. A duplicate email returns HTTP 400, `{"code":"validation_error","errors":{"email":["Email ini sudah digunakan oleh akun lain."]}}`. A missing or incorrect CSRF token on an authenticated PATCH returns HTTP 403, `{"code":"csrf_failed","detail":"CSRF validation failed."}`. Validation failures do not persist partial User or Profile changes.

Validation failures should be HTTP 400 with field keyed arrays, for example:

```json
{"errors":{"email":["Email ini sudah digunakan oleh akun lain."]},"code":"validation_error"}
```

Implemented account API errors use `{"code":"...","detail":"..."}` except validation, which uses `{"code":"validation_error","errors":{"field":["message"]}}`. Codes and statuses: `validation_error` (400), `malformed_request` (400), `authentication_required` (403), `invalid_credentials` (403), `csrf_failed` (403), `permission_denied` (403), `account_closure_not_allowed` (403), `already_authenticated` (409), `account_closure_blocked` (409), `method_not_allowed` (405), and `account_integrity_error` (500 for a missing profile). DRF session authentication returns 403 rather than 401 for unauthenticated requests because it does not provide an authentication challenge header. Invalid username, wrong password, and inactive account share the same generic credential error. Network failures have no Django HTTP response. Unexpected server errors are not presented as successful API responses.

## Session and CSRF flow

Use Django session cookies, shared with existing authenticated web and DRF modules. Browser calls must send credentials (for example `credentials: "include"`) and the CSRF header on unsafe methods. Native Flutter must persist the session and CSRF cookies and send them back to the same origin. `GET csrf/` sets the CSRF cookie and returns a masked token. Anonymous registration and login explicitly enforce CSRF because DRF `SessionAuthentication` alone does not enforce it for anonymous requests. Authenticated logout uses `SessionAuthentication` and `IsAuthenticated`, including CSRF enforcement. The accounts API returns JSON and sets `Cache-Control: no-store` on responses.

Registration and login rotate CSRF credentials through Django's `login()`. Flutter must use the fresh token returned in the success body or call `GET csrf/` again after login before another unsafe request. The old token is invalid after rotation. Logout invalidates the current server session; a later authenticated request fails. Other modules can continue using the same authenticated Django session and their own permissions. No token authentication or unrestricted cross origin access is used.

Cookie attributes and cross origin deployment details remain deployment decisions. Hard deletion is outside this API because related records would cascade.
