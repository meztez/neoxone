#!/usr/bin/env python3
"""Neoxone static site generator & Egregore graph compiler (Python 3.12+ stdlib only -> dist/)."""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import html
import json
import math
import re
import shutil
import subprocess
import sys
import tomllib
from dataclasses import dataclass, field
from html.parser import HTMLParser
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parent
CONTENT = ROOT / "content"
ASSETS = ROOT / "assets"
STATIC = ROOT / "static"
DIST = ROOT / "dist"
SITE_URL = "https://neoxone.com"

VALID_MEDIA_TYPES = ("book", "essay", "video", "podcast", "paper", "talk", "wiki")
VALID_WORK_STATUSES = ("live", "archived")
VALID_CLIP_LANGS = ("fr", "en")

SACRED_DIST_FILES = (
    "gym/index.html",
    "gym/kettlegrok.html",
    "gym/kettlegrok.Rmd",
    "2020/12/12/deploying-r-api-in-production/index.html",
    "2021/01/31/plumber-v1-0-showcase-part-1/index.html",
    "2021/09/28/r-basic-tips-for-production-code/index.html",
    "2025/05/15/kettlegrok-v1/index.html",
    "1/01/01/kettlegrok/index.html",
    "egregore/index.html",
    "egregore/graph.json",
    "egregore/library/index.html",
)

LOGO_SVG = """<svg class="brand-mark" viewBox="0 0 64 64" fill="none" aria-hidden="true">
  <defs>
    <clipPath id="nx-ring">
      <circle cx="32" cy="32" r="24.6"/>
    </clipPath>
  </defs>
  <g clip-path="url(#nx-ring)">
    <rect x="6" y="6" width="52" height="39" fill="var(--logo-sky, #9ec5e3)" fill-opacity="0.3"/>
    <rect x="11.2" y="29" width="5.2" height="19" rx="2.6" fill="var(--logo-gold, #c88d19)"/>
    <rect x="18.2" y="19.5" width="5.4" height="29" rx="2.7" fill="var(--logo-gold, #c88d19)"/>
    <rect x="25.3" y="26.5" width="5.2" height="22" rx="2.6" fill="currentColor"/>
    <rect x="32.3" y="19" width="5.4" height="28" rx="2.7" fill="var(--stamp)"/>
    <rect x="39.4" y="15.5" width="5.4" height="31" rx="2.7" fill="currentColor"/>
    <rect x="46.5" y="27.5" width="5.2" height="19" rx="2.6" fill="var(--logo-gold, #c88d19)"/>
    <path d="M5 42 C15 47.5 24 44.5 33 39.5 C42 34.5 51 35.5 59 40.5 L59 60 L5 60 Z" fill="var(--accent)"/>
    <path d="M9 48 C19 51.5 28 49 37 44.8 C45 41.2 51 41.8 57 44.8" stroke="var(--bg)" stroke-width="2.4" stroke-opacity="0.65" stroke-linecap="round"/>
  </g>
  <circle cx="32" cy="32" r="28.3" stroke="currentColor" stroke-width="3.6"/>
</svg>"""

THEME_INIT_SCRIPT = """<script>
(function(){try{var k='neoxone-theme',s=localStorage.getItem(k);
var d=(s==='dark'||s==='light')?s:(window.matchMedia&&window.matchMedia('(prefers-color-scheme: dark)').matches?'dark':'light');
document.documentElement.setAttribute('data-theme',d);}catch(e){}})();
</script>"""

def asset_url(rel_path: str) -> str:
    """Return a cache-busted /assets/<rel_path>?v=<sha256[:8]> URL for an asset file."""
    clean = rel_path.lstrip("/")
    fp = ASSETS / clean
    if fp.is_file():
        digest = hashlib.sha256(fp.read_bytes()).hexdigest()[:8]
        return f"/assets/{clean}?v={digest}"
    return f"/assets/{clean}"


EGREGORE_HEAD_CSS = f'  <link rel="stylesheet" href="{asset_url("css/egregore.css")}" />'
EGREGORE_SCRIPT_JS = f'  <script src="{asset_url("js/egregore.js")}" defer></script>'
GYM_TRACKER_HEAD_CSS = f'  <link rel="stylesheet" href="{asset_url("css/gym-tracker.css")}" />'
GYM_TRACKER_SCRIPT_JS = f'  <script src="{asset_url("js/gym-tracker.js")}" defer></script>'

LIGHTBOX_MARKUP = """<div id="plate-lightbox" class="lightbox" role="dialog" aria-modal="true" aria-hidden="true" aria-label="Scanned notebook viewer">
  <div class="lightbox-inner">
    <button class="lightbox-close" type="button">Close [Esc]</button>
    <div class="lightbox-stage"></div>
    <div class="lightbox-meta" hidden></div>
  </div>
</div>"""

TIMER_SPLASH_MARKUP = """<aside id="gym-timer-splash" class="timer-splash" aria-label="Rest timer countdown" hidden>
  <div class="timer-splash-head">
    <span class="timer-splash-status" data-splash-status></span>
    <button class="timer-splash-dismiss" type="button" data-splash-dismiss aria-label="Dismiss completed timer" title="Dismiss (Esc)" hidden>&times;</button>
  </div>
  <div class="timer-splash-value" data-splash-display>0:45</div>
  <div class="timer-splash-track" aria-hidden="true">
    <div class="timer-splash-bar" data-splash-bar></div>
  </div>
</aside>"""


def slugify(text: str) -> str:
    s = text.lower().strip()
    s = re.sub(r"[^a-z0-9\s-]", "", s)
    s = re.sub(r"[\s]+", "-", s)
    s = re.sub(r"-+", "-", s)
    return s.strip("-")


def titleize_slug(slug: str) -> str:
    return " ".join(part.capitalize() for part in slug.replace("_", "-").split("-") if part)


def parse_list(val: str) -> list[str]:
    if not val:
        return []
    cleaned = val.strip()
    if cleaned.startswith("[") and cleaned.endswith("]"):
        cleaned = cleaned[1:-1]
    items: list[str] = []
    for raw in cleaned.split(","):
        item = raw.strip().strip('"').strip("'").strip()
        if item:
            items.append(item)
    return items


def dedupe_preserve(items: list[str]) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for item in items:
        if item and item not in seen:
            seen.add(item)
            out.append(item)
    return out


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
            v = v.strip()
            if not (v.startswith("[") and v.endswith("]")):
                v = v.strip('"').strip("'")
            meta[k] = v
            current_key = k
    return meta, body.lstrip("\n")


def parse_partial_date(date_str: str) -> tuple[int, int, int] | None:
    s = (date_str or "").strip()
    if not s:
        return None
    m = re.match(r"^(\d{4})(?:-(\d{1,2})(?:-(\d{1,2}))?)?", s)
    if not m:
        return None
    year = int(m.group(1))
    month = int(m.group(2)) if m.group(2) else 1
    day = int(m.group(3)) if m.group(3) else 1
    month = max(1, min(12, month))
    day = max(1, min(28 if month == 2 else 30 if month in (4, 6, 9, 11) else 31, day))
    return (year, month, day)


def normalize_date_sort_key(date_str: str) -> str:
    parsed = parse_partial_date(date_str)
    if not parsed:
        return "0000-01-01"
    return f"{parsed[0]:04d}-{parsed[1]:02d}-{parsed[2]:02d}"


def date_to_decimal_year(date_str: str, fallback: float = 2026.0) -> float:
    s = (date_str or "").strip()
    m_full = re.match(r"^(\d{4})-(\d{1,2})-(\d{1,2})", s)
    if m_full:
        try:
            d = dt.date(int(m_full.group(1)), int(m_full.group(2)), int(m_full.group(3)))
            doy = d.timetuple().tm_yday
            return round(d.year + (doy - 1) / 365.25, 2)
        except ValueError:
            pass
    m_ym = re.match(r"^(\d{4})-(\d{1,2})$", s)
    if m_ym:
        y, mo = int(m_ym.group(1)), max(1, min(12, int(m_ym.group(2))))
        return round(y + (mo - 0.5) / 12.0, 2)
    m_y = re.match(r"^(\d{4})$", s)
    if m_y:
        return float(int(m_y.group(1))) + 0.5
    return fallback


def fmt_date_human(iso_date: str) -> str:
    s = (iso_date or "").strip()
    try:
        if len(s) >= 10:
            d = dt.date.fromisoformat(s[:10])
            return d.strftime("%B %-d, %Y")
        if re.match(r"^\d{4}-\d{2}$", s):
            d = dt.date.fromisoformat(s + "-01")
            return d.strftime("%B %Y")
        return s
    except ValueError:
        return s


def fmt_month_year(iso_date: str) -> str:
    s = (iso_date or "").strip()
    if re.match(r"^\d{4}$", s):
        return s
    parsed = parse_partial_date(s)
    if not parsed:
        return s
    d = dt.date(parsed[0], parsed[1], parsed[2])
    return d.strftime("%b %Y")


def fmt_date_rfc822(iso_date: str) -> str:
    try:
        d = dt.datetime.fromisoformat(iso_date[:10])
        return d.strftime("%a, %d %b %Y 00:00:00 +0000")
    except ValueError:
        return "Mon, 01 Dec 2026 00:00:00 +0000"


def format_source_span(start_date: str, end_date: str) -> str:
    if not start_date:
        return ""
    a = fmt_month_year(start_date)
    b = fmt_month_year(end_date or start_date)
    if not b or a == b:
        return a
    return f"{a} – {b}"


def clip_zoom_attrs(clip: dict[str, Any]) -> str:
    attrs = [
        "data-clip-zoom",
        f'data-clip-id="{html.escape(clip["id"], quote=True)}"',
        f'data-clip-src="{html.escape(clip["image"], quote=True)}"',
        f'data-clip-date="{html.escape(clip["source_date"], quote=True)}"',
        f'data-clip-date-label="{html.escape(fmt_month_year(clip["source_date"]), quote=True)}"',
        f'data-clip-lang="{html.escape(clip["lang"].upper(), quote=True)}"',
        f'data-clip-transcription="{html.escape(clip["transcription"], quote=True)}"',
        f'data-clip-translation="{html.escape(clip["translation"], quote=True)}"',
        f'data-clip-note="{html.escape(clip["note"], quote=True)}"',
    ]
    return " ".join(attrs)


def render_mobile_clip_inline(clips: list[dict[str, Any]], ctx: MarkdownContext | None = None) -> str:
    valid: list[dict[str, Any]] = []
    seen_local: set[str] = set()
    for c in clips:
        cid = c.get("id", "")
        if not c.get("image") or not cid or cid in seen_local:
            continue
        if ctx is not None and (cid in ctx.emitted_mobile_clips or cid in ctx.ink_block_clips):
            continue
        seen_local.add(cid)
        if ctx is not None:
            ctx.emitted_mobile_clips.add(cid)
        valid.append(c)
    if not valid:
        return ""
    cards: list[str] = []
    for c in valid:
        date_lbl = fmt_month_year(c["source_date"])
        lang_lbl = c["lang"].upper()
        alt = c["transcription"] or f'Notebook clipping {c["id"]}'
        gloss = (
            f'<span class="clip-gloss">{html.escape(c["translation"])}</span>'
            if c.get("translation")
            else ""
        )
        cards.append(
            f"""  <figure class="clip-inline-card" data-clip-id="{html.escape(c['id'], quote=True)}">
    <button type="button" class="clip-strip-trigger" {clip_zoom_attrs(c)} aria-label="Inspect full-resolution clipping ({html.escape(date_lbl, quote=True)})">
      <img src="{html.escape(c['image'], quote=True)}" alt="{html.escape(alt, quote=True)}" loading="lazy" />
    </button>
    <figcaption class="clip-strip-meta">
      <span class="clip-stamp-row">
        <span class="clip-date-stamp">{html.escape(date_lbl)}</span>
        <span class="clip-lang-pill">{html.escape(lang_lbl)}</span>
      </span>
      {gloss}
    </figcaption>
  </figure>"""
        )
    return '<div class="mobile-clip-inline" aria-label="Inline notebook clippings">\n' + "\n".join(cards) + "\n</div>"


@dataclass
class MarkdownContext:
    source_label: str = ""
    clips: dict[str, dict[str, Any]] = field(default_factory=dict)
    library: dict[str, dict[str, Any]] = field(default_factory=dict)
    wikilink_map: dict[str, tuple[str, str, str]] = field(default_factory=dict)
    wikilink_targets: list[str] = field(default_factory=list)
    referenced_clips: list[str] = field(default_factory=list)
    emitted_mobile_clips: set[str] = field(default_factory=set)
    ink_block_clips: set[str] = field(default_factory=set)
    ink_cutout_count: int = 0
    cited_readings: list[str] = field(default_factory=list)
    citation_numbers: dict[str, int] = field(default_factory=dict)
    citation_occ: dict[str, int] = field(default_factory=dict)
    unresolved_wikilinks: list[tuple[str, str]] = field(default_factory=list)
    unresolved_clips: list[tuple[str, str]] = field(default_factory=list)
    unresolved_readings: list[tuple[str, str]] = field(default_factory=list)
    enable_egregore_primitives: bool = True

    def register_clip(self, clip_id: str) -> dict[str, Any] | None:
        clip = self.clips.get(clip_id)
        if clip is None:
            self.unresolved_clips.append((self.source_label, clip_id))
            return None
        if clip_id not in self.referenced_clips:
            self.referenced_clips.append(clip_id)
        return clip

    def register_citation(self, work_id: str) -> tuple[int, int, dict[str, Any]] | None:
        work = self.library.get(work_id)
        if work is None:
            self.unresolved_readings.append((self.source_label, work_id))
            return None
        if work_id not in self.citation_numbers:
            self.cited_readings.append(work_id)
            self.citation_numbers[work_id] = len(self.cited_readings)
        occ = self.citation_occ.get(work_id, 0) + 1
        self.citation_occ[work_id] = occ
        return self.citation_numbers[work_id], occ, work

    def resolve_wikilink(self, raw_target: str) -> tuple[str, str, str] | None:
        key = raw_target.strip().lower()
        if key in self.wikilink_map:
            return self.wikilink_map[key]
        slug_key = slugify(key)
        if slug_key in self.wikilink_map:
            return self.wikilink_map[slug_key]
        return None


def extract_clip_tokens(text: str, ctx: MarkdownContext | None) -> tuple[str, list[str]]:
    """Strip {clip:<id>} tokens outside backtick code spans and return (cleaned_text, clip_ids)."""
    if ctx is None or not ctx.enable_egregore_primitives or "{clip:" not in text:
        return text, []

    code_tokens: list[str] = []

    def stash_code(m: re.Match[str]) -> str:
        code_tokens.append(m.group(0))
        return f"\x00CSPAN{len(code_tokens) - 1}\x00"

    masked = re.sub(r"`[^`]+`", stash_code, text)
    found_ids: list[str] = []

    def handle_clip(m: re.Match[str]) -> str:
        cid = m.group(1).strip()
        ctx.register_clip(cid)
        if cid not in found_ids:
            found_ids.append(cid)
        return ""

    masked = re.sub(r"\{clip:([A-Za-z0-9._-]+)\}", handle_clip, masked)
    masked = re.sub(r"[ \t]{2,}", " ", masked)
    masked = re.sub(r"\s+([.,;:!?])", r"\1", masked).strip()

    for idx, tok in enumerate(code_tokens):
        masked = masked.replace(f"\x00CSPAN{idx}\x00", tok)
    return masked, found_ids


