---
title: "Active Work"
status: active
verified_at: 2026-12-09
---

# Active Work — Neoxone Egregore

Rolling execution tracker (`<= 120` lines) for Neoxone's Human + AI Egregore. Canonical architecture lives in [present/architecture.md](present/architecture.md); rationale lives in [decisions.md](decisions.md) (`D-01`..`D-10`).

## Current Focus

- **Status:** Shipped on `master` — Phases 0–5 complete plus Kettlegrok Gym interactive workout tracker & weekly progression ledger (`assets/js/gym-tracker.js`, `assets/css/gym-tracker.css`) with per-set `localStorage` tracking, auto-rest timer trigger, bodyweight weigh-ins, guarded reset, inline post-save session editing, live Raw JSON validator, lossless cross-device `Merge & Consolidate`, and pure SVG KSI/e1RM/volume progression charts; zero Kettlegrok/Archive regression (`D-01`).
- **Next Action:** Ongoing authoring cadence — drop future notebook scans into local gitignored `raw/`, run `python3 tools/vault_ingest.py`, visually vet/export cutouts via `python3 tools/studio.py`, manage citations with `python3 tools/bib.py`, and verify with `python3 build.py --check` before pushing to `master`. Automated cross-device Gym ledger sync is captured as deferred decision `D-11`.

## Rollout Checklist

### Phase 0 — Privacy Firewall & Blueprint Tracking `[DONE]`
- [x] Ignore `raw/` and `vault/` in `.gitignore` so personal notebook scans stay local-only (`D-02`).
- [x] Initialize Boostao Blueprint (`system` tier) with `okf/` docs, `D-01`..`D-10`, and `neoxone_privacy_guard.py`.
- [x] Verify `python3 scripts/check-okf.py` and `python3 build.py` pass cleanly.

### Phase 1 — Core Egregore Engine (`build.py`, CSS, JS) `[DONE]`
- [x] Add stdlib `tomllib` loaders for `content/clips.toml` and `content/library.toml` (`D-05`, `D-08`).
- [x] Extend Markdown parser with `[[wikilinks]]`, `{clip:...}`, `> [!ink id]`, and `[@work-id]` citations (`D-03`, `D-05`).
- [x] Auto-compute Folio `source_span` from referenced clips alongside `composed_date` + Journal Source Era / Composed Date sort toggle (`D-10`).
- [x] Generate Concept hub pages (`/egregore/concepts/<slug>/`), Shared Library (`/egregore/library/`), automatic backlinks, and deterministic 3D `graph.json` (`pos_sphere` + `pos_strata`) (`D-05`, `D-06`).
- [x] Implement desktop Synchronized Sticky Collage Rail + deduplicated mobile inline cutouts + uncropped clip-strip cards + Autumnal Rest Paper / Valley-Mist Darkroom Ink styling, Window photography, `#13 Birch Grove Wave` logo & adaptive favicons (`D-04`).
- [x] Add `build.py --check` offline gate (internal routes, anchors, wikilinks, clip files, library IDs, privacy guard) (`D-08`).
- [x] Update top nav to `Egregore | Journal | Gym | Archive | About` (`D-09`) and refresh `content/about.md`, preserving Kettlegrok Gym & Pre-AI Archive verbatim (`D-01`).

### Phase 2 — 3D Astrolabe Constellation & 2D Explorer `[DONE]`
- [x] Build zero-dep `assets/js/egregore.js` & `assets/css/egregore.css` (HiDPI `<canvas>` 3D renderer: `1.6x` inter-node spread, default zoom `zm = 1.96`, orbit/zoom/fly-to, Constellation <-> Timeline Strata morph, Era scrubber, priority star labels, Inspector drawer with darkroom strip previews, Paper/Ink palettes) (`D-06`).
- [x] Build accessible 2D Explorer (instant search across titles/concepts/FR+EN transcriptions, concept chips, era & media filters).
- [x] Add homepage Egregore preview card and compact per-post/concept 1-hop neighborhood widget.
- [x] Verify desktop (`1440x900`) + mobile (`390x844`) layouts in Paper and Ink themes with zero console errors.

### Phase 3 — Local Authoring Workshop (`tools/`) `[DONE]`
- [x] Build `tools/vault_ingest.py` (`pdftoppm` 200 DPI masters + Pillow JPEG thumbs + incremental `vault/index.json` + `vault/inbox/` + privacy-safe `--status`).
- [x] Build `tools/studio.py` (localhost visual Crop Studio with Pillow archival paper-strip cleanup, mandatory Privacy Approved gate, WebP export -> `static/clips/`, comment-preserving TOML upsert -> `content/clips.toml`, `--self-test`) (`D-04`, `D-07`).
- [x] Build `tools/bib.py` (`add`, `list`, `check`, and Wayback Machine `archive` snapshot helper for `content/library.toml`) (`D-08`).

### Phase 4 — Split Dead-Link CI `[DONE]`
- [x] Update `.github/workflows/deploy.yml` to run `python3 build.py --check` on push and pull requests and gate Pages deploy to non-PR events (`D-08`).
- [x] Add `.github/workflows/link-check.yml` (weekly Monday `lychee-action@v2` scan opening/updating/auto-closing one `Link Rot Watch` GitHub Issue with Wayback links) (`D-08`).

### Phase 5 — First Real Vertical Slice (92-Page Notebook PDF) `[DONE]`
- [x] Privately rendered and indexed all 92 pages of local `raw/1523418264551585.pdf` into gitignored `vault/` and mined inaugural multi-year themes.
- [x] Tightened, visually inspected, and exported 36 privacy-vetted archival WebP cutouts (`static/clips/*.webp`) into `content/clips.toml` (`D-02`, `D-04`, `D-07`).
- [x] Curated 21 live-verified (HTTP 200) cross-media works across all 7 media types in `content/library.toml` (19/21 Wayback archived) via `tools/bib.py` (`D-08`).
- [x] Co-composed Folios `002`–`006` (*The Attention Casino*, *One Vehicle, One Life*, *The Quiet Sufficiency of Simple Things*, *Locally Computed Minds*, *The Substitutability Trap*) plus 8 enriched Concept notes (`22` total concepts, `53` graph nodes, `281` edges), verified end-to-end with `python3 build.py --check`, `python3 scripts/check-okf.py`, and Paper/Ink QA.

### Future / Deferred Backlog
- [ ] **Cross-device Kettlegrok Ledger Sync (`D-11`):** Wire automated mobile/laptop/PC sync (Private GitHub Gist with browser-local PAT, or Cloudflare Worker + KV behind `neoxone.com`, or optional `CompressionStream` link/QR) into the shipped `mergeLedgerStates()` consolidation engine.
