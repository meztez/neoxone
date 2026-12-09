---
title: "Decisions"
status: active
verified_at: 2026-12-09
---

# Decisions — Neoxone

Record durable architectural choices and scope boundaries using unique sequential `### D-XX: Short Title` headings. Never reuse or silently delete an accepted ID — mark superseded entries `Superseded by D-YY` and add a new `### D-YY:` entry.

Allowed status values: `Proposed`, `Needs Client Sign-Off`, `Accepted`, `Deferred`, `Superseded by D-YY`.

### D-01: Python 3 Stdlib Static Site Generator & Legacy Route Preservation

- **Status:** Accepted
- **Date:** 2026-12-01
- **Owner / Sign-Off:** Bruno Tremblay
- **Context:** Neoxone originally ran on Hugo/blogdown with R dependencies and accumulated pre-AI technical posts plus the live Kettlegrok workout plan. Maintaining framework toolchains created friction for a personal workbench.
- **Decision:** Build the entire static site with a single Python 3 stdlib script ([build.py](../build.py)) and vanilla HTML/CSS/JS, deploying `dist/` via GitHub Actions. Preserve Kettlegrok v5 (`content/gym/kettlegrok.Rmd`) verbatim and keep every historical archive URL (`/2020/12/12/...`, `/2021/01/31/...`, `/2021/09/28/...`, `/2025/05/15/kettlegrok-v1/`, `/1/01/01/kettlegrok/`) live.
- **Consequences:** Zero npm/Hugo/R CI dependencies, sub-second builds, and strict backward-compatibility guarantees for existing bookmarks and Kettlegrok workout tables.

### D-02: Strict Local-Only Privacy Firewall & Bilingual Ink Editorial Model

- **Status:** Accepted
- **Date:** 2026-12-05
- **Owner / Sign-Off:** Bruno Tremblay
- **Context:** Raw notebook scans (starting with a 92-page Oct 2022–Dec 2025 PDF) contain intimate Quebec French diary pages naming real people and personal events alongside late-2025 English aphorisms, while `neoxone.com` is an English public site.
- **Decision:** Enforce a hard gitignore and CI privacy firewall keeping `raw/` and `vault/` strictly local-only. Compose public essays in English while publishing only privacy-vetted cropped fragments in their authentic original French or English handwriting, paired with subtle hover/caption English translations for French scraps.
- **Consequences:** Cropping acts simultaneously as visual craft and privacy curation; raw scans never enter git history or `dist/`. Enforced automatically via [neoxone_privacy_guard.py](../scripts/okf_checks.d/neoxone_privacy_guard.py) and `build.py --check`.

### D-03: Co-Authored Thematic Essays with Visible Provenance

- **Status:** Accepted
- **Date:** 2026-12-05
- **Owner / Sign-Off:** Bruno Tremblay
- **Context:** Merging human analog notes with AI synthesis risks flattening personal voice into generic prose unless human ink and AI connective writing remain legible.
- **Decision:** Compose thematic essays collaboratively with AI weaving curated multi-date extracts into coherent narratives, visually distinguishing verbatim human ink extracts (`> [!ink <id>]` and `{clip:<id>}` anchors) from AI connective prose, with mandatory human editorial review before publishing.
- **Consequences:** Requires explicit provenance primitives in Folio Markdown and clear typographic contrast between human ink quotations and synthesized commentary.

### D-04: Synchronized Sticky Collage Rail & Cleaned Archival Paper Strips

- **Status:** Accepted
- **Date:** 2026-12-05
- **Owner / Sign-Off:** Bruno Tremblay
- **Context:** Readers need to experience the handwritten clippings beside the composed essay without excessive whitespace gaps on desktop, cramped split columns on mobile, or harsh white slabs in Darkroom Ink mode.
- **Decision:** Render a synchronized sticky collage rail alongside the essay on desktop (scroll/hover highlights matching clippings; click opens lightbox) and interleave matching cutouts inline on mobile. Process cropped extracts as cleaned archival paper strips — gently correcting scanner cast and reverse-page bleed-through while preserving ruled paper texture, subtle borders, micro-tilt, date stamps, and darkroom contact-sheet styling in Ink mode.
- **Consequences:** `tools/studio.py` performs gentle Pillow paper-strip cleanup rather than destructive background removal; `assets/js/site.js` adds lightweight `IntersectionObserver` rail sync.