def inline_md(text: str, ctx: MarkdownContext | None = None) -> str:
    """Safe inline Markdown formatter supporting code, wikilinks, citations, images, links, bold, italic."""
    tokens: list[str] = []

    def stash(rendered: str) -> str:
        tokens.append(rendered)
        return f"\x00TOK{len(tokens) - 1}\x00"

    # 1. Stash inline code first so [[, @, _, *, {clip:} inside code stay literal
    text = re.sub(
        r"`([^`]+)`",
        lambda m: stash(f"<code>{html.escape(m.group(1))}</code>"),
        text,
    )

    if ctx is not None and ctx.enable_egregore_primitives:
        # 2. Wikilinks [[slug]] or [[slug|Label]]
        def render_wikilink(m: re.Match[str]) -> str:
            raw_target = m.group(1).strip()
            custom_label = m.group(2).strip() if m.group(2) else ""
            resolved = ctx.resolve_wikilink(raw_target)
            if resolved is None:
                ctx.unresolved_wikilinks.append((ctx.source_label, raw_target))
                label = custom_label or raw_target
                return stash(f'<span class="wikilink is-unresolved">{html.escape(label)}</span>')
            route, default_label, node_id = resolved
            if node_id not in ctx.wikilink_targets:
                ctx.wikilink_targets.append(node_id)
            label = custom_label or default_label
            return stash(
                f'<a class="wikilink" href="{html.escape(route, quote=True)}" data-target-id="{html.escape(node_id, quote=True)}">{html.escape(label)}</a>'
            )

        text = re.sub(r"\[\[([^\[\]|\n]+?)(?:\|([^\[\]\n]+?))?\]\]", render_wikilink, text)

        # 3. Citations [@work-id] or [@id1; @id2]
        def render_citation(m: re.Match[str]) -> str:
            raw_ids = [part.strip().lstrip("@") for part in re.split(r"[,;]", m.group(1)) if part.strip()]
            parts: list[str] = []
            for wid in raw_ids:
                reg = ctx.register_citation(wid)
                if reg is None:
                    parts.append(f'<sup class="cite-ref is-unresolved">[@{html.escape(wid)}]</sup>')
                else:
                    num, occ, work = reg
                    year_part = f", {work['year']}" if work.get("year") else ""
                    tip = f"{work['title']} ({work['creator']}{year_part})" if work.get("creator") else work["title"]
                    parts.append(
                        f'<sup class="cite-ref"><a href="#reading-{html.escape(wid, quote=True)}" id="cite-{html.escape(wid, quote=True)}-{occ}" title="{html.escape(tip, quote=True)}">[{num}]</a></sup>'
                    )
            return stash("".join(parts))

        text = re.sub(r"\[@([A-Za-z0-9._-]+(?:\s*[,;]\s*@?[A-Za-z0-9._-]+)*)\]", render_citation, text)

    # 4. Images ![alt](src)
    text = re.sub(
        r"!\[([^\]]*)\]\(([^)]+)\)",
        lambda m: stash(
            f'<img src="{html.escape(m.group(2), quote=True)}" alt="{html.escape(m.group(1), quote=True)}" loading="lazy" />'
        ),
        text,
    )

    # 5. Markdown links [label](url)
    def render_link(m: re.Match[str]) -> str:
        label = html.escape(m.group(1), quote=False)
        url = m.group(2).strip()
        label = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", label)
        label = re.sub(r"\*([^*]+)\*", r"<em>\1</em>", label)
        ext = ' target="_blank" rel="noopener"' if url.startswith("http") else ""
        return stash(f'<a href="{html.escape(url, quote=True)}"{ext}>{label}</a>')

    text = re.sub(r"\[([^\]]+)\]\(([^)]+)\)", render_link, text)

    # 6. Escape remaining raw HTML characters
    text = html.escape(text, quote=False)

    # 7. Bold, italic
    text = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", text)
    text = re.sub(r"(?<!\*)\*([^*]+)\*(?!\*)", r"<em>\1</em>", text)
    text = re.sub(r"(?<!\w)_([^_]+)_(?!\w)", r"<em>\1</em>", text)

    # Restore tokens in reverse order (supports nested safety)
    for idx in range(len(tokens) - 1, -1, -1):
        text = text.replace(f"\x00TOK{idx}\x00", tokens[idx])
    return text


def render_ink_blockquote(clip_id: str, quote_lines: list[str], ctx: MarkdownContext | None) -> str:
    clip = ctx.register_clip(clip_id) if ctx else None
    if clip is None:
        fallback = " ".join(quote_lines) or f"[Missing clipping: {clip_id}]"
        return (
            f'<blockquote class="ink-quote is-unresolved" data-clips="{html.escape(clip_id, quote=True)}">'
            f'<p class="ink-quote-text">{inline_md(fallback, ctx=ctx)}</p></blockquote>'
        )

    date_label = fmt_month_year(clip["source_date"])
    lang_label = clip["lang"].upper()
    quote_html = (
        inline_md(" ".join(quote_lines), ctx=ctx)
        if quote_lines
        else html.escape(clip["transcription"])
    )
    has_cutout = bool(clip.get("image"))
    if has_cutout and ctx is not None:
        ctx.ink_cutout_count += 1
    zoom_btn = (
        f'<button type="button" class="ink-stamp-btn" {clip_zoom_attrs(clip)}>Inspect cutout</button>'
        if has_cutout
        else ""
    )
    view_switch = (
        '    <div class="ink-view-switch" role="group" aria-label="Switch between handwritten cutout and typed text">\n'
        '      <button type="button" class="ink-view-btn is-active" data-ink-mode="ink" aria-pressed="true">Ink</button>\n'
        '      <button type="button" class="ink-view-btn" data-ink-mode="text" aria-pressed="false">Text</button>\n'
        '    </div>\n'
        if has_cutout
        else ""
    )
    alt = clip["transcription"] or f'Notebook clipping {clip["id"]}'
    cutout_html = (
        f'  <div class="ink-quote-cutout">\n'
        f'    <button type="button" class="clip-strip-trigger" {clip_zoom_attrs(clip)} aria-label="Inspect full-resolution clipping ({html.escape(date_label, quote=True)})">\n'
        f'      <img src="{html.escape(clip["image"], quote=True)}" alt="{html.escape(alt, quote=True)}" loading="lazy" />\n'
        f'    </button>\n'
        f'  </div>\n'
        if has_cutout
        else ""
    )
    gloss_html = (
        f'\n  <p class="ink-quote-gloss"><span class="ink-gloss-tag">EN</span> {html.escape(clip["translation"])}</p>'
        if clip.get("translation")
        else ""
    )
    extra_cls = " has-mobile-cutout" if has_cutout else ""
    extra_attr = ' data-ink-view="ink"' if has_cutout else ""
    return (
        f'<blockquote class="ink-quote collage-anchor{extra_cls}" data-clips="{html.escape(clip_id, quote=True)}" data-clip-id="{html.escape(clip_id, quote=True)}"{extra_attr}>\n'
        f'  <div class="ink-quote-stamp">\n'
        f'    <span class="ink-badge">Human Ink</span>\n'
        f'    <span class="ink-date" title="{html.escape(clip["source_date"], quote=True)}">{html.escape(date_label)}</span>\n'
        f'    <span class="clip-lang-pill">{html.escape(lang_label)}</span>\n'
        f'    {zoom_btn}\n'
        f'{view_switch}'
        f'  </div>\n'
        f'{cutout_html}'
        f'  <p class="ink-quote-text">{quote_html}</p>{gloss_html}\n'
        f"</blockquote>"
    )


def render_markdown(md: str, ctx: MarkdownContext | None = None) -> str:
    """Stdlib Markdown renderer with Egregore Folio primitives."""
    lines = md.replace("\r\n", "\n").splitlines()
    if ctx is not None and ctx.enable_egregore_primitives:
        in_fence = False
        in_bq = False
        for raw_line in lines:
            s = raw_line.strip()
            if s.startswith("```"):
                in_fence = not in_fence
                in_bq = False
                continue
            if in_fence:
                continue
            if s.startswith(">"):
                if not in_bq:
                    q_body = s[1:].lstrip()
                    im = re.match(r"^\[!ink\s+([A-Za-z0-9._-]+)\]\s*$", q_body)
                    if im:
                        cid = im.group(1).strip()
                        c = ctx.clips.get(cid)
                        if c and c.get("image"):
                            ctx.ink_block_clips.add(cid)
                in_bq = True
            else:
                in_bq = False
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
            i += 1
            cls = f' class="language-{html.escape(lang, quote=True)}"' if lang else ""
            out.append(f"<pre><code{cls}>{html.escape(chr(10).join(code_lines))}</code></pre>")
            continue

        # Horizontal rule
        if stripped in ("---", "***", "___"):
            out.append("<hr />")
            i += 1
            continue

        # Standalone {clip:...} line(s)
        if ctx is not None and ctx.enable_egregore_primitives and re.match(r"^(?:\{clip:[A-Za-z0-9._-]+\}\s*)+$", stripped):
            _, cids = extract_clip_tokens(stripped, ctx)
            resolved = [ctx.clips[c] for c in cids if c in ctx.clips]
            out.append(
                f'<div class="clip-beat collage-anchor" data-clips="{html.escape(",".join(cids), quote=True)}" aria-hidden="true"></div>'
            )
            mobile_html = render_mobile_clip_inline(resolved, ctx=ctx)
            if mobile_html:
                out.append(mobile_html)
            i += 1
            continue

        # Headings
        hm = re.match(r"^(#{1,4})\s+(.*)$", stripped)
        if hm:
            lvl = len(hm.group(1))
            txt = hm.group(2).strip()
            cleaned_txt, cids = extract_clip_tokens(txt, ctx)
            attrs = f' id="{slugify(cleaned_txt)}"'
            if cids:
                attrs += f' class="collage-anchor" data-clips="{html.escape(",".join(cids), quote=True)}"'
            out.append(f"<h{lvl}{attrs}>{inline_md(cleaned_txt, ctx=ctx)}</h{lvl}>")
            if cids and ctx is not None:
                mobile_html = render_mobile_clip_inline([ctx.clips[c] for c in cids if c in ctx.clips], ctx=ctx)
                if mobile_html:
                    out.append(mobile_html)
            i += 1
            continue

        # Blockquote (including > [!ink <id>] human-ink provenance blocks)
        if stripped.startswith(">"):
            bq_lines: list[str] = []
            while i < n and lines[i].strip().startswith(">"):
                raw_q = lines[i].strip()
                raw_q = raw_q[1:].lstrip() if raw_q.startswith(">") else raw_q
                bq_lines.append(raw_q)
                i += 1
            ink_m = (
                re.match(r"^\[!ink\s+([A-Za-z0-9._-]+)\]\s*$", bq_lines[0])
                if bq_lines and ctx is not None and ctx.enable_egregore_primitives
                else None
            )
            if ink_m:
                clip_id = ink_m.group(1).strip()
                quote_body = [ql for ql in bq_lines[1:] if ql]
                out.append(render_ink_blockquote(clip_id, quote_body, ctx))
            else:
                cleaned_q, cids = extract_clip_tokens(" ".join(bq_lines), ctx)
                q_attrs = (
                    f' class="collage-anchor" data-clips="{html.escape(",".join(cids), quote=True)}"'
                    if cids
                    else ""
                )
                out.append(f"<blockquote{q_attrs}><p>{inline_md(cleaned_q, ctx=ctx)}</p></blockquote>")
                if cids and ctx is not None:
                    mobile_html = render_mobile_clip_inline([ctx.clips[c] for c in cids if c in ctx.clips], ctx=ctx)
                    if mobile_html:
                        out.append(mobile_html)
            continue

        # Unordered list
        if re.match(r"^[-*]\s+", stripped):
            list_items_html: list[str] = []
            list_clips: list[str] = []
            while i < n and re.match(r"^\s*[-*]\s+", lines[i]):
                item_raw = re.sub(r"^\s*[-*]\s+", "", lines[i]).strip()
                cleaned_item, cids = extract_clip_tokens(item_raw, ctx)
                for cid in cids:
                    if cid not in list_clips:
                        list_clips.append(cid)
                li_attrs = (
                    f' class="collage-anchor" data-clips="{html.escape(",".join(cids), quote=True)}"'
                    if cids
                    else ""
                )
                list_items_html.append(f"  <li{li_attrs}>{inline_md(cleaned_item, ctx=ctx)}</li>")
                i += 1
            out.append("<ul>\n" + "\n".join(list_items_html) + "\n</ul>")
            if list_clips and ctx is not None:
                mobile_html = render_mobile_clip_inline([ctx.clips[c] for c in list_clips if c in ctx.clips], ctx=ctx)
                if mobile_html:
                    out.append(mobile_html)
            continue

        # Ordered list
        if re.match(r"^\d+\.\s+", stripped):
            list_items_html = []
            list_clips = []
            while i < n and re.match(r"^\s*\d+\.\s+", lines[i]):
                item_raw = re.sub(r"^\s*\d+\.\s+", "", lines[i]).strip()
                cleaned_item, cids = extract_clip_tokens(item_raw, ctx)
                for cid in cids:
                    if cid not in list_clips:
                        list_clips.append(cid)
                li_attrs = (
                    f' class="collage-anchor" data-clips="{html.escape(",".join(cids), quote=True)}"'
                    if cids
                    else ""
                )
                list_items_html.append(f"  <li{li_attrs}>{inline_md(cleaned_item, ctx=ctx)}</li>")
                i += 1
            out.append("<ol>\n" + "\n".join(list_items_html) + "\n</ol>")
            if list_clips and ctx is not None:
                mobile_html = render_mobile_clip_inline([ctx.clips[c] for c in list_clips if c in ctx.clips], ctx=ctx)
                if mobile_html:
                    out.append(mobile_html)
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
                or (ctx is not None and ctx.enable_egregore_primitives and re.match(r"^(?:\{clip:[A-Za-z0-9._-]+\}\s*)+$", cur))
            ):
                break
            para.append(cur)
            i += 1

        joined = " ".join(para)
        cleaned_p, cids = extract_clip_tokens(joined, ctx)
        p_attrs = (
            f' class="collage-anchor" data-clips="{html.escape(",".join(cids), quote=True)}"'
            if cids
            else ""
        )
        out.append(f"<p{p_attrs}>{inline_md(cleaned_p, ctx=ctx)}</p>")
        if cids and ctx is not None:
            mobile_html = render_mobile_clip_inline([ctx.clips[c] for c in cids if c in ctx.clips], ctx=ctx)
            if mobile_html:
                out.append(mobile_html)

    return "\n\n".join(out)


def render_kettlegrok_rmd(rmd_text: str) -> tuple[dict[str, str], str]:
    """Render content/gym/kettlegrok.Rmd verbatim with exact section anchors & tables."""
    meta, body = parse_frontmatter(rmd_text)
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

        if re.match(r"^\s{2,}-\s+", line):
            item_text = re.sub(r"^\s+-\s+", "", line)
            if not in_sub_ul:
                out.append("<ul>")
                in_sub_ul = True
            out.append(f"<li>{inline_md(item_text)}</li>")
            i += 1
            continue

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


def render_shell(
    *,
    title: str,
    description: str,
    active_nav: str,
    canonical_path: str,
    body_html: str,
    extra_head: str = "",
    extra_after_main: str = "",
    extra_scripts: str = "",
) -> str:
    full_title = title if "neoxone" in title.lower() else f"{title} — Neoxone"
    canonical = f"{SITE_URL}{canonical_path}"

    nav_items = [
        ("egregore", "Egregore", "/egregore/"),
        ("journal", "Journal", "/journal/"),
        ("gym", "Gym", "/gym/"),
        ("archive", "Archive", "/archive/"),
        ("about", "About", "/about/"),
    ]
    nav_html = "\n".join(
        f'          <li><a href="{href}"{" aria-current=\"page\"" if key == active_nav else ""}>{label}</a></li>'
        for key, label, href in nav_items
    )

    head_extra = f"\n{extra_head}" if extra_head else ""
    scripts_extra = f"\n{extra_scripts}" if extra_scripts else ""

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
  <meta property="og:image" content="{SITE_URL}/images/autumn-window-og.jpg" />
  <meta property="og:image:width" content="1200" />
  <meta property="og:image:height" content="630" />
  <meta name="twitter:card" content="summary_large_image" />
  <meta name="twitter:image" content="{SITE_URL}/images/autumn-window-og.jpg" />
  <link rel="icon" href="/favicon.svg" type="image/svg+xml" />
  <link rel="alternate icon" href="/favicon.ico" type="image/x-icon" />
  <link rel="alternate" type="application/rss+xml" title="Neoxone RSS" href="/index.xml" />
  {THEME_INIT_SCRIPT}
  <link rel="stylesheet" href="{asset_url("css/style.css")}" />{head_extra}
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
          <span class="brand-sub">Egregore &amp; Field Journal</span>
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
        <li><a href="/egregore/">Egregore</a></li>
        <li><a href="/egregore/library/">Library</a></li>
        <li><a href="/journal/">Field Journal</a></li>
        <li><a href="/gym/">Kettlegrok Gym</a></li>
        <li><a href="/archive/">Archive</a></li>
        <li><a href="https://www.boostao.ca" target="_blank" rel="noopener">Boostao</a></li>
        <li><a href="https://github.com/meztez" target="_blank" rel="noopener">GitHub</a></li>
        <li><a href="/index.xml">RSS</a></li>
      </ul>
    </div>
  </footer>

  <script src="{asset_url("js/site.js")}" defer></script>{scripts_extra}
