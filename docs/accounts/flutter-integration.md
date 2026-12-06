# Flutter integration handoff: accounts API

Implement against `/api/v1/accounts/` on the **same Django origin**. The [account API contract](api-contract.md) defines the server behavior in detail; this guide records the transport and integration decisions needed by the Flutter team. This is a backend handoff, not a claim that the existing Flutter client has been migrated.

## Endpoint reference

`Session` means a valid Django `sessionid` cookie. `CSRF` means a `csrftoken` cookie **and** an `X-CSRFToken` header on the same request. Unsafe requests use `Content-Type: application/json`. All listed responses use JSON except the three HTTP 204 successes, whose bodies are empty. Account API responses set `Cache-Control: no-store`.

| Method and relative URL | Session / CSRF | JSON request | Success response | Main errors | Cookie and session effect |
| --- | --- | --- | --- | --- | --- |
| `GET /api/v1/accounts/csrf/` | No / No | None | 200 `{"csrf_token":"<masked token>"}` | 405 `method_not_allowed` | Sets or refreshes `csrftoken`; no login session. |
| `POST /api/v1/accounts/register/` | Anonymous / Yes | `username`, `first_name`, `last_name`, `email`, `password`, `password_confirmation` | 201 `{"account":Account,"csrf_token":"<fresh masked token>"}` | 400 `validation_error` or `malformed_request`; 403 `csrf_failed`; 409 `already_authenticated` | Creates an ordinary account and session; rotates CSRF credentials. |
| `POST /api/v1/accounts/login/` | Anonymous / Yes | `username`, `password`; optional JSON boolean `remember_me` | 200 `{"account":Account,"csrf_token":"<fresh masked token>"}` | 400 `validation_error` or `malformed_request`; 403 `csrf_failed` or `invalid_credentials`; 409 `already_authenticated` | Establishes a session, rotates session key and CSRF credentials. |
| `POST /api/v1/accounts/logout/` | Yes / Yes | Empty JSON object is sufficient | 204, empty body | 403 `authentication_required` or `csrf_failed` | Flushes current session; server expires its session cookie. Other users' sessions remain. |
| `GET /api/v1/accounts/me/` | Yes / No | None | 200 `{"account":Account}` | 403 `authentication_required`; 500 `account_integrity_error` | Reads current identity; no session change. |
| `PATCH /api/v1/accounts/me/` | Yes / Yes | Any subset of `first_name`, `last_name`, `email`, `phone_number`, `address`, `avatar_url` | 200 `{"account":Account}` | 400 `validation_error` or `malformed_request`; 403 `authentication_required` or `csrf_failed`; 500 `account_integrity_error` | Updates only current account; session persists. |
| `POST /api/v1/accounts/me/password/` | Yes / Yes | `current_password`, `new_password`, `new_password_confirmation` | 204, empty body | 400 `validation_error` or `malformed_request`; 403 `authentication_required` or `csrf_failed` | Rehashes password, rotates current session key, invalidates other sessions when used. Replace the cookie. |
| `POST /api/v1/accounts/me/deactivate/` | Yes / Yes | `current_password`, JSON boolean `confirm: true` | 204, empty body | 400 `validation_error` or `malformed_request`; 403 `authentication_required`, `csrf_failed`, or `account_closure_not_allowed`; 409 `account_closure_blocked`; 500 `account_integrity_error` | Marks current user inactive, rehashes password, flushes current session; other sessions lose access when used. |

Unsupported HTTP methods on these routes return 405 `method_not_allowed`. `permission_denied` is the account API's generic 403 permission code. Never parse a 204 response as JSON. Neither the account object nor any JSON error contains a session ID.

## Typed account model

Decode the exact nested shape below; reject missing fields or wrong types rather than supplying client defaults that could hide a changed server contract:

```text
Account {
  id: int, username: String, first_name: String, last_name: String,
  email: String, full_name: String, is_active: bool,
  profile: {
    role: String, points: int, phone_number: String, address: String,
    avatar_url: String, updated_at: String
  }
}
```

All displayed fields are present and non-null in successful account responses. `role` is `user`, `manager`, or `partner`. The optional contact values are empty strings when unset, not `null`. `full_name` can be empty. `updated_at` is an ISO 8601 timestamp with timezone offset. `points`, role, activation, username, IDs, and timestamp are server-owned. Passwords and administrative flags are absent. Use the backend's numeric `id` for display/state identity only; it is never a request target selector.

## Shared authentication transport

Use one origin-scoped transport for account requests and for other modules that require the same Django login. The following is a **proposed Flutter interface**, not an existing backend or Flutter API:

```text
AccountTransport.request(method, sameOriginPath, jsonBody?, requiresSession, unsafe)
AccountTransport.currentAccount() -> Account?
AccountTransport.onSessionExpired(listener)
AccountTransport.clearAccountState()
```

The transport owns cookies and CSRF. Widgets and JSON models never receive a raw session cookie. A native client uses an origin-scoped cookie jar or equivalent transport-owned secure persistence; do not store passwords. A browser uses browser-managed cookies and credentialed requests (`withCredentials` / `credentials: include`). Never forward Django cookies to another origin. Public Education endpoints can use independent unauthenticated requests; authenticated module requests can reuse this transport and the current-user state.

