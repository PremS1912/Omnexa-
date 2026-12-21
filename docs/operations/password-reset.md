# Password reset operations

## How it works

- `POST /api/v1/auth/forgot-password` always returns the same generic
  message (no account enumeration), rate limited per user
  (`PASSWORD_RESET_MAX_PER_HOUR`, default 3) and by the auth rate-limit
  tier. A new request invalidates earlier unused tokens.
- Tokens are random, stored only as SHA-256 hashes
  (`password_reset_tokens`, migration 0029), single-use (atomic claim),
  expiring after `PASSWORD_RESET_TOKEN_EXPIRY_MINUTES` (default 60).
- `POST /api/v1/auth/reset-password` sets the new Argon2-hashed
  password and revokes every refresh-token session. Unknown, expired
  and reused tokens all return the same 400 error.
- Tokens and passwords are never logged.

## Enable emailed reset links (Render)

On the **omnexa-api** service → Environment, set:

| Variable | Value |
|---|---|
| `APP_PUBLIC_URL` | `https://omnexa-web.onrender.com` (already in render.yaml) |
| `SMTP_HOST` | e.g. `smtp.gmail.com` |
| `SMTP_PORT` | `587` |
| `SMTP_USERNAME` | sending mailbox |
| `SMTP_PASSWORD` | SMTP password / Gmail **app password** (not the account password) |
| `SMTP_FROM` | From address (usually same as username) |
| `SMTP_USE_TLS` | `true` |

Then redeploy the API. Until SMTP is set, forgot-password still
answers generically in the UI but **no email is sent**; the API logs
`password_reset_email_not_sent_smtp_not_configured`.

## Owner locked out before SMTP is configured

Use the admin CLI with direct database access — Render dashboard →
omnexa-api → Shell:

```bash
python scripts/ops/reset_password.py premvishals@gmail.com
```

It prompts for the new password (hidden input, never argv/logs),
updates the hash, revokes all sessions and outstanding reset tokens.
`PLATFORM_ADMIN_EMAILS` does not reset passwords; it only gates the
platform-admin endpoints. There is no HTTP admin reset endpoint by
design.