</body>
</html>
"""


def write_page(rel_path: str, content: str) -> None:
    target = DIST / rel_path.lstrip("/")
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")


# ==========================================================================
# Registries & Content Loaders
# ==========================================================================


def load_clips(errors: list[str]) -> dict[str, dict[str, Any]]:
    path = CONTENT / "clips.toml"
    if not path.exists():
        return {}
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError as exc:
        errors.append(f"Invalid TOML in content/clips.toml: {exc}")
        return {}

    clips_tbl = data.get("clips", {})
    if not isinstance(clips_tbl, dict):
        errors.append("content/clips.toml: [clips] must be a TOML table")
        return {}

    clips: dict[str, dict[str, Any]] = {}
    for cid, entry in clips_tbl.items():
        if not isinstance(entry, dict):
            errors.append(f"content/clips.toml: [clips.{cid}] must be a table")
            continue
        lang = str(entry.get("lang", "en")).strip().lower()
        if lang not in VALID_CLIP_LANGS:
            errors.append(f"content/clips.toml: clip '{cid}' has invalid lang '{lang}' (expected {VALID_CLIP_LANGS})")
        image = str(entry.get("image", "")).strip()
        if not image:
            errors.append(f"content/clips.toml: clip '{cid}' missing 'image'")
        raw_concepts = entry.get("concepts", [])
        if isinstance(raw_concepts, str):
            raw_concepts = parse_list(raw_concepts)
        concepts = dedupe_preserve([slugify(str(c)) for c in raw_concepts if str(c).strip()])
        try:
            tilt = float(entry.get("tilt", 0.0))
        except (TypeError, ValueError):
            tilt = 0.0
            errors.append(f"content/clips.toml: clip '{cid}' has non-numeric tilt")
        clips[cid] = {
            "id": cid,
            "image": image,
            "source_date": str(entry.get("source_date", "")).strip(),
            "lang": lang,
            "transcription": str(entry.get("transcription", "")).strip(),
            "translation": str(entry.get("translation", "")).strip(),
            "concepts": concepts,
            "tilt": max(-2.0, min(2.0, tilt)),
            "note": str(entry.get("note", "")).strip(),
            "folios": [],
        }
    return clips


def load_library(errors: list[str]) -> dict[str, dict[str, Any]]:
    path = CONTENT / "library.toml"
    if not path.exists():
        return {}
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError as exc:
        errors.append(f"Invalid TOML in content/library.toml: {exc}")
        return {}

    works_tbl = data.get("works", {})
    if not isinstance(works_tbl, dict):
        errors.append("content/library.toml: [works] must be a TOML table")
        return {}

    library: dict[str, dict[str, Any]] = {}
    for wid, entry in works_tbl.items():
        if not isinstance(entry, dict):
            errors.append(f"content/library.toml: [works.{wid}] must be a table")
            continue
        media = str(entry.get("media", "essay")).strip().lower()
        if media not in VALID_MEDIA_TYPES:
            errors.append(f"content/library.toml: work '{wid}' has invalid media '{media}'")
        status = str(entry.get("status", "live")).strip().lower()
        if status not in VALID_WORK_STATUSES:
            errors.append(f"content/library.toml: work '{wid}' has invalid status '{status}'")
        raw_concepts = entry.get("concepts", [])
        if isinstance(raw_concepts, str):
            raw_concepts = parse_list(raw_concepts)
        concepts = dedupe_preserve([slugify(str(c)) for c in raw_concepts if str(c).strip()])
        raw_year = entry.get("year")
        year_int: int | None = None
        if raw_year is not None and str(raw_year).strip() != "":
            try:
                year_int = int(raw_year)
            except (TypeError, ValueError):
                errors.append(f"content/library.toml: work '{wid}' has invalid year '{raw_year}'")
        library[wid] = {
            "id": wid,
            "title": str(entry.get("title", wid)).strip(),
            "creator": str(entry.get("creator", "")).strip(),
            "year": year_int,
            "media": media,
            "url": str(entry.get("url", "")).strip(),
            "archive_url": str(entry.get("archive_url", "")).strip(),
            "status": status,
            "isbn_or_doi": str(entry.get("isbn_or_doi", "")).strip(),
            "concepts": concepts,
            "why": str(entry.get("why", "")).strip(),
            "route": f"/egregore/library/#work-{wid}",
            "cited_by": [],
        }
    return library


def load_raw_concept_notes() -> dict[str, dict[str, Any]]:
    notes: dict[str, dict[str, Any]] = {}
    cdir = CONTENT / "concepts"
    if not cdir.exists():
        return notes
    for p in sorted(cdir.glob("*.md")):
        meta, body = parse_frontmatter(p.read_text(encoding="utf-8"))
        slug = slugify(meta.get("slug") or p.stem)
        if not slug:
            continue
        related = dedupe_preserve([slugify(r) for r in parse_list(meta.get("related", "")) if slugify(r)])
        notes[slug] = {
            "slug": slug,
            "title": meta.get("title") or titleize_slug(slug),
            "summary": meta.get("summary", "").strip(),
            "related": [r for r in related if r != slug],
            "body_md": body,
            "source_path": str(p.relative_to(ROOT)),
        }
    return notes


def folio_num(val: Any) -> int:
    m = re.search(r"\d+", str(val or ""))
    return int(m.group(0)) if m else 0


def folio_sort_key(entry: dict[str, Any]) -> tuple[str, int, str]:
    return (normalize_date_sort_key(entry["composed_date"]), folio_num(entry.get("folio")), entry["slug"])


def load_raw_journal_entries() -> list[dict[str, Any]]:
    entries: list[dict[str, Any]] = []
    jdir = CONTENT / "journal"
    if not jdir.exists():
        return entries
    for p in sorted(jdir.glob("*.md")):
        meta, body = parse_frontmatter(p.read_text(encoding="utf-8"))
        slug = meta.get("slug") or p.stem
        composed_date = meta.get("composed_date") or meta.get("date") or "2026-12-01"
        date_val = meta.get("date") or composed_date
        tags = parse_list(meta.get("tags", ""))
        concepts_raw = parse_list(meta.get("concepts", ""))
        # Merge declared concepts with tags (backward compatible with Folio 001 and future Folios)
        concepts = dedupe_preserve([slugify(c) for c in (concepts_raw + tags) if slugify(c)])
        readings_fm = dedupe_preserve(parse_list(meta.get("readings", "")))
        clips_fm = dedupe_preserve(parse_list(meta.get("clips", "")))
        entries.append(
            {
                "folio": meta.get("folio", "000"),
                "title": meta.get("title", p.stem),
                "date": date_val,
                "composed_date": composed_date,
                "slug": slug,
                "route": f"/journal/{slug}/",
                "summary": meta.get("summary", "").strip(),
                "tags": ", ".join(tags),
                "tag_list": tags,
                "concepts": concepts,
                "readings_fm": readings_fm,
                "clips_fm": clips_fm,
                "coauthor_note": meta.get("coauthor_note", "").strip(),
                "plate": meta.get("plate", "").strip(),
                "plate_label": meta.get("plate_label", "").strip(),
                "plate_caption": meta.get("plate_caption", "").strip(),
                "body_md": body,
                "source_path": str(p.relative_to(ROOT)),
            }
        )
    entries.sort(key=folio_sort_key, reverse=True)
    return entries


def load_archive_posts() -> list[dict[str, Any]]:
    posts: list[dict[str, Any]] = []
    adir = CONTENT / "archive"
    for p in sorted(adir.glob("*.html")):
        meta, body = parse_frontmatter(p.read_text(encoding="utf-8"))
        route = meta["route"]
        aslug = slugify(route.strip("/").split("/")[-1])
        posts.append(
            {
                "slug": aslug,
                "title": meta["title"],
                "date": meta["date"],
                "author": meta.get("author", "Bruno Tremblay"),
                "route": route,
                "category": meta.get("category", "Archive"),
                "tags": meta.get("tags", ""),
                "tag_list": parse_list(meta.get("tags", "")),
                "summary": meta.get("summary", ""),
                "body_html": body,
            }
        )
    posts.append(
        {
            "slug": "kettlegrok-v1",
            "title": "kettlegrok (v1 Archive)",
            "date": "2025-05-15",
            "author": "Bruno Tremblay",
            "route": "/2025/05/15/kettlegrok-v1/",
            "category": "Kettlegrok",
            "tags": "grok, AI trainer, kettlebells, workout",
            "tag_list": ["grok", "AI trainer", "kettlebells", "workout"],
            "summary": "Original May 2025 bullet-list edition of the 6-day kettlebell routine, preserved intact before the October 2025 longevity v5 update.",
            "body_html": (CONTENT / "gym" / "kettlegrok-v1.html").read_text(encoding="utf-8"),
        }
    )
    posts.sort(key=lambda p: p["date"], reverse=True)
    return posts


# ==========================================================================
# Deterministic 3D Graph Layout Compiler (pure Python math)
# ==========================================================================


def stable_unit_hash(seed_str: str) -> float:
    digest = hashlib.sha256(seed_str.encode("utf-8")).digest()
    val = int.from_bytes(digest[:8], "big")
    return val / float(1 << 64)


def compute_3d_layouts(
    nodes: list[dict[str, Any]],
    edges: list[dict[str, Any]],
    era_bounds: tuple[int, int],
) -> None:
    """Compute deterministic pos_sphere (Fruchterman-Reingold 3D) and pos_strata (chronological helix)."""
    n = len(nodes)
    if n == 0:
        return

    id_to_idx = {node["id"]: idx for idx, node in enumerate(nodes)}
    ordered_indices = sorted(
        range(n),
        key=lambda idx: (hashlib.sha256(nodes[idx]["id"].encode("utf-8")).hexdigest(), nodes[idx]["id"]),
    )
    rank_of = [0] * n
    for rank, idx in enumerate(ordered_indices):
        rank_of[idx] = rank

    # Separate core Egregore constellation (folio/concept/reading) from archive strata so
    # archive nodes (hidden by default) never compress the active constellation.
    active_indices = [idx for idx in range(n) if nodes[idx]["type"] != "archive"]
    outer_indices = [idx for idx in range(n) if nodes[idx]["type"] == "archive"]
    if not active_indices:
        active_indices = list(range(n))
        outer_indices = []

    golden_angle = math.pi * (3.0 - math.sqrt(5.0))

    # 1. pos_sphere: 3D Fruchterman-Reingold on active constellation
    m = len(active_indices)
    pos_active: list[list[float]] = []
    active_map = {orig_idx: local_idx for local_idx, orig_idx in enumerate(active_indices)}
    active_ordered = sorted(
        range(m),
        key=lambda li: (hashlib.sha256(nodes[active_indices[li]]["id"].encode("utf-8")).hexdigest(), nodes[active_indices[li]]["id"]),
    )
    active_rank = [0] * m
    for r, li in enumerate(active_ordered):
        active_rank[li] = r

    for li in range(m):
        if m == 1:
            pos_active.append([0.0, 0.0, 0.0])
            continue
        r_idx = active_rank[li]
        y = 1.0 - (2.0 * (r_idx + 0.5)) / m
        rad = math.sqrt(max(0.0, 1.0 - y * y))
        theta = golden_angle * r_idx
        t_scale = {"folio": 0.48, "concept": 0.68, "reading": 0.88}.get(nodes[active_indices[li]]["type"], 0.78)
        pos_active.append([math.cos(theta) * rad * t_scale, y * t_scale, math.sin(theta) * rad * t_scale])

    if m > 1:
        k = max(0.58, (6.2 / m) ** (1.0 / 3.0))
        iterations = 150
        adj: list[tuple[int, int, float]] = []
        local_deg = [1] * m
        for e in edges:
            u0 = id_to_idx.get(e["source"])
            v0 = id_to_idx.get(e["target"])
            if u0 in active_map and v0 in active_map and u0 != v0:
                lu, lv = active_map[u0], active_map[v0]
                adj.append((lu, lv, float(e.get("weight", 1.0))))
                local_deg[lu] += 1
                local_deg[lv] += 1

        for step in range(iterations):
            temp = 0.24 * (1.0 - step / iterations) + 0.008
            disp = [[0.0, 0.0, 0.0] for _ in range(m)]

            for i in range(m):
                xi, yi, zi = pos_active[i]
                ti = nodes[active_indices[i]]["type"]
                for j in range(i + 1, m):
                    dx = xi - pos_active[j][0]
                    dy = yi - pos_active[j][1]
                    dz = zi - pos_active[j][2]
                    dist_sq = dx * dx + dy * dy + dz * dz
                    dist = math.sqrt(dist_sq) if dist_sq > 1e-10 else 1e-5
                    # Give folio-folio pairs slightly stronger repulsion so major hubs stay distinct
                    pair_boost = 1.65 if (ti == "folio" and nodes[active_indices[j]]["type"] == "folio") else 1.0
                    force = ((k * k) / dist) * pair_boost
                    fx = (dx / dist) * force
                    fy = (dy / dist) * force
                    fz = (dz / dist) * force
                    disp[i][0] += fx
                    disp[i][1] += fy
                    disp[i][2] += fz
                    disp[j][0] -= fx
                    disp[j][1] -= fy
                    disp[j][2] -= fz

            for u, v, w in adj:
                dx = pos_active[u][0] - pos_active[v][0]
                dy = pos_active[u][1] - pos_active[v][1]
                dz = pos_active[u][2] - pos_active[v][2]
                dist = math.sqrt(dx * dx + dy * dy + dz * dz) or 1e-5
                # Damp attraction by hub degrees so high-degree folios/concepts don't pinch into the origin
                deg_damp = (local_deg[u] * local_deg[v]) ** 0.26
                force = ((dist * dist) / k) * (0.42 + 0.18 * w) / max(1.0, deg_damp)
                fx = (dx / dist) * force
                fy = (dy / dist) * force
                fz = (dz / dist) * force
                disp[u][0] -= fx
                disp[u][1] -= fy
                disp[u][2] -= fz
                disp[v][0] += fx
                disp[v][1] += fy
                disp[v][2] += fz

            for i in range(m):
                gravity = 0.08 if nodes[active_indices[i]]["type"] == "concept" else 0.05
                disp[i][0] -= pos_active[i][0] * gravity
                disp[i][1] -= pos_active[i][1] * gravity
                disp[i][2] -= pos_active[i][2] * gravity

                dlen = math.sqrt(disp[i][0] ** 2 + disp[i][1] ** 2 + disp[i][2] ** 2)
                if dlen > 1e-9:
                    step_len = min(dlen, temp)
                    pos_active[i][0] += (disp[i][0] / dlen) * step_len
                    pos_active[i][1] += (disp[i][1] / dlen) * step_len
                    pos_active[i][2] += (disp[i][2] / dlen) * step_len

        cx = sum(p[0] for p in pos_active) / m
        cy = sum(p[1] for p in pos_active) / m
        cz = sum(p[2] for p in pos_active) / m
        max_r = 0.0
        for p in pos_active:
            p[0] -= cx
            p[1] -= cy
            p[2] -= cz
            r = math.sqrt(p[0] ** 2 + p[1] ** 2 + p[2] ** 2)
            if r > max_r:
                max_r = r
        for li, orig_idx in enumerate(active_indices):
            p = pos_active[li]
            r = math.sqrt(p[0] ** 2 + p[1] ** 2 + p[2] ** 2)
            if max_r > 1e-6 and r > 1e-6:
                # Monotonic radial expansion keeps inner hubs legible (r ~ 0.20..0.86) while preserving topology
                r_norm = r / max_r
                target_r = 0.16 + 0.70 * (r_norm ** 0.78)
                mult = target_r / r
            else:
                mult = 1.0
            nodes[orig_idx]["pos_sphere"] = [
                round(max(-1.0, min(1.0, p[0] * mult)), 4),
                round(max(-1.0, min(1.0, p[1] * mult)), 4),
                round(max(-1.0, min(1.0, p[2] * mult)), 4),
            ]
    else:
        nodes[active_indices[0]]["pos_sphere"] = [0.0, 0.0, 0.0]

    # Place archive nodes cleanly on an outer celestial perimeter (r ~ 0.92..0.96)
    if outer_indices:
        outer_sorted = sorted(outer_indices, key=lambda idx: (nodes[idx]["era_year"], nodes[idx]["id"]))
        oc = len(outer_sorted)
        # Map any edges connecting an archive node to core nodes so it orbits near its linked concept
        outer_neighbors: dict[int, list[int]] = {}
        for e in edges:
            u0 = id_to_idx.get(e["source"])
            v0 = id_to_idx.get(e["target"])
            if u0 in active_map and v0 is not None and nodes[v0]["type"] == "archive":
                outer_neighbors.setdefault(v0, []).append(u0)
            elif v0 in active_map and u0 is not None and nodes[u0]["type"] == "archive":
                outer_neighbors.setdefault(u0, []).append(v0)

        for slot, orig_idx in enumerate(outer_sorted):
            nbrs = outer_neighbors.get(orig_idx, [])
            if nbrs:
                ax = sum(nodes[nb]["pos_sphere"][0] for nb in nbrs) / len(nbrs)
                ay = sum(nodes[nb]["pos_sphere"][1] for nb in nbrs) / len(nbrs)
                az = sum(nodes[nb]["pos_sphere"][2] for nb in nbrs) / len(nbrs)
                alen = math.sqrt(ax * ax + ay * ay + az * az)
                if alen > 1e-4:
                    r_orb = 0.94
                    nodes[orig_idx]["pos_sphere"] = [
                        round(max(-1.0, min(1.0, (ax / alen) * r_orb)), 4),
                        round(max(-1.0, min(1.0, (ay / alen) * r_orb)), 4),
                        round(max(-1.0, min(1.0, (az / alen) * r_orb)), 4),
                    ]
                    continue
            y = -0.52 + (1.04 * slot / max(oc - 1, 1)) if oc > 1 else 0.0
            rad_xz = math.sqrt(max(0.15, 0.94 * 0.94 - y * y))
            angle = golden_angle * (slot + 1) + stable_unit_hash(nodes[orig_idx]["id"]) * 0.6
            nodes[orig_idx]["pos_sphere"] = [
                round(max(-1.0, min(1.0, rad_xz * math.cos(angle))), 4),
                round(max(-1.0, min(1.0, y)), 4),
                round(max(-1.0, min(1.0, rad_xz * math.sin(angle))), 4),
            ]

    # 2. pos_strata: Deterministic chronological 3D helix aligned with era_bounds rings [-0.95, 0.95]
    min_y, max_y = era_bounds
    span_y = max(float(max_y - min_y), 1.0)
    type_radius = {"concept": 0.44, "folio": 0.64, "reading": 0.82, "archive": 0.74}
    type_sector = {"concept": 0.0, "folio": math.pi * 0.5, "reading": math.pi, "archive": math.pi * 1.5}

    buckets: dict[tuple[int, str], list[int]] = {}
    for idx, node in enumerate(nodes):
        yr_bucket = int(math.floor(node["era_year"]))
        buckets.setdefault((yr_bucket, node["type"]), []).append(idx)

    for b_key, member_indices in buckets.items():
        member_indices.sort(key=lambda idx: nodes[idx]["id"])
        count = len(member_indices)
        for slot, idx in enumerate(member_indices):
            node = nodes[idx]
            # Map era_year directly onto egregore.js strata ring formula: y = -0.86 + 1.72 * t
            t = max(0.0, min(1.0, (float(node["era_year"]) - min_y) / span_y))
            y = -0.86 + 1.72 * t
            if count > 1:
                y += ((slot / (count - 1)) - 0.5) * 0.04
            y = max(-0.94, min(0.94, y))

            base_angle = t * 2.25 * 2.0 * math.pi + type_sector.get(node["type"], 0.0)
            slot_angle = (2.0 * math.pi * slot / max(count, 1)) * 0.55
            jitter_angle = (stable_unit_hash(node["id"] + ":ang") - 0.5) * 0.22
            angle = base_angle + slot_angle + jitter_angle

            radius = type_radius.get(node["type"], 0.65) + (stable_unit_hash(node["id"] + ":rad") - 0.5) * 0.08
            radius = max(0.22, min(0.92, radius))
            x = radius * math.cos(angle)
            z = radius * math.sin(angle)
            node["pos_strata"] = [
                round(max(-1.0, min(1.0, x)), 4),
                round(max(-1.0, min(1.0, y)), 4),
                round(max(-1.0, min(1.0, z)), 4),
            ]


# ==========================================================================
# HTML Render Helpers for Egregore / Folios / Concepts / Library
# ==========================================================================


def render_concept_chips(slugs: list[str], concepts_map: dict[str, dict[str, Any]]) -> str:
    chips: list[str] = []
    for cslug in slugs:
        c = concepts_map.get(cslug)
        if not c:
            continue
        chips.append(
            f'<a class="concept-chip" href="{html.escape(c["route"], quote=True)}">{html.escape(c["title"])}</a>'
        )
    return "".join(chips)


def render_reading_item(
    work: dict[str, Any],
    concepts_map: dict[str, dict[str, Any]],
    *,
    item_id: str,
    citation_num: int | None = None,
    show_cited_by: bool = False,
    folios_by_slug: dict[str, dict[str, Any]] | None = None,
) -> str:
    num_badge = f'<span class="reading-num">[{citation_num}]</span>' if citation_num is not None else ""
    year_str = f" ({work['year']})" if work.get("year") else ""
    creator_str = f" &mdash; {html.escape(work['creator'])}" if work.get("creator") else ""
    status_badge = (
        '<span class="reading-status is-archived">Archived</span>'
        if work["status"] == "archived"
        else ""
    )
    archive_link = (
        f' <a class="reading-archive-link" href="{html.escape(work["archive_url"], quote=True)}" target="_blank" rel="noopener">Wayback snapshot</a>'
        if work.get("archive_url")
        else ""
    )
    title_html = (
        f'<a class="reading-title" href="{html.escape(work["url"], quote=True)}" target="_blank" rel="noopener">{html.escape(work["title"])}</a>'
        if work.get("url")
        else f'<span class="reading-title">{html.escape(work["title"])}</span>'
    )
    why_html = f'<p class="reading-why">{html.escape(work["why"])}</p>' if work.get("why") else ""
    concept_html = render_concept_chips(work.get("concepts", []), concepts_map)
    cited_html = ""
    if show_cited_by and work.get("cited_by") and folios_by_slug:
        cited_folios = sorted(
            [folios_by_slug[fslug] for fslug in work["cited_by"] if fslug in folios_by_slug],
            key=folio_sort_key,
            reverse=True,
        )
        links = [
            f'<a href="{html.escape(f["route"], quote=True)}">Folio {html.escape(f["folio"])}</a>'
            for f in cited_folios
        ]
        if links:
            cited_html = f'<span class="reading-cited-in">Referenced in: {", ".join(links)}</span>'

    data_concepts = ",".join(work.get("concepts", []))
    return f"""<article class="reading-card" id="{html.escape(item_id, quote=True)}" data-media="{html.escape(work['media'], quote=True)}" data-concepts="{html.escape(data_concepts, quote=True)}">
  <div class="reading-head">
    {num_badge}
    <span class="media-badge media-badge--{html.escape(work['media'], quote=True)}">{html.escape(work['media'])}</span>
    {status_badge}
    <span class="reading-byline">{title_html}{creator_str}{html.escape(year_str)}</span>
  </div>
  {why_html}
  <div class="reading-foot">
    <div class="concept-row">{concept_html}</div>
    <div class="reading-links">{cited_html}{archive_link}</div>
  </div>
