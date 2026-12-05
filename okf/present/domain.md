---
title: "Domain Model"
status: active
verified_at: 2026-12-05
---

# Domain Model — Neoxone

## Personas & Users

- **Author & Curator (Bruno Tremblay):** Writes physical analog notebook pages (Quebec French and English), curates and privacy-vets extracts via the local Crop Studio, co-composes essays with AI, enriches Concepts and Further Readings over time, and uses Kettlegrok Gym between sets.
- **AI Co-Author / Agent:** Indexes local private scans inside gitignored `vault/`, surfaces recurring multi-year themes, proposes draft crop boxes and cross-media bibliography entries, drafts English essay synthesis with visible provenance, and maintains OKF/site hygiene.
- **Readers:** Explore Neoxone's composed essays, bilingual handwritten cutouts, Concept hubs, and 3D/2D Egregore constellation across desktop and mobile in Paper or Ink themes, or visit preserved Kettlegrok Gym / Pre-AI Archive pages.

## Core Concepts & Terminology

| Term | Definition | Constraints / Notes |
| --- | --- | --- |
| **Folio** | A numbered Field Journal entry (`content/journal/<folio>-<slug>.md`) — either a single scanned plate (e.g. Folio 001) or a Human + AI Collage Essay weaving multiple clippings | Dual-dated: auto-derived `source_span` + honest `composed_date` ([D-10](../decisions.md)) |
| **Clipping** | A privacy-vetted, cleaned archival paper strip cutout (`static/clips/<id>.webp`) registered in `content/clips.toml` with `source_date`, `lang`, `transcription`, optional `translation`, and `concepts` | Reusable across multiple Folios; authentic FR/EN ink ([D-02](../decisions.md), [D-04](../decisions.md)) |
| **Concept** | A recurring idea or theme node in the Egregore (`/egregore/concepts/<slug>/`) | Auto-spawned from any Folio/Clip/Work reference; optionally enriched via `content/concepts/<slug>.md` ([D-05](../decisions.md)) |
| **Work / Reading** | A cross-media bibliography reference (book, philosophical text, video, podcast, essay, paper, talk) stored once in `content/library.toml` | Supports Wayback `archive_url` and `status` ([D-08](../decisions.md)) |
| **Egregore** | The evolving 3-tier knowledge graph connecting Folios, Concepts, Clippings, and Works, explored via `/egregore/` (3D astrolabe + 2D explorer) | Zero external JS dependencies; pre-computed deterministic 3D coordinates ([D-06](../decisions.md)) |
| **Vault** | Strictly local, gitignored staging corpus (`vault/`) holding rendered PDF pages, searchable OCR/theme index, digital inbox sparks, and AI crop proposals | Never committed or published ([D-02](../decisions.md), [D-07](../decisions.md)) |
| **Kettlegrok Gym** | Bruno's live 6-day kettlebell & longevity training ledger (`content/gym/kettlegrok.Rmd`) with expandable cues and interval timer | Verbatim content & legacy v1 archive routes preserved ([D-01](../decisions.md)) |
| **Pre-AI Archive** | Preserved 2020–2025 R/Plumber/Kubernetes posts and Kettlegrok v1 kept at exact original permalinks | Read-only historical shelf ([D-01](../decisions.md)) |

## Hard Domain Invariants

1. **Zero Private Leakage:** `raw/` and `vault/` remain gitignored, untracked, and excluded from `dist/`; only human-vetted cutouts enter `static/clips/` ([D-02](../decisions.md)).
2. **Visible Human/AI Provenance:** Verbatim handwritten ink extracts remain visually distinct from AI connective prose ([D-03](../decisions.md)).
3. **Zero-Dependency Production Runtime:** [build.py](../../build.py) uses Python 3 stdlib only; client assets use vanilla HTML/CSS/JS with zero npm/bundler/CDN dependencies ([D-01](../decisions.md), [D-06](../decisions.md)).
4. **Sacred Legacy Routes & Kettlegrok Fidelity:** Existing archive permalinks, `/gym/`, `/gym/kettlegrok.html`, `/gym/kettlegrok.Rmd`, and `window.toggleDetails` behavior never break ([D-01](../decisions.md)).
5. **Non-Flaky Link CI:** Broken internal links/graph references fail push CI immediately; external link rot is tracked weekly via a non-blocking GitHub Issue ([D-08](../decisions.md)).

## Explicit Non-Goals

- Publishing full unvetted diary pages or storing raw personal PDFs in public git history.
- Adding JS frameworks (React, Vue, Three.js CDN), npm build pipelines, third-party analytics, comments, or backend databases.
- Backdating RSS publication timestamps to fake historical publishing dates ([D-10](../decisions.md)).
- Writing new boilerplate technical code tutorials (retired in Folio 001).
