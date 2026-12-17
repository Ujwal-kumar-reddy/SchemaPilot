# Authentication

SchemaPilot uses same-origin API calls through the existing Vite and Nginx proxies. A successful registration signs the user in. A successful login or registration creates a fresh session and revokes any previous session presented by that browser. The frontend reads `GET /api/v1/users/me` to restore the session after a reload. Authentication credentials stay out of JavaScript storage.

## Passwords and account identity

Registration accepts a syntactically valid email and a password of 15–128 Unicode characters. Email matching is case-insensitive across the entire address. PostgreSQL enforces a unique canonical email, so concurrent registrations can create at most one account. User creation and session issuance share one transaction. Passwords use salted Argon2id with 19 MiB, two iterations, and one lane. Unknown users go through a dummy Argon2id verification, and invalid credentials return the same response for unknown emails and wrong passwords. [OWASP password storage guidance](https://cheatsheetseries.owasp.org/cheatsheets/Password_Storage_Cheat_Sheet.html)

## Cookies and authorization

Sessions use a random 256-bit token. PostgreSQL stores only the token's SHA-256 digest and the account association and expiry. The browser cookie is host-only, `HttpOnly`, `SameSite=Strict`, and bound to path `/`. HTTPS mode uses `Secure` and the `__Host-` prefix. The cookie duration matches the absolute server-side session lifetime. Logout deletes the server-side session and clears the cookie. Each authenticated API request checks the database expiry. [OWASP session management guidance](https://cheatsheetseries.owasp.org/cheatsheets/Session_Management_Cheat_Sheet.html)

Auth mutations require a browser `Origin` that exactly matches a configured frontend origin. Cross-origin CORS permissions are disabled. Safe reads stay read-only, and authentication responses use `Cache-Control: no-store`. Session ownership comes from the cookie. The current-user API takes no user identifier. The React guard protects the workspace view and the API authorizes independently. [OWASP CSRF prevention guidance](https://cheatsheetseries.owasp.org/cheatsheets/Cross-Site_Request_Forgery_Prevention_Cheat_Sheet.html)

## Rate limits and errors

PostgreSQL makes concurrent rate-limit updates atomic across API workers. Each fixed window allows 12 registration attempts, 60 login attempts, and 60 logout requests per peer. Login also has a separate limit of 10 attempts per normalized account. Throttled writes return HTTP 429 and `Retry-After`. The counters bound authentication work after request validation. Deployments behind a proxy must set Uvicorn's trusted proxy addresses explicitly to preserve per-client limits. The default local Compose configuration groups proxied requests by their shared peer. Nginx replaces the incoming forwarding header with the observed peer address.

Typed errors omit submitted input, connection details and database exception text. Logs record failure event names and exception types. Duplicate registration returns HTTP 409, which reveals that an email already has an account even though the login error is generic.

## Environment

| Variable | Behavior |
| --- | --- |
| `AUTH_ORIGINS` | Comma-separated exact UI origins. Local defaults cover `localhost` and `127.0.0.1` on ports 8080 and 5173. Use the actual HTTPS origin for deployment. |
| `AUTH_COOKIE_SECURE` | Defaults to `true` in the API. Local Compose uses `false` to support loopback HTTP. Non-loopback origins require HTTPS and secure cookies. |
| `AUTH_SESSION_SECONDS` | Absolute lifetime, default 43200 seconds. Accepted range is 60–604800. |
| `AUTH_RATE_WINDOW_SECONDS` | Fixed rate-limit window, default 900 seconds. Accepted range is 60–3600. |
| `FORWARDED_ALLOW_IPS` | Uvicorn's proxy trust setting. Local Compose defaults to an empty allowlist. Set it to the verified immediate proxy address or trusted CIDR only when the proxy overwrites forwarded headers. |

Phase 2 includes email/password authentication, with email ownership verification, account recovery, MFA, and account administration outside this phase. Expired session rows are rejected on every lookup. Scheduled database retention and distributed ingress controls remain deployment concerns.