</article>"""


def render_collage_rail(clips: list[dict[str, Any]]) -> str:
    strips: list[str] = []
    for c in clips:
        date_lbl = fmt_month_year(c["source_date"])
        lang_lbl = c["lang"].upper()
        alt = c["transcription"] or f'Notebook clipping {c["id"]}'
        gloss_html = (
            f'<p class="clip-gloss"><span class="ink-gloss-tag">EN</span> {html.escape(c["translation"])}</p>'
            if c.get("translation")
            else ""
        )
        strips.append(
            f"""  <figure class="clip-strip" data-clip-id="{html.escape(c['id'], quote=True)}" style="--clip-tilt:{c['tilt']:.2f}deg;">
    <button type="button" class="clip-strip-trigger" {clip_zoom_attrs(c)} aria-label="Inspect full-resolution clipping from {html.escape(date_lbl, quote=True)}">
      <img src="{html.escape(c['image'], quote=True)}" alt="{html.escape(alt, quote=True)}" loading="lazy" />
    </button>
    <figcaption class="clip-strip-meta">
      <div class="clip-stamp-row">
        <span class="clip-date-stamp" title="{html.escape(c['source_date'], quote=True)}">{html.escape(date_lbl)}</span>
        <span class="clip-lang-pill">{html.escape(lang_lbl)}</span>
      </div>
      {gloss_html}
    </figcaption>
  </figure>"""
        )

    return f"""<aside class="collage-rail" aria-label="Synchronized notebook clippings">
  <div class="collage-rail-head">
    <span class="collage-rail-title">{len(clips)} Notebook Clipping{"s" if len(clips) != 1 else ""}</span>
    <button type="button" class="tool-btn clip-sheet-toggle" data-clip-sheet-toggle aria-pressed="false" title="Toggle raw paper vs darkroom contact-sheet styling">Raw paper</button>
  </div>
  <div class="collage-rail-stack">
{chr(10).join(strips)}
  </div>
</aside>"""


def render_backlinks_and_mini(
    *,
    focus_id: str,
    backlink_nodes: list[dict[str, Any]],
    related_folios: list[dict[str, Any]] | None = None,
) -> str:
    bl_items: list[str] = []
    for n in backlink_nodes:
        badge = n["type"].capitalize()
        span = f' &middot; {html.escape(n["source_span"])}' if n.get("source_span") else ""
        bl_items.append(
            f'      <li class="backlink-item"><a href="{html.escape(n["route"], quote=True)}">{html.escape(n["label"])}</a> <span class="backlink-kind">{html.escape(badge)}{span}</span></li>'
        )
    if related_folios:
        existing_routes = {n["route"] for n in backlink_nodes}
        for f in related_folios:
            if f["route"] not in existing_routes:
                bl_items.append(
                    f'      <li class="backlink-item"><a href="{html.escape(f["route"], quote=True)}">Folio {html.escape(f["folio"])}: {html.escape(f["title"])}</a> <span class="backlink-kind">Shared thread</span></li>'
                )

    if bl_items:
        backlinks_html = f"""    <ul class="backlinks-list">
{chr(10).join(bl_items)}
    </ul>"""
    else:
        backlinks_html = '    <p class="muted-note">No inbound wikilinks yet. Every connected concept and reading is mapped in the neighborhood graph.</p>'

    return f"""<section class="egregore-connections" aria-label="Connections and local Egregore neighborhood">
  <div class="connections-col">
    <h2 class="section-label"><span>Backlinks &amp; Threads</span></h2>
{backlinks_html}
  </div>
  <div class="connections-col">
    <h2 class="section-label">
      <span>Local Neighborhood</span>
      <a href="/egregore/" style="text-decoration:none;color:var(--accent);">Open Egregore &rarr;</a>
    </h2>
    <div class="egregore-mini" data-egregore-mini data-graph-url="/egregore/graph.json" data-focus-id="{html.escape(focus_id, quote=True)}"></div>
  </div>
