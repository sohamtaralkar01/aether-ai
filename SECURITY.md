# Security Policy

## Reporting a Vulnerability

Please do **not** open public GitHub issues for security vulnerabilities or share API keys, tokens, or user data in issues or pull requests.

To report a vulnerability privately, contact the repository maintainer via GitHub Security Advisories on `https://github.com/sohamtaralkar01/aether-ai/security/advisories`.

Include:
- Affected file path or endpoint
- Steps to reproduce or proof of concept
- Potential impact

## Implemented Security Controls

- **Authentication & Sessions:** `scrypt` password hashing, timing-safe HS256 JWTs (`30 min`), rotating SHA-256 hashed refresh sessions stored strictly in `HttpOnly` cookies (first-party via Next.js `/api/v1/:path*` rewrites), refresh-token reuse detection revoking all active sessions, and in-memory frontend access tokens.
- **CSRF Protection:** Cookie-authenticated `POST /api/v1/auth/refresh` and `POST /api/v1/auth/logout` enforce `Origin` / `Referer` validation against `AETHER_CORS_ORIGINS` in production.
- **BYOK Secret Encryption:** Per-user provider API keys are Fernet-encrypted at rest (`AETHER_ENCRYPTION_KEY`), isolated per `user_id`, and redacted from upstream error messages.
- **SSRF Protection:** Outbound provider and web-loader URLs validate IPv4, IPv6, IPv4-mapped IPv6, loopback, private, link-local, reserved, multicast, unspecified, CGNAT, and cloud metadata destinations, perform off-thread DNS validation with IP pinning (preserving TLS SNI), and set `follow_redirects=False`.
- **Security Headers:** Both FastAPI and Next.js emit `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: strict-origin-when-cross-origin`, and `Permissions-Policy`.

## Known Security Limitations

- Rate limiting is currently in-memory per process (resets on restart).
- Short-lived access tokens for WebSocket voice connections are passed via query parameter (`?token=`).
- `apps/api` uses `Base.metadata.create_all()` with a lightweight column helper rather than versioned Alembic migrations.
