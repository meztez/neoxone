#!/usr/bin/env python3
"""Neoxone static site generator (Python 3 stdlib only -> dist/)."""

from __future__ import annotations

import datetime as dt
import html
import re
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parent
CONTENT = ROOT / "content"
ASSETS = ROOT / "assets"
STATIC = ROOT / "static"
DIST = ROOT / "dist"
SITE_URL = "https://neoxone.com"

LOGO_SVG = """<svg class="brand-mark" viewBox="0 0 64 64" fill="none" aria-hidden="true">
  <circle cx="32" cy="32" r="28.5" stroke="currentColor" stroke-width="4.2"/>
  <g fill="currentColor">
    <rect x="11" y="30" width="5.2" height="8" rx="0.6"/>
    <rect x="18" y="20" width="5.4" height="19.5" rx="0.6"/>
    <rect x="25.2" y="27.5" width="5.2" height="11.5" rx="0.6"/>
    <rect x="32.2" y="20" width="5.4" height="16.5" rx="0.6"/>
    <rect x="39.4" y="15.5" width="5.4" height="19" rx="0.6"/>
    <rect x="46.6" y="29" width="5.2" height="7" rx="0.6"/>
  </g>
  <clipPath id="nx-ring">
    <circle cx="32" cy="32" r="25"/>
  </clipPath>
  <path clip-path="url(#nx-ring)" fill="var(--accent)" d="M5 41.5 C15 47, 24 44.5, 33 39.5 C42 34.5, 51 35, 59 40 L59 60 L5 60 Z"/>
</svg>"""

THEME_INIT_SCRIPT = """<script>
(function(){try{var k='neoxone-theme',s=localStorage.getItem(k);
var d=(s==='dark'||s==='light')?s:(window.matchMedia&&window.matchMedia('(prefers-color-scheme: dark)').matches?'dark':'light');
document.documentElement.setAttribute('data-theme',d);}catch(e){}})();
</script>"""


def slugify(text: str) -> str:
    s = text.lower().strip()
    s = re.sub(r"[^a-z0-9\s-]", "", s)
    s = re.sub(r"[\s]+", "-", s)
    s = re.sub(r"-+", "-", s)
    return s.strip("-")


def parse_frontmatter(raw: str) -> tuple[dict[str, str], str]:
    raw = raw.replace("\r\n", "\n")
    if not raw.startswith("---\n"):
        return {}, raw
    end = raw.find("\n---\n", 4)
    if end == -1:
        return {}, raw
    fm_block = raw[4:end]
    body = raw[end + 5 :]
    meta: dict[str, str] = {}
    current_key = None
    for line in fm_block.splitlines():
        if not line.strip():
            continue
        if line.startswith("  - ") or line.startswith("- "):
            if current_key:
                prev = meta.get(current_key, "")
                item = line.strip()[2:].strip().strip('"').strip("'")
                meta[current_key] = f"{prev}, {item}" if prev else item
            continue
        if ":" in line:
            k, v = line.split(":", 1)
            k = k.strip()
            v = v.strip().strip('"').strip("'")
            meta[k] = v
            current_key = k
    return meta, body.lstrip("\n")


def inline_md(text: str) -> str:
    """Minimal safe inline Markdown formatter (code, links, bold, italic)."""
    code_tokens: list[str] = []

    def stash_code(m: re.Match[str]) -> str:
        code_tokens.append(f"<code>{html.escape(m.group(1))}</code>")
        return f"\x00CODE{len(code_tokens) - 1}\x00"

    text = re.sub(r"`([^`]+)`", stash_code, text)

    # Escape raw HTML characters before inserting our tags
    text = html.escape(text, quote=False)

    # Images ![alt](src)
    text = re.sub(
        r"!\[([^\]]*)\]\(([^)]+)\)",
        lambda m: f'<img src="{html.escape(m.group(2), quote=True)}" alt="{html.escape(m.group(1), quote=True)}" loading="lazy" />',
        text,
    )

    # Links [label](url) - allow bold inside label
    def render_link(m: re.Match[str]) -> str:
        label = m.group(1)
        url = m.group(2)
        label = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", label)
        label = re.sub(r"\*([^*]+)\*", r"<em>\1</em>", label)
        ext = ' target="_blank" rel="noopener"' if url.startswith("http") else ""
        return f'<a href="{html.escape(url, quote=True)}"{ext}>{label}</a>'

    text = re.sub(r"\[([^\]]+)\]\(([^)]+)\)", render_link, text)

    # Bold, italic (asterisk and underscore)
    text = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", text)
    text = re.sub(r"(?<!\*)\*([^*]+)\*(?!\*)", r"<em>\1</em>", text)
    text = re.sub(r"(?<!\w)_([^_]+)_(?!\w)", r"<em>\1</em>", text)

    for idx, tok in enumerate(code_tokens):
        text = text.replace(f"\x00CODE{idx}\x00", tok)
    return text


