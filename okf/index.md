---
okf_version: "0.3"
title: "Neoxone"
description: "Canonical knowledge map, Egregore architecture, active work tracker, and hard invariants for Neoxone (neoxone.com)."
---

# Neoxone

Canonical OKF v0.3 knowledge entry point for `neoxone.com` (`meztez/neoxone`). Keep this manifest concise (`<= 10 KB`) and link every document under `okf/`.

## Knowledge Map

| Document | Purpose |
| --- | --- |
| [now.md](now.md) | Active work queue and phased rollout tracker (`<= 120` lines) |
| [decisions.md](decisions.md) | Accepted architectural decisions (`D-01`..`D-10`) and trade-offs |
| [playbook.md](playbook.md) | Prerequisites, build/preview/hygiene commands, and data handoff |
| [present/architecture.md](present/architecture.md) | Current site topology plus accepted Egregore, collage, 3D/2D, Crop Studio, and split-CI spec |
| [present/domain.md](present/domain.md) | Personas, core domain terms, hard invariants, and explicit non-goals |
| [history/evolution.md](history/evolution.md) | Frozen historical timeline of Neoxone (2020–2026) |

- Agent & contributor instructions: [AGENTS.md](../AGENTS.md)
- OKF configuration & privacy plugin: [okf.toml](../okf.toml), [scripts/okf_checks.d/neoxone_privacy_guard.py](../scripts/okf_checks.d/neoxone_privacy_guard.py)

## Starter Prompt

```text
You are working on Neoxone (neoxone.com). Before proposing or making changes:
1. Read in order: `AGENTS.md`, `okf/index.md`, `okf/now.md`, `okf/decisions.md`, `okf/present/architecture.md`, `okf/present/domain.md`, and `okf/playbook.md`.
2. Respect every Hard Invariant in `AGENTS.md` and accepted `D-01`..`D-10` decisions — especially the `raw/` + `vault/` privacy firewall, Python stdlib-only `build.py`, and verbatim Kettlegrok/legacy route preservation.
3. Keep changes minimal and verified: run `python3 build.py` (and `python3 build.py --check` once Phase 1 lands) plus `python3 scripts/check-okf.py` before finishing, and update `okf/now.md` in place.

Task: <describe your task here>
```
