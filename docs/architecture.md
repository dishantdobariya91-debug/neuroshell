# NeuroShell Architecture

## Overview

NeuroShell is a cross-platform AI-powered shell assistant. A single codebase runs on Windows, Linux, and macOS. OS-specific behavior is fully isolated in platform adapters.

## The One Rule

**The pipeline never checks the OS directly.** No `if platform.system() == "Windows"` outside of `adapters/factory.py`. The pipeline calls the adapter; the adapter handles OS differences.

## Full Pipeline Flow

```
User Input (str)
    │
    ▼
┌─────────────────────────────────────┐
│  IntentParser (Anthropic Claude)    │  → ParsedIntent
│  └─ FallbackParser (rule-based)     │     action, category, params,
└─────────────────────────────────────┘     risk_level, confidence
    │
    ▼
┌─────────────────────────────────────┐
│  Planner                            │  → ExecutionPlan
│  ACTION_MAP: action → capability    │     capability, method, args,
│  ILP: classify execution speed      │     risk_level, exec_class
└─────────────────────────────────────┘
    │
    ▼
┌─────────────────────────────────────┐
│  PolicyEngine                       │  → PolicyDecision
│  Block fork bombs, root deletions   │     allowed / blocked_reason
│  Flag for audit                     │
└─────────────────────────────────────┘
    │
    ▼
┌─────────────────────────────────────┐
│  PBACEngine                         │  → PBACDecision
│  Permission-Based Access Control    │     allowed / missing_permissions
│  Risk level → required permissions  │
└─────────────────────────────────────┘
    │
    ▼
┌─────────────────────────────────────┐
│  NeuroPauseEngine                   │  → NeuroPauseGate
│  Timing safety gate                 │     delay / require_confirm
│  HIGH: delay + confirm              │
│  CRITICAL: longer delay + mandatory │
└─────────────────────────────────────┘
    │
    ▼
┌─────────────────────────────────────┐
│  Executor                           │  → ExecutionResult
│  Dispatches to Capability handler   │     status, output, duration
└─────────────────────────────────────┘
    │
    ▼
┌─────────────────────────────────────┐
│  Capability Layer                   │
│  filesystem / process / shell /     │
│  scheduler / notification           │
└─────────────────────────────────────┘
    │
    ▼
┌─────────────────────────────────────┐
│  Platform Adapter                   │
│  WindowsAdapter / LinuxAdapter /    │
│  MacOSAdapter                       │
└─────────────────────────────────────┘
    │
    ▼
OS-Native Execution
(PowerShell / bash / zsh / schtasks / cron / launchd)
```

## Cloud Pipeline (API Mode)

```
CLI  ──HTTP──▶  FastAPI  ──▶  Pipeline  ──▶  Capability  ──▶  Adapter
                              (same as above)
                    │
                    ├──▶  Celery (SLOW class jobs)
                    │
                    └──▶  AuditService  ──▶  PostgreSQL
```

## ILP Execution Classes

| Class  | Est. Duration | Execution Path       |
|--------|--------------|----------------------|
| FAST   | < 1 s        | Inline, no queue     |
| NORMAL | 1–10 s       | Thread pool / sync   |
| SLOW   | > 10 s       | Celery worker        |

## Risk Levels

| Level    | Examples                        | NeuroPause | PBAC Permission   |
|----------|---------------------------------|------------|-------------------|
| LOW      | list files, show processes      | None       | shell:read        |
| MEDIUM   | write file, schedule task       | None       | shell:write       |
| HIGH     | kill process, delete file       | Delay+Confirm | shell:dangerous |
| CRITICAL | system changes, registry        | Long delay+Mandatory | shell:admin |

## Plugin Architecture

Plugins are loaded by `PluginRegistry` at startup. Each plugin declares a `PluginManifest` and implements `handle(command, args)`.

Built-in plugins: `filesystem`, `process`, `reminders`, `microsoft`.

## Cloud Infrastructure

- **PostgreSQL** — execution audit log, users, reminders
- **Redis** — Celery broker + result backend
- **Celery** — async execution of SLOW-class jobs + reminder beat scheduler
- **FastAPI** — REST API with JWT auth and CORS
- **Anthropic Claude** — AI intent parsing (with rule-based fallback)

## Key Design Decisions

1. **Adapter pattern** — OS specifics isolated; pipeline is OS-agnostic
2. **FallbackParser** — works offline without API key
3. **PBAC** — granular permission model, separate from OS-level permissions
4. **NeuroPause** — human-in-the-loop for dangerous actions
5. **ILP** — automatic routing between inline and queued execution
6. **Plugin registry** — extend capabilities without touching core