def render_markdown(md: str) -> str:
    """Clean stdlib Markdown renderer for journal notes & About page."""
    lines = md.replace("\r\n", "\n").splitlines()
    out: list[str] = []
    i = 0
    n = len(lines)

    while i < n:
        line = lines[i]
        stripped = line.strip()

        if not stripped:
            i += 1
            continue

        # Fenced code block
        if stripped.startswith("```"):
            lang = stripped[3:].strip()
            code_lines: list[str] = []
            i += 1
            while i < n and not lines[i].strip().startswith("```"):
                code_lines.append(lines[i])
                i += 1
            i += 1  # consume closing fence
            cls = f' class="language-{html.escape(lang, quote=True)}"' if lang else ""
            out.append(f"<pre><code{cls}>{html.escape(chr(10).join(code_lines))}</code></pre>")
            continue

        # Horizontal rule
        if stripped in ("---", "***", "___"):
            out.append("<hr />")
            i += 1
            continue

        # Headings
        hm = re.match(r"^(#{1,4})\s+(.*)$", stripped)
        if hm:
            lvl = len(hm.group(1))
            txt = hm.group(2).strip()
            out.append(f'<h{lvl} id="{slugify(txt)}">{inline_md(txt)}</h{lvl}>')
            i += 1
            continue

        # Blockquote
        if stripped.startswith(">"):
            bq_lines: list[str] = []
            while i < n and lines[i].strip().startswith(">"):
                bq_lines.append(lines[i].strip().lstrip(">").strip())
                i += 1
            out.append(f"<blockquote><p>{inline_md(' '.join(bq_lines))}</p></blockquote>")
            continue

        # Unordered list
        if re.match(r"^[-*]\s+", stripped):
            items: list[str] = []
            while i < n and re.match(r"^\s*[-*]\s+", lines[i]):
                items.append(re.sub(r"^\s*[-*]\s+", "", lines[i]).strip())
                i += 1
            li_html = "\n".join(f"  <li>{inline_md(it)}</li>" for it in items)
            out.append(f"<ul>\n{li_html}\n</ul>")
            continue

        # Ordered list
        if re.match(r"^\d+\.\s+", stripped):
            items = []
            while i < n and re.match(r"^\s*\d+\.\s+", lines[i]):
                items.append(re.sub(r"^\s*\d+\.\s+", "", lines[i]).strip())
                i += 1
            li_html = "\n".join(f"  <li>{inline_md(it)}</li>" for it in items)
            out.append(f"<ol>\n{li_html}\n</ol>")
            continue

        # Paragraph
        para: list[str] = []
        while i < n:
            cur = lines[i].strip()
            if (
                not cur
                or cur.startswith("#")
                or cur.startswith("```")
                or cur.startswith(">")
                or cur in ("---", "***", "___")
                or re.match(r"^[-*]\s+", cur)
                or re.match(r"^\d+\.\s+", cur)
            ):
                break
            para.append(cur)
            i += 1
        out.append(f"<p>{inline_md(' '.join(para))}</p>")

    return "\n\n".join(out)


def render_kettlegrok_rmd(rmd_text: str) -> tuple[dict[str, str], str]:
    """Render content/gym/kettlegrok.Rmd verbatim with exact section anchors & tables."""
    meta, body = parse_frontmatter(rmd_text)
    # Strip the embedded <script>toggleDetails...</script> since site.js defines window.toggleDetails
    body = re.sub(r"<script>.*?</script>\s*", "", body, count=1, flags=re.S)

    lines = body.splitlines()
    out: list[str] = []
    in_l1 = False
    in_l2 = False
    in_ul = False
    in_sub_ul = False

    def close_lists() -> None:
        nonlocal in_ul, in_sub_ul
        if in_sub_ul:
            out.append("</ul></li>")
            in_sub_ul = False
        elif in_ul:
            out.append("</li>")
        if in_ul:
            out.append("</ul>")
            in_ul = False

    def close_l2() -> None:
        nonlocal in_l2
        close_lists()
        if in_l2:
            out.append("</section>")
            in_l2 = False

    def close_l1() -> None:
        nonlocal in_l1
        close_l2()
        if in_l1:
            out.append("</section>")
            in_l1 = False

    i = 0
    n = len(lines)
    while i < n:
        line = lines[i]
        stripped = line.strip()

        if not stripped:
            i += 1
            continue

        # Pass raw <table>...</table> blocks through 100% VERBATIM wrapped for mobile scroll
        if stripped.startswith("<table"):
            close_lists()
            tbl_lines = [line]
            i += 1
            while i < n:
                tbl_lines.append(lines[i])
                if "</table>" in lines[i]:
                    i += 1
                    break
                i += 1
            out.append('<div class="table-wrap">\n' + "\n".join(tbl_lines) + "\n</div>")
            continue

        if stripped == "---":
            close_lists()
            out.append("<hr />")
            i += 1
            continue

        if stripped.startswith("# "):
            close_l1()
            heading = stripped[2:].strip()
            out.append(f'<section id="{slugify(heading)}" class="level1">')
            out.append(f"<h1>{inline_md(heading)}</h1>")
            in_l1 = True
            i += 1
            continue

        if stripped.startswith("## "):
            close_l2()
            heading = stripped[3:].strip()
            out.append(f'<section id="{slugify(heading)}" class="level2">')
            out.append(f"<h2>{inline_md(heading)}</h2>")
            in_l2 = True
            i += 1
            continue

        # Nested bullet ("  - ...")
        if re.match(r"^\s{2,}-\s+", line):
            item_text = re.sub(r"^\s+-\s+", "", line)
            if not in_sub_ul:
                out.append("<ul>")
                in_sub_ul = True
            out.append(f"<li>{inline_md(item_text)}</li>")
            i += 1
            continue

        # Top-level bullet ("- ...")
        if line.startswith("- "):
            item_text = line[2:]
            if in_sub_ul:
                out.append("</ul></li>")
                in_sub_ul = False
            elif in_ul:
                out.append("</li>")
            else:
                out.append("<ul>")
                in_ul = True
            out.append(f"<li>{inline_md(item_text)}")
            i += 1
            continue

        close_lists()
        out.append(f"<p>{inline_md(stripped)}</p>")
        i += 1

    close_l1()
    return meta, "\n".join(out)