</section>"""


# ==========================================================================
# Core Site Build
# ==========================================================================


def build() -> dict[str, Any]:
    diagnostics: dict[str, Any] = {
        "errors": [],
        "unresolved_wikilinks": [],
        "unresolved_clips": [],
        "unresolved_readings": [],
        "missing_clip_images": [],
    }

    if DIST.exists():
        shutil.rmtree(DIST)
    DIST.mkdir(parents=True)

    # 1. Copy static files and assets verbatim
    shutil.copytree(STATIC, DIST, dirs_exist_ok=True)
    shutil.copytree(ASSETS, DIST / "assets", dirs_exist_ok=True)

    # Copy raw Kettlegrok Rmd verbatim to /gym/kettlegrok.Rmd
    (DIST / "gym").mkdir(parents=True, exist_ok=True)
    shutil.copy2(CONTENT / "gym" / "kettlegrok.Rmd", DIST / "gym" / "kettlegrok.Rmd")

    # 2. Load registries & raw content
    clips = load_clips(diagnostics["errors"])
    library = load_library(diagnostics["errors"])
    raw_concept_notes = load_raw_concept_notes()
    journal_entries = load_raw_journal_entries()
    archive_posts = load_archive_posts()

    # Validate that every clips.toml image exists under static/
    for cid, c in clips.items():
        img = c.get("image", "")
        if img.startswith("/"):
            disk_path = STATIC / img.lstrip("/")
            if not disk_path.is_file():
                diagnostics["missing_clip_images"].append((cid, img))

    # 3. Auto-spawn Concept registry across Folios, Clips, Works, and content/concepts/*.md
    all_concept_slugs: set[str] = set(raw_concept_notes.keys())
    for note in raw_concept_notes.values():
        all_concept_slugs.update(note["related"])
    for entry in journal_entries:
        all_concept_slugs.update(entry["concepts"])
    for clip in clips.values():
        all_concept_slugs.update(clip["concepts"])
    for work in library.values():
        all_concept_slugs.update(work["concepts"])

    concepts: dict[str, dict[str, Any]] = {}
    for cslug in sorted(all_concept_slugs):
        note = raw_concept_notes.get(cslug)
        concepts[cslug] = {
            "slug": cslug,
            "id": f"concept:{cslug}",
            "title": note["title"] if note else titleize_slug(cslug),
            "route": f"/egregore/concepts/{cslug}/",
            "summary": note["summary"] if note else "",
            "related": list(note["related"]) if note else [],
            "body_md": note["body_md"] if note else "",
            "body_html": "",
            "source_path": note["source_path"] if note else "",
            "has_note": note is not None,
            "folios": [],
            "clips": [],
            "readings": [],
            "co_concepts": set(),
            "wikilink_targets": [],
        }

    # 4. Build wikilink resolution table (Folios, Concepts, Archive)
    wikilink_map: dict[str, tuple[str, str, str]] = {}
    # Archive lowest priority for bare slugs, explicit archive:<slug> always available
    for post in archive_posts:
        target = (post["route"], post["title"], f"archive:{post['slug']}")
        wikilink_map[f"archive:{post['slug']}"] = target
        wikilink_map.setdefault(post["slug"], target)
    # Concepts
    for cslug, concept in concepts.items():
        target = (concept["route"], concept["title"], concept["id"])
        wikilink_map[f"concept:{cslug}"] = target
        wikilink_map[cslug] = target
    # Folios (highest priority for bare folio slugs)
    short_folio_counts: dict[str, int] = {}
    for entry in journal_entries:
        short_slug = re.sub(r"^\d+-", "", entry["slug"])
        short_folio_counts[short_slug] = short_folio_counts.get(short_slug, 0) + 1
    for entry in journal_entries:
        target = (entry["route"], entry["title"], f"folio:{entry['slug']}")
        wikilink_map[f"folio:{entry['slug']}"] = target
        wikilink_map[entry["slug"].lower()] = target
        short_slug = re.sub(r"^\d+-", "", entry["slug"]).lower()
        if short_slug and short_folio_counts.get(short_slug) == 1 and short_slug not in wikilink_map:
            wikilink_map[short_slug] = target

    # 5. Compile Folios (with wikilinks, {clip:...}, > [!ink ...], [@work-id], and Dual Dating)
    outgoing_wikilinks: dict[str, list[str]] = {}
    folios_by_slug: dict[str, dict[str, Any]] = {}

    for entry in journal_entries:
        ctx = MarkdownContext(
            source_label=entry["source_path"],
            clips=clips,
            library=library,
            wikilink_map=wikilink_map,
        )
        entry["body_html"] = render_markdown(entry["body_md"], ctx=ctx)

        # Register any frontmatter clips and readings as well
        for cid in entry["clips_fm"]:
            ctx.register_clip(cid)
        for wid in entry["readings_fm"]:
            if wid not in library:
                ctx.unresolved_readings.append((entry["source_path"], wid))
            elif wid not in ctx.cited_readings:
                ctx.cited_readings.append(wid)

        diagnostics["unresolved_wikilinks"].extend(ctx.unresolved_wikilinks)
        diagnostics["unresolved_clips"].extend(ctx.unresolved_clips)
        diagnostics["unresolved_readings"].extend(ctx.unresolved_readings)

        entry["referenced_clips"] = list(ctx.referenced_clips)
        entry["ink_cutout_count"] = ctx.ink_cutout_count
        entry["cited_readings"] = list(ctx.cited_readings)
        entry["citation_numbers"] = dict(ctx.citation_numbers)
        entry["wikilink_targets"] = list(ctx.wikilink_targets)
        outgoing_wikilinks[f"folio:{entry['slug']}"] = list(ctx.wikilink_targets)

        # Absorb concepts from referenced clips into this Folio's concept list
        for cid in entry["referenced_clips"]:
            clip_obj = clips.get(cid)
            if clip_obj:
                if entry["slug"] not in clip_obj["folios"]:
                    clip_obj["folios"].append(entry["slug"])
                for cslug in clip_obj["concepts"]:
                    if cslug in concepts and cslug not in entry["concepts"]:
                        entry["concepts"].append(cslug)

        # Dual dating (D-10)
        clip_dates = [
            clips[cid]["source_date"]
            for cid in entry["referenced_clips"]
            if cid in clips and clips[cid].get("source_date")
        ]
        if clip_dates:
            sorted_dates = sorted(clip_dates, key=normalize_date_sort_key)
            entry["source_start"] = sorted_dates[0]
            entry["source_end"] = sorted_dates[-1]
            entry["source_span"] = format_source_span(entry["source_start"], entry["source_end"])
            entry["era_year"] = date_to_decimal_year(entry["source_start"])
        else:
            entry["source_start"] = entry["composed_date"]
            entry["source_end"] = entry["composed_date"]
            entry["source_span"] = fmt_month_year(entry["composed_date"])
            entry["era_year"] = date_to_decimal_year(entry["composed_date"])

        # Back-reference readings
        for wid in entry["cited_readings"]:
            if wid in library and entry["slug"] not in library[wid]["cited_by"]:
                library[wid]["cited_by"].append(entry["slug"])

        folios_by_slug[entry["slug"]] = entry

    # 6. Compile Concept notes Markdown
    for cslug, concept in concepts.items():
        if concept["body_md"]:
            ctx = MarkdownContext(
                source_label=concept["source_path"],
                clips=clips,
                library=library,
                wikilink_map=wikilink_map,
            )
            concept["body_html"] = render_markdown(concept["body_md"], ctx=ctx)
            diagnostics["unresolved_wikilinks"].extend(ctx.unresolved_wikilinks)
            diagnostics["unresolved_clips"].extend(ctx.unresolved_clips)
            diagnostics["unresolved_readings"].extend(ctx.unresolved_readings)
            concept["wikilink_targets"] = list(ctx.wikilink_targets)
            outgoing_wikilinks[concept["id"]] = list(ctx.wikilink_targets)
        else:
            outgoing_wikilinks[concept["id"]] = []

    # Populate Concept memberships & co-occurrences
    for entry in journal_entries:
        for cslug in entry["concepts"]:
            if cslug in concepts:
                concepts[cslug]["folios"].append(entry["slug"])
                for other in entry["concepts"]:
                    if other != cslug and other in concepts:
                        concepts[cslug]["co_concepts"].add(other)
    for cid, clip in clips.items():
        for cslug in clip["concepts"]:
            if cslug in concepts:
                concepts[cslug]["clips"].append(cid)
                for other in clip["concepts"]:
                    if other != cslug and other in concepts:
                        concepts[cslug]["co_concepts"].add(other)
    for wid, work in library.items():
        for cslug in work["concepts"]:
            if cslug in concepts:
                concepts[cslug]["readings"].append(wid)
                for other in work["concepts"]:
                    if other != cslug and other in concepts:
                        concepts[cslug]["co_concepts"].add(other)
    for cslug, concept in concepts.items():
        # Sort clips chronologically for the Concept's Ink Wall
        concept["clips"].sort(key=lambda cid: (normalize_date_sort_key(clips[cid]["source_date"]), cid))
        # Ensure bidirectional explicit related links
        for rel in list(concept["related"]):
            if rel in concepts and cslug not in concepts[rel]["related"]:
                concepts[rel]["related"].append(cslug)

    # 7. Compile Graph Nodes, Edges, Bidirectional Backlinks, and 3D Coordinates
    nodes: list[dict[str, Any]] = []
    node_by_id: dict[str, dict[str, Any]] = {}

    # Compute era_bounds across Folios, Clips, Archive (excluding ancient reading publication years)
    timeline_years: list[float] = []
    for entry in journal_entries:
        timeline_years.append(entry["era_year"])
        timeline_years.append(date_to_decimal_year(entry["composed_date"]))
    for clip in clips.values():
        if clip.get("source_date"):
            timeline_years.append(date_to_decimal_year(clip["source_date"]))
    for post in archive_posts:
        timeline_years.append(date_to_decimal_year(post["date"]))

    if timeline_years:
        min_year = int(math.floor(min(timeline_years)))
        max_year = int(math.floor(max(timeline_years)))
        if max_year <= min_year:
            min_year = max_year - 1
    else:
        min_year, max_year = 2022, 2026
    era_bounds = (min_year, max_year)
    latest_active_era = max((e["era_year"] for e in journal_entries), default=float(max_year))

    # Build Folio nodes
    for entry in journal_entries:
        clip_texts = [
            f"{clips[cid]['transcription']} {clips[cid]['translation']}"
            for cid in entry["referenced_clips"]
            if cid in clips
        ]
        thumb = entry["plate"]
        if not thumb and entry["referenced_clips"]:
            first_c = clips.get(entry["referenced_clips"][0])
            if first_c:
                thumb = first_c["image"]
        nid = f"folio:{entry['slug']}"
        node = {
            "id": nid,
            "type": "folio",
            "slug": entry["slug"],
            "label": entry["title"],
            "folio": entry["folio"],
            "route": entry["route"],
            "summary": entry["summary"],
            "composed_date": entry["composed_date"],
            "source_start": entry["source_start"],
            "source_end": entry["source_end"],
            "source_span": entry["source_span"],
            "era_year": entry["era_year"],
            "degree": 0,
            "clip_count": len(entry["referenced_clips"]),
            "thumb": thumb,
            "concepts": list(entry["concepts"]),
            "media": "",
            "creator": "Bruno Tremblay",
            "year": int(math.floor(entry["era_year"])),
            "url": "",
            "archive_url": "",
            "status": "live",
            "search_text": " ".join(
                [
                    entry["folio"],
                    entry["title"],
                    entry["summary"],
                    " ".join(entry["concepts"]),
                    " ".join(clip_texts),
                ]
            ).strip(),
            "pos_sphere": [0.0, 0.0, 0.0],
            "pos_strata": [0.0, 0.0, 0.0],
        }
        nodes.append(node)
        node_by_id[nid] = node

    # Build Concept nodes
    for cslug in sorted(concepts.keys()):
        c = concepts[cslug]
        cand_years: list[float] = []
        for fslug in c["folios"]:
            cand_years.append(folios_by_slug[fslug]["era_year"])
        for cid in c["clips"]:
            if clips[cid].get("source_date"):
                cand_years.append(date_to_decimal_year(clips[cid]["source_date"]))
        c_era = min(cand_years) if cand_years else latest_active_era
        c_dates = [clips[cid]["source_date"] for cid in c["clips"] if clips[cid].get("source_date")]
        if c_dates:
            sd = sorted(c_dates, key=normalize_date_sort_key)
            c_start, c_end = sd[0], sd[-1]
            c_span = format_source_span(c_start, c_end)
        elif c["folios"]:
            f_starts = sorted((folios_by_slug[fs]["source_start"] for fs in c["folios"]), key=normalize_date_sort_key)
            f_ends = sorted((folios_by_slug[fs]["source_end"] for fs in c["folios"]), key=normalize_date_sort_key)
            c_start, c_end = f_starts[0], f_ends[-1]
            c_span = format_source_span(c_start, c_end)
        else:
            c_start, c_end, c_span = "", "", ""

        clip_texts = [f"{clips[cid]['transcription']} {clips[cid]['translation']}" for cid in c["clips"]]
        thumb = clips[c["clips"][0]]["image"] if c["clips"] else ""
        nid = c["id"]
        summary = c["summary"] or f"Concept hub linking {len(c['folios'])} folio(s), {len(c['clips'])} clipping(s), and {len(c['readings'])} reading(s)."
        node = {
            "id": nid,
            "type": "concept",
            "slug": cslug,
            "label": c["title"],
            "folio": "",
            "route": c["route"],
            "summary": summary,
            "composed_date": "",
            "source_start": c_start,
            "source_end": c_end,
            "source_span": c_span,
            "era_year": round(c_era, 2),
            "degree": 0,
            "clip_count": len(c["clips"]),
            "thumb": thumb,
            "concepts": [cslug] + [r for r in c["related"] if r in concepts],
            "media": "",
            "creator": "",
            "year": int(math.floor(c_era)),
            "url": "",
            "archive_url": "",
            "status": "live",
            "search_text": " ".join([c["title"], cslug, summary, " ".join(c["related"]), " ".join(clip_texts)]).strip(),
            "pos_sphere": [0.0, 0.0, 0.0],
            "pos_strata": [0.0, 0.0, 0.0],
        }
        nodes.append(node)
        node_by_id[nid] = node

    # Build Reading nodes
    for wid in sorted(library.keys()):
        w = library[wid]
        cand_years = [folios_by_slug[fs]["era_year"] for fs in w["cited_by"] if fs in folios_by_slug]
        if not cand_years:
            for cslug in w["concepts"]:
                cn = node_by_id.get(f"concept:{cslug}")
                if cn:
                    cand_years.append(cn["era_year"])
        w_era = min(cand_years) if cand_years else latest_active_era
        nid = f"reading:{wid}"
        node = {
            "id": nid,
            "type": "reading",
            "slug": wid,
            "label": w["title"],
            "folio": "",
            "route": w["route"],
            "summary": w["why"],
            "composed_date": "",
            "source_start": str(w["year"]) if w.get("year") else "",
            "source_end": str(w["year"]) if w.get("year") else "",
            "source_span": str(w["year"]) if w.get("year") else "",
            "era_year": round(w_era, 2),
            "degree": 0,
            "clip_count": 0,
            "thumb": "",
            "concepts": list(w["concepts"]),
            "media": w["media"],
            "creator": w["creator"],
            "year": w["year"],
            "url": w["url"],
            "archive_url": w["archive_url"],
            "status": w["status"],
            "search_text": " ".join(
                [w["title"], w["creator"], str(w["year"] or ""), w["media"], w["why"], " ".join(w["concepts"])]
            ).strip(),
            "pos_sphere": [0.0, 0.0, 0.0],
            "pos_strata": [0.0, 0.0, 0.0],
        }
        nodes.append(node)
        node_by_id[nid] = node

    # Build Archive nodes
    for post in archive_posts:
        a_era = date_to_decimal_year(post["date"])
        nid = f"archive:{post['slug']}"
        matching_concepts = [slugify(t) for t in post["tag_list"] if slugify(t) in concepts]
        node = {
            "id": nid,
            "type": "archive",
            "slug": post["slug"],
            "label": post["title"],
            "folio": "",
            "route": post["route"],
            "summary": post["summary"],
            "composed_date": post["date"],
            "source_start": post["date"],
            "source_end": post["date"],
            "source_span": fmt_month_year(post["date"]),
            "era_year": a_era,
            "degree": 0,
            "clip_count": 0,
            "thumb": "",
            "concepts": matching_concepts,
            "media": "",
            "creator": post["author"],
            "year": int(math.floor(a_era)),
            "url": "",
            "archive_url": "",
            "status": "archived",
            "search_text": " ".join([post["title"], post["summary"], post["category"], post["tags"]]).strip(),
            "pos_sphere": [0.0, 0.0, 0.0],
            "pos_strata": [0.0, 0.0, 0.0],
        }
        nodes.append(node)
        node_by_id[nid] = node

    # Build Edges (deduplicated, no self-loops)
    edges: list[dict[str, Any]] = []
    seen_edges: set[tuple[str, str, str]] = set()

    def add_edge(src: str, dst: str, kind: str, weight: float, undirected: bool = False) -> None:
        if src == dst or src not in node_by_id or dst not in node_by_id:
            return
        a, b = (min(src, dst), max(src, dst)) if undirected else (src, dst)
        key = (a, b, kind)
        if key in seen_edges:
            return
        seen_edges.add(key)
        edges.append({"source": a, "target": b, "kind": kind, "weight": round(weight, 2)})

    # Wikilink edges & bidirectional backlinks
    backlinks: dict[str, list[dict[str, Any]]] = {nid: [] for nid in node_by_id}
    for src_id, targets in outgoing_wikilinks.items():
        for dst_id in targets:
            if src_id != dst_id and dst_id in node_by_id and src_id in node_by_id:
                add_edge(src_id, dst_id, "wikilink", 1.5)
                if node_by_id[src_id] not in backlinks[dst_id]:
                    backlinks[dst_id].append(node_by_id[src_id])

    for dst_id, bl_nodes in backlinks.items():
        # Keep Folio backlinks newest-first (005 -> 001), followed by Concept/other backlinks A-Z
        folio_bl = sorted(
            [n for n in bl_nodes if n["type"] == "folio"],
            key=lambda n: (normalize_date_sort_key(n["composed_date"]), folio_num(n.get("folio")), n["slug"]),
            reverse=True,
        )
        other_bl = sorted(
            [n for n in bl_nodes if n["type"] != "folio"],
            key=lambda n: n["label"].lower(),
        )
        backlinks[dst_id] = folio_bl + other_bl

    # Explores (Folio -> Concept, Reading -> Concept, Archive -> Concept)
    for entry in journal_entries:
        fid = f"folio:{entry['slug']}"
        for cslug in entry["concepts"]:
            add_edge(fid, f"concept:{cslug}", "explores", 1.2)
        for wid in entry["cited_readings"]:
            add_edge(fid, f"reading:{wid}", "cites", 1.1)

    for wid, work in library.items():
        rid = f"reading:{wid}"
        for cslug in work["concepts"]:
            add_edge(rid, f"concept:{cslug}", "explores", 0.9)

    for post in archive_posts:
        aid = f"archive:{post['slug']}"
        for cslug in node_by_id[aid]["concepts"]:
            add_edge(aid, f"concept:{cslug}", "explores", 0.6)

    # Shared-clip edges (Folio <-> Folio)
    for cid, clip in clips.items():
        flist = clip["folios"]
        for i in range(len(flist)):
            for j in range(i + 1, len(flist)):
                add_edge(f"folio:{flist[i]}", f"folio:{flist[j]}", "shared_clip", 2.0, undirected=True)

    # Concept <-> Concept related edges
    for cslug, concept in concepts.items():
        for rel in concept["related"]:
            add_edge(f"concept:{cslug}", f"concept:{rel}", "related", 1.1, undirected=True)

    # Update node degrees
    for e in edges:
        node_by_id[e["source"]]["degree"] += 1
        node_by_id[e["target"]]["degree"] += 1

    # Compute deterministic 3D coordinates
    compute_3d_layouts(nodes, edges, era_bounds)

    # Emit /egregore/graph.json
    generated_at = dt.date.today().isoformat()
    graph_payload = {
        "generated_at": generated_at,
        "era_bounds": [era_bounds[0], era_bounds[1]],
        "nodes": nodes,
        "edges": edges,
        "clips": list(clips.values()),
    }
    write_page("egregore/graph.json", json.dumps(graph_payload, indent=2, ensure_ascii=False) + "\n")

    # 8. Load Kettlegrok & About
    kg_rmd = (CONTENT / "gym" / "kettlegrok.Rmd").read_text(encoding="utf-8")
    kg_meta, kg_body = render_kettlegrok_rmd(kg_rmd)
    about_raw = (CONTENT / "about.md").read_text(encoding="utf-8")
    about_meta, about_md_body = parse_frontmatter(about_raw)
    about_html = render_markdown(about_md_body)

    sitemap_routes: list[tuple[str, str]] = []

    # 9. Build Kettlegrok Gym (/gym/ AND /gym/kettlegrok.html) — 100% verbatim content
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
      <span class="timer-display" role="timer" aria-live="off">0:45</span>
      <button class="timer-action" type="button" data-timer-toggle>Start</button>
      <button class="timer-action" type="button" data-timer-reset>Reset</button>
      <button class="timer-chip timer-auto-btn is-selected" type="button" data-timer-auto aria-pressed="true" title="Auto-start rest countdown whenever you tick off a workout set">Auto</button>
      <span id="gym-timer-announce" class="sr-only" role="status" aria-live="polite" aria-atomic="true"></span>
    </div>
  </div>
</div>

<section id="gym-ledger" class="gym-ledger" aria-label="Session tracker and training ledger"></section>

<p class="gym-hint">Tip: tap any exercise name marked with <strong>+</strong> for Technique cues; tick set chips to log sets, adjust weight or reps inline, and click <strong>Log Session</strong> to record weekly progression.</p>

<article class="gym-content" id="kettlegrok-plan">
{kg_body}
</article>"""

    gym_page = render_shell(
        title="kettlegrok — Kettlegrok Gym",
        description="Kettlegrok 6-day kettlebell workout plan for longevity, joint health, flexibility, and VO2 max.",
        active_nav="gym",
        canonical_path="/gym/",
        body_html=gym_body,
        extra_head=GYM_TRACKER_HEAD_CSS,
        extra_after_main=TIMER_SPLASH_MARKUP,
        extra_scripts=GYM_TRACKER_SCRIPT_JS,
    )
    write_page("gym/index.html", gym_page)
    write_page("gym/kettlegrok.html", gym_page)
    sitemap_routes.append(("/gym/", kg_meta.get("date", "2025-10-13")))

    # 10. Build Kettlegrok v1 verbatim at BOTH legacy routes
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

    # 11. Build Field Journal index & individual Folios
    journal_cards_html: list[str] = []
    for entry in journal_entries:
        concept_chips = render_concept_chips(entry["concepts"], concepts)
        resolved_clips = [clips[cid] for cid in entry["referenced_clips"] if cid in clips]
        first_clip = resolved_clips[0] if resolved_clips else None
        is_clip_thumb = (not entry["plate"]) and (first_clip is not None)
        thumb_src = entry["plate"] or (first_clip["image"] if first_clip else "")
        thumb_alt = (
            entry["plate_label"]
            or (first_clip["transcription"] if is_clip_thumb and first_clip else "")
            or entry["title"]
        )
        composed_label = fmt_month_year(entry["composed_date"])
        dual_date_html = (
            f'<span>Source: {html.escape(entry["source_span"])}</span><span>&middot;</span><span>Composed: {html.escape(composed_label)}</span>'
            if entry["source_span"] and entry["source_span"] != composed_label
            else f'<span>{html.escape(fmt_date_human(entry["composed_date"]))}</span>'
        )
        clip_badge = (
            f'<span>&middot;</span><span>{len(resolved_clips)} clipping{"s" if len(resolved_clips) != 1 else ""}</span>'
            if resolved_clips
            else ""
        )

        if is_clip_thumb and first_clip is not None:
            c_date = fmt_month_year(first_clip["source_date"])
            c_lang = first_clip["lang"].upper()
            c_gloss = (
                f'<span class="journal-clip-gloss">{html.escape(first_clip["translation"])}</span>'
                if first_clip.get("translation")
                else ""
            )
            clip_preview = f"""    <a class="journal-thumb journal-thumb--clip" href="{html.escape(entry["route"], quote=True)}">
      <img src="{html.escape(thumb_src, quote=True)}" alt="{html.escape(thumb_alt, quote=True)}" loading="lazy" />
      <span class="journal-clip-stamp"><span>{html.escape(c_date)} &middot; {html.escape(c_lang)}</span>{c_gloss}</span>
    </a>"""
            journal_cards_html.append(
                f"""<article class="journal-entry-card journal-entry-card--clip" data-composed-date="{html.escape(normalize_date_sort_key(entry['composed_date']), quote=True)}" data-source-date="{html.escape(normalize_date_sort_key(entry['source_start']), quote=True)}" data-folio="{html.escape(entry['folio'], quote=True)}">
  <div>
    <div class="eyebrow">
      <span class="eyebrow-stamp">Folio {html.escape(entry["folio"])}</span>
      {dual_date_html}{clip_badge}
    </div>
    <h2 style="margin:0.55rem 0 0.45rem;font-size:1.5rem;font-weight:500;"><a href="{html.escape(entry["route"], quote=True)}" style="color:var(--ink);text-decoration:none;">{html.escape(entry["title"])}</a></h2>
    <p style="margin:0 0 0.85rem;color:var(--ink-soft);max-width:62ch;">{html.escape(entry["summary"])}</p>
{clip_preview}
    <div class="concept-row" style="margin-top:0.85rem;">{concept_chips}</div>
    <p style="margin:0.9rem 0 0;"><a class="cta-link" href="{html.escape(entry["route"], quote=True)}">Open folio &rarr;</a></p>
  </div>
</article>"""
            )
        else:
            plate_thumb = (
                f'<a class="journal-thumb" href="{html.escape(entry["route"], quote=True)}"><img src="{html.escape(thumb_src, quote=True)}" alt="{html.escape(thumb_alt, quote=True)}" loading="lazy" /></a>'
                if thumb_src
                else ""
            )
            card_cls = "journal-entry-card" if thumb_src else "journal-entry-card no-plate"
            journal_cards_html.append(
                f"""<article class="{card_cls}" data-composed-date="{html.escape(normalize_date_sort_key(entry['composed_date']), quote=True)}" data-source-date="{html.escape(normalize_date_sort_key(entry['source_start']), quote=True)}" data-folio="{html.escape(entry['folio'], quote=True)}">
  {plate_thumb}
  <div>
    <div class="eyebrow">
      <span class="eyebrow-stamp">Folio {html.escape(entry["folio"])}</span>
      {dual_date_html}{clip_badge}
    </div>
    <h2 style="margin:0.55rem 0 0.45rem;font-size:1.5rem;font-weight:500;"><a href="{html.escape(entry["route"], quote=True)}" style="color:var(--ink);text-decoration:none;">{html.escape(entry["title"])}</a></h2>
    <p style="margin:0 0 0.8rem;color:var(--ink-soft);max-width:58ch;">{html.escape(entry["summary"])}</p>
    <div class="concept-row">{concept_chips}</div>
    <p style="margin:0.9rem 0 0;"><a class="cta-link" href="{html.escape(entry["route"], quote=True)}">Open folio &rarr;</a></p>
  </div>
</article>"""
            )

        # Individual Folio Page
        if resolved_clips:
            ink_count = entry.get("ink_cutout_count", 0)
            mobile_bar_html = (
                f"""  <div class="mobile-folio-bar" role="region" aria-label="Notebook clipping display controls">
    <div class="mobile-folio-group">
      <span class="mobile-folio-label">All ({ink_count})</span>
      <div class="ink-view-switch" role="group" aria-label="Switch all clippings between handwritten cutout and typed text">
        <button type="button" class="ink-view-btn is-active" data-ink-all="ink" aria-pressed="true">Ink</button>
        <button type="button" class="ink-view-btn" data-ink-all="text" aria-pressed="false">Text</button>
      </div>
    </div>
    <button type="button" class="tool-btn clip-sheet-toggle clip-sheet-toggle--mobile" data-clip-sheet-toggle aria-pressed="false" title="Toggle raw paper vs darkroom contact-sheet styling">Raw paper</button>
  </div>
"""
                if ink_count > 0
                else ""
            )
            entry_body_inner = f"""<div class="collage-spread" data-collage-folio>
{mobile_bar_html}  <article class="prose collage-prose">
{entry["body_html"]}
  </article>
  {render_collage_rail(resolved_clips)}
</div>"""
        elif entry["plate"]:
            # Preserve Folio 001's exact .journal-spread plate layout intact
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

        coauthor_html = (
            f'<div class="provenance-note"><strong>Provenance:</strong> {html.escape(entry["coauthor_note"])}</div>'
            if entry["coauthor_note"]
            else ""
        )

        # Further Readings footer for this Folio
        readings_section = ""
        if entry["cited_readings"]:
            r_cards = [
                render_reading_item(
                    library[wid],
                    concepts,
                    item_id=f"reading-{wid}",
                    citation_num=entry["citation_numbers"].get(wid),
                )
                for wid in entry["cited_readings"]
                if wid in library
            ]
            if r_cards:
                readings_section = f"""<section class="folio-readings" id="further-readings" aria-label="Further readings">
  <h2 class="section-label">
    <span>Further Readings</span>
    <a href="/egregore/library/" style="text-decoration:none;color:var(--accent);">Shared Library &rarr;</a>
  </h2>
  <div class="readings-stack">
{chr(10).join(r_cards)}
  </div>
</section>"""

        # Related folios (sharing clips or concepts)
        related_folios: list[dict[str, Any]] = []
        for other in journal_entries:
            if other["slug"] == entry["slug"]:
                continue
            shared_c = set(entry["concepts"]) & set(other["concepts"])
            shared_cl = set(entry["referenced_clips"]) & set(other["referenced_clips"])
            if shared_c or shared_cl:
                related_folios.append(other)

        connections_html = render_backlinks_and_mini(
            focus_id=f"folio:{entry['slug']}",
            backlink_nodes=backlinks.get(f"folio:{entry['slug']}", []),
            related_folios=related_folios,
        )

        header_dual_date = (
            f'<span>Source Era: {html.escape(entry["source_span"])}</span><span>&middot;</span><span>Composed {html.escape(fmt_date_human(entry["composed_date"]))}</span>'
            if entry["source_span"] and entry["source_span"] != composed_label
            else f'<span>{html.escape(fmt_date_human(entry["composed_date"]))}</span>'
        )
        header_concepts = f'<div class="concept-row" style="margin-top:0.85rem;">{concept_chips}</div>' if concept_chips else ""

        entry_page_body = f"""<header class="gym-header">
  <div class="eyebrow">
    <span class="eyebrow-stamp">Field Journal &middot; Folio {html.escape(entry["folio"])}</span>
    {header_dual_date}
  </div>
  <h1 class="page-title">{html.escape(entry["title"])}</h1>
  <p class="lead">{html.escape(entry["summary"])}</p>
  {header_concepts}
</header>
{coauthor_html}
{entry_body_inner}
{readings_section}
{connections_html}
<p style="margin-top:2.5rem;font-family:var(--font-mono);font-size:0.78rem;"><a href="/journal/">&larr; Back to Field Journal</a></p>"""

        needs_lightbox = bool(entry["plate"] or resolved_clips)
        write_page(
            entry["route"].strip("/") + "/index.html",
            render_shell(
                title=f'Folio {entry["folio"]} — {entry["title"]}',
                description=entry["summary"],
                active_nav="journal",
                canonical_path=entry["route"],
                body_html=entry_page_body,
                extra_head=EGREGORE_HEAD_CSS,
                extra_after_main=LIGHTBOX_MARKUP if needs_lightbox else "",
                extra_scripts=EGREGORE_SCRIPT_JS,
            ),
        )
        sitemap_routes.append((entry["route"], entry["composed_date"]))

    journal_index_body = f"""<header class="gym-header">
  <div class="eyebrow">
    <span class="eyebrow-stamp">Analog Input</span>
    <span>Notebook Clippings &amp; Co-Authored Folios</span>
  </div>
  <h1 class="page-title">Field Journal</h1>
  <p class="lead">Handwritten notebook extracts woven into thematic essays alongside scanned studio plates—dual-dated by notebook era and composition date.</p>
</header>

<div class="journal-toolbar" role="region" aria-label="Sort journal folios">
  <span class="journal-toolbar-label">Sort order</span>
  <div class="sort-toggle" role="group" aria-label="Sort folios by date">
    <button type="button" class="tool-btn is-active" data-journal-sort="composed" aria-pressed="true">Composed Date</button>
    <button type="button" class="tool-btn" data-journal-sort="source" aria-pressed="false">Source Era</button>
  </div>
  <span class="journal-sort-status" id="journal-sort-status">Newest composed first</span>
</div>

<section class="journal-list" id="journal-list" aria-label="Journal entries">
{"".join(journal_cards_html)}
</section>"""

    write_page(
        "journal/index.html",
        render_shell(
            title="Field Journal",
            description="Scanned notebook pages, bilingual ink clippings, and thematic essays from Bruno Tremblay.",
            active_nav="journal",
            canonical_path="/journal/",
            body_html=journal_index_body,
        ),
    )
    sitemap_routes.append(("/journal/", journal_entries[0]["composed_date"] if journal_entries else "2026-12-01"))

    # 12. Build Concept Hub Pages (/egregore/concepts/<slug>/)
    for cslug in sorted(concepts.keys()):
        c = concepts[cslug]
        c_clips = [clips[cid] for cid in c["clips"] if cid in clips]
        c_folios = sorted(
            [folios_by_slug[fs] for fs in c["folios"] if fs in folios_by_slug],
            key=folio_sort_key,
            reverse=True,
        )
        c_readings = [library[wid] for wid in c["readings"] if wid in library]
        related_slugs = dedupe_preserve(c["related"] + sorted(c["co_concepts"]))

        thesis_html = (
            f'<article class="prose concept-thesis">\n{c["body_html"]}\n</article>'
            if c["body_html"]
            else '<p class="muted-note concept-auto-note">Auto-spawned Concept Hub — add <code>content/concepts/'
            + html.escape(cslug)
            + ".md</code> anytime to grow an evergreen thesis here.</p>"
        )

        # Chronological Ink Wall
        if c_clips:
            wall_cards: list[str] = []
            for clip in c_clips:
                date_lbl = fmt_month_year(clip["source_date"])
                lang_lbl = clip["lang"].upper()
                clip_folios_sorted = sorted(
                    [folios_by_slug[fs] for fs in clip["folios"] if fs in folios_by_slug],
                    key=folio_sort_key,
                    reverse=True,
                )
                folio_links = ", ".join(
                    f'<a href="{html.escape(f["route"], quote=True)}">Folio {html.escape(f["folio"])}</a>'
                    for f in clip_folios_sorted
                )
                gloss_html = (
                    f'<p class="clip-gloss"><span class="ink-gloss-tag">EN</span> {html.escape(clip["translation"])}</p>'
                    if clip.get("translation")
                    else ""
                )
                wall_cards.append(
                    f"""  <figure class="ink-wall-card" style="--clip-tilt:{clip['tilt']:.2f}deg;">
    <button type="button" class="clip-strip-trigger" {clip_zoom_attrs(clip)} aria-label="Inspect full-resolution clipping from {html.escape(date_lbl, quote=True)}">
      <img src="{html.escape(clip['image'], quote=True)}" alt="{html.escape(clip['transcription'] or clip['id'], quote=True)}" loading="lazy" />
    </button>
    <figcaption class="clip-strip-meta">
      <div class="clip-stamp-row">
        <span class="clip-date-stamp">{html.escape(date_lbl)}</span>
        <span class="clip-lang-pill">{html.escape(lang_lbl)}</span>
        {f'<span class="clip-folio-ref">{folio_links}</span>' if folio_links else ''}
      </div>
      <p class="ink-wall-quote">{html.escape(clip['transcription'])}</p>
      {gloss_html}
    </figcaption>
  </figure>"""
                )
            ink_wall_section = f"""<section class="concept-section" aria-label="Chronological ink wall">
  <h2 class="section-label"><span>Chronological Ink Wall ({len(c_clips)})</span></h2>
  <div class="ink-wall-grid">
{chr(10).join(wall_cards)}
  </div>
</section>"""
        else:
            ink_wall_section = """<section class="concept-section" aria-label="Chronological ink wall">
  <h2 class="section-label"><span>Chronological Ink Wall</span></h2>
  <p class="muted-note">No handwritten clippings filed under this concept yet. Export vetted strips from the Crop Studio to populate this wall.</p>
</section>"""

        # Connected Folios
        if c_folios:
            folio_items = "\n".join(
                f"""  <li class="ledger-item">
    <span class="ledger-date">Folio {html.escape(f['folio'])}</span>
    <div>
      <a class="ledger-title" href="{html.escape(f['route'], quote=True)}">{html.escape(f['title'])}</a>
      <p class="concept-folio-summary">{html.escape(f['summary'])}</p>
    </div>
    <span class="ledger-tag">{html.escape(f['source_span'])}</span>
  </li>"""
                for f in c_folios
            )
            folios_section = f"""<section class="concept-section" aria-label="Connected folios">
  <h2 class="section-label"><span>Connected Folios ({len(c_folios)})</span></h2>
  <ul class="ledger-list">
{folio_items}
  </ul>
</section>"""
        else:
            folios_section = ""

        # Related Concepts
        related_section = ""
        if related_slugs:
            related_section = f"""<section class="concept-section" aria-label="Related concepts">
  <h2 class="section-label"><span>Related Concepts</span></h2>
  <div class="concept-row">{render_concept_chips(related_slugs, concepts)}</div>
</section>"""

        # Orbiting Further Readings
        readings_section = ""
        if c_readings:
            r_html = "\n".join(
                render_reading_item(
                    w,
                    concepts,
                    item_id=f"concept-reading-{w['id']}",
                    show_cited_by=True,
                    folios_by_slug=folios_by_slug,
                )
                for w in c_readings
            )
            readings_section = f"""<section class="concept-section" aria-label="Orbiting further readings">
  <h2 class="section-label">
    <span>Orbiting Further Readings ({len(c_readings)})</span>
    <a href="/egregore/library/" style="text-decoration:none;color:var(--accent);">All works &rarr;</a>
  </h2>
  <div class="readings-stack">
{r_html}
  </div>
</section>"""

        connections_html = render_backlinks_and_mini(
            focus_id=c["id"],
            backlink_nodes=backlinks.get(c["id"], []),
        )

        lead_html = f'<p class="lead">{html.escape(c["summary"])}</p>' if c["summary"] else ""
        concept_page_body = f"""<header class="gym-header">
  <div class="eyebrow">
    <span class="eyebrow-accent">Egregore &middot; Concept Hub</span>
    <span>{len(c_folios)} folio{"s" if len(c_folios) != 1 else ""}</span>
    <span>&middot;</span>
    <span>{len(c_clips)} clipping{"s" if len(c_clips) != 1 else ""}</span>
    <span>&middot;</span>
    <span>{len(c_readings)} reading{"s" if len(c_readings) != 1 else ""}</span>
  </div>
  <h1 class="page-title">{html.escape(c["title"])}</h1>
  {lead_html}
</header>
{thesis_html}
{folios_section}
{ink_wall_section}
{related_section}
{readings_section}
{connections_html}
<p style="margin-top:2.5rem;font-family:var(--font-mono);font-size:0.78rem;"><a href="/egregore/">&larr; Back to Egregore</a></p>"""

        write_page(
            c["route"].strip("/") + "/index.html",
            render_shell(
                title=f'{c["title"]} — Concept Hub',
                description=c["summary"] or f'Concept hub for {c["title"]} inside the Neoxone Egregore.',
                active_nav="egregore",
                canonical_path=c["route"],
                body_html=concept_page_body,
                extra_head=EGREGORE_HEAD_CSS,
                extra_after_main=LIGHTBOX_MARKUP if c_clips else "",
                extra_scripts=EGREGORE_SCRIPT_JS,
            ),
        )
        sitemap_routes.append((c["route"], generated_at))

    # 13. Build Shared Library Page (/egregore/library/)
    media_counts = {m: sum(1 for w in library.values() if w["media"] == m) for m in VALID_MEDIA_TYPES}
    library_concepts = sorted({cslug for w in library.values() for cslug in w["concepts"] if cslug in concepts})

    media_btns = ['<button type="button" class="tool-btn is-active" data-lib-media="all" aria-pressed="true">All (' + str(len(library)) + ")</button>"]
    for m in VALID_MEDIA_TYPES:
        cnt = media_counts[m]
        empty_cls = " is-empty" if cnt == 0 else ""
        media_btns.append(
            f'<button type="button" class="tool-btn{empty_cls}" data-lib-media="{m}" aria-pressed="false">{m.capitalize()} ({cnt})</button>'
        )

    concept_filter_btns = ['<button type="button" class="concept-filter-chip is-active" data-lib-concept="all" aria-pressed="true">All concepts</button>']
    for cslug in library_concepts:
        concept_filter_btns.append(
            f'<button type="button" class="concept-filter-chip" data-lib-concept="{html.escape(cslug, quote=True)}" aria-pressed="false">{html.escape(concepts[cslug]["title"])}</button>'
        )

    sorted_works = sorted(library.values(), key=lambda w: (-(w["year"] or 0), w["title"].lower()))
    library_cards_html = "\n".join(
        render_reading_item(
            w,
            concepts,
            item_id=f"work-{w['id']}",
            show_cited_by=True,
            folios_by_slug=folios_by_slug,
        )
        for w in sorted_works
    )

    library_page_body = f"""<header class="gym-header">
  <div class="eyebrow">
    <span class="eyebrow-accent">Egregore &middot; Shared Bibliography</span>
    <span>{len(library)} works</span>
    <span>&middot;</span>
    <span>Cross-Media Shelf</span>
  </div>
  <h1 class="page-title">Shared Library</h1>
  <p class="lead">Essays, books, talks, papers, and podcasts orbiting the notebooks—stored once in <code>content/library.toml</code> and linked across Folios and Concept hubs.</p>
</header>

<section class="library-controls" data-library-filter aria-label="Filter library works">
  <div class="library-filter-row">
    <span class="filter-label">Media</span>
    <div class="filter-btn-group" role="group" aria-label="Filter by media type">
      {" ".join(media_btns)}
    </div>
  </div>
  <div class="library-filter-row">
    <span class="filter-label">Concept</span>
    <div class="filter-btn-group" role="group" aria-label="Filter by concept">
      {" ".join(concept_filter_btns)}
    </div>
  </div>
  <p class="library-count" id="library-match-count" aria-live="polite">Showing {len(library)} of {len(library)} works</p>
</section>

<section class="library-grid" id="library-grid" aria-label="Library works">
{library_cards_html}
</section>
<p id="library-empty-state" class="muted-note" hidden>No works match the selected media and concept filters.</p>
<p style="margin-top:2.5rem;font-family:var(--font-mono);font-size:0.78rem;"><a href="/egregore/">&larr; Back to Egregore</a></p>"""

    write_page(
        "egregore/library/index.html",
        render_shell(
            title="Shared Library — Egregore",
            description="Cross-media bibliography of books, essays, talks, papers, and podcasts orbiting Neoxone.",
            active_nav="egregore",
            canonical_path="/egregore/library/",
            body_html=library_page_body,
        ),
    )
    sitemap_routes.append(("/egregore/library/", generated_at))

    # 14. Build Egregore Main Interactive Page (/egregore/index.html)
    # Static progressive-enhancement fallback HTML inside #egregore-2d-results
    fallback_concepts = "\n".join(
        f'          <li><a href="{html.escape(c["route"], quote=True)}">{html.escape(c["title"])}</a> <span class="fallback-meta">{len(c["folios"])}F &middot; {len(c["clips"])}C &middot; {len(c["readings"])}R</span></li>'
        for c in sorted(concepts.values(), key=lambda x: x["title"].lower())
    )
    fallback_folios = "\n".join(
        f'          <li><a href="{html.escape(f["route"], quote=True)}">Folio {html.escape(f["folio"])}: {html.escape(f["title"])}</a> <span class="fallback-meta">{html.escape(f["source_span"])}</span></li>'
        for f in journal_entries
    )
    fallback_readings = "\n".join(
        '          <li><a href="{route}">{title}</a> <span class="fallback-meta">{media}{yr}</span></li>'.format(
            route=html.escape(w["route"], quote=True),
            title=html.escape(w["title"]),
            media=html.escape(w["media"]),
            yr=f" &middot; {w['year']}" if w.get("year") else "",
        )
        for w in sorted_works
    )
    fallback_archive = "\n".join(
        f'          <li><a href="{html.escape(p["route"], quote=True)}">{html.escape(p["title"])}</a> <span class="fallback-meta">{html.escape(p["date"][:4])}</span></li>'
        for p in archive_posts
    )

    egregore_page_body = f"""<header class="gym-header">
  <div class="eyebrow">
    <span class="eyebrow-accent">Living Knowledge Graph</span>
    <span>{len(journal_entries)} Folio{"s" if len(journal_entries) != 1 else ""} &middot; {len(concepts)} Concept{"s" if len(concepts) != 1 else ""} &middot; {len(library)} Reading{"s" if len(library) != 1 else ""}</span>
  </div>
  <div class="gym-header-row">
    <div>
      <h1 class="page-title">Egregore</h1>
      <p class="lead">An interactive star-chart and searchable index connecting Field Journal folios, recurring concepts, handwritten clippings, and orbiting readings across years.</p>
    </div>
    <div class="gym-header-links">
      <a href="/egregore/library/">Shared Library ({len(library)})</a>
      <a href="/journal/">Field Journal ({len(journal_entries)})</a>
    </div>
  </div>
</header>

<section id="egregore-app" class="egregore-app" data-graph-url="/egregore/graph.json" aria-label="Interactive Egregore Explorer">
  <div class="egregore-toolbar">
    <div class="egregore-mode-tabs" role="tablist" aria-label="Egregore view mode">
      <button type="button" id="tab-egregore-3d" class="egregore-tab is-active" role="tab" data-egregore-mode="3d" aria-selected="true" aria-controls="egregore-stage-3d">3D Astrolabe</button>
      <button type="button" id="tab-egregore-2d" class="egregore-tab" role="tab" data-egregore-mode="2d" aria-selected="false" aria-controls="egregore-stage-2d">2D Explorer</button>
    </div>
    <div class="egregore-controls" aria-label="Constellation controls">
      <div class="egregore-control-group" role="group" aria-label="3D layout mode">
        <button type="button" class="egregore-btn is-active" data-egregore-layout="sphere" aria-pressed="true">Constellation</button>
        <button type="button" class="egregore-btn" data-egregore-layout="strata" aria-pressed="false">Timeline Strata</button>
      </div>
      <div class="egregore-control-group" role="group" aria-label="Visible node layers">
        <button type="button" class="egregore-btn is-active" data-egregore-layer="folio" aria-pressed="true">Folios</button>
        <button type="button" class="egregore-btn is-active" data-egregore-layer="concept" aria-pressed="true">Concepts</button>
        <button type="button" class="egregore-btn is-active" data-egregore-layer="reading" aria-pressed="true">Readings</button>
        <button type="button" class="egregore-btn" data-egregore-layer="archive" aria-pressed="false">Archive</button>
      </div>
      <div class="egregore-era-control">
        <label for="egregore-era">Era</label>
        <input id="egregore-era" type="range" min="{era_bounds[0]}" max="{era_bounds[1]}" step="0.25" value="{era_bounds[1]}" aria-label="Scrub Egregore timeline era" />
        <output id="egregore-era-label" for="egregore-era">{era_bounds[0]}&ndash;{era_bounds[1]}</output>
      </div>
      <button id="egregore-reset" type="button" class="egregore-btn">Reset</button>
    </div>
  </div>

  <div id="egregore-stage-3d" class="egregore-stage-3d" role="tabpanel" aria-labelledby="tab-egregore-3d">
    <div class="egregore-canvas-wrap">
      <canvas id="egregore-canvas" aria-label="Interactive 3D Egregore constellation"></canvas>
      <div id="egregore-tooltip" class="egregore-tooltip" hidden></div>
    </div>
    <aside id="egregore-inspector" class="egregore-inspector" aria-live="polite">
      <div class="egregore-inspector-empty">
        <p class="eyebrow"><span class="eyebrow-accent">Astrolabe Guide</span></p>
        <h2>Select any star</h2>
        <p>Drag to orbit, scroll to zoom, toggle between the semantic <strong>Constellation</strong> and chronological <strong>Timeline Strata</strong>, or switch to the <strong>2D Explorer</strong> to search across concepts, folios, and readings.</p>
      </div>
    </aside>
  </div>

  <div id="egregore-stage-2d" class="egregore-stage-2d" role="tabpanel" aria-labelledby="tab-egregore-2d" hidden>
    <div class="egregore-search-bar">
      <label class="sr-only" for="egregore-search">Search concepts, folios, readings, and transcriptions</label>
      <input id="egregore-search" class="egregore-search" type="search" placeholder="Search concepts, folios, readings, FR/EN ink transcriptions…" autocomplete="off" />
    </div>
    <div id="egregore-2d-results" class="egregore-2d-results">
      <section class="egregore-fallback-group">
        <h2>Concepts ({len(concepts)})</h2>
        <ul>
{fallback_concepts}
        </ul>
      </section>
      <section class="egregore-fallback-group">
        <h2>Field Journal Folios ({len(journal_entries)})</h2>
        <ul>
{fallback_folios}
        </ul>
      </section>
      <section class="egregore-fallback-group">
        <h2>Shared Library ({len(library)})</h2>
        <ul>
{fallback_readings}
        </ul>
      </section>
      <section class="egregore-fallback-group">
        <h2>Pre-AI Archive ({len(archive_posts)})</h2>
        <ul>
{fallback_archive}
        </ul>
      </section>
    </div>
  </div>
</section>"""

    write_page(
        "egregore/index.html",
        render_shell(
            title="Egregore — Knowledge Constellation",
            description="Explore Bruno Tremblay's interconnected 3D/2D knowledge constellation of Field Journal folios, concepts, notebook clippings, and further readings.",
            active_nav="egregore",
            canonical_path="/egregore/",
            body_html=egregore_page_body,
            extra_head=EGREGORE_HEAD_CSS,
            extra_scripts=EGREGORE_SCRIPT_JS,
        ),
    )
    sitemap_routes.append(("/egregore/", generated_at))

    # 15. Build Pre-AI Archive posts (at exact original routes!) + /archive/ + /post/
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
    <h2><a href="{html.escape(post["route"], quote=True)}">{html.escape(post["title"])}</a></h2>
    <p>{html.escape(post["summary"])}</p>
    <div class="tag-row"><span class="tag">{html.escape(post["category"])}</span>{tags_html}</div>
  </div>
