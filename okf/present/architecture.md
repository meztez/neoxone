---
title: "Architecture"
status: active
verified_at: 2026-12-09
covers:
  - "build.py"
  - "assets/js/site.js"
  - "assets/js/egregore.js"
  - "assets/js/gym-tracker.js"
  - "assets/css/egregore.css"
  - "assets/css/gym-tracker.css"
  - "tools/vault_ingest.py"
  - "tools/studio.py"
  - "tools/bib.py"
  - ".github/workflows/deploy.yml"
  - ".github/workflows/link-check.yml"
---

# Architecture — Neoxone

Canonical technical topology for `neoxone.com` on `HEAD`: the Human + AI **Egregore** static site engine, 3D/2D constellation, local private authoring workshop, and split dead-link CI (`D-01`..`D-10`). Active Phase 5 curation progress lives in [../now.md](../now.md).

## 1. Current Production Topology (`HEAD`)

| Component | Path | Responsibility | Interface / Contract |
| --- | --- | --- | --- |
| Static site & graph compiler | [build.py](../../build.py) | Compiles Markdown/TOML/Rmd/HTML into `dist/` (`/`, `/egregore/`, `/egregore/graph.json`, `/egregore/concepts/<slug>/`, `/egregore/library/`, `/journal/`, `/gym/`, `/archive/`, `/about/`, `/404.html`, `/index.xml`, `/sitemap.xml`) and runs offline integrity checks | Python 3.12+ stdlib only (`tomllib`, `json`, `math`, `html.parser`); `python3 build.py --check` |
| Core styling | [assets/css/style.css](../../assets/css/style.css) | Warm archival Paper (light) & Darkroom Ink (dark) themes, Kettlegrok table UX, `.journal-spread` plate layout, Sticky Collage Rail + Darkroom contact sheet, lightbox | Zero external CSS/fonts |
| Egregore styling | [assets/css/egregore.css](../../assets/css/egregore.css) | Responsive Paper/Ink styling for `/egregore/` 3D Astrolabe toolbar, Inspector drawer, 2D Explorer, and compact `[data-egregore-mini]` cards | Zero external CSS/fonts |
| Site scripts | [assets/js/site.js](../../assets/js/site.js) | Theme toggle, `window.toggleDetails(id)` Kettlegrok cues, interval timer (with optional `Auto` rest hook), lightbox, Sticky Collage Rail `IntersectionObserver` + hover sync, Paper/Darkroom strip toggle, Journal dual-date sort toggle, Library filters | Vanilla JS; preserves global `toggleDetails` |
| Kettlegrok Gym tracker | [assets/js/gym-tracker.js](../../assets/js/gym-tracker.js), [assets/css/gym-tracker.css](../../assets/css/gym-tracker.css) | Progressive-enhancement workout set chips, per-exercise default + optional per-set rep/weight tracking, bodyweight weigh-ins, guarded global reset, post-save session editing, live Raw JSON validator, lossless cross-device `Merge & Consolidate`, and weekly SVG progression charts (Kettlegrok Strength Index / Epley e1RM / Volume / Bodyweight) | Loaded only on `/gym/` & `/gym/kettlegrok.html` with `?v=<sha256[:8]>` cache-busting; preserves verbatim `content/gym/kettlegrok.Rmd` (`D-01`); automated sync deferred (`D-11`) |
| Egregore 3D/2D client | [assets/js/egregore.js](../../assets/js/egregore.js) | HiDPI `<canvas>` 3D Astrolabe (orbit/zoom/fly-to, Constellation `<->` Timeline Strata morph, Era scrubber, layer toggles, Inspector, Paper/Ink sync), 2D Explorer instant search, and `[data-egregore-mini]` 1-hop/homepage previews | Zero-dep vanilla JS (<15 KB gzipped); consumes `/egregore/graph.json` |
| Content & registries | `content/` | `clips.toml`, `library.toml`, `concepts/*.md`, `journal/*.md`, `gym/kettlegrok.Rmd`, `gym/kettlegrok-v1.html`, `archive/*.html`, `about.md` | TOML parsed via stdlib `tomllib`; verbatim Kettlegrok & legacy archive routes (`D-01`) |
| Static assets | `static/` | Copied verbatim to `dist/` (`CNAME`, `.nojekyll`, favicons, legacy images, specimen plate, human-vetted `static/clips/*.webp`) | Direct root copy |
| Local authoring workshop | [tools/vault_ingest.py](../../tools/vault_ingest.py), [tools/studio.py](../../tools/studio.py), [tools/bib.py](../../tools/bib.py) | Local-only private PDF rendering (`vault/`), visual Crop Studio (`http://127.0.0.1:8787`) with Pillow archival paper-strip cleanup + privacy gate + TOML upsert, and `library.toml` CLI + Wayback lookup | Local-only (`pdftoppm`, `pdfinfo`, Pillow); never invoked in CI |
| Deploy & integrity CI | [.github/workflows/deploy.yml](../../.github/workflows/deploy.yml) | Runs `python3 build.py --check` on push and pull requests to `master`; uploads & deploys `dist/` to GitHub Pages only on non-PR events | Python 3.12, OIDC Pages deploy (`D-08`) |
| External link-rot CI | [.github/workflows/link-check.yml](../../.github/workflows/link-check.yml) | Weekly Monday (`0 9 * * 1`) + manual `lychee-action@v2` external URL scan over `dist/**/*.html`; opens/updates/auto-closes one `Link Rot Watch` GitHub Issue with Wayback lookup links | Non-blocking; never halts deploy (`D-08`) |
| Hygiene & privacy CI | [.github/workflows/okf-hygiene.yml](../../.github/workflows/okf-hygiene.yml) | Runs [scripts/check-okf.py](../../scripts/check-okf.py) + [neoxone_privacy_guard.py](../../scripts/okf_checks.d/neoxone_privacy_guard.py) | Blocks tracked `raw/`/`vault/` & OKF drift |