### D-05: Three-Tier Living Egregore Knowledge Graph

- **Status:** Accepted
- **Date:** 2026-12-05
- **Owner / Sign-Off:** Bruno Tremblay
- **Context:** Building thinking over time requires connecting essays, recurring concepts across years, shared references, and reused notebook fragments without heavy manual taxonomy upkeep.
- **Decision:** Model the Egregore as a 3-tier static graph compiled by `build.py`: **Folios** (posts), **Concepts** (auto-generated hub pages at `/egregore/concepts/<slug>/` from frontmatter/tags, optionally enriched with `content/concepts/<slug>.md`), and **Shared Bibliography Works & Reusable Clippings**. Connect nodes via `[[wikilinks]]`, `[@work-id]` citations, concept declarations, shared clips, and automatically computed bidirectional backlinks.
- **Consequences:** Zero friction to spawn new ideas (just declare a concept), seamless evergreen maturation later, and a single handwritten clipping can connect multiple essays across years.

### D-06: Zero-Dependency Vanilla JS 3D Canvas Astrolabe & 2D Explorer

- **Status:** Accepted
- **Date:** 2026-12-05
- **Owner / Sign-Off:** Bruno Tremblay
- **Context:** An explorable 3D constellation plus 2D navigation is central to the Egregore experience, yet pulling React/Three.js/npm would break Neoxone's zero-dependency archival ethos.
- **Decision:** Pre-compute deterministic 3D coordinates inside `build.py` (both a semantic `pos_sphere` spring layout and a chronological `pos_strata` 2022–2026 helix) into `/egregore/graph.json`, and render them with a <15 KB zero-dep vanilla JS HiDPI `<canvas>` star-chart (`assets/js/egregore.js`) styled for Paper and Ink themes, paired with a full keyboard-accessible 2D Explorer, era scrubber, and instant search.
- **Consequences:** Instant jitter-free load, zero external scripts or bundlers, native Paper/Ink palette sync, and accessible fallback navigation.

### D-07: Two-Stage Local Authoring Pipeline (Private Vault + Visual Crop Studio)

- **Status:** Accepted
- **Date:** 2026-12-05
- **Owner / Sign-Off:** Bruno Tremblay
- **Context:** Mining cross-year threads across 92+ handwritten pages requires searchable indexing, while accurate framing and privacy redaction require human eyes on the actual scan before exporting public crops.
- **Decision:** Split local authoring into (1) `tools/vault_ingest.py` populating a gitignored `vault/` corpus (200 DPI page PNGs, thumbnails, incremental `vault/index.json`, and `vault/inbox/` for digital sparks) and (2) `tools/studio.py`, a lightweight local `localhost` browser Crop Studio where AI-proposed crop boxes can be visually nudged, privacy-approved, cleaned, and exported straight to `static/clips/*.webp` and `content/clips.toml`.
- **Consequences:** Local workshop scripts may use local Pillow and `pdftoppm`, while `build.py` and GitHub Actions stay 100% Python stdlib-only.

### D-08: Centralized TOML Bibliography & Split Dead-Link CI

- **Status:** Accepted
- **Date:** 2026-12-05
- **Owner / Sign-Off:** Bruno Tremblay
- **Context:** Essays cite philosophical texts, videos, podcasts, and external essays that suffer link rot over years, yet failing deploys on flaky third-party HTTP 429/503 responses makes publishing miserable.
- **Decision:** Store all further readings once in `content/library.toml` (parsed via stdlib `tomllib`, supporting `media`, `url`, `archive_url`, `status`, and `concepts`) with a local `tools/bib.py` Wayback snapshot helper. Split link CI into: (1) push/PR-blocking `python3 build.py --check` verifying 100% of internal routes, anchors, `[[wikilinks]]`, clip assets, library IDs, and privacy rules offline; and (2) a non-blocking weekly GitHub Action (`link-check.yml`) running `lychee` to maintain one `Link Rot Watch` GitHub Issue with Wayback suggestions.
- **Consequences:** Internal graph rot can never ship, external link rot is surfaced weekly without halting deploys, and fixing a dead citation URL updates every post referencing it in one place.

