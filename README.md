# NeuroShell

**Cross-platform AI execution shell with natural language control, safety governance, and Microsoft 365 integration.**

Run shell commands, manage files, schedule tasks, and send emails — all in plain English.

```bash
neuro run "show files in downloads"
neuro run "list top 10 processes by CPU"
neuro run "send outlook email to boss@company.com subject Weekly Update"
neuro run "remind me tomorrow at 9am to review the PR"
```

---

## What this is

NeuroShell is a **launch-ready MVP** for developers and small teams who want:
- A natural language interface to their OS across Windows, Linux, and macOS
- Microsoft 365 integration (Outlook, Calendar, Teams) from the terminal
- AI-governed execution (PBAC + NeuroPause + PRO control loop) that prevents accidents
- A REST API + background worker infrastructure they can build on

**Honest scope:** This is an MVP. It is not a battle-hardened enterprise SaaS. Live OS testing on Windows and macOS, and Microsoft OAuth with a real Azure tenant, are the two remaining steps before claiming full cross-platform production readiness.

---

## Quick start

```bash
# Install
git clone https://github.com/yourorg/neuroshell
cd neuroshell && pip install -e ".[dev]"

# Configure (minimum: add ANTHROPIC_API_KEY)
cp .env.example .env

# Bootstrap (checks Python, installs deps, runs doctor + tests)
python scripts/bootstrap.py

# Run
neuro doctor
neuro run "show files in downloads"
```

Works without ANTHROPIC_API_KEY — uses built-in rule-based parser for common commands.

---

## Feature status

| Feature | Status | Notes |
|---|---|---|
| Windows / Linux / macOS adapters | ✅ Complete | Shell, FS, process, scheduler, notifications |
| Natural language pipeline | ✅ Complete | Claude AI + rule-based fallback |
| Microsoft 365 (Outlook / Calendar / Teams) | ✅ Code-complete | Needs live OAuth test with your Azure tenant |
| AES-256-GCM token encryption | ✅ Verified | HKDF-SHA256 key, tamper-proof, production fail-closed |
| Token key rotation | ✅ Complete | `make rotate-keys`, rotation window |
| Auth — revoke / reset / email verify | ✅ Complete | DB-backed, consume-on-use |
| OAuth CSRF protection | ✅ Complete | Server-side state, 10-min TTL, replay-proof |
| Redis rate limiting | ✅ Complete | Sliding window, multi-instance safe |
| Redis Celery idempotency | ✅ Complete | `SET NX EX` atomic, worker-restart safe |
| Stripe billing (global) | ✅ Complete | Checkout sessions, webhook signature verified |
| Razorpay billing (India) | ✅ Complete | Subscriptions, HMAC-SHA256 webhooks |
| Budget pricing (Free / Starter / Pro) | ✅ Complete | $0 / $9/₹750 / $29/₹2,400 |
| NPC governance stack (PRO / ILP / UGL) | ✅ Complete | Safety control with hash chain audit |
| PyInstaller packaging (all 3 OSes) | ✅ Complete | windows.spec, linux.spec, macos.spec |
| CI/CD pipeline | ✅ Complete | Matrix tests + hygiene check + release builds |
| 554 automated tests | ✅ All passing | Unit + integration + encryption + governance |
| One-command bootstrap | ✅ Complete | `python scripts/bootstrap.py` |

---

## Safety model

Every command passes through a five-layer safety pipeline before execution:

```
Input → Parser → Planner → PBAC → NeuroPause → ILP → PRO → UGL → Execute
```

- **PBAC** — Permission-based access control with risk escalation
- **NeuroPause** — Mandatory confirmation delay for destructive actions
- **ILP (NPC-DCS-1.1)** — Intelligent Logic Pause: P = U/(I+U) pacing
- **PRO (NPC-PRO-1.1)** — ProReactive control: PID + confidence + disturbance estimation
- **UGL (UGL-1.1)** — Unified Governance: G = C·F·A·(1-K_eff) score
- **Hash chain (NPC-CAN-1.1)** — SHA-256 tamper-evident audit trail

---

## Microsoft 365 setup

```bash
# 1. Register app at portal.azure.com > App registrations
#    Redirect URI: http://localhost:8000/api/v1/auth/microsoft/callback
#    Permissions: User.Read, Mail.Send, Calendars.ReadWrite, ChannelMessage.Send, offline_access

# 2. Add to .env
MICROSOFT_CLIENT_ID=your-client-id
MICROSOFT_CLIENT_SECRET=your-client-secret
MICROSOFT_TENANT_ID=common

# 3. Authenticate
neuro auth microsoft   # opens browser OAuth flow

# 4. Use
neuro run "send outlook email to team@company.com"
neuro run "list my calendar events for this week"
neuro run "send teams message to general channel"
```

---

## Payment setup

### Stripe (USD, global)
```bash
STRIPE_SECRET_KEY=sk_live_...
STRIPE_WEBHOOK_SECRET=whsec_...
# Update PLANS["starter"]["stripe_price_id"] in neuroshell/billing/service.py
# Test: stripe listen --forward-to localhost:8000/api/v1/billing/stripe/webhook
```

### Razorpay (INR, India)
```bash
RAZORPAY_KEY_ID=rzp_live_...
RAZORPAY_KEY_SECRET=...
RAZORPAY_WEBHOOK_SECRET=...
# Update PLANS["starter"]["razorpay_plan_id"] in neuroshell/billing/service.py
```

### Plans

| | Free | Starter | Pro | Enterprise |
|---|---|---|---|---|
| Price (USD/mo) | $0 | $9 | $29 | Custom |
| Price (INR/mo) | ₹0 | ₹750 | ₹2,400 | Custom |
| Executions/mo | 100 | 1,000 | 10,000 | Unlimited |
| Microsoft 365 | ✗ | ✅ | ✅ | ✅ |
| API access | ✗ | ✅ | ✅ | ✅ |

---

## CLI reference

```bash
neuro run "<command>"            # execute natural language command
neuro run "<command>" --dry-run  # preview plan, no execution
neuro run "<command>" --verbose  # show governance metadata
neuro run "<command>" --json     # JSON output

neuro doctor                     # health check
neuro history                    # recent executions
neuro history --cloud            # cloud execution history

neuro auth login                 # email/password login
neuro auth logout                # revoke tokens
neuro auth status                # check current auth
neuro auth microsoft             # connect Microsoft 365

neuro plugin list                # installed plugins
neuro plugin enable <name>       # enable plugin
neuro plugin disable <name>      # disable plugin

neuro config show                # current config
neuro config mode local|cloud    # switch execution mode

neuro governance status          # PRO/ILP/UGL config
neuro governance simulate        # stability simulation
neuro governance score           # UGL score for custom inputs
neuro governance chain           # hash chain status
```

---

## Development

```bash
make test                        # 554 tests
make test-unit                   # unit only (no DB/Redis)
make lint                        # ruff
make docker-up                   # postgres + redis
make run-api                     # FastAPI on :8000
make run-worker                  # Celery worker
make validate                    # cross-platform validation
make bootstrap                   # one-command setup
make rotate-keys                 # re-encrypt tokens after key rotation
```

---

## Production deploy

```bash
cp .env.prod.example .env.prod   # fill all secrets
docker-compose -f docker-compose.prod.yml up -d
# PostgreSQL + Redis + API (4 workers) + Celery + Nginx
```

---

## Release

```bash
git tag v1.0.0 && git push --tags
# Automatically: hygiene check → 554 tests on 3 OSes → binaries → PyPI → Docker
```

---

## License

MIT
