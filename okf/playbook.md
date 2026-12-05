---
title: "Playbook"
status: active
verified_at: 2026-12-05
covers:
  - "build.py"
  - "tools/vault_ingest.py"
  - "tools/studio.py"
  - "tools/bib.py"
  - ".github/workflows/deploy.yml"
  - ".github/workflows/link-check.yml"
  - ".github/workflows/okf-hygiene.yml"
---

# Playbook — Neoxone

## Prerequisites

- **Production build & CI (zero external packages):** Python `3.12+` (stdlib only — `tomllib`, `html`, `json`, `math`, `re`, `shutil`, `pathlib`). Minimum `3.11+` for [scripts/check-okf.py](../scripts/check-okf.py).
- **Local authoring workshop (local-only, optional for site builds):**
  - `pdftoppm` and `pdfinfo` (`poppler-utils`) to render local PDFs under `raw/` into private `vault/pages/`.
  - Python `Pillow` (`PIL`) for fast thumbnails (`tools/vault_ingest.py`) and archival paper-strip cleanup + WebP export (`tools/studio.py`).

## Build, Preview & Verify (`HEAD`)

```bash
# Build static site -> dist/ and run the offline integrity & privacy gate
python3 build.py --check

# Build only (skip integrity audit)
python3 build.py

# Preview locally at http://localhost:8000
python3 -m http.server 8000 -d dist

# Run OKF v0.3 hygiene + raw/vault privacy firewall check
python3 scripts/check-okf.py
```

## Local Authoring Workshop Commands (`tools/`)

```bash
# Render raw/*.pdf into gitignored vault/pages/ & vault/thumbs/ and refresh vault/index.json
python3 tools/vault_ingest.py

# Inspect aggregate vault statistics (privacy-safe; prints zero private text)
python3 tools/vault_ingest.py --status

# Launch Local Visual Crop Studio at http://127.0.0.1:8787
python3 tools/studio.py

# Run isolated automated Crop Studio self-test in a temp dir (zero repo writes)
python3 tools/studio.py --self-test

# Manage centralized bibliography in content/library.toml
python3 tools/bib.py list
python3 tools/bib.py add --interactive
python3 tools/bib.py check
python3 tools/bib.py archive --dry-run
```

## CI Workflows

- **[.github/workflows/deploy.yml](../.github/workflows/deploy.yml):** Runs `python3 build.py --check` on push and pull requests to `master`; uploads & deploys `dist/` to GitHub Pages on push to `master` and `workflow_dispatch`.
- **[.github/workflows/link-check.yml](../.github/workflows/link-check.yml):** Non-blocking weekly Monday (`0 9 * * 1`) + `workflow_dispatch` `lychee-action@v2` external link scan over `dist/**/*.html`, maintaining and auto-closing one `Link Rot Watch` GitHub Issue with Wayback lookup links (`D-08`).
- **[.github/workflows/okf-hygiene.yml](../.github/workflows/okf-hygiene.yml):** Runs `python3 scripts/check-okf.py --github-annotations` including `neoxone_privacy_guard.py`.

## Access, Secrets & External Data Handoff

Never commit raw credentials, private notebook scans, or personal home paths into tracked files. Store machine-specific notes in gitignored `.agents.local.md` (copy from [.agents.local.md.example](../.agents.local.md.example)).

| Resource | Owner / System | Access / Retrieval Method | Notes |
| --- | --- | --- | --- |
| GitHub Pages & Custom Domain | Bruno Tremblay (`meztez/neoxone`) | GitHub Actions OIDC (`deploy.yml`) + `static/CNAME` (`neoxone.com`) | Auto-deploys on push to `master`; PRs run `build.py --check` |
| Private Raw Notebook Scans | Local workstation (`raw/`) | Out-of-band physical scan / personal backup | Strictly gitignored (`D-02`); never committed |
| Local OCR & Proposal Vault | Local workstation (`vault/`) | Generated locally by `tools/vault_ingest.py` + local theme mining | Strictly gitignored (`D-02`, `D-07`) |

## Repository Conventions

- Follow [AGENTS.md](../AGENTS.md) for hard invariants and stack guardrails.
- Update living truth in place under `okf/` and track active rollout items in [now.md](now.md) (`<= 120` lines).
- Record durable architecture or schema changes as sequential `### D-XX:` entries in [decisions.md](decisions.md).
- Keep site content Markdown under `content/` (pruned from OKF relative-link checks in [okf.toml](../okf.toml); validated by `build.py --check`).