1. Call `GET csrf/` before anonymous registration or login. Keep its returned **masked** token for `X-CSRFToken`; the `csrftoken` cookie value is separate and need not match the masked token text.
2. Send registration or login JSON with cookie and header. Replace the stored session and CSRF cookies from `Set-Cookie`; replace the masked token with the fresh response token. A pre-login token is invalid after rotation. Registration uses Django's configured session lifetime; login defaults to browser-close expiry, while `remember_me: true` sets 14 days.
3. Restore by sending the saved cookie to `GET me/`. A 403 `authentication_required` clears local account state. A 500 `account_integrity_error` is a server data problem, not ordinary expiry. Refresh a masked token with `GET csrf/` before an unsafe call when none is available.
4. Send authenticated `GET me/` without CSRF; send `PATCH me/` and the three authenticated POSTs with both cookie and header. Password change keeps the current session authenticated but rotates its key: persist the replacement cookie from that response. Other sessions using the old authentication hash are rejected when used.
5. On confirmed logout or deactivation 204, discard the session and CSRF cookies, masked token, private account cache, and account-specific drafts; notify other modules and enter guest state. The server's expired session cookie should replace any locally saved value. To switch accounts, log out first, then bootstrap CSRF and log in to the next account. An already authenticated register/login request returns 409 rather than switching identity.

For cross-origin Flutter Web, the deployment must explicitly allow the specific Web origin, credentials, and CSRF trusted origin. The repository does not configure unrestricted CORS. Cookie `SameSite`, `Secure`, domain, reverse-proxy, and HTTPS behavior must be tested on the deployed origin; do not assume a local browser test proves PWS behavior.

## Error handling and uncertain outcomes

The account API uses `{"code":"...","detail":"..."}` for ordinary errors and `{"code":"validation_error","errors":{"field":["message"]}}` for validation failures. The implemented codes are `validation_error` (400), `malformed_request` (400), `authentication_required`, `invalid_credentials`, `csrf_failed`, `permission_denied`, `account_closure_not_allowed` (403), `already_authenticated`, `account_closure_blocked` (409), `method_not_allowed` (405), and `account_integrity_error` (500). A client-side timeout or connection error has **no server error code**. The generic `invalid_credentials` response does not disclose whether a username, password, or active state caused failure.

Only `authentication_required` establishes that the request lacked an accepted authenticated session. Do not treat every 403 as expiry: `csrf_failed` calls for a fresh CSRF token, `invalid_credentials` belongs to login, and `account_closure_not_allowed` is an eligibility decision. Field errors should stay attached to fields; display generic server failures without leaking request bodies.

An interrupted unsafe call has an uncertain outcome. After registration, check `GET me/` before considering a retry or a new login; a duplicate username may mean the first request succeeded. After password change, check whether the current session still works, then use a deliberate reauthentication flow if needed. After logout or deactivation, check `GET me/`; a 403 may mean logout, deactivation, or expiry, so do not infer account state from it alone. Never automatically replay password change, registration, logout, or deactivation after a timeout.

## Local integration and migration from the current Flutter client

The sibling Flutter repository currently implements the website HTML/form flow in `lib/features/account/account_api.dart`: `/accounts/...` pages, `password1`/`password2`, redirects, HTML profile parsing, and a JSON website profile update. Its existing integration test uses that contract. Section 03A should migrate its transport and tests to the eight DRF routes and envelopes above; retaining the current form assumptions will produce false failures. Preserve origin-scoped native cookie persistence and browser credential handling, then update model parsing and typed errors. Do not expose cookies in widgets or rewrite unrelated module clients solely to migrate accounts.

The sibling `tool/account_test_server.py` already launches Django on loopback with `PRODUCTION=False` and an in-memory SQLite database. Before running new lifecycle tests, give that disposable server a temporary `MEDIA_ROOT`, use a synthetic account, and verify the selected backend path points to a disposable checkout. Start it with the backend virtualenv's Python, for example:

```powershell
..\KelolaKita\env\Scripts\python.exe .\tool\account_test_server.py --backend C:\pbpkelompok\KelolaKita --port 8765
```

After the Flutter test has been migrated to the DRF contract, run it against loopback with `flutter test --dart-define=ACCOUNT_TEST_URL=http://127.0.0.1:8765 test/integration/account_django_test.dart`. The test reads a Dart compile-time define, not a process environment variable. Loopback HTTP testing validates request flow, not HTTPS cookie or PWS deployment behavior. Never run automated account lifecycle tests against the existing development or production database.

## Backend readiness and remaining gates

| Item | State | Evidence or next action |
| --- | --- | --- |
| Assigned account read, update, registration, login, logout, password change, and deactivation operations | VERIFIED | Eight DRF endpoints and genuine serializers/views; JSON and session/CSRF request tests pass locally. |
| Website compatibility and cross-module record preservation | VERIFIED | Website/API session tests and deactivation preservation tests pass on disposable SQLite. |
| Automated backend regression and migrations | VERIFIED | Run the final account/full suites, Django check, and migration dry run after any later merge. |
| Flutter REST client, shared transport, and demo flow | PENDING INTEGRATION | Migrate the existing HTML-form client and its integration harness in Section 03A; run an end-to-end mobile demo. |
| Closure of unresolved past schedules, `Menunggu` semantics, privileged closure, retention/media, reactivation authority, and concurrent cross-module writes | REQUIRES TEAM DECISION | The current deactivation rule is a conservative proposal; the owning teams have not approved the full policy. |
| PWS HTTPS/proxy behavior, cookie attributes, trusted origins, native Android access, actual database behavior, and PostgreSQL concurrency | REQUIRES PRODUCTION VERIFICATION | Verify after feature-branch integration; SQLite tests cannot establish these properties. |
| Production signing key | REQUIRES PRODUCTION VERIFICATION | The repository currently contains a hard-coded Django signing key. Configure a private deployment key and an appropriate rotation/migration plan before production use; this section does not change production settings. |
| Final project submission requirements | PENDING INTEGRATION | Confirm team-wide deliverables and demo prerequisites separately from backend completion. |

No PWS deployment, production database operation, Flutter change, or final project demo was performed in Section 02F.
