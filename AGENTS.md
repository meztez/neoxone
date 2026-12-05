# AGENTS.md — Neoxone

## Purpose

**Neoxone** (`neoxone.com`, `meztez/neoxone`) is Bruno Tremblay's personal static website: an Analog Field Journal evolving into a Human + AI **Egregore** (bilingual cropped notebook extracts paired with co-composed thematic essays, interconnected concept hubs, shared cross-media bibliography, and a 3D/2D constellation), alongside the live **Kettlegrok Gym** training ledger and the **Pre-AI Archive**.

The production site builds cleanly from plain files via a single Python 3 stdlib script ([build.py](build.py)) and deploys to GitHub Pages. Keep this file crisp (`< 24 KB`); put detailed specs and plans inside `okf/`.

## Knowledge Routing

Read [okf/index.md](okf/index.md) first, then follow the relevant document below:

<!-- blueprint:routing:start -->
| Need | Canonical Document |
| --- | --- |
| Knowledge map & starter prompt | [okf/index.md](okf/index.md) |
| Active phases & next work (`<= 120` lines) | [okf/now.md](okf/now.md) |
| System architecture & target Egregore spec | [okf/present/architecture.md](okf/present/architecture.md) |
| Domain model, terminology & invariants | [okf/present/domain.md](okf/present/domain.md) |
| Historical context & milestones | [okf/history/evolution.md](okf/history/evolution.md) |
| Decisions (`D-01`..`D-10`) & rationale | [okf/decisions.md](okf/decisions.md) |
| Setup, run, test & data handoff | [okf/playbook.md](okf/playbook.md) |
<!-- blueprint:routing:end -->

- OKF curation & wave-boundary protocol: [.agents/skills/okf-curator/SKILL.md](.agents/skills/okf-curator/SKILL.md)
- Local workstation paths & sibling repos: optional gitignored `.agents.local.md` (never commit personal home paths)

## Hard Invariants

- **Privacy firewall (`raw/` & `vault/`):** Raw notebook PDFs (`raw/`) and local OCR/index/proposal working files (`vault/`) are strictly local-only and gitignored. Never commit, stage, or publish raw pages or unvetted personal identifiers; only human-approved cutouts exported via [tools/studio.py](tools/studio.py) enter `static/clips/` and `content/clips.toml`. Enforced by [scripts/okf_checks.d/neoxone_privacy_guard.py](scripts/okf_checks.d/neoxone_privacy_guard.py) and `python3 build.py --check`.
- **Zero-dependency production build:** [build.py](build.py) and client assets (`assets/`) use Python `3.12+` stdlib and vanilla HTML/CSS/JS only — no npm, no Hugo/R build steps, no external JS CDNs, no analytics. (Local-only workshop helpers [tools/vault_ingest.py](tools/vault_ingest.py), [tools/studio.py](tools/studio.py), and [tools/bib.py](tools/bib.py) may use Pillow and `pdftoppm`.)
- **Sacred routes & Kettlegrok fidelity:** Never break legacy archive URLs (`/2020/12/12/...`, `/2021/01/31/...`, `/2021/09/28/...`, `/2025/05/15/kettlegrok-v1/`, `/1/01/01/kettlegrok/`, `/gym/`, `/gym/kettlegrok.html`, `/gym/kettlegrok.Rmd`) or alter Kettlegrok v5 exercise content/tables.
- **In-place OKF truth:** Update living docs under `okf/` in place as phases ship; keep `okf/now.md` `<= 120` lines.
- **Zero secrets or personal paths:** Never commit `.env` files, private keys, or workstation home paths.
- **Single agent source of truth:** Keep `CLAUDE.md` (`@AGENTS.md`) and `.github/copilot-instructions.md` as thin pointers to this file.

## Stack Guardrails

<!-- blueprint:traits:start -->
- Follow core OKF v0.3 hygiene rules and verify with `python3 scripts/check-okf.py`.
<!-- blueprint:traits:end -->

- Site content Markdown lives under `content/` (pruned from OKF relative-link checks in [okf.toml](okf.toml) because it uses site-root routes and `[[wikilinks]]`, validated by `build.py`).
- Preserve both **Paper** (light) and **Ink** (darkroom) themes with AA contrast across all UI additions.

## Validation

```bash
# Production static build + offline internal link/graph/privacy gate (CI blocking in deploy.yml)
python3 build.py --check

# Optional local workshop self-test (isolated temp dir, zero repo writes)
python3 tools/studio.py --self-test
```

External link rot is checked weekly (non-blocking) by [.github/workflows/link-check.yml](.github/workflows/link-check.yml) and locally via `python3 tools/bib.py check` / `python3 tools/bib.py archive`.

<!-- blueprint:validation:start -->
```bash
python3 scripts/check-okf.py
```
<!-- blueprint:validation:end -->
