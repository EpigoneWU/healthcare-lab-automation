# Optional account security

Migration 009 adds separate settings and session tables. Back up the database before upgrading and install the current requirements. Existing passwords and roles stay in place. Sign in again after upgrading because tokens issued before the session table lack a session ID. MFA starts off for every account. The offline demo and shared-token mode do not support personal security settings.

## Set up an authenticator

1. Sign in with your username and password. Leave the code field empty until MFA is enabled.
2. Open **Security → Set up MFA**, enter the current password and choose **Get setup key**. Use the manual time-based key option in your authenticator (six digits, SHA-1, 30 seconds). Keep the setup key private.
3. Save the eight recovery codes privately. Confirm within ten minutes in the same session using your password and a fresh authenticator code. Cancelling leaves MFA off and the pending codes inactive.
4. Confirmation signs you out everywhere. Wait for the next code to sign in. Each accepted time step can be used once. A single-use recovery code can replace the authenticator code at sign-in.
5. To turn MFA off, use **Disable MFA** with your password and a fresh authenticator or unused recovery code. This revokes all sessions and retires the codes.

Codes follow the [RFC 6238 time-step and replay guidance](https://www.rfc-editor.org/rfc/rfc6238.html#section-5.2). The verifier accepts one step of clock difference in either direction while rejecting already consumed steps.

## Recovery and access

**Replace recovery codes** generates a new set and signs you out. Save them before closing the screen. This also works with MFA off, allowing optional self-service password recovery. The database stores only digests of the random recovery codes. See [OWASP recovery guidance](https://cheatsheetseries.owasp.org/cheatsheets/Multifactor_Authentication_Cheat_Sheet.html).

**Forgot password?** requires a saved recovery code, a new passphrase and, when enrolled, a fresh authenticator code. A password change or reset retires all recovery codes, revokes sessions and preserves MFA. Generate replacements after signing in. Another administrator can reset a password but cannot switch off another person's MFA. There is no email recovery or override for loss of all factors.

Five failed attempts pause new sign-ins and factor verification for ten minutes. Successful login clears the counter. Existing sessions continue until revoked or expired. An administrator can refresh **Accounts**, check **Unlock** and save another account. The existing per-process client throttle still applies.

**My active sessions** lists unexpired sign-ins. Browser and OS labels are inferred from the client, not verified device identities. Revoke a single session there or use **Sign out** to revoke all. Tokens expire after 30 minutes. Reloading clears the browser token but leaves its server entry until expiry or revocation.

Administrators can turn off **Allow analyst imports** for an individual. This blocks CSV, Observation and linked Bundle uploads through the API. Viewer and administrator roles retain their own rules. Security totals span the workspace. Actor and exact-action filters narrow the audit table and CSV. The CSV includes filenames and actor names, so handle downloads privately.

## Key management and migration

Use a persistent independent Fernet key in LAB_MFA_KEY. Generate it once in a private environment with Python's cryptography.fernet.Fernet.generate_key(). Store it separately from database backups and the signing secret. Never commit it, put it into the frontend or regenerate it on restart. Docker Compose forwards the variable to the web service.

Only the default project SQLite database can use the local fallback .env.accounts/mfa-key. The owner and permission checks match the local signing key. Without a key, normal password-only login remains available and new MFA setup is unavailable. Encrypted factors require the matching key after restore. SQLite-to-PostgreSQL transfer copies encrypted settings, skips sessions and increments account versions. Supply the original MFA key on the destination.

## API

All paths below start with `/api/auth`. Use named bearer sessions except for login and recovery. Avoid logging credentials, codes or setup responses.

- POST `/login` takes username, password and optional code. Enrolled users must provide a code.
- GET `/security` returns MFA status, remaining code count and active sessions. DELETE `/sessions/{id}` revokes one owned session.
- POST `/mfa/setup` takes password. POST `/mfa/confirm` takes password, setup ticket and code. POST `/mfa/disable` and `/mfa/codes` require password and, if enrolled, a valid code.
- POST `/recover` takes username, replacement password, recovery and optional code.
- GET `/events` is administrator-only and supports actor, action, offset and download=true. PATCH `/api/users/{id}` accepts imports and unlock flags.