</article>"""
        )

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

    # 16. Build About Page (/about/)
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
  <div class="about-sidebar">
    <figure class="about-window-figure">
      <button class="window-trigger" type="button" data-plate-zoom data-full-src="/images/autumn-window-full.webp" data-clip-meta="Photograph &middot; Bruno Tremblay" data-clip-trans="Autumnal Rest &mdash; valley mist and crimson maple." aria-label="Inspect full-resolution photograph: Autumnal Rest">
        <img src="/images/autumn-window-mist.webp" width="1200" height="440" alt="Crimson autumn maple and balsam conifers rising through quiet valley mist framed by sunlit birch leaves" loading="lazy" />
      </button>
      <figcaption class="window-caption">
        <strong>Valley Mist</strong>
        <span>Photograph &middot; Click to inspect</span>
      </figcaption>
    </figure>
    <aside class="colophon-box">
      <p class="section-label" style="margin-bottom:0.75rem;">Colophon</p>
      <p><strong>Neoxone</strong> is a quiet personal workbench: the <a href="/egregore/">Egregore</a> and <a href="/journal/">Field Journal</a> (bilingual handwritten notebook clippings co-composed into essays), <a href="/gym/">Kettlegrok Gym</a> kept open between sets, and the <a href="/archive/">Pre-AI Archive</a> of earlier R writing.</p>
      <p>Generated from plain Markdown, TOML, and a single Python 3 stdlib script&mdash;no client framework, no analytics, no external scripts.</p>
      <div class="colophon-links">
        <a href="/egregore/">/egregore/</a>
        <a href="/journal/">/journal/</a>
        <a href="/gym/">/gym/</a>
        <a href="https://www.boostao.ca" target="_blank" rel="noopener">boostao.ca</a>
        <a href="https://github.com/meztez" target="_blank" rel="noopener">github.com/meztez</a>
        <a href="/index.xml">RSS</a>
      </div>
    </aside>
  </div>
</div>"""

    write_page(
        "about/index.html",
        render_shell(
            title="About",
            description="About Bruno Tremblay — casualty actuary, DevOps and data-science solution engineer, analog notebook writer, and kettlebell practitioner.",
            active_nav="about",
            canonical_path="/about/",
            body_html=about_body,
            extra_after_main=LIGHTBOX_MARKUP,
        ),
    )
    sitemap_routes.append(("/about/", about_meta.get("date", generated_at)[:10]))

    # 17. Build Front Door (/index.html) with live Egregore preview card
    latest = journal_entries[0] if journal_entries else None
    latest_teaser = ""
    if latest:
        l_first_clip = (
            clips[latest["referenced_clips"][0]]
            if latest["referenced_clips"] and latest["referenced_clips"][0] in clips
            else None
        )
        l_is_clip = (not latest["plate"]) and (l_first_clip is not None)
        l_thumb = latest["plate"] or (l_first_clip["image"] if l_first_clip else "")
        l_alt = (
            latest["plate_label"]
            or (l_first_clip["transcription"] if l_is_clip and l_first_clip else "")
            or latest["title"]
        )
        thumb_cls = "journal-thumb journal-thumb--clip" if l_is_clip else "journal-thumb"
        teaser_cls = "journal-teaser journal-teaser--clip" if l_is_clip else "journal-teaser"
        thumb_html = (
            f'<a class="{thumb_cls}" href="{html.escape(latest["route"], quote=True)}"><img src="{html.escape(l_thumb, quote=True)}" alt="{html.escape(l_alt, quote=True)}" /></a>'
            if l_thumb
            else ""
        )
        latest_teaser = f"""<div class="{teaser_cls}">
      {thumb_html}
      <div>
        <div class="eyebrow" style="margin-bottom:0.35rem;">
          <span>Folio {html.escape(latest["folio"])}</span>
          <span>&middot;</span>
          <span>{html.escape(latest["source_span"])}</span>
        </div>
        <h3 class="journal-teaser-title"><a href="{html.escape(latest["route"], quote=True)}">{html.escape(latest["title"])}</a></h3>
        <p>{html.escape(latest["summary"])}</p>
      </div>
    </div>"""

    ledger_items_html = "\n".join(
        f"""      <li class="ledger-item">
        <span class="ledger-date">{html.escape(p["date"][:7])}</span>
        <a class="ledger-title" href="{html.escape(p["route"], quote=True)}">{html.escape(p["title"])}</a>
        <span class="ledger-tag">{html.escape(p["category"])}</span>
      </li>"""
        for p in archive_posts
    )

    top_concepts = sorted(
        concepts.values(),
        key=lambda c: (-node_by_id[c["id"]]["degree"], c["title"].lower()),
    )[:6]
    home_concept_chips = render_concept_chips([c["slug"] for c in top_concepts], concepts)

    home_body = f"""<section class="hero">
  <div class="hero-grid">
    <div class="hero-copy">
      <div class="eyebrow">
        <span class="eyebrow-stamp">Personal Workbench</span>
        <span>neoxone.com &middot; Human + AI Egregore</span>
      </div>
      <h1 class="display-title">Notes from the analog side of the desk.</h1>
      <p class="lead">Most how-to code posts expired overnight. What stays worth keeping here is smaller and more physical: handwritten notebook fragments woven into an explorable Egregore, a kettlebell routine that actually gets used, and a quiet shelf for older R essays.</p>
      <dl class="hero-meta-strip">
        <div>
          <dt>Author</dt>
          <dd>Bruno Tremblay</dd>
        </div>
        <div>
          <dt>Living Graph</dt>
          <dd><a href="/egregore/">Egregore</a> ({len(concepts)} concepts &middot; {len(library)} readings)</dd>
        </div>
        <div>
          <dt>Active Routine</dt>
          <dd><a href="/gym/">Kettlegrok v5</a> (6 days &middot; 35 min)</dd>
        </div>
        <div>
          <dt>Consulting</dt>
          <dd><a href="https://www.boostao.ca" target="_blank" rel="noopener">boostao.ca</a></dd>
        </div>
      </dl>
    </div>
    <div class="hero-window">
      <figure class="window-plate">
        <button class="window-trigger" type="button" data-plate-zoom data-full-src="/images/autumn-window-full.webp" data-clip-meta="Photograph &middot; Bruno Tremblay" data-clip-trans="Autumnal Rest &mdash; a window into the soul of creation." aria-label="Inspect full-resolution photograph: Autumnal Rest">
          <img src="/images/autumn-window.webp" width="840" height="1261" alt="Golden autumn birch foliage framing misty valley trees and a single crimson maple under a pale morning sky" />
        </button>
        <figcaption class="window-caption">
          <strong>Autumnal Rest</strong>
          <span>Photograph &middot; Bruno Tremblay</span>
        </figcaption>
      </figure>
    </div>
  </div>
</section>

<section class="egregore-preview-band" aria-label="Egregore live preview">
  <article class="room-card room-card--egregore">
    <div class="egregore-preview-grid">
      <div class="egregore-preview-copy">
        <div class="eyebrow">
          <span class="eyebrow-accent">Living Egregore</span>
          <span>3D Astrolabe &amp; 2D Explorer</span>
        </div>
        <h2><a href="/egregore/">Idea Constellation</a></h2>
        <p class="room-copy">Explore how recurring notebook themes, co-authored Field Journal folios, and cross-media readings orbit one another across years—rendered in zero-dependency vanilla canvas.</p>
        <div class="concept-row" style="margin-top:1rem;">{home_concept_chips}</div>
        <div class="room-footer" style="margin-top:1.25rem;">
          <a class="cta-link" href="/egregore/">Enter Egregore &rarr;</a>
          <a href="/egregore/library/" style="color:var(--ink-muted);text-decoration:none;">Shared Library ({len(library)})</a>
        </div>
      </div>
      <div class="egregore-preview-stage">
        <div class="egregore-mini" data-egregore-mini data-graph-url="/egregore/graph.json" data-focus-id=""></div>
      </div>
    </div>
  </article>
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
        <span>Scanned Pages &amp; Clippings</span>
      </div>
      <h2><a href="/journal/">Field Journal</a></h2>
      <p class="room-copy">Room for photographed notebook pages, cropped bilingual ink fragments, and co-composed commentary—paper first, screen second.</p>
      {latest_teaser}
    </div>
    <div class="room-footer">
      <a class="cta-link" href="{html.escape(latest["route"], quote=True) if latest else "/journal/"}">{f'Read Folio {html.escape(latest["folio"])} &rarr;' if latest else 'Open Journal &rarr;'}</a>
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
    <p>Built by <strong>Bruno Tremblay</strong>&mdash;casualty actuary, DevOps and data-science solution engineer. Everything here is static HTML, CSS, and vanilla JS compiled by Python stdlib.</p>
    <p>Switch between warm <em>Paper</em> and <em>Ink</em> darkroom themes anytime from the top bar.</p>
    <div class="colophon-links">
      <a href="/about/">About</a>
      <a href="/egregore/">Egregore</a>
      <a href="https://www.boostao.ca" target="_blank" rel="noopener">Consulting</a>
      <a href="https://github.com/meztez" target="_blank" rel="noopener">GitHub</a>
      <a href="/index.xml">RSS</a>
    </div>
  </aside>
</section>"""

    write_page(
        "index.html",
        render_shell(
            title="Neoxone — Egregore, Field Journal & Kettlegrok Gym",
            description="Bruno Tremblay's Human + AI Egregore, analog field journal, Kettlegrok Gym kettlebell ledger, and pre-AI R archive.",
            active_nav="home",
            canonical_path="/",
            body_html=home_body,
            extra_head=EGREGORE_HEAD_CSS,
            extra_after_main=LIGHTBOX_MARKUP,
            extra_scripts=EGREGORE_SCRIPT_JS,
        ),
    )
    sitemap_routes.insert(0, ("/", generated_at))

    # 18. Custom 404 Page
    not_found_body = """<header class="gym-header">
  <div class="eyebrow">
    <span class="eyebrow-stamp">Folio Missing &middot; 404</span>
  </div>
  <h1 class="page-title">Nothing on this page.</h1>
  <p class="lead">That route does not exist in this notebook. Try one of the rooms below instead.</p>
</header>
<div class="quick-days" style="margin-top:1.75rem;">
  <a class="day-pill" href="/">Home</a>
  <a class="day-pill" href="/egregore/">Egregore</a>
  <a class="day-pill" href="/egregore/library/">Library</a>
  <a class="day-pill" href="/journal/">Field Journal</a>
  <a class="day-pill" href="/gym/">Kettlegrok Gym</a>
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

    # 19. Generate RSS Feed (/index.xml) — strictly honest composed publication dates (D-10)
    rss_items: list[dict[str, Any]] = []
    for e in journal_entries:
        rss_items.append(
            {
                "title": f'Folio {e["folio"]}: {e["title"]}',
                "link": f'{SITE_URL}{e["route"]}',
                "date": e["composed_date"],
                "folio_order": folio_num(e["folio"]),
                "desc": e["summary"],
            }
        )
    rss_items.append(
        {
            "title": "Kettlegrok Gym (v5 — Longevity & Joint Health)",
            "link": f"{SITE_URL}/gym/",
            "date": kg_meta.get("date", "2025-10-13"),
            "folio_order": 0,
            "desc": "Six-day kettlebell and longevity training plan with expandable technique cues.",
        }
    )
    for p in archive_posts:
        rss_items.append(
            {
                "title": p["title"],
                "link": f'{SITE_URL}{p["route"]}',
                "date": p["date"],
                "folio_order": 0,
                "desc": p["summary"],
            }
        )
    rss_items.sort(key=lambda x: (normalize_date_sort_key(x["date"]), x["folio_order"]), reverse=True)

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
    <description>Bruno Tremblay's Egregore, field journal, Kettlegrok Gym ledger, and pre-AI archive.</description>
    <language>en-us</language>
    <atom:link href="{SITE_URL}/index.xml" rel="self" type="application/rss+xml" />
{rss_xml_items}
  </channel>
</rss>
"""
    write_page("index.xml", rss_xml)

    # 20. Generate Sitemap (/sitemap.xml)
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

    print(
        f"Built Neoxone -> {DIST} "
        f"({len(seen_urls)} sitemap routes, {len(nodes)} graph nodes, {len(edges)} edges, {len(concepts)} concepts)"
    )
    return diagnostics


