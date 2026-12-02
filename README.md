# Neoxone (`neoxone.com`)

Bruno Tremblay's personal field journal, Kettlegrok Gym training ledger, and pre-AI archive.

Zero frameworks, zero npm/Hugo/R dependencies — built with a single Python 3 standard-library script (`build.py`) and deployed automatically to GitHub Pages via `.github/workflows/deploy.yml`.

## Repository Layout

```text
.
├── build.py                      # Python 3 stdlib static site generator -> dist/
├── assets/
│   ├── css/style.css             # Warm archival paper (light) & darkroom ink (dark)
│   └── js/site.js                # Theme toggle, Kettlegrok cues & rest timer, plate lightbox
├── content/
│   ├── about.md                  # Bio shown on /about/
│   ├── gym/
│   │   ├── kettlegrok.Rmd        # Verbatim Kettlegrok v5 source -> /gym/ & /gym/kettlegrok.html
│   │   └── kettlegrok-v1.html    # Preserved Kettlegrok v1 archive -> /2025/05/15/kettlegrok-v1/
│   ├── journal/                  # Field Journal Markdown entries (scanned pages + notes)
│   └── archive/                  # Preserved pre-AI R/DevOps posts at original URLs
├── static/                       # Copied verbatim to dist/ (CNAME, .nojekyll, favicons, images)
└── .github/workflows/deploy.yml  # Auto-builds & deploys dist/ to neoxone.com on push to master
```

## Build & Preview Locally

```bash
python3 build.py
python3 -m http.server 8000 -d dist
# Open http://localhost:8000
```

## Adding a Scanned Journal Entry

1. Drop your scanned notebook page (JPG, PNG, WebP, or SVG) into `static/journal/`, e.g. `static/journal/002-page.jpg`.
2. Create a Markdown file in `content/journal/`, e.g. `content/journal/002-workshop-notes.md` (or hand the scan to an agent and let it draft the note):

```markdown
---
folio: "002"
title: "Morning Bench Notes"
date: "2026-12-05"
slug: "002-morning-bench-notes"
summary: "Rough sketches from the notebook."
tags: notebook, sketch
plate: /journal/002-page.jpg
plate_label: "Plate 01 · Notebook p. 14"
plate_caption: "Ballpoint ink on dot-grid paper, scanned at 300 dpi."
---

Your improvised commentary or transcription goes here.
```

3. Rebuild locally (`python3 build.py`) to preview, then commit and push to `master` — GitHub Actions publishes automatically to `https://neoxone.com/`.

## Editing Kettlegrok Gym

Edit `content/gym/kettlegrok.Rmd` directly, run `python3 build.py`, and push to `master`. Both `/gym/` and `/gym/kettlegrok.html` update automatically, and the raw source remains downloadable at `/gym/kettlegrok.Rmd`.
