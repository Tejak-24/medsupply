# Security policy

MedSupply is a decision-support prototype that runs on **simulated data only**. It stores no patient data,
no personal data and no secrets.

## Reporting a vulnerability

Please open a private security advisory on this repository (Security tab → "Report a vulnerability")
rather than a public issue. Include steps to reproduce and the affected endpoint or file.

## Controls in place

| Area | Control | Where |
| --- | --- | --- |
| Input validation | Pydantic models reject unknown fields; numbers range-checked; codes pattern-checked and must exist; lists and text length-limited | `backend/app/schemas.py`, `backend/app/api/context.py` |
| Authorisation | Optional bearer token (`API_TOKEN`) on every state-changing endpoint, compared in constant time; a facility in-charge may only decide on their own facility's recommendations | `backend/app/api/auth.py`, `backend/app/api/routes_actions.py` |
| Abuse protection | Per-client rate limit on write endpoints; request bodies over 16 KB rejected (HTTP 413) | `backend/app/security.py` |
| Browser hardening | Content-Security-Policy without `unsafe-inline`, HSTS, X-Frame-Options, X-Content-Type-Options, Referrer-Policy, Permissions-Policy, CORP/COOP | `backend/app/security.py` |
| CORS | Only the origins listed in `ALLOWED_ORIGINS`; production is same-origin | `backend/app/config.py` |
| File serving | Path traversal blocked: resolved paths must stay inside the built frontend folder | `backend/app/security.py` |
| Exports | CSV cells that a spreadsheet would execute as formulas are neutralised (CWE-1236) | `backend/app/api/exports.py` |
| Errors | Generic error message to clients; details logged server-side only | `backend/app/main.py` |
| Container | Runs as an unprivileged user; no secrets baked in | `Dockerfile` |
| Supply chain | Version-bounded dependencies, `npm audit` in CI (0 known vulnerabilities), `ruff` flake8-bandit security rules | `.github/workflows/ci.yml`, `backend/pyproject.toml` |

## Configuration for a real deployment

| Variable | Recommended production value |
| --- | --- |
| `API_TOKEN` | A long random secret, provided by the platform's secret store |
| `ENABLE_RESET` | `false` |
| `ALLOWED_ORIGINS` | Empty (same-origin) or your exact front-end origin |
| `RATE_LIMIT_PER_MINUTE` | Tune to expected traffic |

The "Viewing as" role selector personalises the interface; it is **not** an authentication mechanism.
In production the role would come from the signed-in identity (e.g. the organisation's SSO).