# ==========================================================================
# Offline Integrity Gate (`python3 build.py --check`)
# ==========================================================================


class HtmlLinkScanner(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.ids: set[str] = set()
        self.refs: list[tuple[str, str]] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attr_map = dict(attrs)
        el_id = attr_map.get("id")
        if el_id:
            self.ids.add(el_id)
        for key in ("href", "src", "data-graph-url", "data-full-src"):
            val = attr_map.get(key)
            if val is not None:
                self.refs.append((key, val.strip()))


def resolve_dist_target(url_path: str) -> Path | None:
    clean = url_path.lstrip("/")
    if not clean:
        cand = DIST / "index.html"
        return cand if cand.is_file() else None
    direct = DIST / clean
    if direct.is_file():
        return direct
    if direct.is_dir():
        idx = direct / "index.html"
        if idx.is_file():
            return idx
    idx = DIST / clean.rstrip("/") / "index.html"
    if idx.is_file():
        return idx
    return None


def run_check(diagnostics: dict[str, Any]) -> int:
    failures: list[str] = []

    # 1. Registry / Markdown compilation diagnostics
    failures.extend(diagnostics.get("errors", []))
    for src, target in diagnostics.get("unresolved_wikilinks", []):
        failures.append(f"Unresolved wikilink [[{target}]] in {src}")
    for src, cid in diagnostics.get("unresolved_clips", []):
        failures.append(f"Unresolved clip reference '{cid}' in {src}")
    for src, wid in diagnostics.get("unresolved_readings", []):
        failures.append(f"Unresolved reading citation '[@{wid}]' in {src}")
    for cid, img in diagnostics.get("missing_clip_images", []):
        failures.append(f"Clip '{cid}' references missing image in static/: {img}")

    # 2. Verify TOML files are directly parseable even if empty
    for toml_rel in ("content/clips.toml", "content/library.toml"):
        p = ROOT / toml_rel
        if not p.is_file():
            failures.append(f"Missing required registry: {toml_rel}")
        else:
            try:
                tomllib.loads(p.read_text(encoding="utf-8"))
            except tomllib.TOMLDecodeError as exc:
                failures.append(f"TOML parse error in {toml_rel}: {exc}")

    # 3. Verify sacred routes & core outputs exist
    for rel in SACRED_DIST_FILES:
        if not (DIST / rel).is_file():
            failures.append(f"Missing required dist output: {rel}")

    # 4. Validate dist/egregore/graph.json schema & coordinates
    graph_path = DIST / "egregore" / "graph.json"
    if graph_path.is_file():
        try:
            g = json.loads(graph_path.read_text(encoding="utf-8"))
            g_nodes = g.get("nodes", [])
            g_edges = g.get("edges", [])
            if not isinstance(g_nodes, list) or len(g_nodes) == 0:
                failures.append("dist/egregore/graph.json has empty 'nodes' array")
            eb = g.get("era_bounds")
            if not (isinstance(eb, list) and len(eb) == 2 and all(isinstance(v, (int, float)) for v in eb)):
                failures.append("dist/egregore/graph.json has invalid 'era_bounds'")
            node_ids = {n.get("id") for n in g_nodes if isinstance(n, dict)}
            for n in g_nodes:
                for coord_key in ("pos_sphere", "pos_strata"):
                    coords = n.get(coord_key)
                    if not (
                        isinstance(coords, list)
                        and len(coords) == 3
                        and all(isinstance(c, (int, float)) and math.isfinite(c) and -1.0 <= c <= 1.0 for c in coords)
                    ):
                        failures.append(f"graph.json node '{n.get('id')}' has invalid {coord_key}: {coords}")
            for e in g_edges:
                if e.get("source") not in node_ids or e.get("target") not in node_ids:
                    failures.append(f"graph.json edge references unknown node: {e}")
        except json.JSONDecodeError as exc:
            failures.append(f"Invalid JSON in dist/egregore/graph.json: {exc}")

    # 5. Scan all HTML files in dist/ for internal links & #anchors
    html_files = sorted(DIST.rglob("*.html"))
    ids_by_file: dict[Path, set[str]] = {}
    refs_by_file: dict[Path, list[tuple[str, str]]] = {}

    for hf in html_files:
        scanner = HtmlLinkScanner()
        scanner.feed(hf.read_text(encoding="utf-8", errors="replace"))
        ids_by_file[hf] = scanner.ids
        refs_by_file[hf] = scanner.refs

    checked_links = 0
    for hf, refs in refs_by_file.items():
        rel_hf = hf.relative_to(DIST)
        for attr_name, raw_ref in refs:
            if not raw_ref or raw_ref.startswith(("http://", "https://", "mailto:", "tel:", "data:", "javascript:")):
                continue
            parts = urlsplit(raw_ref)
            path_part = parts.path
            frag = parts.fragment

            if raw_ref.startswith("#"):
                checked_links += 1
                if frag and frag not in ids_by_file[hf]:
                    failures.append(f"Broken same-page anchor '{raw_ref}' in dist/{rel_hf}")
            elif path_part.startswith("/"):
                checked_links += 1
                target_file = resolve_dist_target(path_part)
                if target_file is None:
                    failures.append(f"Broken internal {attr_name}='{raw_ref}' in dist/{rel_hf}")
                elif frag and target_file.suffix == ".html":
                    target_ids = ids_by_file.get(target_file, set())
                    if frag not in target_ids:
                        failures.append(
                            f"Broken anchor '{raw_ref}' in dist/{rel_hf} (id '{frag}' missing in dist/{target_file.relative_to(DIST)})"
                        )

    # 6. Privacy firewall: zero raw/ or vault/ files in dist/ or tracked in git
    for priv in ("raw", "vault"):
        priv_dist = DIST / priv
        if priv_dist.exists():
            failures.append(f"Privacy violation: dist/{priv}/ must never exist")
        for p in DIST.rglob("*"):
            if priv in p.relative_to(DIST).parts:
                failures.append(f"Privacy violation: private segment '{priv}' found in dist/{p.relative_to(DIST)}")
                break

    if (ROOT / ".git").exists():
        proc = subprocess.run(
            ["git", "-C", str(ROOT), "ls-files", "-z", "--", "raw", "vault"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
        if proc.returncode == 0:
            tracked = [item for item in proc.stdout.split("\0") if item]
            for item in tracked:
                failures.append(f"Privacy violation: '{item}' is tracked in git")

    if failures:
        print("Check FAILED:")
        for msg in failures:
            print(f"  [ERROR] {msg}")
        return 1

    print(
        f"Check PASSED: {len(html_files)} HTML pages, {checked_links} internal links/anchors verified, "
        f"TOML/graph valid, privacy firewall clean."
    )
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build Neoxone static site and Egregore knowledge graph.")
    parser.add_argument(
        "--check",
        action="store_true",
        help="Run offline integrity checks after building (internal links, anchors, wikilinks, clips, readings, graph, privacy).",
    )
    args = parser.parse_args(argv)
    diagnostics = build()
    if args.check:
        return run_check(diagnostics)
    return 0


if __name__ == "__main__":
    sys.exit(main())
