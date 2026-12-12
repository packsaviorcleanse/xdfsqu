# Security Policy

## Supported versions

| Version | Supported          |
| ------- | ------------------ |
| v1.x    | :white_check_mark: |
| < 1.0   | :x:                |

## Reporting a vulnerability

We take security issues seriously. If you discover a vulnerability, please follow these steps:

1. **Open a private GitHub Security Advisory**: https://github.com/itboy365/ashare-quant-workbench/security/advisories/new
2. Include: description of the issue, steps to reproduce, and your contact / handling preference.
3. **Do not** disclose the vulnerability publicly until the maintainers have had a chance to assess and (if needed) publish a fix.

## What counts as a vulnerability

- Secrets (API keys, tokens, webhooks, real IPs) accidentally committed to the repo.
- Hardcoded credentials or credentials passed via URL / plain text in templates.
- Injection vectors in MCP / web / Feishu notification paths.
- Dependency supply-chain issues (check [`dependabot.yml`](../.github/dependabot.yml)).

## What doesn't count

- Feature requests (file as Issues under "Enhancement").
- Known limitations of free data sources (e.g., EastMoney blocking server IPs).
- Design opinions ("I'd structure it differently").

## After disclosure

Once a fix is ready, we'll publish an advisory and release a patch version. If you'd like to be credited, tell us at the time you report; if not, we'll keep it anonymous.

---

_Security is a shared responsibility. If in doubt, report it via the Security tab rather than opening a public Issue._

---

📡 daily picks: [https://194-242-56-10.sslip.io/m/gh](https://194-242-56-10.sslip.io/m/gh)