def fmt_date_human(iso_date: str) -> str:
    try:
        d = dt.date.fromisoformat(iso_date[:10])
        return d.strftime("%B %-d, %Y")
    except ValueError:
        return iso_date


def fmt_date_rfc822(iso_date: str) -> str:
    try:
        d = dt.datetime.fromisoformat(iso_date[:10])
        return d.strftime("%a, %d %b %Y 00:00:00 +0000")
    except ValueError:
        return "Mon, 01 Dec 2026 00:00:00 +0000"


def render_shell(
    *,
    title: str,
    description: str,
    active_nav: str,
    canonical_path: str,
    body_html: str,
    extra_after_main: str = "",
) -> str:
    full_title = title if "neoxone" in title.lower() else f"{title} — Neoxone"
    canonical = f"{SITE_URL}{canonical_path}"

    nav_items = [
        ("journal", "Journal", "/journal/"),
        ("gym", "Gym", "/gym/"),
        ("archive", "Archive", "/archive/"),
        ("about", "About", "/about/"),
    ]
    nav_html = "\n".join(
        f'          <li><a href="{href}"{" aria-current=\"page\"" if key == active_nav else ""}>{label}</a></li>'
        for key, label, href in nav_items
    )

    return f"""<!DOCTYPE html>
<html lang="en" data-theme="light">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>{html.escape(full_title)}</title>
  <meta name="description" content="{html.escape(description, quote=True)}" />
  <meta name="author" content="Bruno Tremblay" />
  <link rel="canonical" href="{html.escape(canonical, quote=True)}" />
  <meta property="og:title" content="{html.escape(full_title, quote=True)}" />
  <meta property="og:description" content="{html.escape(description, quote=True)}" />
  <meta property="og:type" content="website" />
  <meta property="og:url" content="{html.escape(canonical, quote=True)}" />
  <link rel="icon" href="/favicon.svg" type="image/svg+xml" />
  <link rel="alternate icon" href="/favicon.ico" type="image/x-icon" />
  <link rel="alternate" type="application/rss+xml" title="Neoxone RSS" href="/index.xml" />
  {THEME_INIT_SCRIPT}
  <link rel="stylesheet" href="/assets/css/style.css" />
</head>
<body>
  <div class="top-rule" aria-hidden="true"></div>
  <a class="skip-link" href="#main-content">Skip to content</a>

  <header class="site-header">
    <div class="container masthead">
      <a class="brand" href="/" aria-label="Neoxone home">
        {LOGO_SVG}
        <span class="brand-text">
          <span class="brand-name">Neoxone</span>
          <span class="brand-sub">Field Journal &amp; Kettlebell Ledger</span>
        </span>
      </a>
      <div class="nav-wrap">
        <nav aria-label="Primary">
          <ul class="site-nav">
{nav_html}
          </ul>
        </nav>
        <button id="theme-toggle" class="theme-toggle" type="button" aria-pressed="false" aria-label="Switch to darkroom ink dark theme">
          <span class="theme-dot" aria-hidden="true"></span>
          <span class="theme-label">Ink</span>
        </button>
      </div>
    </div>
  </header>

  <main id="main-content" class="site-main">
    <div class="container">
{body_html}
    </div>
  </main>
{extra_after_main}
  <footer class="site-footer">
    <div class="container footer-inner">
      <span>Bruno Tremblay &middot; neoxone.com</span>
      <ul class="footer-links">
        <li><a href="/gym/">Kettlegrok Gym</a></li>
        <li><a href="/journal/">Field Journal</a></li>
        <li><a href="/archive/">Archive</a></li>
        <li><a href="https://www.boostao.ca" target="_blank" rel="noopener">Boostao</a></li>
        <li><a href="https://github.com/meztez" target="_blank" rel="noopener">GitHub</a></li>
        <li><a href="/index.xml">RSS</a></li>
      </ul>
    </div>
  </footer>

  <script src="/assets/js/site.js" defer></script>
</body>
</html>
"""


def write_page(rel_path: str, content: str) -> None:
    target = DIST / rel_path.lstrip("/")
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")


def load_journal_entries() -> list[dict[str, str]]:
    entries: list[dict[str, str]] = []
    jdir = CONTENT / "journal"
    if not jdir.exists():
        return entries
    for p in sorted(jdir.glob("*.md")):
        meta, body = parse_frontmatter(p.read_text(encoding="utf-8"))
        slug = meta.get("slug") or p.stem
        entries.append(
            {
                "folio": meta.get("folio", "000"),
                "title": meta.get("title", p.stem),
                "date": meta.get("date", "2026-12-01"),
                "slug": slug,
                "route": f"/journal/{slug}/",
                "summary": meta.get("summary", ""),
                "tags": meta.get("tags", ""),
                "plate": meta.get("plate", ""),
                "plate_label": meta.get("plate_label", ""),
                "plate_caption": meta.get("plate_caption", ""),
                "body_html": render_markdown(body),
            }
        )
    entries.sort(key=lambda e: (e["date"], e["folio"]), reverse=True)
    return entries


