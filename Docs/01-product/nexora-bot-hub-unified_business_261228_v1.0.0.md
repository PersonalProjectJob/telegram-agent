# Unified Bot Hub Dashboard (Nexora Deals & Community AI Personas)

**Last Updated:** 2026-12-28\
**Audience:** Product Owner, Operations, QA, Support\
**Status:** Implemented and deployed on `gw-01` (Port `8791` over Tailscale); Community timers remain disabled pending Feed/Inbox locator check\
**Version:** v1.1.0\
**Harness Owner:** AlexChu\
**Tracking:** No dedicated GitHub issue has been assigned.

---

## Overview

Unified Bot Hub brings together operational monitoring and administration for both **Nexora Deals** (US & Vietnam deal/coupon crawler) and **Nexora Community AI Personas** (the 10-account persona rotation and draft suite), alongside read-only status visibility for the other server bots. Operators can review daily health, read recent logs, download Deals batch files, adjust crawl thresholds and sources, manage the persona roster, and safely control user-scoped timers from a single password-protected page.

> **Important:** Community timers (`nexora-community-live.timer`, `nexora-community-draft.timer`) stay **disabled** after deployment until the Feed/Inbox UI timeout observed in December 2026 is resolved.

---

## Key Concepts

| Term | Definition |
| :--- | :--- |
| Bot Hub | Single Tailscale-bound dashboard managing monitoring, logs, controls, Deals config/batches, and Community personas. |
| Deals Batch | Exported JSON import file (and matching CSV review file) produced by Nexora Deals. |
| Policy Override | Operator-adjusted crawler thresholds saved separately from default rules so defaults can be restored anytime. |
| Persona Roster | Central list of AI persona accounts (DNA, display name, type, profile voice/motivation, and status). |
| Activity Sync | Streaming summary step that converts historical persona event logs into lightweight daily reports for Bot Hub. |

---

## User Roles

| Role | Responsibilities |
| :--- | :--- |
| Product Owner | Approves enabling schedules, manages persona roster/voice guidelines, reviews source permissions. |
| Operations | Monitors status and errors, checks recent logs, runs manual crawls, downloads batches, updates crawl config. |
| Administrator | Imports downloaded JSON batches into Nexora Admin and tracks confirmed rows. |

---

## End-to-End Workflows

### Workflow: Unified Monitoring & Service Control

```mermaid
flowchart TD
    A([Operator signs in to Bot Hub]) --> B[View unified Overview & Need Attention]
    B --> C{Select bot row}
    C --> D[Review daily runs, metrics & tables]
    D --> E{Action needed?}
    E -- Read logs --> F[Open Logs tab & fetch recent lines]
    E -- Run / Pause / Schedule --> G[Use Control bar with confirmation]
    G --> H[Systemd executes user-scoped action]
    H --> B
```

### Workflow: Manage Nexora Deals Config & Download Batches

```mermaid
flowchart TD
    A([Open Nexora Deals]) --> B{Choose tab}
    B -- File xuất --> C[Review pending vs imported row counts]
    C --> D[Download JSON or CSV attachment]
    D --> E([Upload JSON in Nexora Admin])
    B -- Cấu hình Crawl --> F[Toggle US/VN markets, sources, policy & OAuth agent]
    F --> G[Save changes or reset policy defaults]
    G --> H([Next daily or manual crawl uses updated config])
```

### Workflow: Manage Community AI Personas

```mermaid
flowchart TD
    A([Open Nexora Community]) --> B[Overview shows 1 unified row & 10-persona status table]
    B --> C[Switch to Personas tab]
    C --> D{Manage roster}
    D -- Add / Edit / Delete --> E[Validate unique DNA & email]
    E --> F[Auto-backup roster & save atomically]
    F --> G[Refresh Bot Hub daily activity snapshot]
    D -- Sync Report --> G
    D -- Shared Settings --> H[Update mode, model & draft scenarios]
```

### Workflow: Manage Schedules, Operational Settings & System Admin

```mermaid
flowchart TD
    A([Operator opens Quản trị or bot tab]) --> B{Choose area}
    B -- Lịch chạy --> C[Preview OnCalendar next 3 runs]
    C --> D[Save drop-in override without auto-enabling]
    B -- Cài đặt hoạt động --> E[Update Community runtime-config.json]
    E --> F[Trigger isolated Dry-run / Audit / Draft unit & read logs]
    B -- Hệ thống & Khẩn cấp --> G[Inspect CPU/RAM/Disk & Source Mirror lock]
    G --> H[Optional Emergency Pause All user bots]
    B -- Bảo mật & Audit --> I[Change password live or inspect audit.jsonl]
```

---

## Business & Safety Rules

- **Secrets stay out of Git:** Only source code and `community/roster.example.json` (placeholder `@example.invalid` emails) live in the repository. Real `roster.json`, session JSON files, and credentials remain strictly on `gw-01`.
- **Single row at Overview:** Nexora Community appears as one entry (`Nexora Community (N Personas)`) so the main overview stays uncluttered even if persona count changes.
- **Controlled scope:** Only user-scoped systemd units explicitly marked `controllable: true` can be started, stopped, enabled, or disabled. System units and `bot-hub.service` itself cannot be controlled from the web UI.
- **Confirmation gates:** Stopping a running bot, disabling a schedule, deleting a persona, resetting policy defaults, and enabling `nexora-community-live.timer` require explicit confirmation.
- **Safe roster edits:** Every save writes a timestamped backup (retaining the latest 20), checks uniqueness of DNA and email, and refuses deleting the last remaining persona.
- **Protected file downloads:** Batch downloads accept only strict `Nexora_*.json|csv` names inside `batches/` and refuse symlinks or path traversal.
- **Loopback / Tailscale + auth:** Non-loopback binding requires a scrypt password file, `Host` allowlist check, and exact `Origin` check on all mutating endpoints.
- **Isolated manual checks:** Dry-run, Session Audit, and Draft AGY execute via dedicated static systemd user units so Playwright never runs inside Bot Hub's hardened cgroup.
- **Schedule safety:** Saving a timer schedule only updates `90-bothub-schedule.conf` and reloads systemd; disabled timers are never automatically enabled.
- **Live password rotation & auditability:** Password changes apply immediately in memory, revoke all other active sessions, and record sanitized events in `audit.jsonl` (never storing passwords, tokens, or cookies).

---

## Related Documentation

- [Proposed Bot Hub UX and shared Listener resources plan (Vietnamese)](../nexora-bot-hub-unified/00-master/nexora-bot-hub-unified-noissue_master-vi_261228_v1.0.0.md)
- [Bot Hub operating guide](../../bot-hub/README.md)
- [Nexora Community operating guide](../../community/README.md)
- [Nexora Deals operating guide](../../deals/README.md)
- [Nexora Deals business document](nexora-deals-noissue_business_261223_v1.0.0.md)
