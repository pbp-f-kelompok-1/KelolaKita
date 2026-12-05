# Accounts API contract (planned)

Namespace: `/api/v1/accounts/`. **No endpoints in this document are implemented in Section 02A.** Section 02A defines the proposed account shape and validation in `accounts/serializers/`; later sections must add views, permissions, CSRF handling, and URLs before clients use this contract.

| Method | Path | Purpose | Planned success |
| --- | --- | --- | --- |
| GET | `csrf/` | Set CSRF cookie and return a masked token | 200 |
| POST | `register/` | Create ordinary user and profile, then sign in | 201 |
| POST | `login/` | Sign in | 200 |
| POST | `logout/` | Invalidate current session | 204 |
| GET | `me/` | Read own account | 200 |
| PATCH | `me/` | Update own allowed fields | 200 |
| POST | `me/password/` | Change own password | 200 or 204 (pending policy) |
| POST | `me/deactivate/` | Deactivate own account | 200 or 204 (pending policy) |

## JSON representation

Successful registration, login, GET `me/`, and PATCH `me/` should return an `account` object:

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

Views must use stable machine codes: `validation_error` (400), `authentication_required` (403 for DRF session authentication without a challenge header), `invalid_credentials` (403), `csrf_failed` (403), and `permission_denied` (403). Distinguish these in a consistent JSON envelope even though several share HTTP 403. A missing account/profile or server failure uses 500 with a non-sensitive `server_error` code. Network failures have no HTTP response and must be handled separately by Flutter. The final error envelope and status choices need tests when views are implemented.

## Session and CSRF flow

Use Django session cookies, shared with existing authenticated web and DRF modules. The existing website registration signs in immediately; API registration should do the same. Browser calls must send credentials (for example `credentials: "include"`) and the CSRF header on unsafe methods. Native Flutter must persist the session and CSRF cookies and send them back to the same origin. The planned `GET csrf/` must set the CSRF cookie and return a usable masked token in JSON. Anonymous registration and login must explicitly enforce CSRF; DRF `SessionAuthentication` alone does not enforce CSRF for anonymous requests.

Login rotates CSRF credentials. Flutter must use the fresh CSRF token returned by login or call `GET csrf/` again after login before another unsafe request. Logout must invalidate the current server session and clear client stored session state; a later authenticated request must fail. Other modules can continue using the same authenticated Django session and their own permissions. No token authentication or unrestricted cross origin access is proposed.

Password change input, reauthentication, session revocation policy, deactivation lifecycle, cookie attributes and cross origin deployment details remain unresolved for subsequent sections. Hard deletion is not proposed because related records would cascade.