def load_archive_posts() -> list[dict[str, str]]:
    posts: list[dict[str, str]] = []
    adir = CONTENT / "archive"
    for p in sorted(adir.glob("*.html")):
        meta, body = parse_frontmatter(p.read_text(encoding="utf-8"))
        posts.append(
            {
                "title": meta["title"],
                "date": meta["date"],
                "author": meta.get("author", "Bruno Tremblay"),
                "route": meta["route"],
                "category": meta.get("category", "Archive"),
                "tags": meta.get("tags", ""),
                "summary": meta.get("summary", ""),
                "body_html": body,
            }
        )
    # Include Kettlegrok v1 in archive list as well (rendered separately at its exact legacy routes)
    posts.append(
        {
            "title": "kettlegrok (v1 Archive)",
            "date": "2025-05-15",
            "author": "Bruno Tremblay",
            "route": "/2025/05/15/kettlegrok-v1/",
            "category": "Kettlegrok",
            "tags": "grok, AI trainer, kettlebells, workout",
            "summary": "Original May 2025 bullet-list edition of the 6-day kettlebell routine, preserved intact before the October 2025 longevity v5 update.",
            "body_html": (CONTENT / "gym" / "kettlegrok-v1.html").read_text(encoding="utf-8"),
        }
    )
    posts.sort(key=lambda p: p["date"], reverse=True)
    return posts