### D-09: Site Information Architecture Evolution

- **Status:** Accepted
- **Date:** 2026-12-05
- **Owner / Sign-Off:** Bruno Tremblay
- **Context:** Adding the Egregore constellation, concept hubs, and shared library needs a clear home without fragmenting Field Journal or crowding Kettlegrok Gym.
- **Decision:** Evolve top navigation to `Egregore | Journal | Gym | Archive | About`. Keep composed Collage Folios inside Field Journal (`/journal/`, preserving Folio 001), dedicate `/egregore/` to the 3D/2D constellation, concept hubs (`/egregore/concepts/<slug>/`), and shared library (`/egregore/library/`), and feature an Egregore preview alongside Gym and Journal on `/`.
- **Consequences:** Clean separation between reading chronological essays (`/journal/`) and spatially exploring the interconnected idea cloud (`/egregore/`).

### D-10: Dual-Dated Retroactive Folios

- **Status:** Accepted
- **Date:** 2026-12-05
- **Owner / Sign-Off:** Bruno Tremblay
- **Context:** Composed essays weave notebook extracts retroactively from 2022–2025 into newly written 2026+ posts; faking publish timestamps breaks RSS honesty, while ignoring source dates hides the retroactive evolution of ideas.
- **Decision:** Give every Folio both an auto-derived `source_span` (computed from the min/max `source_date` of its referenced clippings, e.g. `Oct 2022 – Dec 2025`) and an honest `composed_date` (`Dec 2026`). Map ideas retroactively across 2022–2026 in the Egregore timeline strata and provide a `Source Era` vs `Composed Date` sort toggle in the Field Journal while keeping RSS publication dates accurate.
- **Consequences:** Readers get honest editorial provenance and true retroactive exploration across years.

### D-11: Cross-Device Kettlegrok Ledger Sync

- **Status:** Deferred
- **Date:** 2026-12-09
- **Owner / Sign-Off:** Bruno Tremblay
- **Context:** Kettlegrok Gym stores workout history, weigh-ins, and progressive defaults in browser `localStorage` (`neoxone-gym-v1`), which is isolated per device (mobile, laptop, PC). To consolidate logs without losing sessions or breaking Neoxone's static zero-backend runtime (`D-01`), `assets/js/gym-tracker.js` already ships an idempotent `mergeLedgerStates()` consolidation engine (deduping sessions by `id` + timestamp/metrics signature, resolving edits by newest `updatedAt || ts`, unioning weigh-ins by `date`, and preserving active in-progress workouts) accessible via **Export JSON**, **Import / Merge JSON**, and **Raw Data / Validate**.
- **Decision:** Defer automated cloud sync for now and keep manual JSON export/copy + validated **Merge & Consolidate** as the active cross-device workflow. When revisiting automated sync, plug one of the following transports directly into `mergeLedgerStates()` without committing any secrets or tokens to git:
  1. **Private GitHub Gist Sync (recommended zero-backend option):** One private Gist (`kettlegrok-ledger.json`) accessed via a Gist-only fine-grained PAT stored strictly in each device's `localStorage`; adds a 1-click **Sync** (pull -> merge -> push) with GitHub Gist revision history.
  2. **Cloudflare Worker + KV Sync (zero PAT rotation):** Small Worker behind `neoxone.com` backed by a single KV key and personal bearer passphrase saved per browser, enabling silent auto-sync on load and on `Log Session` / `Save Changes` while keeping `/gym/` fully functional offline.
  3. **Zero-Cloud Compressed Snapshot Link / QR (companion option):** Browser-native `CompressionStream("gzip")` payload transferred between devices directly into the validator's **Merge & Consolidate** flow.
- **Consequences:** Zero server footprint or token management today, full offline/local consolidation immediately, and a clean drop-in merge boundary when automated sync is prioritized later.