## 2. Egregore Subsystems & Public Contracts

### 2.1 One-Way Privacy Firewall (`D-02`, `D-07`)

```text
PRIVATE LOCAL WORKSHOP (gitignored)              PUBLIC REPO (stdlib-only build)
───────────────────────────────────              ────────────────────────────────
raw/*.pdf (personal notebook scans)              static/clips/*.webp (vetted strips)
  └─> tools/vault_ingest.py                        content/clips.toml
        └─> vault/pages/ & vault/index.json        content/library.toml
vault/inbox/*.md (digital sparks)                  content/concepts/*.md (optional)
        └─> tools/studio.py (localhost UI) ──────> content/journal/*.md (Folios)
tools/bib.py (Wayback lookup) ───────────────────>   └─> build.py --check -> dist/
```

Raw scans (`raw/`) and local OCR/index/proposal state (`vault/`) never enter git or `dist/`. Every public cutout crosses the boundary explicitly via the mandatory human **Privacy Approved** gate in `tools/studio.py`.

### 2.2 Public Data Contracts (`D-03`, `D-05`, `D-08`, `D-10`)

All structured public registries use **TOML** parsed with Python stdlib `tomllib`:

1. **Reusable Clippings (`content/clips.toml`):**
   - Keyed by stable ID (`[clips.c-YYYY-MM-DD-slug]`), storing `image` (`/clips/<id>.webp`), `source_date`, `lang` (`fr` | `en`), `transcription`, optional `translation` (EN gloss for FR clips), `concepts`, `tilt` (`-1.2`..`+1.2` deg), and optional `note`.
   - One clipping may be cited across multiple Folios (creating `shared_clip` graph edges).
2. **Centralized Further Readings (`content/library.toml`):**
   - Keyed by stable ID (`[works.<id>]`), storing `title`, `creator`, `year`, `media` (`book` | `essay` | `video` | `podcast` | `paper` | `talk` | `wiki`), `url`, `archive_url` (Wayback snapshot), `status` (`live` | `archived`), optional `isbn_or_doi`, `concepts`, and `why`.
3. **Optional Concept Notes (`content/concepts/<slug>.md`):**
   - Any concept declared in a Folio, Clip, or Work auto-spawns a Concept node and hub page at `/egregore/concepts/<slug>/` showing its chronological ink wall, connected Folios, related concepts, and orbiting readings.
   - Adding `content/concepts/<slug>.md` enriches that hub with an evolving thesis and explicit `related:` edges.
