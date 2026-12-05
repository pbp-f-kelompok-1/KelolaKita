# Accounts API contract

Namespace: `/api/v1/accounts/`. The first four routes below are implemented in Section 02B. The remaining routes are planned and unavailable.

| Method | Path | Status | Purpose | Success |
| --- | --- | --- | --- | --- |
| GET | `csrf/` | Implemented | Set CSRF cookie and return a masked token | 200 |
| POST | `register/` | Implemented | Create ordinary user and profile, then sign in | 201 |
| POST | `login/` | Implemented | Sign in | 200 |
| POST | `logout/` | Implemented | Invalidate current session | 204 |
| GET | `me/` | Planned | Read own account | 200 |
| PATCH | `me/` | Planned | Update own allowed fields | 200 |
| POST | `me/password/` | Planned | Change own password | Pending policy |
| POST | `me/deactivate/` | Planned | Deactivate own account | Pending policy |

## JSON representation

Successful registration and login return an `account` object (and a separate `csrf_token`). Planned GET/PATCH `me/` should use the same account shape:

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

`id`, `username`, `full_name`, `is_active`, `role`, `points`, and `updated_at` are read only in profile updates. Role values are exactly `user`, `manager`, and `partner`. Optional contact fields use empty strings when unset; `updated_at` is an ISO 8601 timestamp with timezone. A missing profile is an account integrity error, not an invitation to create one during a read. Views must select `request.user`, never a client supplied account ID.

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

Username uses Django's Unicode username validator, a 150 character limit, and database uniqueness. Names are required and limited to 150 characters. Email is required, valid, limited to 254 characters, trimmed and lowercased; an existing email is rejected case insensitively. Passwords must match and pass configured Django password validators. Password values are write only and absent from responses. Unknown fields, including `role`, `points`, `is_staff`, and `is_superuser`, are rejected. Username uniqueness is also handled at database write time. Case insensitive email uniqueness is currently an application check, not a database guarantee against concurrent writers.

PATCH `me/` accepts any subset of `first_name`, `last_name`, `email`, `phone_number`, `address`, and `avatar_url`:

```json
{"first_name":"Rayna","phone_number":"08123456789","avatar_url":"https://example.com/avatar.png"}
```

Omitted values remain unchanged. Names and email cannot be blank. Phone may be empty and is limited to 20 characters. Address may be empty. Avatar may be empty or an HTTP(S) URL of at most 200 characters; validation does not fetch it. Existing email can be retained. User and profile writes are atomic. Unknown or protected fields are rejected, including `id`, `username`, `password`, `role`, `points`, `is_active`, and administrative flags. Future views must enforce ownership and authentication in addition to serializer validation.

Validation failures should be HTTP 400 with field keyed arrays, for example:

```json
{"errors":{"email":["Email ini sudah digunakan oleh akun lain."]},"code":"validation_error"}
```

Implemented account API errors use `{"code":"...","detail":"..."}` except validation, which uses `{"code":"validation_error","errors":{"field":["message"]}}`. Codes and statuses: `validation_error` (400), `malformed_request` (400), `authentication_required` (403), `invalid_credentials` (403), `csrf_failed` (403), `permission_denied` (403), `already_authenticated` (409), and `method_not_allowed` (405). DRF session authentication returns 403 rather than 401 for unauthenticated requests because it does not provide an authentication challenge header. Invalid username, wrong password, and inactive account share the same generic credential error. Network failures have no Django HTTP response. Unexpected server errors are not presented as successful API responses.

## Session and CSRF flow

Use Django session cookies, shared with existing authenticated web and DRF modules. Browser calls must send credentials (for example `credentials: "include"`) and the CSRF header on unsafe methods. Native Flutter must persist the session and CSRF cookies and send them back to the same origin. `GET csrf/` sets the CSRF cookie and returns a masked token. Anonymous registration and login explicitly enforce CSRF because DRF `SessionAuthentication` alone does not enforce it for anonymous requests. Authenticated logout uses `SessionAuthentication` and `IsAuthenticated`, including CSRF enforcement. The accounts API returns JSON and sets `Cache-Control: no-store` on responses.

Registration and login rotate CSRF credentials through Django's `login()`. Flutter must use the fresh token returned in the success body or call `GET csrf/` again after login before another unsafe request. The old token is invalid after rotation. Logout invalidates the current server session; a later authenticated request fails. Other modules can continue using the same authenticated Django session and their own permissions. No token authentication or unrestricted cross origin access is used.

Password change input, reauthentication, session revocation policy, deactivation lifecycle, cookie attributes and cross origin deployment details remain unresolved for subsequent sections. Hard deletion is not proposed because related records would cascade.
