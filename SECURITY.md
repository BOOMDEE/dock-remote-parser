# Security policy

## Scope and current status

This repository is a local-only parser scaffold. It does not currently connect to Dock, expose an HTTP listener, accept remote jobs, or hold production credentials. Do not expose the container through a reverse proxy or provide it with production R2/Dock secrets.

## Reporting a vulnerability

Please report suspected security issues privately through GitHub's repository **Security → Advisories → Report a vulnerability** workflow, rather than opening a public issue. Include the affected commit, reproducible steps, impact, and a proposed mitigation when available.

Never attach private PDFs, extracted text, passwords, node pairing codes, API tokens, signing keys, or presigned object URLs. Redact personal data and use a synthetic document for reproduction.

## Security invariants

The runtime should remain non-root, read-only at the container root, network-disabled for local smoke tests, and resource-limited. Any production job client must use per-node revocable credentials, fixed Dock API origins, job-scoped short-lived object access, tenant ACL checks, authenticated anti-replay receipts, and explicit per-job user consent. See the Dock Remote Parser security design in the linked Dock repository branch.