4. **Folio Markdown Primitives (`content/journal/<folio>-<slug>.md`):**
   - Backward-compatible with single-plate entries (`001-after-the-tutorials.md`).
   - Supports `composed_date`, `concepts`, `readings`, `coauthor_note`, and auto-derived `source_span` from referenced clips' `source_date` bounds (`D-10`).
   - Inline primitives compiled by `build.py`:
     - `[[slug]]` / `[[slug|Label]]` — resolves against Folios, Concepts, and Archive; auto-generates bidirectional backlinks.
     - `{clip:<id>}` & `> [!ink <id>]` — binds prose passages (`data-clips`) to the Sticky Collage Rail and renders human ink quotations with distinct provenance styling (`D-03`, `D-04`).
     - `[@<work-id>]` — numbered inline citation linking to the post's Further Readings footer.

### 2.3 Collage Rail & Visual Cutouts (`D-04`)

- **Desktop (`>= 960px`):** Sticky collage rail beside the essay; `IntersectionObserver` + hover events spotlight matching clippings as the reader moves through the prose; clicking any strip opens the full-resolution lightbox with date stamp, transcription, and French-to-English gloss.
- **Mobile (`< 960px`):** Matching cutouts render inline once per `clip_id` at first anchor appearance.
- **Paper / Darkroom Ink Adaptation:** `tools/studio.py` preserves ruled paper texture while leveling scanner cast and suppressing reverse-page bleed-through; Ink dark mode applies a darkroom contact-sheet treatment with a one-click raw-paper toggle.

### 2.4 Egregore 3D Astrolabe & 2D Explorer (`D-06`, `D-09`)

- **Build-Time Graph Compiler (`build.py` -> `/egregore/graph.json`):**
  - Emits typed nodes (`folio`, `concept`, `reading`, `archive`) and typed edges (`wikilink`, `explores`, `shared_clip`, `cites`, `related`).
  - Computes deterministic 3D coordinates in pure Python `math`: `pos_sphere` (seeded 3D Fruchterman-Reingold semantic constellation) and `pos_strata` (chronological helix across `era_bounds`).
- **Client Renderer (`assets/js/egregore.js`):**
  - Retina HiDPI `<canvas>` 3D perspective engine supporting mouse/touch orbit, zoom, smooth node fly-to, `Constellation <-> Timeline Strata` morph, Era scrubber, layer toggles, Paper/Ink palette sync via `MutationObserver`, and `prefers-reduced-motion`.
  - Paired with a keyboard-accessible **2D Explorer** (instant search across titles/concepts/creators/FR+EN transcriptions, concept filter chips, and `3D ↗` locate) plus compact `[data-egregore-mini]` widgets on `/`, Folios, and Concept hubs.

### 2.5 Split Dead-Link & Integrity CI (`D-08`)

1. **Blocking Push/PR Gate (`deploy.yml` -> `python3 build.py --check`):** Offline <1s validation of all internal routes, `#anchors`, `[[wikilinks]]`, `{clip:...}` IDs, `static/clips/*` assets, `[@reading]` IDs, TOML/graph validity, and zero `raw/`/`vault/` leakage into `dist/` or git.
2. **Weekly External Link-Rot Watch (`.github/workflows/link-check.yml`):** Non-blocking Monday cron + `workflow_dispatch` running `lycheeverse/lychee-action@v2` over `dist/**/*.html`, maintaining one `Link Rot Watch` GitHub Issue with broken external URLs and Wayback Machine lookup links (and auto-closing when green).

## 3. Security & Runtime Boundaries

- **Static Runtime:** Zero server-side execution, zero cookies, zero external scripts, zero analytics.
- **Privacy Boundary:** Enforced at gitignore (`.gitignore`), OKF hygiene plugin ([neoxone_privacy_guard.py](../../scripts/okf_checks.d/neoxone_privacy_guard.py)), build gate (`build.py --check`), and localhost-only Crop Studio (`127.0.0.1` bind + mandatory Privacy Approved check).
- See [domain.md](domain.md) for domain invariants, [../decisions.md](../decisions.md) for rationale (`D-01`..`D-10`), and [../playbook.md](../playbook.md) for commands.
