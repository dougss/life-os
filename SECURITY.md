# Security Policy

## Supported versions

| Version / branch | Supported |
| ---------------- | --------- |
| `main`           | Yes       |

## Reporting a vulnerability

Please report security issues **privately** so they can be addressed before public disclosure.

- Prefer [GitHub Security Advisories](https://github.com/dougss/life-os/security/advisories/new) for this repository.
- Or email **dev@dssdev.com.br** with a subject line such as `[security] life-os`.

Include reproduction steps, affected components (API, frontend, Docker), and impact if known.

## Scope

**In scope:** vulnerabilities in application code, Docker compose templates, and GitHub Actions in this repository.

**Out of scope:** third-party services (LLM providers, hosted DBs) except where this repo’s configuration or integration is clearly at fault; social engineering; denial-of-service against infrastructure you do not own.

## Response

We aim to acknowledge valid reports within a few business days and coordinate disclosure after a fix is available.

## CI notes

- Backend: `pytest` unit tests and CodeQL (Python).
- Frontend: `pnpm build`; `pnpm audit` in CI uses `--audit-level critical` until transitive dev-dependency advisories are resolved upstream.
