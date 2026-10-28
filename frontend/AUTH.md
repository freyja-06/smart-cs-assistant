# Frontend authentication

## Run without backend
Copy .env.example to .env.local, set VITE_MOCK_AUTH=true, then run npm run dev.
Login with demo@example.com / Demo123!.
Mock mode works only in Vite development; production builds always call the real API.
Mock tokens are opaque test identifiers, not signed JWTs. Mock and real sessions use separate localStorage keys.
Products still require the products backend; the home page is independent.

## Proposed API contract — confirm with TV2
POST /auth/login (relative to VITE_API_URL)
Content-Type: application/json
Request:
```json
{ "email": "agent@example.com", "password": "your-password" }
```
200 response (no data wrapper):
```json
{
  "access_token": "<JWT>",
  "token_type": "bearer",
  "user": {
    "id": "user-123",
    "email": "agent@example.com",
    "full_name": "Nguyen Van A",
    "role": "agent"
  }
}
```
401 response proposal: { "message": "Invalid credentials" }.
User id is a string; role values must be agreed with TV2. The frontend does not implement role-based authorization yet.
If TV2 uses a different envelope, adapt src/services/auth.ts.
No refresh-token endpoint is assumed.

## Behavior
Zustand persists token/user, validates restored fields, and syncs browser tabs.
Axios reads the latest token for every request and adds Authorization: Bearer <token>.
A 401 for the current authenticated request clears the session and redirects through the route guard.
An old request's 401 cannot clear a newer session.
Logout clears session fields and React Query cache. Client guards do not replace server authorization.
Tokens in localStorage are accessible to JavaScript: avoid unsafe HTML and never store passwords.

## Manual acceptance
1. Visit /products while logged out: redirected to /login.
2. Wrong mock password: error, no session.
3. Correct mock login: returns to original route; use / for the backend-independent home.
4. Reload: still signed in. Logout: returns to login; browser Back cannot access protected content.
5. Logout in another tab: protected page returns to login.
6. With mock disabled, test real login against the contract, inspect Bearer header, then return 401 for a protected request: session clears.
7. npm run build and npm run lint.

## Registration and password recovery (frontend)
- /login: sign-in, link to recovery, and registration navigation.
- /register: name, email, password (8+ characters), confirmation; success returns to login with the email prefilled.
- /forgot-password: email request form; returns to login and retains the original protected destination.
- Mock registrations persist in sessionStorage for this tab only. Reloading preserves them; closing the tab removes them. Only fake details and a demo-only password should be used.
- Mock records store a salted PBKDF2 verifier, never the plaintext password. This is a development fixture, not a server authentication mechanism.
- Mock recovery simulates a request only. No email is sent and no password is changed. A real reset-link page awaits TV2's token/link contract.

### Additional proposed endpoints — TV2 confirmation required
POST /auth/register:
Request: { "full_name": "Nguyen Van A", "email": "agent@example.com", "password": "demo-only-password" }
Expected: HTTP 201 (account immediately ready to sign in); response body may contain { "message": "Account created" }.
409: duplicate email; 429: rate limited. No role is accepted from the registration form; the server assigns role/access.
If verification or invitation is required, update this success flow when that contract is confirmed.

POST /auth/forgot-password:
Request: { "email": "agent@example.com" }
Expected: HTTP 200 or 202 for any syntactically valid email, regardless of whether an account exists.
The backend sends recovery mail and enforces throttling. Frontend displays a generic acknowledgement only after success.
Email delivery and actual password reset require backend implementation.

### Additional checks
Run npm test. Manually check mismatched confirmation, duplicate registration, switching between auth pages, signing in with a registered demo user after a page reload, recovery acknowledgement, and desktop/mobile layout.