def build() -> None:
    if DIST.exists():
        shutil.rmtree(DIST)
    DIST.mkdir(parents=True)

    # 1. Copy static files verbatim (CNAME, .nojekyll, favicons, images, AdobeStock, etc.)
    shutil.copytree(STATIC, DIST, dirs_exist_ok=True)
    shutil.copytree(ASSETS, DIST / "assets", dirs_exist_ok=True)

    # Copy raw Kettlegrok Rmd verbatim to /gym/kettlegrok.Rmd
    (DIST / "gym").mkdir(parents=True, exist_ok=True)
    shutil.copy2(CONTENT / "gym" / "kettlegrok.Rmd", DIST / "gym" / "kettlegrok.Rmd")

    # 2. Load content collections
    journal_entries = load_journal_entries()
    archive_posts = load_archive_posts()
    kg_rmd = (CONTENT / "gym" / "kettlegrok.Rmd").read_text(encoding="utf-8")
    kg_meta, kg_body = render_kettlegrok_rmd(kg_rmd)
    about_raw = (CONTENT / "about.md").read_text(encoding="utf-8")
    _, about_md_body = parse_frontmatter(about_raw)
    about_html = render_markdown(about_md_body)

    sitemap_routes: list[tuple[str, str]] = []

    # 3. Build Kettlegrok Gym (/gym/ AND /gym/kettlegrok.html) — 100% verbatim content
    gym_body = f"""<header class="gym-header">
  <div class="eyebrow">
    <span class="eyebrow-accent">Kettlegrok Gym</span>
    <span>Active Routine &middot; v5</span>
    <span>Updated {html.escape(fmt_date_human(kg_meta.get('date', '2025-10-13')))}</span>
  </div>
  <div class="gym-header-row">
    <div>
      <h1 class="page-title">{html.escape(kg_meta.get('title', 'kettlegrok'))}</h1>
      <div class="meta-line">
        <span>By {html.escape(kg_meta.get('author', 'Bruno Tremblay'))} &middot; 6-day longevity &amp; kettlebell circuit</span>
      </div>
    </div>
    <div class="gym-header-links">
      <a href="/gym/kettlegrok.Rmd">Raw .Rmd source</a>
      <a href="/2025/05/15/kettlegrok-v1/">v1 Archive (May 2025)</a>
    </div>
  </div>
</header>

<div class="gym-toolbar" role="region" aria-label="Workout navigation and circuit timer">
  <nav class="gym-jump" aria-label="Workout sections">
    <a href="#workout-plan-overview" class="is-active">Overview</a>
    <a href="#warm-up-routine">Warm-up</a>
    <a href="#cool-down-routine">Cool-down</a>
    <a href="#day-1-upper-body-push-and-core" title="Day 1: Upper Body Push and Core">D1</a>
    <a href="#day-2-lower-body-and-cardio" title="Day 2: Lower Body and Cardio">D2</a>
    <a href="#day-3-upper-body-pull-and-core" title="Day 3: Upper Body Pull and Core">D3</a>
    <a href="#day-4-full-body" title="Day 4: Full Body">D4</a>
    <a href="#day-5-legs-and-shoulders" title="Day 5: Legs and Shoulders">D5</a>
    <a href="#day-6-back-and-chest" title="Day 6: Back and Chest">D6</a>
    <a href="#additional-notes">Notes</a>
  </nav>
  <div class="gym-controls">
    <button id="gym-expand-all" class="tool-btn" type="button" aria-pressed="false">Expand cues</button>
    <div id="gym-timer" class="timer-bar" aria-label="Interval timer">
      <button class="timer-chip is-selected" type="button" data-timer-preset="45">45s</button>
      <button class="timer-chip" type="button" data-timer-preset="60">60s</button>
      <button class="timer-chip" type="button" data-timer-preset="90">90s</button>
      <button class="timer-chip" type="button" data-timer-preset="120">2m</button>
      <span class="timer-display" aria-live="polite">0:45</span>
      <button class="timer-action" type="button" data-timer-toggle>Start</button>
      <button class="timer-action" type="button" data-timer-reset>Reset</button>
    </div>
  </div>
</div>

<p class="gym-hint">Tip: tap or press Enter on any exercise name marked with <strong>+</strong> to reveal Technique &amp; How to Perform cues.</p>

<article class="gym-content" id="kettlegrok-plan">
{kg_body}
</article>"""

    gym_page = render_shell(
        title="kettlegrok — Kettlegrok Gym",
        description="Kettlegrok 6-day kettlebell workout plan for longevity, joint health, flexibility, and VO2 max.",
        active_nav="gym",
        canonical_path="/gym/",
        body_html=gym_body,
    )
    write_page("gym/index.html", gym_page)
    write_page("gym/kettlegrok.html", gym_page)
    sitemap_routes.append(("/gym/", kg_meta.get("date", "2025-10-13")))

    # 4. Build Kettlegrok v1 verbatim at BOTH legacy routes (/2025/05/15/kettlegrok-v1/ and /1/01/01/kettlegrok/)
    v1_body = (CONTENT / "gym" / "kettlegrok-v1.html").read_text(encoding="utf-8")
    for route, date_str, label_date in [
        ("/2025/05/15/kettlegrok-v1/", "2025-05-15", "May 15, 2025"),
        ("/1/01/01/kettlegrok/", "2025-05-15", "0001-01-01"),
    ]:
        v1_page_body = f"""<header class="gym-header">
  <div class="eyebrow">
    <span class="eyebrow-stamp">Archive &middot; Kettlegrok v1</span>
    <span>{html.escape(label_date)}</span>
  </div>
  <h1 class="page-title">kettlegrok</h1>
  <div class="meta-line">
    <span>By Bruno Tremblay</span>
    <span>&middot;</span>
    <span>Original May 2025 Edition</span>
  </div>
</header>

<div class="archive-banner">
  <strong>Archived v1 edition.</strong> The current longevity &amp; joint-health plan (v5, October 2025) with expandable cues lives at <a href="/gym/">/gym/</a>.
</div>

<article class="prose">
{v1_body}
</article>"""
        v1_page = render_shell(
            title="kettlegrok (v1)",
            description="Archived May 2025 v1 edition of Kettlegrok kettlebell workout plan.",
            active_nav="archive",
            canonical_path=route,
            body_html=v1_page_body,
        )
        write_page(route.strip("/") + "/index.html", v1_page)
        sitemap_routes.append((route, date_str))

    # 5. Build Field Journal index & individual entries
    lightbox_markup = """<div id="plate-lightbox" class="lightbox" role="dialog" aria-modal="true" aria-hidden="true" aria-label="Scanned notebook plate viewer">
  <div class="lightbox-inner">
    <button class="lightbox-close" type="button">Close [Esc]</button>
    <div class="lightbox-stage"></div>
  </div>
</div>"""

    journal_cards_html: list[str] = []
    for entry in journal_entries:
        tags_html = "".join(
            f'<span class="tag">{html.escape(t.strip())}</span>'
            for t in entry["tags"].split(",")
            if t.strip()
        )
        plate_thumb = (
            f'<a class="journal-thumb" href="{entry["route"]}"><img src="{html.escape(entry["plate"], quote=True)}" alt="{html.escape(entry["plate_label"] or entry["title"], quote=True)}" loading="lazy" /></a>'
            if entry["plate"]
            else ""
        )
        card_cls = "journal-entry-card" if entry["plate"] else "journal-entry-card no-plate"
        journal_cards_html.append(
            f"""<article class="{card_cls}">
  {plate_thumb}
  <div>
    <div class="eyebrow">
      <span class="eyebrow-stamp">Folio {html.escape(entry["folio"])}</span>
      <span>{html.escape(fmt_date_human(entry["date"]))}</span>
    </div>
    <h2 style="margin:0.55rem 0 0.45rem;font-size:1.5rem;font-weight:500;"><a href="{entry["route"]}" style="color:var(--ink);text-decoration:none;">{html.escape(entry["title"])}</a></h2>
    <p style="margin:0 0 0.8rem;color:var(--ink-soft);max-width:58ch;">{html.escape(entry["summary"])}</p>
    <div class="tag-row">{tags_html}</div>
    <p style="margin:0.9rem 0 0;"><a class="cta-link" href="{entry["route"]}">Open folio &rarr;</a></p>
  </div>
</article>"""
        )

        # Individual entry page
        if entry["plate"]:
            entry_body_inner = f"""<div class="journal-spread">
  <figure class="plate-figure">
    <button class="plate-trigger" type="button" data-plate-zoom aria-label="Inspect full-size scanned plate">
      <img src="{html.escape(entry["plate"], quote=True)}" alt="{html.escape(entry["plate_label"] or entry["title"], quote=True)}" />
    </button>
    <figcaption class="plate-caption">
      <strong>{html.escape(entry["plate_label"] or "Scanned Plate")}</strong>
      <span>{html.escape(entry["plate_caption"])}</span>
      <span>Click plate to inspect full size.</span>
    </figcaption>
  </figure>
  <article class="prose">
{entry["body_html"]}
  </article>
</div>"""
        else:
            entry_body_inner = f"""<article class="prose" style="margin-top:2rem;">
{entry["body_html"]}
</article>"""

        entry_page_body = f"""<header class="gym-header">
  <div class="eyebrow">
    <span class="eyebrow-stamp">Field Journal &middot; Folio {html.escape(entry["folio"])}</span>
    <span>{html.escape(fmt_date_human(entry["date"]))}</span>
  </div>
  <h1 class="page-title">{html.escape(entry["title"])}</h1>
  <p class="lead">{html.escape(entry["summary"])}</p>
</header>
{entry_body_inner}
<p style="margin-top:2.5rem;font-family:var(--font-mono);font-size:0.78rem;"><a href="/journal/">&larr; Back to Field Journal</a></p>"""

        write_page(
            entry["route"].strip("/") + "/index.html",
            render_shell(
                title=f'Folio {entry["folio"]} — {entry["title"]}',
                description=entry["summary"],
                active_nav="journal",
                canonical_path=entry["route"],
                body_html=entry_page_body,
                extra_after_main=lightbox_markup if entry["plate"] else "",
            ),
        )
        sitemap_routes.append((entry["route"], entry["date"]))

    journal_index_body = f"""<header class="gym-header">
  <div class="eyebrow">
    <span class="eyebrow-stamp">Analog Input</span>
    <span>Notebook Scans &amp; Marginalia</span>
  </div>
  <h1 class="page-title">Field Journal</h1>
  <p class="lead">Scanned paper pages, sketches, and short notes improvised from the margins—built to replace throwaway code tutorials with things written by hand.</p>
</header>

<section class="journal-list" aria-label="Journal entries">
{"".join(journal_cards_html)}
</section>"""

    write_page(
        "journal/index.html",
        render_shell(
            title="Field Journal",
            description="Scanned notebook pages, sketches, and short notes from Bruno Tremblay.",
            active_nav="journal",
            canonical_path="/journal/",
            body_html=journal_index_body,
        ),
    )
    sitemap_routes.append(("/journal/", journal_entries[0]["date"] if journal_entries else "2026-12-01"))

    # 6. Build Pre-AI Archive posts (at exact original routes!) + /archive/ + /post/
    archive_rows_html: list[str] = []
    for post in archive_posts:
        tags_html = "".join(
            f'<span class="tag">{html.escape(t.strip())}</span>'
            for t in post["tags"].split(",")
            if t.strip()
        )
        archive_rows_html.append(
            f"""<article class="archive-row">
  <div class="ledger-date">{html.escape(post["date"])}</div>
  <div>
    <h2><a href="{post["route"]}">{html.escape(post["title"])}</a></h2>
    <p>{html.escape(post["summary"])}</p>
    <div class="tag-row"><span class="tag">{html.escape(post["category"])}</span>{tags_html}</div>
  </div>
</article>"""
        )

        # Render the 3 R/DevOps posts (Kettlegrok v1 already rendered above)
        if post["route"] != "/2025/05/15/kettlegrok-v1/":
            post_body = f"""<header class="gym-header">
  <div class="eyebrow">
    <span class="eyebrow-stamp">Pre-AI Archive</span>
    <span>{html.escape(post["category"])}</span>
    <span>{html.escape(fmt_date_human(post["date"]))}</span>
  </div>
  <h1 class="page-title">{html.escape(post["title"])}</h1>
  <div class="meta-line">
    <span>By {html.escape(post["author"])}</span>
    <span>&middot;</span>
    <span>Original URL preserved</span>
  </div>
</header>

<div class="archive-banner">
  <strong>Pre-AI Archive ({html.escape(post["date"][:4])}).</strong> Kept intact at its original permalink for reference. Newer entries live in the <a href="/journal/">Field Journal</a> and <a href="/gym/">Kettlegrok Gym</a>.
</div>

<article class="prose">
{post["body_html"]}
</article>
<p style="margin-top:2.5rem;font-family:var(--font-mono);font-size:0.78rem;"><a href="/archive/">&larr; Back to Archive</a></p>"""
            write_page(
                post["route"].strip("/") + "/index.html",
                render_shell(
                    title=post["title"],
                    description=post["summary"],
                    active_nav="archive",
                    canonical_path=post["route"],
                    body_html=post_body,
                ),
            )
            sitemap_routes.append((post["route"], post["date"]))

    archive_index_body = f"""<header class="gym-header">
  <div class="eyebrow">
    <span class="eyebrow-stamp">2020 &ndash; 2025</span>
    <span>Historical Shelf</span>
  </div>
  <h1 class="page-title">Pre-AI Archive</h1>
  <p class="lead">Older R, Plumber, and Kubernetes posts written when syntax notes still earned their keep, plus the original Kettlegrok v1 snapshot. Every original permalink remains live.</p>
</header>

<section class="archive-list" aria-label="Archived posts">
{"".join(archive_rows_html)}
</section>"""

    archive_page = render_shell(
        title="Pre-AI Archive",
        description="Archived R, Plumber, DevOps posts and Kettlegrok v1 snapshot from 2020–2025.",
        active_nav="archive",
        canonical_path="/archive/",
        body_html=archive_index_body,
    )
    write_page("archive/index.html", archive_page)
    write_page("post/index.html", archive_page)
    sitemap_routes.append(("/archive/", "2025-05-15"))

    # 7. Build About Page (/about/) — preserving Bruno's original about.md verbatim
    about_body = f"""<header class="gym-header">
  <div class="eyebrow">
    <span class="eyebrow-accent">About</span>
    <span>Bruno Tremblay</span>
  </div>
  <h1 class="page-title">About</h1>
</header>

<div class="about-grid">
  <article class="prose">
{about_html}
  </article>
  <aside class="colophon-box">
    <p class="section-label" style="margin-bottom:0.75rem;">Colophon</p>
    <p><strong>Neoxone</strong> is a quiet personal workbench: a kettlebell training ledger kept open between sets, a home for upcoming scanned paper notebook pages, and a small archive of earlier R writing.</p>
    <p>Generated from plain Markdown and a single Python 3 stdlib script&mdash;no client framework, no analytics, no external scripts.</p>
    <div class="colophon-links">
      <a href="https://www.boostao.ca" target="_blank" rel="noopener">boostao.ca</a>
      <a href="https://github.com/meztez" target="_blank" rel="noopener">github.com/meztez</a>
      <a href="/gym/">/gym/</a>
      <a href="/index.xml">RSS</a>
    </div>
  </aside>
</div>"""

    write_page(
        "about/index.html",
        render_shell(
            title="About",
            description="About Bruno Tremblay — casualty actuary, DevOps and solution engineering in data science.",
            active_nav="about",
            canonical_path="/about/",
            body_html=about_body,
        ),
    )
    sitemap_routes.append(("/about/", "2026-12-01"))

    # 8. Build Front Door (/index.html)
    latest = journal_entries[0] if journal_entries else None
    latest_teaser = ""
    if latest:
        thumb_html = (
            f'<a class="journal-thumb" href="{latest["route"]}"><img src="{html.escape(latest["plate"], quote=True)}" alt="{html.escape(latest["plate_label"] or latest["title"], quote=True)}" /></a>'
            if latest["plate"]
            else ""
        )
        latest_teaser = f"""<div class="journal-teaser">
      {thumb_html}
      <div>
        <div class="eyebrow" style="margin-bottom:0.35rem;">
          <span>Folio {html.escape(latest["folio"])}</span>
          <span>&middot;</span>
          <span>{html.escape(latest["date"])}</span>
        </div>
        <h3 class="journal-teaser-title"><a href="{latest["route"]}">{html.escape(latest["title"])}</a></h3>
        <p>{html.escape(latest["summary"])}</p>
      </div>
    </div>"""

    ledger_items_html = "\n".join(
        f"""      <li class="ledger-item">
        <span class="ledger-date">{html.escape(p["date"][:7])}</span>
        <a class="ledger-title" href="{p["route"]}">{html.escape(p["title"])}</a>
        <span class="ledger-tag">{html.escape(p["category"])}</span>
      </li>"""
        for p in archive_posts
    )

    home_body = f"""<section class="hero">
  <div class="hero-grid">
    <div>
      <div class="eyebrow">
        <span class="eyebrow-stamp">Personal Workbench</span>
        <span>neoxone.com &middot; Post-AI Edition</span>
      </div>
      <h1 class="display-title">Notes from the analog side of the desk.</h1>
      <p class="lead">Most how-to code posts expired overnight. What stays worth keeping here is smaller and more physical: a kettlebell routine that actually gets used, scanned pages from a paper notebook, and a quiet shelf for the older R essays.</p>
    </div>
    <dl class="hero-aside">
      <dt>Author</dt>
      <dd>Bruno Tremblay</dd>
      <dt>Active Routine</dt>
      <dd><a href="/gym/">Kettlegrok v5</a> (6 days &middot; 35 min)</dd>
      <dt>Next Format</dt>
      <dd>Scanned paper journal plates</dd>
      <dt>Consulting</dt>
      <dd><a href="https://www.boostao.ca" target="_blank" rel="noopener">boostao.ca</a></dd>
    </dl>
  </div>
</section>

<section class="rooms-grid" aria-label="Primary rooms">
  <article class="room-card room-card--gym">
    <div>
      <div class="eyebrow">
        <span class="eyebrow-accent">Active Ledger &middot; v5</span>
        <span>October 2025</span>
      </div>
      <h2><a href="/gym/">Kettlegrok Gym</a></h2>
      <p class="room-copy">Six-day kettlebell &amp; longevity circuit built for joint health, flexibility, and VO2 max. Every exercise row expands in place for technique cues, paired with a quick interval timer.</p>
      <div class="quick-days" aria-label="Jump directly to Kettlegrok sections">
        <a class="day-pill" href="/gym/#warm-up-routine">Warm-up</a>
        <a class="day-pill" href="/gym/#day-1-upper-body-push-and-core">Day 1 &middot; Push</a>
        <a class="day-pill" href="/gym/#day-2-lower-body-and-cardio">Day 2 &middot; Legs</a>
        <a class="day-pill" href="/gym/#day-3-upper-body-pull-and-core">Day 3 &middot; Pull</a>
        <a class="day-pill" href="/gym/#day-4-full-body">Day 4 &middot; Full</a>
        <a class="day-pill" href="/gym/#day-5-legs-and-shoulders">Day 5 &middot; Shoulders</a>
        <a class="day-pill" href="/gym/#day-6-back-and-chest">Day 6 &middot; Back/Chest</a>
        <a class="day-pill" href="/gym/#additional-notes">Notes</a>
      </div>
    </div>
    <div class="room-footer">
      <a class="cta-link" href="/gym/">Open Kettlegrok Gym &rarr;</a>
      <span style="color:var(--ink-muted);">48 cues &middot; 6 days</span>
    </div>
  </article>

  <article class="room-card room-card--journal">
    <div>
      <div class="eyebrow">
        <span class="eyebrow-stamp">Analog Folio</span>
        <span>Scanned Pages</span>
      </div>
      <h2><a href="/journal/">Field Journal</a></h2>
      <p class="room-copy">Room for photographed notebook pages, workshop sketches, and improvised commentary—paper first, screen second.</p>
      {latest_teaser}
    </div>
    <div class="room-footer">
      <a class="cta-link" href="{latest["route"] if latest else "/journal/"}">{f'Read Folio {html.escape(latest["folio"])} &rarr;' if latest else 'Open Journal &rarr;'}</a>
      <a href="/journal/" style="color:var(--ink-muted);text-decoration:none;">All entries</a>
    </div>
  </article>
</section>

<section class="home-ledger" aria-label="Archive and colophon">
  <div>
    <h2 class="section-label">
      <span>Pre-AI Archive (2020&ndash;2025)</span>
      <a href="/archive/" style="text-decoration:none;color:var(--accent);">Full shelf &rarr;</a>
    </h2>
    <ul class="ledger-list">
{ledger_items_html}
    </ul>
  </div>

  <aside class="colophon-box">
    <h2 class="section-label" style="margin-bottom:0.85rem;">Colophon</h2>
    <p>Built by <strong>Bruno Tremblay</strong>&mdash;casualty actuary, DevOps and data-science solution engineer. Everything here is static HTML, CSS, and a handful of vanilla JS lines.</p>
    <p>Switch between warm <em>Paper</em> and <em>Ink</em> darkroom themes anytime from the top bar.</p>
    <div class="colophon-links">
      <a href="/about/">About</a>
      <a href="https://www.boostao.ca" target="_blank" rel="noopener">Consulting</a>
      <a href="https://github.com/meztez" target="_blank" rel="noopener">GitHub</a>
      <a href="/index.xml">RSS</a>
    </div>
  </aside>
</section>"""

    write_page(
        "index.html",
        render_shell(
            title="Neoxone — Field Journal & Kettlegrok Gym",
            description="Bruno Tremblay's personal field journal, Kettlegrok Gym kettlebell ledger, and pre-AI R archive.",
            active_nav="home",
            canonical_path="/",
            body_html=home_body,
        ),
    )
    sitemap_routes.insert(0, ("/", "2026-12-01"))

    # 9. Custom 404 Page
    not_found_body = """<header class="gym-header">
  <div class="eyebrow">
    <span class="eyebrow-stamp">Folio Missing &middot; 404</span>
  </div>
  <h1 class="page-title">Nothing on this page.</h1>
  <p class="lead">That route does not exist in this notebook. Try one of the rooms below instead.</p>
</header>
<div class="quick-days" style="margin-top:1.75rem;">
  <a class="day-pill" href="/">Home</a>
  <a class="day-pill" href="/gym/">Kettlegrok Gym</a>
  <a class="day-pill" href="/journal/">Field Journal</a>
  <a class="day-pill" href="/archive/">Pre-AI Archive</a>
  <a class="day-pill" href="/about/">About</a>
</div>"""
    write_page(
        "404.html",
        render_shell(
            title="404 — Page Not Found",
            description="Page not found on neoxone.com.",
            active_nav="",
            canonical_path="/404.html",
            body_html=not_found_body,
        ),
    )

    # 10. Generate RSS Feed (/index.xml)
    rss_items: list[dict[str, str]] = []
    for e in journal_entries:
        rss_items.append(
            {
                "title": f'Folio {e["folio"]}: {e["title"]}',
                "link": f'{SITE_URL}{e["route"]}',
                "date": e["date"],
                "desc": e["summary"],
            }
        )
    rss_items.append(
        {
            "title": "Kettlegrok Gym (v5 — Longevity & Joint Health)",
            "link": f"{SITE_URL}/gym/",
            "date": kg_meta.get("date", "2025-10-13"),
            "desc": "Six-day kettlebell and longevity training plan with expandable technique cues.",
        }
    )
    for p in archive_posts:
        rss_items.append(
            {
                "title": p["title"],
                "link": f'{SITE_URL}{p["route"]}',
                "date": p["date"],
                "desc": p["summary"],
            }
        )
    rss_items.sort(key=lambda x: x["date"], reverse=True)

    rss_xml_items = "\n".join(
        f"""    <item>
      <title>{html.escape(it["title"])}</title>
      <link>{html.escape(it["link"])}</link>
      <guid>{html.escape(it["link"])}</guid>
      <pubDate>{fmt_date_rfc822(it["date"])}</pubDate>
      <description>{html.escape(it["desc"])}</description>
    </item>"""
        for it in rss_items
    )
    rss_xml = f"""<?xml version="1.0" encoding="utf-8" standalone="yes"?>
<rss version="2.0" xmlns:atom="http://www.w3.org/2005/Atom">
  <channel>
    <title>neoxone.com</title>
    <link>{SITE_URL}/</link>
    <description>Bruno Tremblay's field journal, Kettlegrok Gym ledger, and pre-AI archive.</description>
    <language>en-us</language>
    <atom:link href="{SITE_URL}/index.xml" rel="self" type="application/rss+xml" />
{rss_xml_items}
  </channel>
</rss>
"""
    write_page("index.xml", rss_xml)

    # 11. Generate Sitemap (/sitemap.xml)
    seen_urls: set[str] = set()
    sm_entries: list[str] = []
    for route, lastmod in sitemap_routes:
        full = f"{SITE_URL}{route}"
        if full in seen_urls:
            continue
        seen_urls.add(full)
        sm_entries.append(
            f"""  <url>
    <loc>{html.escape(full)}</loc>
    <lastmod>{html.escape(lastmod[:10])}</lastmod>
  </url>"""
        )
    sitemap_xml = (
        '<?xml version="1.0" encoding="utf-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        + "\n".join(sm_entries)
        + "\n</urlset>\n"
    )
    write_page("sitemap.xml", sitemap_xml)

    print(f"Built Neoxone -> {DIST} ({len(seen_urls)} sitemap routes)")


if __name__ == "__main__":
    build()
