#!/usr/bin/env python3
"""
Neoxone Local Visual Crop Studio (Phase 3 — D-02, D-04, D-07).

Zero-npm localhost workbench (`http://127.0.0.1:8787`) powered by Python stdlib
`http.server` + Pillow:
  - Browse rendered private scans in `vault/pages/` or load AI proposal queues
    from `vault/proposals/*.json`.
  - Visually draw, move, resize, and keyboard-nudge crop boxes with zoom/fit.
  - Preview real-time Pillow Archival Paper Strip Cleanup (gentle scanner
    white-point leveling + adjustable reverse-page bleed-through suppression
    while preserving authentic ruled lines & crisp ink).
  - Enforce an explicit Privacy Approval gate (client + server) before exporting
    optimized WebP cutouts to `static/clips/<id>.webp` (max 1200px, quality 88)
    and cleanly upserting `[clips.<id>]` in `content/clips.toml`.

Run `python3 tools/studio.py --self-test` for an isolated automated verification
inside a temporary directory (zero writes to repo files).
"""

from __future__ import annotations

import argparse
import io
import json
import os
import re
import sys
import tempfile
import threading
import tomllib
import unicodedata
import urllib.parse
import urllib.request
import webbrowser
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from PIL import Image, ImageChops, ImageDraw, ImageEnhance, ImageFilter, ImageMath, ImageOps

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_VAULT_DIR = REPO_ROOT / "vault"
DEFAULT_CLIPS_DIR = REPO_ROOT / "static" / "clips"
DEFAULT_CLIPS_TOML = REPO_ROOT / "content" / "clips.toml"

CLIP_ID_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{1,80}$")
PAGE_NUM_RE = re.compile(r"(\d+)$")
TABLE_HEADER_RE = re.compile(r"^\s*\[([^\[\]]+)\]\s*(?:#.*)?$")

# Warm archival paper target white-point matching Neoxone Paper palette (#f8f4ea)
ARCHIVAL_PAPER_RGB = (248, 244, 234)


# ---------------------------------------------------------------------------
# TOML formatting & comment-preserving table upserter (stdlib tomllib checked)
# ---------------------------------------------------------------------------


def toml_escape_basic(value: str) -> str:
    out: list[str] = ['"']
    for ch in value:
        code = ord(ch)
        if ch == "\\":
            out.append("\\\\")
        elif ch == '"':
            out.append('\\"')
        elif ch == "\b":
            out.append("\\b")
        elif ch == "\t":
            out.append("\\t")
        elif ch == "\n":
            out.append("\\n")
        elif ch == "\f":
            out.append("\\f")
        elif ch == "\r":
            out.append("\\r")
        elif code < 0x20 or code == 0x7F:
            out.append(f"\\u{code:04x}")
        else:
            out.append(ch)
    out.append('"')
    return "".join(out)


def toml_format_string(value: str) -> str:
    text = value.replace("\r\n", "\n").replace("\r", "\n")
    if "\n" not in text:
        return toml_escape_basic(text)
    # Multiline basic string: escape backslashes, control chars, and triple quotes safely
    escaped = text.replace("\\", "\\\\")
    escaped = escaped.replace('"""', '""\\"')
    if escaped.endswith('"'):
        escaped = escaped[:-1] + '\\"'
    safe_chars: list[str] = []
    for ch in escaped:
        code = ord(ch)
        if ch == "\n" or ch == "\t" or (code >= 0x20 and code != 0x7F):
            safe_chars.append(ch)
        else:
            safe_chars.append(f"\\u{code:04x}")
    return '"""\n' + "".join(safe_chars) + '\n"""'


def toml_format_value(value: Any) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float):
        formatted = f"{value:.2f}".rstrip("0").rstrip(".")
        if "." not in formatted:
            formatted += ".0"
        return formatted
    if isinstance(value, str):
        return toml_format_string(value)
    if isinstance(value, list):
        return "[" + ", ".join(toml_format_value(v) for v in value) + "]"
    return toml_format_string(str(value))


def format_clip_toml_block(clip_id: str, fields: dict[str, Any]) -> str:
    lines = [f"[clips.{clip_id}]"]
    ordered_keys = [
        "image",
        "source_date",
        "lang",
        "transcription",
        "translation",
        "concepts",
        "tilt",
        "note",
    ]
    seen: set[str] = set()
    for key in ordered_keys:
        if key not in fields:
            continue
        val = fields[key]
        if key in ("translation", "note") and val == "":
            continue
        lines.append(f"{key} = {toml_format_value(val)}")
        seen.add(key)
    for key, val in fields.items():
        if key in seen:
            continue
        lines.append(f"{key} = {toml_format_value(val)}")
    return "\n".join(lines) + "\n"


def _strip_key_quotes(part: str) -> str:
    part = part.strip()
    if len(part) >= 2 and part[0] == part[-1] and part[0] in ('"', "'"):
        return part[1:-1]
    return part


def _header_matches_table(header_inner: str, section: str, entry_id: str) -> bool:
    # Split dotted table path outside quotes
    parts: list[str] = []
    cur: list[str] = []
    quote: str | None = None
    escaped = False
    for ch in header_inner.strip():
        if escaped:
            cur.append(ch)
            escaped = False
            continue
        if quote:
            cur.append(ch)
            if ch == "\\" and quote == '"':
                escaped = True
            elif ch == quote:
                quote = None
            continue
        if ch in ('"', "'"):
            quote = ch
            cur.append(ch)
        elif ch == ".":
            parts.append("".join(cur).strip())
            cur = []
        else:
            cur.append(ch)
    if cur:
        parts.append("".join(cur).strip())
    if len(parts) != 2:
        return False
    return _strip_key_quotes(parts[0]) == section and _strip_key_quotes(parts[1]) == entry_id


def _find_table_span(lines: list[str], section: str, entry_id: str) -> tuple[int, int] | None:
    """Locate line slice [start, end) of `[section.entry_id]`, skipping multiline strings."""
    in_multiline: str | None = None
    start_idx: int | None = None

    for idx, line in enumerate(lines):
        if in_multiline is not None:
            # Scan line for closing triple quotes
            pos = 0
            while pos < len(line):
                if in_multiline == '"""' and line[pos] == "\\":
                    pos += 2
                    continue
                if line.startswith(in_multiline, pos):
                    in_multiline = None
                    pos += 3
                    break
                pos += 1
            continue

        m = TABLE_HEADER_RE.match(line)
        if m:
            if start_idx is not None:
                return (start_idx, idx)
            if _header_matches_table(m.group(1), section, entry_id):
                start_idx = idx
            continue

        # Track opening/closing multiline strings on non-header lines (ignore comments)
        pos = 0
        in_single_quote: str | None = None
        while pos < len(line):
            ch = line[pos]
            if in_single_quote:
                if in_single_quote == '"' and ch == "\\":
                    pos += 2
                    continue
                if ch == in_single_quote:
                    in_single_quote = None
                pos += 1
                continue
            if ch == "#":
                break
            if line.startswith('"""', pos):
                # Check if closed on same line
                close_pos = pos + 3
                closed = False
                while close_pos < len(line):
                    if line[close_pos] == "\\":
                        close_pos += 2
                        continue
                    if line.startswith('"""', close_pos):
                        pos = close_pos + 3
                        closed = True
                        break
                    close_pos += 1
                if not closed:
                    in_multiline = '"""'
                    break
                continue
            if line.startswith("'''", pos):
                close_pos = line.find("'''", pos + 3)
                if close_pos == -1:
                    in_multiline = "'''"
                    break
                pos = close_pos + 3
                continue
            if ch in ('"', "'"):
                in_single_quote = ch
            pos += 1

    if start_idx is not None:
        return (start_idx, len(lines))
    return None


def upsert_clip_toml(
    toml_path: Path, clip_id: str, fields: dict[str, Any]
) -> tuple[bool, dict[str, Any]]:
    """
    Cleanly upsert `[clips.<clip_id>]` into `content/clips.toml`, preserving existing
    comments and entries. Validates the full file with `tomllib.loads` before atomic write.
    Returns `(was_updated, parsed_toml)`.
    """
    if toml_path.is_file():
        original = toml_path.read_text(encoding="utf-8")
        # Validate existing file before modifying
        tomllib.loads(original)
    else:
        original = (
            "# Neoxone Reusable Handwritten Clippings Registry (D-02, D-04, D-05)\n"
            "# Exported via tools/studio.py after explicit human privacy approval.\n\n"
            "[clips]\n"
        )

    block = format_clip_toml_block(clip_id, fields)
    lines = original.splitlines(keepends=True)
    span = _find_table_span(lines, "clips", clip_id)

    if span is not None:
        start, end = span
        # Keep a single trailing blank line if there are following tables
        replacement = block if end == len(lines) else block + "\n"
        new_text = "".join(lines[:start]) + replacement + "".join(lines[end:])
        updated = True
    else:
        prefix = original
        if prefix and not prefix.endswith("\n"):
            prefix += "\n"
        if prefix and not prefix.endswith("\n\n"):
            prefix += "\n"
        new_text = prefix + block
        updated = False

    # Hard validity gate before touching disk
    parsed = tomllib.loads(new_text)

    toml_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = toml_path.parent / f".{toml_path.name}.tmp"
    try:
        tmp_path.write_text(new_text, encoding="utf-8")
        os.replace(tmp_path, toml_path)
    finally:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)

    return (updated, parsed)


def load_existing_clips(toml_path: Path) -> dict[str, dict[str, Any]]:
    if not toml_path.is_file():
        return {}
    try:
        data = tomllib.loads(toml_path.read_text(encoding="utf-8"))
        clips = data.get("clips")
        if isinstance(clips, dict):
            return {k: v for k, v in clips.items() if isinstance(v, dict)}
    except (tomllib.TOMLDecodeError, OSError):
        pass
    return {}


# ---------------------------------------------------------------------------
# Archival Paper Strip Cleanup (Pillow C-accelerated pipeline — D-04)
# ---------------------------------------------------------------------------


def _percentile_from_histogram(hist: list[int], pct: float) -> int:
    total = sum(hist)
    if total <= 0:
        return 235
    target = total * max(0.0, min(1.0, pct))
    acc = 0
    for level, count in enumerate(hist):
        acc += count
        if acc >= target:
            return level
    return 255


def archival_strip_cleanup(
    img: Image.Image,
    *,
    box: tuple[float, float, float, float],
    max_width: int = 1200,
    cleanup: float = 0.45,
    crispness: float = 0.35,
    raw: bool = False,
) -> tuple[Image.Image, tuple[int, int]]:
    """
    Crop normalized `[x1, y1, x2, y2]` and perform gentle Archival Paper Strip Cleanup:
      1. Flat-field illumination leveling (neutralizes gray/yellow scanner casts and
         gutter shadows via downsampled MaxFilter + GaussianBlur background estimation).
      2. Saturation-aware highlight shoulder (suppresses faint gray reverse-page
         bleed-through near paper white while keeping ruled lines & crisp pen strokes).
      3. Gentle ink contrast & micro-sharpening.

    Returns `(processed_rgb_image, (crop_pixel_w, crop_pixel_h))`.
    """
    x1, y1, x2, y2 = box
    rgb = ImageOps.exif_transpose(img).convert("RGB")
    w, h = rgb.size

    px1 = max(0, min(w - 1, round(x1 * w)))
    py1 = max(0, min(h - 1, round(y1 * h)))
    px2 = max(px1 + 1, min(w, round(x2 * w)))
    py2 = max(py1 + 1, min(h, round(y2 * h)))

    crop = rgb.crop((px1, py1, px2, py2))
    orig_crop_size = crop.size

    if max_width > 0 and crop.width > max_width:
        new_h = max(1, round(crop.height * (max_width / crop.width)))
        crop = crop.resize((max_width, new_h), Image.Resampling.LANCZOS)

    cleanup = max(0.0, min(1.0, float(cleanup)))
    crispness = max(0.0, min(1.0, float(crispness)))

    if raw or (cleanup <= 0.001 and crispness <= 0.001):
        return (crop, orig_crop_size)

    cw, ch = crop.size
    result = crop

    if cleanup > 0.001:
        # 1. Estimate local paper illumination without thin ink strokes dragging it down
        small_w = max(24, cw // 6)
        small_h = max(24, ch // 6)
        bg_small = result.resize((small_w, small_h), Image.Resampling.BILINEAR)
        bg_small = bg_small.filter(ImageFilter.MaxFilter(size=7))
        bg_small = bg_small.filter(ImageFilter.GaussianBlur(radius=6))
        bg_map = bg_small.resize((cw, ch), Image.Resampling.BILINEAR)

        # Flat-field divide against warm archival paper white-point
        src_ch = result.split()
        bg_ch = bg_map.split()
        leveled_channels: list[Image.Image] = []
        for s_band, b_band, target_val in zip(src_ch, bg_ch, ARCHIVAL_PAPER_RGB):
            tv = int(target_val)
            leveled_band = ImageMath.lambda_eval(
                lambda d, tv=tv: d["convert"](
                    d["min"](d["max"]((d["a"] * tv) / d["max"](d["b"], 56), 0), 255),
                    "L",
                ),
                a=s_band,
                b=b_band,
            )
            leveled_channels.append(leveled_band)
        leveled = Image.merge("RGB", tuple(leveled_channels))

        # Blend raw and flat-fielded smoothly so authentic paper micro-grain stays alive
        level_alpha = 0.25 + 0.65 * cleanup
        result = Image.blend(result, leveled, level_alpha)

        # 2. Gentle reverse-page bleed-through suppression (saturation-protected shoulder)
        gray = result.convert("L")
        p88 = _percentile_from_histogram(gray.histogram(), 0.88)
        # Bleed-through sits in the soft gray band just below paper white
        band_span = max(14, int(18 + 56 * cleanup))
        bleed_low = max(135, min(p88 - 10, p88 - band_span))
        bleed_high = max(bleed_low + 8, min(250, p88 + 4))

        # Build smoothstep highlight shoulder LUT (0..255 alpha toward warm archival paper)
        max_pull = int(255 * (0.20 + 0.68 * cleanup))
        lum_lut: list[int] = []
        denom = float(bleed_high - bleed_low)
        for v in range(256):
            if v <= bleed_low:
                lum_lut.append(0)
            elif v >= bleed_high:
                lum_lut.append(max_pull)
            else:
                t = (v - bleed_low) / denom
                smooth = t * t * (3.0 - 2.0 * t)
                lum_lut.append(int(round(smooth * max_pull)))
        lum_mask = gray.point(lum_lut)

        # Protect chromatic elements (e.g. blue/cyan/pink ruled notebook lines or blue ink)
        r_b, g_b, b_b = result.split()
        max_rgb = ImageChops.lighter(ImageChops.lighter(r_b, g_b), b_b)
        min_rgb = ImageChops.darker(ImageChops.darker(r_b, g_b), b_b)
        chroma = ImageChops.subtract(max_rgb, min_rgb)
        # Chroma >= 28 is strongly protected; gray bleed-through (chroma < 12) is cleaned
        chroma_protect_lut = [
            255 if c <= 10 else (0 if c >= 34 else int(round(255 * (34 - c) / 24.0)))
            for c in range(256)
        ]
        neutral_mask = chroma.point(chroma_protect_lut)

        paper_mask = ImageMath.lambda_eval(
            lambda d: d["convert"]((d["a"] * d["b"]) / 255, "L"),
            a=lum_mask,
            b=neutral_mask,
        )
        paper_fill = Image.new("RGB", (cw, ch), ARCHIVAL_PAPER_RGB)
        result = Image.composite(paper_fill, result, paper_mask)

    if crispness > 0.001:
        result = ImageEnhance.Contrast(result).enhance(1.0 + 0.16 * crispness)
        result = result.filter(
            ImageFilter.UnsharpMask(
                radius=1.0,
                percent=int(25 + 75 * crispness),
                threshold=3,
            )
        )

    return (result, orig_crop_size)


# ---------------------------------------------------------------------------
# Vault & Proposal discovery (strictly read-only on vault/)
# ---------------------------------------------------------------------------


def slugify(text: str, max_len: int = 36) -> str:
    norm = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode("ascii")
    norm = re.sub(r"[^a-zA-Z0-9]+", "-", norm.lower()).strip("-")
    if len(norm) > max_len:
        norm = norm[:max_len].rstrip("-")
    return norm or "clip"


def parse_page_num(name: str) -> int:
    m = PAGE_NUM_RE.search(Path(name).stem)
    return int(m.group(1)) if m else 0


def safe_vault_file(vault_dir: Path, rel_path: str, *, allow_thumbs: bool = False) -> Path:
    """Resolve a relative image path strictly inside `vault/pages/` (or `vault/thumbs/`)."""
    cleaned = rel_path.strip().lstrip("/")
    if cleaned.startswith("vault/"):
        cleaned = cleaned[len("vault/") :]
    candidate = (vault_dir / cleaned).resolve()

    allowed_roots = [(vault_dir / "pages").resolve()]
    if allow_thumbs:
        allowed_roots.append((vault_dir / "thumbs").resolve())

    for root in allowed_roots:
        try:
            candidate.relative_to(root)
            if candidate.is_file():
                return candidate
        except ValueError:
            continue
    raise ValueError(f"Path is not an accessible file under vault/: {rel_path}")


def normalize_box(raw_box: Any) -> list[float]:
    default_box = [0.08, 0.12, 0.92, 0.42]
    if isinstance(raw_box, dict):
        keys = ("x1", "y1", "x2", "y2")
        if all(k in raw_box for k in keys):
            raw_box = [raw_box["x1"], raw_box["y1"], raw_box["x2"], raw_box["y2"]]
        elif all(k in raw_box for k in ("x", "y", "w", "h")):
            raw_box = [
                raw_box["x"],
                raw_box["y"],
                raw_box["x"] + raw_box["w"],
                raw_box["y"] + raw_box["h"],
            ]
    if not isinstance(raw_box, (list, tuple)) or len(raw_box) != 4:
        return default_box
    try:
        vals = [float(v) for v in raw_box]
    except (TypeError, ValueError):
        return default_box
    # If coordinates look like percentages (0..100), scale to 0..1
    if max(vals) > 1.0 and max(vals) <= 100.0:
        vals = [v / 100.0 for v in vals]
    x1, y1, x2, y2 = [max(0.0, min(1.0, v)) for v in vals]
    if x2 <= x1 + 0.01 or y2 <= y1 + 0.01:
        return default_box
    return [round(x1, 4), round(y1, 4), round(x2, 4), round(y2, 4)]


def _str_list(val: Any) -> list[str]:
    if isinstance(val, list):
        return [str(v).strip() for v in val if str(v).strip()]
    if isinstance(val, str) and val.strip():
        return [v.strip() for v in val.split(",") if v.strip()]
    return []


def discover_vault_pages(vault_dir: Path) -> list[dict[str, Any]]:
    pages_root = vault_dir / "pages"
    thumbs_root = vault_dir / "thumbs"
    index_path = vault_dir / "index.json"

    index_by_img: dict[str, dict[str, Any]] = {}
    index_by_doc_page: dict[tuple[str, int], dict[str, Any]] = {}
    if index_path.is_file():
        try:
            idx_data = json.loads(index_path.read_text(encoding="utf-8"))
            raw_pages = idx_data.get("pages") if isinstance(idx_data, dict) else []
            if isinstance(raw_pages, list):
                for rec in raw_pages:
                    if not isinstance(rec, dict):
                        continue
                    img_rel = str(rec.get("image") or "")
                    if img_rel:
                        index_by_img[img_rel] = rec
                        if img_rel.startswith("vault/"):
                            index_by_img[img_rel[len("vault/") :]] = rec
                    doc_id = str(rec.get("doc_id") or "")
                    pnum = rec.get("page")
                    if doc_id and isinstance(pnum, int):
                        index_by_doc_page[(doc_id, pnum)] = rec
        except (json.JSONDecodeError, OSError):
            pass

    pages: list[dict[str, Any]] = []
    if not pages_root.is_dir():
        return pages

    for doc_dir in sorted(
        d for d in pages_root.iterdir() if d.is_dir() and not d.name.startswith(".")
    ):
        doc_id = doc_dir.name
        pngs = sorted(doc_dir.glob("*.png"), key=lambda p: (parse_page_num(p.name), p.name))
        for idx, png in enumerate(pngs, start=1):
            pnum = parse_page_num(png.name) or idx
            rel_from_vault = f"pages/{doc_id}/{png.name}"
            full_rel = f"vault/{rel_from_vault}"
            thumb_file = thumbs_root / doc_id / f"{png.stem}.jpg"
            thumb_rel = (
                f"thumbs/{doc_id}/{png.stem}.jpg" if thumb_file.is_file() else rel_from_vault
            )

            meta = (
                index_by_doc_page.get((doc_id, pnum))
                or index_by_img.get(full_rel)
                or index_by_img.get(rel_from_vault)
                or {}
            )
            privacy_flags = _str_list(meta.get("privacy_flags"))
            if meta.get("privacy_flag") is True and "flagged" not in privacy_flags:
                privacy_flags.append("flagged")

            pages.append(
                {
                    "doc_id": doc_id,
                    "page": pnum,
                    "image": rel_from_vault,
                    "thumb": thumb_rel,
                    "dates": _str_list(meta.get("dates")),
                    "lang": str(meta.get("lang") or ""),
                    "themes": _str_list(meta.get("themes")),
                    "summary": str(meta.get("summary") or ""),
                    "privacy_flags": privacy_flags,
                    "segments": meta.get("segments")
                    if isinstance(meta.get("segments"), list)
                    else [],
                }
            )
    return pages


def _resolve_proposal_image(
    item: dict[str, Any],
    pages: list[dict[str, Any]],
    default_doc_id: str,
) -> str:
    raw_img = str(item.get("image") or item.get("page_image") or "").strip()
    if raw_img:
        if raw_img.startswith("vault/"):
            return raw_img[len("vault/") :]
        return raw_img.lstrip("/")

    doc_id = str(item.get("doc_id") or default_doc_id or "")
    page_val = item.get("page")
    page_num: int | None = None
    if isinstance(page_val, int):
        page_num = page_val
    elif isinstance(page_val, str) and page_val.strip().isdigit():
        page_num = int(page_val.strip())

    if page_num is not None:
        for p in pages:
            if p["page"] == page_num and (not doc_id or p["doc_id"] == doc_id):
                return p["image"]
        if doc_id:
            return f"pages/{doc_id}/page-{page_num:03d}.png"
    return ""


def _normalize_proposal_item(
    raw: dict[str, Any],
    *,
    pages: list[dict[str, Any]],
    default_doc_id: str,
    theme_concepts: list[str],
    fallback_idx: int,
) -> dict[str, Any]:
    image = _resolve_proposal_image(raw, pages, default_doc_id)
    page_num = raw.get("page")
    if not isinstance(page_num, int):
        page_num = parse_page_num(image) or fallback_idx

    raw_box = (
        raw.get("box")
        or raw.get("crop_box")
        or raw.get("crop")
        or raw.get("bbox")
        or raw.get("rect")
    )
    box = normalize_box(raw_box)

    source_date = str(raw.get("source_date") or raw.get("date") or "").strip()
    lang_raw = str(raw.get("lang") or raw.get("language") or "fr").strip().lower()
    lang = "en" if lang_raw.startswith("en") else "fr"

    transcription = str(
        raw.get("transcription")
        or raw.get("text")
        or raw.get("quote")
        or raw.get("excerpt")
        or ""
    ).strip()
    translation = str(
        raw.get("translation")
        or raw.get("en_gloss")
        or raw.get("gloss")
        or raw.get("en_translation")
        or ""
    ).strip()
    concepts = _str_list(raw.get("concepts") or raw.get("tags") or raw.get("themes"))
    if not concepts:
        concepts = list(theme_concepts)
    concepts = [slugify(c, 32) for c in concepts if c]

    note = str(raw.get("note") or raw.get("context") or raw.get("rationale") or "").strip()

    try:
        tilt = max(-1.2, min(1.2, float(raw.get("tilt", 0.0))))
    except (TypeError, ValueError):
        tilt = 0.0

    raw_id = str(raw.get("id") or raw.get("clip_id") or raw.get("slug") or "").strip()
    if raw_id and CLIP_ID_RE.match(raw_id.lower()):
        clip_id = raw_id.lower()
    else:
        date_part = re.sub(r"[^0-9-]", "", source_date)[:10] or "undated"
        seed_text = translation or transcription or f"p{page_num:03d}"
        clip_id = f"c-{date_part}-{slugify(seed_text, 28)}"
        if not CLIP_ID_RE.match(clip_id):
            clip_id = f"c-p{page_num:03d}-{fallback_idx:02d}"

    return {
        "id": clip_id,
        "image": image,
        "page": page_num,
        "box": box,
        "source_date": source_date,
        "lang": lang,
        "transcription": transcription,
        "translation": translation,
        "concepts": concepts,
        "tilt": round(tilt, 2),
        "note": note,
        "label": str(raw.get("label") or raw.get("title") or clip_id),
    }


def discover_proposals(vault_dir: Path, pages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Load and normalize proposal queues from `vault/proposals/*.json`."""
    proposals_dir = vault_dir / "proposals"
    if not proposals_dir.is_dir():
        return []

    default_doc_id = pages[0]["doc_id"] if pages else ""
    queues: list[dict[str, Any]] = []

    for json_path in sorted(proposals_dir.glob("*.json")):
        if json_path.name.startswith("."):
            continue
        try:
            payload = json.loads(json_path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            continue

        file_doc_id = (
            str(payload.get("doc_id") or default_doc_id)
            if isinstance(payload, dict)
            else default_doc_id
        )
        groups: list[dict[str, Any]] = []

        # Determine container shape flexibly (supports theme groups OR flat lists)
        raw_groups: Any = None
        if isinstance(payload, dict):
            for key in ("proposals", "themes", "folios", "clusters", "groups"):
                if isinstance(payload.get(key), list):
                    raw_groups = payload[key]
                    break
            if raw_groups is None:
                for key in ("extracts", "candidates", "clips", "items", "segments"):
                    if isinstance(payload.get(key), list):
                        raw_groups = [
                            {
                                "title": payload.get("title") or json_path.stem,
                                "summary": payload.get("summary") or "",
                                "era_span": payload.get("era_span") or "",
                                "concepts": payload.get("concepts") or [],
                                "extracts": payload[key],
                            }
                        ]
                        break
        elif isinstance(payload, list):
            if payload and isinstance(payload[0], dict) and any(
                k in payload[0]
                for k in ("extracts", "candidates", "clips", "items", "segments")
            ):
                raw_groups = payload
            else:
                raw_groups = [{"title": json_path.stem, "extracts": payload}]

        if not isinstance(raw_groups, list):
            continue

        for g_idx, g in enumerate(raw_groups, start=1):
            if not isinstance(g, dict):
                continue
            theme_concepts = _str_list(
                g.get("concepts") or g.get("suggested_concepts") or g.get("tags")
            )
            raw_items = (
                g.get("extracts")
                or g.get("candidates")
                or g.get("clips")
                or g.get("items")
                or g.get("segments")
                or []
            )
            # If the group itself looks like a single extract item
            if not raw_items and any(k in g for k in ("page", "image", "box", "crop")):
                raw_items = [g]

            items: list[dict[str, Any]] = []
            for i_idx, item in enumerate(raw_items, start=1):
                if not isinstance(item, dict):
                    continue
                items.append(
                    _normalize_proposal_item(
                        item,
                        pages=pages,
                        default_doc_id=str(g.get("doc_id") or file_doc_id),
                        theme_concepts=theme_concepts,
                        fallback_idx=i_idx,
                    )
                )

            if items:
                groups.append(
                    {
                        "id": str(g.get("id") or g.get("slug") or f"group-{g_idx}"),
                        "title": str(g.get("title") or g.get("theme") or f"Proposal {g_idx}"),
                        "summary": str(g.get("summary") or g.get("description") or ""),
                        "era_span": str(g.get("era_span") or g.get("date_span") or ""),
                        "concepts": [slugify(c, 32) for c in theme_concepts if c],
                        "items": items,
                    }
                )

        if groups:
            queues.append({"file": json_path.name, "groups": groups})

    return queues


# ---------------------------------------------------------------------------
# Studio Application Context & HTTP Server
# ---------------------------------------------------------------------------


class StudioContext:
    def __init__(self, vault_dir: Path, clips_dir: Path, clips_toml: Path) -> None:
        self.vault_dir = vault_dir.resolve()
        self.clips_dir = clips_dir.resolve()
        self.clips_toml = clips_toml.resolve()
        self.lock = threading.Lock()

    def get_state(self) -> dict[str, Any]:
        pages = discover_vault_pages(self.vault_dir)
        proposals = discover_proposals(self.vault_dir, pages)
        existing_clips = load_existing_clips(self.clips_toml)
        return {
            "pages": pages,
            "proposals": proposals,
            "exported_ids": sorted(existing_clips.keys()),
            "existing_clips": existing_clips,
        }

    def render_preview(self, payload: dict[str, Any]) -> tuple[bytes, dict[str, str]]:
        rel_image = str(payload.get("image") or "")
        img_path = safe_vault_file(self.vault_dir, rel_image, allow_thumbs=False)
        box = normalize_box(payload.get("box"))
        cleanup = float(payload.get("cleanup", 0.45))
        crispness = float(payload.get("crispness", 0.35))
        raw_mode = bool(payload.get("raw", False))

        with Image.open(img_path) as src:
            processed, (crop_w, crop_h) = archival_strip_cleanup(
                src,
                box=(box[0], box[1], box[2], box[3]),
                max_width=720,
                cleanup=cleanup,
                crispness=crispness,
                raw=raw_mode,
            )

        export_w = min(1200, crop_w)
        export_h = max(1, round(crop_h * (export_w / max(1, crop_w))))
        buf = io.BytesIO()
        processed.save(buf, format="WEBP", quality=86, method=4)
        headers = {
            "X-Crop-Width": str(crop_w),
            "X-Crop-Height": str(crop_h),
            "X-Export-Width": str(export_w),
            "X-Export-Height": str(export_h),
        }
        return (buf.getvalue(), headers)

    def export_clip(self, payload: dict[str, Any]) -> dict[str, Any]:
        # Hard Privacy Gate (D-02)
        if payload.get("privacy_approved") is not True:
            raise ValueError(
                "Privacy approval is mandatory. Check 'Privacy Approved' before exporting."
            )

        clip_id = str(payload.get("id") or "").strip().lower()
        if not CLIP_ID_RE.match(clip_id):
            raise ValueError(
                "Invalid clip id. Use lowercase letters, digits, hyphens, or underscores "
                "(e.g. c-2024-03-14-quiet-craft)."
            )

        rel_image = str(payload.get("image") or "").strip()
        if not rel_image:
            raise ValueError("Missing source page image.")
        img_path = safe_vault_file(self.vault_dir, rel_image, allow_thumbs=False)

        raw_box = payload.get("box")
        if not isinstance(raw_box, (list, tuple)) or len(raw_box) != 4:
            raise ValueError("Invalid crop box; expected [x1, y1, x2, y2].")
        x1, y1, x2, y2 = [float(v) for v in raw_box]
        if not (0.0 <= x1 < x2 <= 1.0 and 0.0 <= y1 < y2 <= 1.0):
            raise ValueError("Crop box coordinates must satisfy 0 <= x1 < x2 <= 1 and 0 <= y1 < y2 <= 1.")

        source_date = str(payload.get("source_date") or "").strip()
        if not source_date:
            raise ValueError("source_date is required (e.g. YYYY-MM-DD).")

        lang = str(payload.get("lang") or "").strip().lower()
        if lang not in ("fr", "en"):
            raise ValueError("lang must be 'fr' or 'en'.")

        transcription = str(payload.get("transcription") or "").strip()
        if not transcription:
            raise ValueError("transcription is required.")

        translation = str(payload.get("translation") or "").strip()
        note = str(payload.get("note") or "").strip()

        raw_concepts = payload.get("concepts", [])
        concepts = [slugify(c, 36) for c in _str_list(raw_concepts) if c.strip()]
        # Deduplicate while preserving order
        concepts = list(dict.fromkeys(concepts))

        try:
            tilt = float(payload.get("tilt", 0.0))
        except (TypeError, ValueError) as exc:
            raise ValueError("tilt must be a number between -1.2 and 1.2.") from exc
        if tilt < -1.2 or tilt > 1.2:
            raise ValueError("tilt must be within -1.2 to +1.2 degrees.")
        tilt = round(tilt, 2)

        cleanup = float(payload.get("cleanup", 0.45))
        crispness = float(payload.get("crispness", 0.35))
        raw_mode = bool(payload.get("raw", False))

        with Image.open(img_path) as src:
            processed, _ = archival_strip_cleanup(
                src,
                box=(x1, y1, x2, y2),
                max_width=1200,
                cleanup=cleanup,
                crispness=crispness,
                raw=raw_mode,
            )

        out_webp = (self.clips_dir / f"{clip_id}.webp").resolve()
        # Defensive check against path traversal
        out_webp.relative_to(self.clips_dir)

        with self.lock:
            self.clips_dir.mkdir(parents=True, exist_ok=True)
            tmp_webp = self.clips_dir / f".{clip_id}.webp.tmp"
            try:
                processed.save(tmp_webp, format="WEBP", quality=88, method=6)
                os.replace(tmp_webp, out_webp)
            finally:
                if tmp_webp.exists():
                    tmp_webp.unlink(missing_ok=True)

            fields: dict[str, Any] = {
                "image": f"/clips/{clip_id}.webp",
                "source_date": source_date,
                "lang": lang,
                "transcription": transcription,
                "translation": translation,
                "concepts": concepts,
                "tilt": tilt,
                "note": note,
            }
            updated, _ = upsert_clip_toml(self.clips_toml, clip_id, fields)

        return {
            "ok": True,
            "id": clip_id,
            "image": f"/clips/{clip_id}.webp",
            "width": processed.width,
            "height": processed.height,
            "bytes": out_webp.stat().st_size,
            "updated": updated,
        }


def make_handler(ctx: StudioContext) -> type[BaseHTTPRequestHandler]:
    class StudioHandler(BaseHTTPRequestHandler):
        def log_message(self, fmt: str, *args: Any) -> None:  # pragma: no cover - quiet stdout
            if os.environ.get("STUDIO_VERBOSE"):
                super().log_message(fmt, *args)

        def _send_bytes(
            self,
            status: int,
            content_type: str,
            body: bytes,
            extra_headers: dict[str, str] | None = None,
        ) -> None:
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            if extra_headers:
                for k, v in extra_headers.items():
                    self.send_header(k, v)
            self.end_headers()
            self.wfile.write(body)

        def _send_json(self, status: int, data: dict[str, Any]) -> None:
            raw = json.dumps(data, ensure_ascii=False).encode("utf-8")
            self._send_bytes(status, "application/json; charset=utf-8", raw)

        def _read_json(self) -> dict[str, Any]:
            length = int(self.headers.get("Content-Length") or "0")
            if length <= 0 or length > 2_000_000:
                raise ValueError("Invalid JSON request body size.")
            raw = self.rfile.read(length)
            data = json.loads(raw.decode("utf-8"))
            if not isinstance(data, dict):
                raise ValueError("JSON body must be an object.")
            return data

        def do_GET(self) -> None:
            parsed = urllib.parse.urlparse(self.path)
            path = parsed.path

            if path == "/" or path == "/index.html":
                self._send_bytes(
                    HTTPStatus.OK,
                    "text/html; charset=utf-8",
                    STUDIO_HTML.encode("utf-8"),
                )
                return

            if path == "/api/state":
                self._send_json(HTTPStatus.OK, ctx.get_state())
                return

            if path.startswith("/vault-file/"):
                rel = urllib.parse.unquote(path[len("/vault-file/") :])
                try:
                    file_path = safe_vault_file(ctx.vault_dir, rel, allow_thumbs=True)
                except ValueError:
                    self._send_json(HTTPStatus.NOT_FOUND, {"error": "File not found."})
                    return
                ext = file_path.suffix.lower()
                mime = (
                    "image/png"
                    if ext == ".png"
                    else ("image/jpeg" if ext in (".jpg", ".jpeg") else "image/webp")
                )
                self._send_bytes(HTTPStatus.OK, mime, file_path.read_bytes())
                return

            self._send_json(HTTPStatus.NOT_FOUND, {"error": "Unknown route."})

        def do_POST(self) -> None:
            parsed = urllib.parse.urlparse(self.path)
            path = parsed.path

            if path == "/api/preview":
                try:
                    payload = self._read_json()
                    img_bytes, extra_headers = ctx.render_preview(payload)
                except (ValueError, json.JSONDecodeError, OSError) as exc:
                    self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
                    return
                self._send_bytes(
                    HTTPStatus.OK, "image/webp", img_bytes, extra_headers=extra_headers
                )
                return

            if path == "/api/export":
                try:
                    payload = self._read_json()
                    result = ctx.export_clip(payload)
                except (ValueError, json.JSONDecodeError, tomllib.TOMLDecodeError, OSError) as exc:
                    self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
                    return
                self._send_json(HTTPStatus.OK, result)
                return

            self._send_json(HTTPStatus.NOT_FOUND, {"error": "Unknown route."})

    return StudioHandler


# ---------------------------------------------------------------------------
# Self-contained Neoxone Paper/Ink HTML5 + CSS + Vanilla JS Workbench UI
# ---------------------------------------------------------------------------

STUDIO_HTML = r"""<!DOCTYPE html>
<html lang="en" data-theme="light">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1" />
<title>Neoxone · Local Crop Studio</title>
<style>
  :root {
    --bg: #f5f1e8;
    --bg-elevated: #fbf8f1;
    --bg-subtle: #ece5d7;
    --bg-hover: #e5dccb;
    --ink: #1c1b18;
    --ink-soft: #4c473d;
    --ink-muted: #6a6357;
    --rule: #d8cebc;
    --rule-strong: #b8ab95;
    --accent: #1b5da8;
    --accent-hover: #144782;
    --accent-soft: rgba(27, 93, 168, 0.12);
    --stamp: #a43d27;
    --stamp-soft: rgba(164, 61, 39, 0.11);
    --ok: #266b41;
    --ok-soft: rgba(38, 107, 65, 0.12);
    --font-serif: "Charter", "Bitstream Charter", "Iowan Old Style", Georgia, serif;
    --font-sans: "Inter", system-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
    --font-mono: "IBM Plex Mono", "JetBrains Mono", ui-monospace, SFMono-Regular, Menlo, monospace;
    --radius: 3px;
  }
  [data-theme="dark"] {
    --bg: #141513;
    --bg-elevated: #1b1d1a;
    --bg-subtle: #232621;
    --bg-hover: #2b2f29;
    --ink: #eae4d7;
    --ink-soft: #bcb4a5;
    --ink-muted: #9e9687;
    --rule: #2e322c;
    --rule-strong: #494f45;
    --accent: #6da9ec;
    --accent-hover: #90c0f5;
    --accent-soft: rgba(109, 169, 236, 0.16);
    --stamp: #e0826b;
    --stamp-soft: rgba(224, 130, 107, 0.16);
    --ok: #6dc48c;
    --ok-soft: rgba(109, 196, 140, 0.14);
  }

  * { box-sizing: border-box; }
  html, body {
    margin: 0; height: 100%; overflow: hidden;
    background: var(--bg); color: var(--ink);
    font-family: var(--font-sans); font-size: 14px; line-height: 1.45;
  }
  .top-rule {
    height: 3px;
    background: linear-gradient(90deg, var(--ink) 0 68%, var(--accent) 68% 91%, var(--stamp) 91% 100%);
  }
  header {
    height: 48px; padding: 0 14px;
    display: flex; align-items: center; justify-content: space-between; gap: 12px;
    background: var(--bg-elevated); border-bottom: 1px solid var(--rule);
  }
  .brand { display: flex; align-items: center; gap: 10px; }
  .brand-title { font-family: var(--font-serif); font-weight: 700; font-size: 16px; letter-spacing: 0.01em; }
  .pill {
    font-family: var(--font-mono); font-size: 11px; padding: 2px 7px;
    border-radius: var(--radius); border: 1px solid var(--rule-strong);
    color: var(--ink-soft); background: var(--bg-subtle);
  }
  .pill-stamp { border-color: var(--stamp); color: var(--stamp); background: var(--stamp-soft); }
  .pill-ok { border-color: var(--ok); color: var(--ok); background: var(--ok-soft); }
  .header-actions { display: flex; align-items: center; gap: 8px; }

  button, input, select, textarea {
    font: inherit; color: var(--ink);
  }
  .btn {
    border: 1px solid var(--rule-strong); background: var(--bg-elevated);
    padding: 5px 10px; border-radius: var(--radius); cursor: pointer;
    font-size: 12.5px; transition: background 0.12s, border-color 0.12s;
  }
  .btn:hover:not(:disabled) { background: var(--bg-hover); }
  .btn:disabled { opacity: 0.45; cursor: not-allowed; }
  .btn-primary {
    background: var(--accent); border-color: var(--accent); color: #fff; font-weight: 600;
  }
  .btn-primary:hover:not(:disabled) { background: var(--accent-hover); border-color: var(--accent-hover); }
  .btn-sm { padding: 3px 8px; font-size: 11.5px; }
  .btn.active { background: var(--accent-soft); border-color: var(--accent); color: var(--accent); font-weight: 600; }

  .workspace {
    display: grid;
    grid-template-columns: 290px minmax(360px, 1fr) 400px;
    height: calc(100vh - 51px);
  }

  /* Left Sidebar */
  .sidebar {
    background: var(--bg-elevated); border-right: 1px solid var(--rule);
    display: flex; flex-direction: column; min-height: 0;
  }
  .tabs { display: grid; grid-template-columns: 1fr 1fr; border-bottom: 1px solid var(--rule); }
  .tab {
    border: 0; border-bottom: 2px solid transparent; background: transparent;
    padding: 10px 8px; cursor: pointer; font-weight: 600; font-size: 12.5px;
    color: var(--ink-muted);
  }
  .tab.active { color: var(--ink); border-bottom-color: var(--accent); background: var(--bg-subtle); }
  .sidebar-controls {
    padding: 8px 10px; border-bottom: 1px solid var(--rule);
    display: flex; flex-direction: column; gap: 6px;
  }
  .sidebar-list { flex: 1; overflow-y: auto; padding: 8px; display: flex; flex-direction: column; gap: 8px; }

  .page-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 8px; }
  .page-card {
    border: 1px solid var(--rule); border-radius: var(--radius); background: var(--bg);
    cursor: pointer; overflow: hidden; text-align: left; padding: 0;
    transition: border-color 0.12s, transform 0.12s;
  }
  .page-card:hover { border-color: var(--accent); }
  .page-card.active { border-color: var(--accent); box-shadow: 0 0 0 2px var(--accent-soft); }
  .page-card img { width: 100%; aspect-ratio: 3/4; object-fit: cover; display: block; background: var(--bg-subtle); }
  .page-card-meta { padding: 5px 6px; display: flex; justify-content: space-between; align-items: center; gap: 4px; }
  .page-num { font-family: var(--font-mono); font-size: 11px; font-weight: 600; }
  .flag-dot { width: 8px; height: 8px; border-radius: 50%; background: var(--stamp); display: inline-block; }

  .theme-group {
    border: 1px solid var(--rule); border-radius: var(--radius); background: var(--bg);
    overflow: hidden;
  }
  .theme-head {
    padding: 8px 10px; background: var(--bg-subtle); border-bottom: 1px solid var(--rule);
  }
  .theme-title { font-family: var(--font-serif); font-weight: 700; font-size: 13.5px; }
  .theme-sub { font-size: 11px; color: var(--ink-muted); margin-top: 2px; font-family: var(--font-mono); }
  .proposal-item {
    width: 100%; text-align: left; border: 0; border-bottom: 1px solid var(--rule);
    background: transparent; padding: 8px 10px; cursor: pointer; display: block;
  }
  .proposal-item:last-child { border-bottom: 0; }
  .proposal-item:hover { background: var(--bg-hover); }
  .proposal-item.active { background: var(--accent-soft); }
  .proposal-top { display: flex; justify-content: space-between; align-items: center; gap: 6px; font-family: var(--font-mono); font-size: 11px; color: var(--ink-muted); }
  .proposal-snippet { font-size: 12px; color: var(--ink); margin-top: 3px; display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden; }

  /* Center Canvas Stage */
  .stage {
    display: flex; flex-direction: column; min-width: 0; min-height: 0; background: var(--bg-subtle);
  }
  .stage-bar {
    padding: 7px 12px; background: var(--bg-elevated); border-bottom: 1px solid var(--rule);
    display: flex; align-items: center; justify-content: space-between; gap: 8px; flex-wrap: wrap;
  }
  .stage-bar-group { display: flex; align-items: center; gap: 6px; }
  .mono { font-family: var(--font-mono); font-size: 11.5px; color: var(--ink-soft); }
  .canvas-viewport {
    flex: 1; position: relative; overflow: hidden; cursor: crosshair; user-select: none;
    background-image: radial-gradient(var(--rule) 1px, transparent 1px);
    background-size: 18px 18px;
  }
  #crop-canvas { width: 100%; height: 100%; display: block; }
  .empty-state {
    position: absolute; inset: 0; display: flex; flex-direction: column;
    align-items: center; justify-content: center; text-align: center; padding: 24px;
    color: var(--ink-muted); pointer-events: none;
  }
  .stage-footer {
    padding: 5px 12px; border-top: 1px solid var(--rule); background: var(--bg-elevated);
    display: flex; justify-content: space-between; gap: 10px; font-size: 11.5px; color: var(--ink-muted);
  }

  /* Right Inspector Panel */
  .inspector {
    background: var(--bg-elevated); border-left: 1px solid var(--rule);
    overflow-y: auto; padding: 12px 14px; display: flex; flex-direction: column; gap: 12px;
  }
  .section-label {
    font-family: var(--font-mono); font-size: 11px; text-transform: uppercase;
    letter-spacing: 0.07em; color: var(--ink-muted); margin-bottom: 6px;
    display: flex; justify-content: space-between; align-items: center;
  }
  .preview-stage {
    border: 1px solid var(--rule); border-radius: var(--radius);
    padding: 16px; min-height: 150px;
    display: flex; align-items: center; justify-content: center;
    background: #f5f1e8; transition: background 0.15s; overflow: hidden;
  }
  .preview-stage.darkroom { background: #141513; }
  .preview-stage img {
    max-width: 100%; max-height: 210px; display: block;
    border: 1px solid rgba(28, 27, 24, 0.14);
    box-shadow: 0 6px 18px rgba(28, 27, 24, 0.14);
    transition: transform 0.12s ease, filter 0.15s ease;
  }
  .preview-stage.darkroom img {
    filter: invert(0.91) hue-rotate(180deg) contrast(0.94);
    border-color: rgba(234, 228, 215, 0.22);
    box-shadow: 0 8px 24px rgba(0, 0, 0, 0.55);
  }

  .slider-row { display: grid; grid-template-columns: 125px 1fr 42px; align-items: center; gap: 8px; font-size: 12px; }
  .slider-row input[type="range"] { width: 100%; accent-color: var(--accent); }

  .field { display: flex; flex-direction: column; gap: 4px; }
  .field-row { display: grid; grid-template-columns: 1fr 82px; gap: 8px; }
  .field label { font-size: 12px; font-weight: 600; color: var(--ink-soft); display: flex; justify-content: space-between; align-items: center; }
  .field input[type="text"], .field input[type="date"], .field select, .field textarea {
    width: 100%; padding: 6px 8px; border: 1px solid var(--rule-strong);
    border-radius: var(--radius); background: var(--bg); font-size: 13px;
  }
  .field textarea { resize: vertical; min-height: 58px; font-family: var(--font-serif); }
  .field input:focus, .field select:focus, .field textarea:focus {
    outline: 2px solid var(--accent-soft); border-color: var(--accent);
  }

  .privacy-box {
    border: 1.5px solid var(--stamp); background: var(--stamp-soft);
    border-radius: var(--radius); padding: 10px; display: flex; flex-direction: column; gap: 6px;
  }
  .privacy-check { display: flex; align-items: flex-start; gap: 8px; cursor: pointer; font-weight: 600; font-size: 12.5px; }
  .privacy-check input { margin-top: 2px; width: 16px; height: 16px; accent-color: var(--stamp); cursor: pointer; }
  .privacy-hint { font-size: 11.5px; color: var(--ink-soft); margin: 0; }

  .status-msg {
    font-size: 12px; padding: 8px 10px; border-radius: var(--radius); display: none;
  }
  .status-msg.show { display: block; }
  .status-msg.ok { background: var(--ok-soft); border: 1px solid var(--ok); color: var(--ok); }
  .status-msg.err { background: var(--stamp-soft); border: 1px solid var(--stamp); color: var(--stamp); }

  @media (max-width: 1120px) {
    .workspace { grid-template-columns: 240px 1fr 340px; }
  }
</style>
</head>
<body>
<div class="top-rule"></div>
<header>
  <div class="brand">
    <span class="brand-title">Neoxone · Crop Studio</span>
    <span class="pill pill-stamp">LOCAL FIREWALL · 127.0.0.1</span>
    <span class="pill" id="exported-count-pill">0 clips</span>
  </div>
  <div class="header-actions">
    <button class="btn btn-sm" id="btn-reload" title="Reload vault pages & proposals">Reload Vault</button>
    <button class="btn btn-sm" id="btn-theme" title="Switch Paper / Ink theme">Ink Mode</button>
  </div>
</header>

<div class="workspace">
  <!-- Left Sidebar -->
  <aside class="sidebar">
    <div class="tabs">
      <button class="tab active" id="tab-proposals" data-tab="proposals">Proposals (<span id="count-proposals">0</span>)</button>
      <button class="tab" id="tab-pages" data-tab="pages">Pages (<span id="count-pages">0</span>)</button>
    </div>

    <div class="sidebar-controls" id="controls-proposals">
      <select id="select-proposal-file" aria-label="Select proposal queue"></select>
    </div>

    <div class="sidebar-controls" id="controls-pages" style="display:none;">
      <select id="select-doc" aria-label="Select document"></select>
      <select id="select-page-filter" aria-label="Filter pages">
        <option value="all">All pages</option>
        <option value="annotated">Annotated only</option>
        <option value="unflagged">Hide privacy-flagged</option>
      </select>
    </div>

    <div class="sidebar-list" id="sidebar-list"></div>
  </aside>

  <!-- Center Canvas -->
  <main class="stage">
    <div class="stage-bar">
      <div class="stage-bar-group">
        <button class="btn btn-sm" id="btn-zoom-fit">Fit</button>
        <button class="btn btn-sm" id="btn-zoom-100">100%</button>
        <button class="btn btn-sm" id="btn-zoom-out">−</button>
        <button class="btn btn-sm" id="btn-zoom-in">+</button>
        <span class="mono" id="zoom-readout">100%</span>
      </div>
      <div class="stage-bar-group">
        <span class="mono" id="page-title-readout">No page selected</span>
        <button class="btn btn-sm" id="btn-reset-box">Reset Crop</button>
      </div>
    </div>

    <div class="canvas-viewport" id="canvas-viewport">
      <canvas id="crop-canvas"></canvas>
      <div class="empty-state" id="empty-state">
        <strong>Select a Vault Page or AI Proposal on the left</strong>
        <p>Drag on the page to frame a clean strip, resize with handles, review privacy, and export directly to <code>static/clips/</code> + <code>content/clips.toml</code>.</p>
      </div>
    </div>

    <div class="stage-footer">
      <span class="mono" id="box-readout">box: [0.000, 0.000, 0.000, 0.000]</span>
      <span>Drag to draw · Drag handles to resize · Space+drag to pan · Arrow keys to nudge</span>
    </div>
  </main>

  <!-- Right Archival Preview & Export Inspector -->
  <aside class="inspector">
    <div>
      <div class="section-label">
        <span>Archival Paper Strip Preview</span>
        <span class="mono" id="preview-dims">—</span>
      </div>
      <div style="display:flex; gap:6px; margin-bottom:8px;">
        <button class="btn btn-sm active" id="btn-mode-cleaned">Cleaned</button>
        <button class="btn btn-sm" id="btn-mode-raw">Raw Scan</button>
        <button class="btn btn-sm" id="btn-backdrop-toggle" style="margin-left:auto;">Darkroom Preview</button>
      </div>
      <div class="preview-stage" id="preview-stage">
        <img id="preview-img" alt="Archival strip preview" style="display:none;" />
        <span class="mono" id="preview-placeholder">Crop preview appears here</span>
      </div>
      <div style="display:flex; flex-direction:column; gap:6px; margin-top:8px;">
        <div class="slider-row">
          <label for="slider-cleanup">Bleed &amp; Cast</label>
          <input type="range" id="slider-cleanup" min="0" max="100" value="45" />
          <span class="mono" id="val-cleanup">45%</span>
        </div>
        <div class="slider-row">
          <label for="slider-crisp">Ink Crispness</label>
          <input type="range" id="slider-crisp" min="0" max="100" value="35" />
          <span class="mono" id="val-crisp">35%</span>
        </div>
      </div>
    </div>

    <div class="field">
      <label for="f-id">
        <span>Clip ID</span>
        <button type="button" class="btn btn-sm" id="btn-auto-id">Auto-ID</button>
      </label>
      <input type="text" id="f-id" placeholder="c-2024-03-14-attention-craft" autocomplete="off" />
    </div>

    <div class="field-row">
      <div class="field">
        <label for="f-date">Source Date</label>
        <input type="text" id="f-date" placeholder="YYYY-MM-DD" />
      </div>
      <div class="field">
        <label for="f-lang">Lang</label>
        <select id="f-lang">
          <option value="fr">fr</option>
          <option value="en">en</option>
        </select>
      </div>
    </div>

    <div class="slider-row">
      <label for="f-tilt">Card Tilt</label>
      <input type="range" id="f-tilt" min="-1.2" max="1.2" step="0.1" value="0" />
      <span class="mono" id="val-tilt">0.0°</span>
    </div>

    <div class="field">
      <label for="f-transcription">Transcription (original ink)</label>
      <textarea id="f-transcription" rows="3" placeholder="Exact handwritten text in original French or English..."></textarea>
    </div>

    <div class="field">
      <label for="f-translation">English Gloss / Translation <span class="mono" style="font-weight:400;">(optional for EN)</span></label>
      <textarea id="f-translation" rows="2" placeholder="Concise English gloss for French fragments..."></textarea>
    </div>

    <div class="field">
      <label for="f-concepts">Concepts (comma-separated slugs)</label>
      <input type="text" id="f-concepts" placeholder="analog, attention, simplicity" />
    </div>

    <div class="field">
      <label for="f-note">Editorial Note (optional)</label>
      <input type="text" id="f-note" placeholder="Context, notebook margin note, or provenance..." />
    </div>

    <div class="privacy-box">
      <label class="privacy-check">
        <input type="checkbox" id="f-privacy" />
        <span>Privacy Approved (no names / private identifiers)</span>
      </label>
      <p class="privacy-hint">Verify the preview contains zero personal names, addresses, or private diary identifiers before crossing into <code>static/clips/</code>.</p>
    </div>

    <button type="button" class="btn btn-primary" id="btn-export" disabled>
      Export WebP &amp; Upsert clips.toml
    </button>
    <div class="status-msg" id="status-msg" role="status"></div>
  </aside>
</div>

<script>
(() => {
  const state = {
    pages: [],
    proposals: [],
    exportedIds: new Set(),
    activeTab: "proposals",
    currentPage: null, // {image, doc_id, page, ...}
    currentImg: null,  // HTMLImageElement
    box: [0.08, 0.12, 0.92, 0.42],
    zoom: 1,
    panX: 0,
    panY: 0,
    rawPreview: false,
    darkroomPreview: false,
    dragMode: null, // 'draw' | 'move' | 'pan' | handle key
    dragStart: null,
    dragOrigBox: null,
    dragOrigPan: null,
    spaceDown: false,
    previewTimer: null,
    previewObjectUrl: null,
    activeProposalKey: null,
  };

  const $ = (id) => document.getElementById(id);
  const canvas = $("crop-canvas");
  const ctx = canvas.getContext("2d");
  const viewport = $("canvas-viewport");

  const HANDLES = [
    { key: "nw", fx: 0, fy: 0, cursor: "nwse-resize" },
    { key: "n",  fx: 0.5, fy: 0, cursor: "ns-resize" },
    { key: "ne", fx: 1, fy: 0, cursor: "nesw-resize" },
    { key: "e",  fx: 1, fy: 0.5, cursor: "ew-resize" },
    { key: "se", fx: 1, fy: 1, cursor: "nwse-resize" },
    { key: "s",  fx: 0.5, fy: 1, cursor: "ns-resize" },
    { key: "sw", fx: 0, fy: 1, cursor: "nesw-resize" },
    { key: "w",  fx: 0, fy: 0.5, cursor: "ew-resize" },
  ];

  function clamp(v, lo, hi) { return Math.max(lo, Math.min(hi, v)); }

  function slugify(text, maxLen = 28) {
    return (text || "")
      .normalize("NFKD").replace(/[\u0300-\u036f]/g, "")
      .toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, "")
      .slice(0, maxLen).replace(/-+$/g, "") || "clip";
  }

  function showStatus(msg, isError = false) {
    const el = $("status-msg");
    el.textContent = msg;
    el.className = "status-msg show " + (isError ? "err" : "ok");
  }

  function clearStatus() {
    const el = $("status-msg");
    el.className = "status-msg";
    el.textContent = "";
  }

  function updateExportReady() {
    const ok = Boolean(
      state.currentPage &&
      $("f-privacy").checked &&
      $("f-id").value.trim() &&
      $("f-date").value.trim() &&
      $("f-transcription").value.trim()
    );
    $("btn-export").disabled = !ok;
  }

  async function loadState() {
    const res = await fetch("/api/state");
    const data = await res.json();
    state.pages = data.pages || [];
    state.proposals = data.proposals || [];
    state.exportedIds = new Set(data.exported_ids || []);

    const totalProposalItems = state.proposals.reduce(
      (sum, q) => sum + q.groups.reduce((gs, g) => gs + g.items.length, 0), 0
    );
    $("count-proposals").textContent = String(totalProposalItems);
    $("count-pages").textContent = String(state.pages.length);
    $("exported-count-pill").textContent = `${state.exportedIds.size} clip${state.exportedIds.size === 1 ? "" : "s"}`;

    // Populate proposal file dropdown
    const pf = $("select-proposal-file");
    const prevPf = pf.value;
    pf.innerHTML = "";
    if (state.proposals.length === 0) {
      const opt = document.createElement("option");
      opt.value = "";
      opt.textContent = "No files in vault/proposals/";
      pf.appendChild(opt);
    } else {
      state.proposals.forEach((q) => {
        const opt = document.createElement("option");
        opt.value = q.file;
        opt.textContent = q.file;
        pf.appendChild(opt);
      });
      if (prevPf && state.proposals.some((q) => q.file === prevPf)) pf.value = prevPf;
    }

    // Populate doc dropdown
    const docs = [...new Set(state.pages.map((p) => p.doc_id))];
    const ds = $("select-doc");
    const prevDoc = ds.value;
    ds.innerHTML = "";
    const allOpt = document.createElement("option");
    allOpt.value = "";
    allOpt.textContent = `All documents (${docs.length})`;
    ds.appendChild(allOpt);
    docs.forEach((d) => {
      const opt = document.createElement("option");
      opt.value = d;
      opt.textContent = d;
      ds.appendChild(opt);
    });
    if (prevDoc && docs.includes(prevDoc)) ds.value = prevDoc;

    // Default to Pages tab if there are no proposals yet
    if (totalProposalItems === 0 && state.pages.length > 0 && state.activeTab === "proposals") {
      switchTab("pages");
    } else {
      renderSidebar();
    }
  }

  function switchTab(tab) {
    state.activeTab = tab;
    $("tab-proposals").classList.toggle("active", tab === "proposals");
    $("tab-pages").classList.toggle("active", tab === "pages");
    $("controls-proposals").style.display = tab === "proposals" ? "" : "none";
    $("controls-pages").style.display = tab === "pages" ? "" : "none";
    renderSidebar();
  }

  function renderSidebar() {
    const list = $("sidebar-list");
    list.innerHTML = "";

    if (state.activeTab === "proposals") {
      const file = $("select-proposal-file").value;
      const queue = state.proposals.find((q) => q.file === file) || state.proposals[0];
      if (!queue) {
        list.innerHTML = `<div class="mono" style="padding:12px;">No proposal JSON files found in <code>vault/proposals/</code>. Switch to <strong>Pages</strong> to browse raw page scans directly.</div>`;
        return;
      }
      queue.groups.forEach((group, gIdx) => {
        const card = document.createElement("div");
        card.className = "theme-group";
        const head = document.createElement("div");
        head.className = "theme-head";
        head.innerHTML = `<div class="theme-title"></div><div class="theme-sub"></div>`;
        head.querySelector(".theme-title").textContent = group.title;
        head.querySelector(".theme-sub").textContent =
          [group.era_span, `${group.items.length} extracts`].filter(Boolean).join(" · ");
        card.appendChild(head);

        group.items.forEach((item, iIdx) => {
          const key = `${queue.file}:${gIdx}:${iIdx}`;
          const btn = document.createElement("button");
          btn.type = "button";
          btn.className = "proposal-item" + (state.activeProposalKey === key ? " active" : "");
          const exported = state.exportedIds.has(item.id);
          btn.innerHTML = `
            <div class="proposal-top">
              <span>p.${String(item.page).padStart(3, "0")} · ${item.source_date || "undated"} · ${item.lang.toUpperCase()}</span>
              ${exported ? '<span class="pill pill-ok">EXPORTED</span>' : ""}
            </div>
            <div class="proposal-snippet"></div>
          `;
          btn.querySelector(".proposal-snippet").textContent = item.transcription || item.translation || item.id;
          btn.addEventListener("click", () => {
            state.activeProposalKey = key;
            loadProposalItem(item);
            renderSidebar();
          });
          card.appendChild(btn);
        });
        list.appendChild(card);
      });
      return;
    }

    // Pages tab
    const docFilter = $("select-doc").value;
    const modeFilter = $("select-page-filter").value;
    const filtered = state.pages.filter((p) => {
      if (docFilter && p.doc_id !== docFilter) return false;
      if (modeFilter === "annotated" && !(p.summary || p.themes.length || p.segments.length)) return false;
      if (modeFilter === "unflagged" && p.privacy_flags.length > 0) return false;
      return true;
    });

    if (filtered.length === 0) {
      list.innerHTML = `<div class="mono" style="padding:12px;">No rendered pages found in <code>vault/pages/</code>. Run <code>python3 tools/vault_ingest.py</code> first.</div>`;
      return;
    }

    const grid = document.createElement("div");
    grid.className = "page-grid";
    filtered.forEach((p) => {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "page-card" + (state.currentPage && state.currentPage.image === p.image ? " active" : "");
      const flagged = p.privacy_flags && p.privacy_flags.length > 0;
      btn.innerHTML = `
        <img loading="lazy" src="/vault-file/${encodeURIComponent(p.thumb).replace(/%2F/g, "/")}" alt="Page ${p.page}" />
        <div class="page-card-meta">
          <span class="page-num">p.${String(p.page).padStart(3, "0")}</span>
          <span class="mono" style="font-size:10px;">${(p.dates && p.dates[0]) || p.lang || ""}</span>
          ${flagged ? '<span class="flag-dot" title="Privacy flag present"></span>' : ""}
        </div>
      `;
      btn.addEventListener("click", () => {
        state.activeProposalKey = null;
        loadPage(p, [0.08, 0.12, 0.92, 0.42]);
        if (p.dates && p.dates[0] && !$("f-date").value) $("f-date").value = p.dates[0];
        if (p.lang === "fr" || p.lang === "en") $("f-lang").value = p.lang;
        $("f-privacy").checked = false;
        updateExportReady();
        renderSidebar();
      });
      grid.appendChild(btn);
    });
    list.appendChild(grid);
  }

  function loadProposalItem(item) {
    clearStatus();
    $("f-id").value = item.id || "";
    $("f-date").value = item.source_date || "";
    $("f-lang").value = item.lang === "en" ? "en" : "fr";
    $("f-transcription").value = item.transcription || "";
    $("f-translation").value = item.translation || "";
    $("f-concepts").value = (item.concepts || []).join(", ");
    $("f-note").value = item.note || "";
    $("f-tilt").value = String(item.tilt || 0);
    updateTiltDisplay();
    // Always require fresh human confirmation on every proposal!
    $("f-privacy").checked = false;
    updateExportReady();

    const matchedPage = state.pages.find((p) => p.image === item.image) || {
      image: item.image,
      page: item.page,
      doc_id: (item.image.split("/")[1] || "vault"),
    };
    loadPage(matchedPage, item.box || [0.08, 0.12, 0.92, 0.42]);
  }

  function loadPage(pageObj, initialBox) {
    state.currentPage = pageObj;
    state.box = initialBox ? [...initialBox] : [0.08, 0.12, 0.92, 0.42];
    $("page-title-readout").textContent = `${pageObj.doc_id} · p.${String(pageObj.page).padStart(3, "0")}`;
    $("empty-state").style.display = "none";
    updateExportReady();

    const img = new Image();
    img.onload = () => {
      state.currentImg = img;
      fitToViewport();
      draw();
      schedulePreview(20);
    };
    img.onerror = () => {
      showStatus(`Failed to load page image: ${pageObj.image}`, true);
    };
    img.src = "/vault-file/" + encodeURIComponent(pageObj.image).replace(/%2F/g, "/");
  }

  function resizeCanvas() {
    const rect = viewport.getBoundingClientRect();
    const dpr = window.devicePixelRatio || 1;
    canvas.width = Math.max(1, Math.round(rect.width * dpr));
    canvas.height = Math.max(1, Math.round(rect.height * dpr));
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    draw();
  }

  function fitToViewport() {
    if (!state.currentImg) return;
    const rect = viewport.getBoundingClientRect();
    const pad = 28;
    const scaleX = (rect.width - pad * 2) / state.currentImg.naturalWidth;
    const scaleY = (rect.height - pad * 2) / state.currentImg.naturalHeight;
    state.zoom = Math.max(0.05, Math.min(2.5, Math.min(scaleX, scaleY)));
    state.panX = (rect.width - state.currentImg.naturalWidth * state.zoom) / 2;
    state.panY = (rect.height - state.currentImg.naturalHeight * state.zoom) / 2;
    updateZoomReadout();
    draw();
  }

  function updateZoomReadout() {
    $("zoom-readout").textContent = `${Math.round(state.zoom * 100)}%`;
  }

  function imgToScreen(nx, ny) {
    const iw = state.currentImg.naturalWidth;
    const ih = state.currentImg.naturalHeight;
    return [state.panX + nx * iw * state.zoom, state.panY + ny * ih * state.zoom];
  }

  function screenToImg(sx, sy) {
    const iw = state.currentImg.naturalWidth;
    const ih = state.currentImg.naturalHeight;
    return [(sx - state.panX) / (iw * state.zoom), (sy - state.panY) / (ih * state.zoom)];
  }

  function draw() {
    const rect = viewport.getBoundingClientRect();
    ctx.clearRect(0, 0, rect.width, rect.height);
    if (!state.currentImg) return;

    const iw = state.currentImg.naturalWidth;
    const ih = state.currentImg.naturalHeight;
    const dw = iw * state.zoom;
    const dh = ih * state.zoom;

    ctx.save();
    ctx.shadowColor = "rgba(0,0,0,0.18)";
    ctx.shadowBlur = 16;
    ctx.drawImage(state.currentImg, state.panX, state.panY, dw, dh);
    ctx.restore();

    const [x1, y1, x2, y2] = state.box;
    const [sx1, sy1] = imgToScreen(x1, y1);
    const [sx2, sy2] = imgToScreen(x2, y2);
    const bw = sx2 - sx1;
    const bh = sy2 - sy1;

    // Dim outside crop rectangle (clamped to page image bounds)
    ctx.save();
    ctx.beginPath();
    ctx.rect(state.panX, state.panY, dw, dh);
    ctx.clip();
    ctx.fillStyle = "rgba(20, 21, 19, 0.48)";
    ctx.beginPath();
    ctx.rect(state.panX, state.panY, dw, dh);
    ctx.rect(sx1, sy1, bw, bh);
    ctx.fill("evenodd");
    ctx.restore();

    // Crop border + subtle thirds guide
    const accent = getComputedStyle(document.documentElement).getPropertyValue("--accent").trim() || "#1b5da8";
    ctx.save();
    ctx.strokeStyle = "rgba(255,255,255,0.45)";
    ctx.lineWidth = 1;
    ctx.setLineDash([4, 4]);
    ctx.beginPath();
    ctx.moveTo(sx1 + bw / 3, sy1); ctx.lineTo(sx1 + bw / 3, sy2);
    ctx.moveTo(sx1 + (2 * bw) / 3, sy1); ctx.lineTo(sx1 + (2 * bw) / 3, sy2);
    ctx.moveTo(sx1, sy1 + bh / 3); ctx.lineTo(sx2, sy1 + bh / 3);
    ctx.moveTo(sx1, sy1 + (2 * bh) / 3); ctx.lineTo(sx2, sy1 + (2 * bh) / 3);
    ctx.stroke();
    ctx.setLineDash([]);

    ctx.strokeStyle = accent;
    ctx.lineWidth = 2;
    ctx.strokeRect(sx1, sy1, bw, bh);

    // 8 Resize Handles
    HANDLES.forEach((h) => {
      const hx = sx1 + bw * h.fx;
      const hy = sy1 + bh * h.fy;
      ctx.fillStyle = "#ffffff";
      ctx.strokeStyle = accent;
      ctx.lineWidth = 2;
      ctx.fillRect(hx - 4.5, hy - 4.5, 9, 9);
      ctx.strokeRect(hx - 4.5, hy - 4.5, 9, 9);
    });
    ctx.restore();

    const pxW = Math.round((x2 - x1) * iw);
    const pxH = Math.round((y2 - y1) * ih);
    $("box-readout").textContent =
      `box: [${x1.toFixed(3)}, ${y1.toFixed(3)}, ${x2.toFixed(3)}, ${y2.toFixed(3)}] · ${pxW}×${pxH}px`;
  }

  function hitTest(sx, sy) {
    if (!state.currentImg) return null;
    const [x1, y1, x2, y2] = state.box;
    const [sx1, sy1] = imgToScreen(x1, y1);
    const [sx2, sy2] = imgToScreen(x2, y2);
    const bw = sx2 - sx1;
    const bh = sy2 - sy1;
    for (const h of HANDLES) {
      const hx = sx1 + bw * h.fx;
      const hy = sy1 + bh * h.fy;
      if (Math.abs(sx - hx) <= 8 && Math.abs(sy - hy) <= 8) return h;
    }
    if (sx >= sx1 && sx <= sx2 && sy >= sy1 && sy <= sy2) {
      return { key: "move", cursor: "move" };
    }
    return null;
  }

  canvas.addEventListener("pointerdown", (e) => {
    if (!state.currentImg) return;
    canvas.setPointerCapture(e.pointerId);
    const rect = canvas.getBoundingClientRect();
    const sx = e.clientX - rect.left;
    const sy = e.clientY - rect.top;

    if (e.button === 1 || state.spaceDown) {
      state.dragMode = "pan";
      state.dragStart = [sx, sy];
      state.dragOrigPan = [state.panX, state.panY];
      return;
    }

    const hit = hitTest(sx, sy);
    if (hit) {
      state.dragMode = hit.key;
      state.dragStart = screenToImg(sx, sy);
      state.dragOrigBox = [...state.box];
    } else {
      const [nx, ny] = screenToImg(sx, sy);
      const cx = clamp(nx, 0, 1);
      const cy = clamp(ny, 0, 1);
      state.dragMode = "draw";
      state.dragStart = [cx, cy];
      state.box = [cx, cy, cx, cy];
    }
  });

  canvas.addEventListener("pointermove", (e) => {
    if (!state.currentImg) return;
    const rect = canvas.getBoundingClientRect();
    const sx = e.clientX - rect.left;
    const sy = e.clientY - rect.top;

    if (!state.dragMode) {
      if (state.spaceDown) {
        viewport.style.cursor = "grab";
      } else {
        const hit = hitTest(sx, sy);
        viewport.style.cursor = hit ? hit.cursor : "crosshair";
      }
      return;
    }

    if (state.dragMode === "pan") {
      state.panX = state.dragOrigPan[0] + (sx - state.dragStart[0]);
      state.panY = state.dragOrigPan[1] + (sy - state.dragStart[1]);
      draw();
      return;
    }

    const [nx, ny] = screenToImg(sx, sy);
    const minSpan = 0.015;

    if (state.dragMode === "draw") {
      const [ax, ay] = state.dragStart;
      const bx = clamp(nx, 0, 1);
      const by = clamp(ny, 0, 1);
      state.box = [Math.min(ax, bx), Math.min(ay, by), Math.max(ax, bx), Math.max(ay, by)];
    } else if (state.dragMode === "move") {
      const dx = nx - state.dragStart[0];
      const dy = ny - state.dragStart[1];
      const [ox1, oy1, ox2, oy2] = state.dragOrigBox;
      const w = ox2 - ox1;
      const h = oy2 - oy1;
      const x1 = clamp(ox1 + dx, 0, 1 - w);
      const y1 = clamp(oy1 + dy, 0, 1 - h);
      state.box = [x1, y1, x1 + w, y1 + h];
    } else {
      let [x1, y1, x2, y2] = state.dragOrigBox;
      if (state.dragMode.includes("w")) x1 = clamp(nx, 0, x2 - minSpan);
      if (state.dragMode.includes("e")) x2 = clamp(nx, x1 + minSpan, 1);
      if (state.dragMode.includes("n")) y1 = clamp(ny, 0, y2 - minSpan);
      if (state.dragMode.includes("s")) y2 = clamp(ny, y1 + minSpan, 1);
      state.box = [x1, y1, x2, y2];
    }
    draw();
    schedulePreview(140);
  });

  canvas.addEventListener("pointerup", () => {
    if (!state.dragMode) return;
    const mode = state.dragMode;
    state.dragMode = null;
    // Prevent accidental zero-size click-draw
    if (mode === "draw" && (state.box[2] - state.box[0] < 0.015 || state.box[3] - state.box[1] < 0.015)) {
      state.box = [0.08, 0.12, 0.92, 0.42];
    }
    draw();
    if (mode !== "pan") schedulePreview(10);
  });

  viewport.addEventListener("wheel", (e) => {
    if (!state.currentImg) return;
    e.preventDefault();
    const rect = viewport.getBoundingClientRect();
    const mx = e.clientX - rect.left;
    const my = e.clientY - rect.top;
    const factor = e.deltaY < 0 ? 1.12 : 0.89;
    const newZoom = clamp(state.zoom * factor, 0.1, 4.0);
    state.panX = mx - ((mx - state.panX) * newZoom) / state.zoom;
    state.panY = my - ((my - state.panY) * newZoom) / state.zoom;
    state.zoom = newZoom;
    updateZoomReadout();
    draw();
  }, { passive: false });

  window.addEventListener("keydown", (e) => {
    if (e.code === "Space" && document.activeElement.tagName !== "INPUT" && document.activeElement.tagName !== "TEXTAREA") {
      state.spaceDown = true;
      viewport.style.cursor = "grab";
    }
    if (!state.currentImg) return;
    if (["INPUT", "TEXTAREA", "SELECT"].includes(document.activeElement.tagName)) return;
    const step = (e.shiftKey ? 5 : 1) / Math.max(state.currentImg.naturalWidth, 1000);
    let [x1, y1, x2, y2] = state.box;
    const w = x2 - x1;
    const h = y2 - y1;
    let moved = false;
    if (e.key === "ArrowLeft")  { x1 = clamp(x1 - step, 0, 1 - w); x2 = x1 + w; moved = true; }
    if (e.key === "ArrowRight") { x1 = clamp(x1 + step, 0, 1 - w); x2 = x1 + w; moved = true; }
    if (e.key === "ArrowUp")    { y1 = clamp(y1 - step, 0, 1 - h); y2 = y1 + h; moved = true; }
    if (e.key === "ArrowDown")  { y1 = clamp(y1 + step, 0, 1 - h); y2 = y1 + h; moved = true; }
    if (moved) {
      e.preventDefault();
      state.box = [x1, y1, x2, y2];
      draw();
      schedulePreview(120);
    }
  });
  window.addEventListener("keyup", (e) => {
    if (e.code === "Space") { state.spaceDown = false; viewport.style.cursor = "crosshair"; }
  });

  function schedulePreview(delayMs = 120) {
    if (!state.currentPage) return;
    clearTimeout(state.previewTimer);
    state.previewTimer = setTimeout(fetchPreview, delayMs);
  }

  async function fetchPreview() {
    if (!state.currentPage) return;
    try {
      const res = await fetch("/api/preview", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          image: state.currentPage.image,
          box: state.box,
          cleanup: Number($("slider-cleanup").value) / 100,
          crispness: Number($("slider-crisp").value) / 100,
          raw: state.rawPreview,
        }),
      });
      if (!res.ok) return;
      const ew = res.headers.get("X-Export-Width");
      const eh = res.headers.get("X-Export-Height");
      if (ew && eh) $("preview-dims").textContent = `export: ${ew}×${eh}px`;
      const blob = await res.blob();
      if (state.previewObjectUrl) URL.revokeObjectURL(state.previewObjectUrl);
      state.previewObjectUrl = URL.createObjectURL(blob);
      const img = $("preview-img");
      img.src = state.previewObjectUrl;
      img.style.display = "block";
      $("preview-placeholder").style.display = "none";
      updateTiltDisplay();
    } catch (_) {
      // transient abort/error ignored during fast drags
    }
  }

  function updateTiltDisplay() {
    const tilt = Number($("f-tilt").value);
    $("val-tilt").textContent = `${tilt.toFixed(1)}°`;
    $("preview-img").style.transform = `rotate(${tilt}deg)`;
  }

  async function handleExport() {
    clearStatus();
    if (!$("f-privacy").checked) {
      showStatus("Check 'Privacy Approved' before exporting.", true);
      return;
    }
    $("btn-export").disabled = true;
    try {
      const concepts = $("f-concepts").value.split(",").map((s) => s.trim()).filter(Boolean);
      const res = await fetch("/api/export", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          image: state.currentPage.image,
          box: state.box,
          cleanup: Number($("slider-cleanup").value) / 100,
          crispness: Number($("slider-crisp").value) / 100,
          raw: state.rawPreview,
          id: $("f-id").value.trim(),
          source_date: $("f-date").value.trim(),
          lang: $("f-lang").value,
          transcription: $("f-transcription").value.trim(),
          translation: $("f-translation").value.trim(),
          concepts,
          tilt: Number($("f-tilt").value),
          note: $("f-note").value.trim(),
          privacy_approved: $("f-privacy").checked,
        }),
      });
      const data = await res.json();
      if (!res.ok) {
        showStatus(data.error || "Export failed.", true);
      } else {
        const kb = (data.bytes / 1024).toFixed(1);
        const verb = data.updated ? "Updated" : "Exported";
        showStatus(
          `${verb} static${data.image} (${kb} KB, ${data.width}×${data.height}px) and upserted [clips.${data.id}] in content/clips.toml.`,
          false
        );
        state.exportedIds.add(data.id);
        $("exported-count-pill").textContent = `${state.exportedIds.size} clip${state.exportedIds.size === 1 ? "" : "s"}`;
        renderSidebar();
      }
    } catch (err) {
      showStatus(String(err), true);
    } finally {
      updateExportReady();
    }
  }

  // Wire controls
  $("tab-proposals").addEventListener("click", () => switchTab("proposals"));
  $("tab-pages").addEventListener("click", () => switchTab("pages"));
  $("select-proposal-file").addEventListener("change", renderSidebar);
  $("select-doc").addEventListener("change", renderSidebar);
  $("select-page-filter").addEventListener("change", renderSidebar);
  $("btn-reload").addEventListener("click", loadState);

  $("btn-theme").addEventListener("click", () => {
    const html = document.documentElement;
    const dark = html.getAttribute("data-theme") === "dark";
    html.setAttribute("data-theme", dark ? "light" : "dark");
    $("btn-theme").textContent = dark ? "Ink Mode" : "Paper Mode";
    draw();
  });

  $("btn-zoom-fit").addEventListener("click", fitToViewport);
  $("btn-zoom-100").addEventListener("click", () => {
    if (!state.currentImg) return;
    state.zoom = 1;
    updateZoomReadout();
    draw();
  });
  $("btn-zoom-in").addEventListener("click", () => {
    if (!state.currentImg) return;
    state.zoom = clamp(state.zoom * 1.2, 0.1, 4.0);
    updateZoomReadout();
    draw();
  });
  $("btn-zoom-out").addEventListener("click", () => {
    if (!state.currentImg) return;
    state.zoom = clamp(state.zoom * 0.82, 0.1, 4.0);
    updateZoomReadout();
    draw();
  });
  $("btn-reset-box").addEventListener("click", () => {
    state.box = [0.08, 0.12, 0.92, 0.42];
    draw();
    schedulePreview(20);
  });

  $("btn-mode-cleaned").addEventListener("click", () => {
    state.rawPreview = false;
    $("btn-mode-cleaned").classList.add("active");
    $("btn-mode-raw").classList.remove("active");
    schedulePreview(10);
  });
  $("btn-mode-raw").addEventListener("click", () => {
    state.rawPreview = true;
    $("btn-mode-raw").classList.add("active");
    $("btn-mode-cleaned").classList.remove("active");
    schedulePreview(10);
  });
  $("btn-backdrop-toggle").addEventListener("click", () => {
    state.darkroomPreview = !state.darkroomPreview;
    $("preview-stage").classList.toggle("darkroom", state.darkroomPreview);
    $("btn-backdrop-toggle").classList.toggle("active", state.darkroomPreview);
    $("btn-backdrop-toggle").textContent = state.darkroomPreview ? "Paper Preview" : "Darkroom Preview";
  });

  $("slider-cleanup").addEventListener("input", () => {
    $("val-cleanup").textContent = `${$("slider-cleanup").value}%`;
    schedulePreview(100);
  });
  $("slider-crisp").addEventListener("input", () => {
    $("val-crisp").textContent = `${$("slider-crisp").value}%`;
    schedulePreview(100);
  });
  $("f-tilt").addEventListener("input", updateTiltDisplay);

  $("btn-auto-id").addEventListener("click", () => {
    const datePart = ($("f-date").value.trim().replace(/[^0-9-]/g, "").slice(0, 10)) || "undated";
    const seed = $("f-translation").value.trim() || $("f-transcription").value.trim() || "note";
    $("f-id").value = `c-${datePart}-${slugify(seed, 26)}`;
    updateExportReady();
  });

  ["f-id", "f-date", "f-transcription", "f-privacy"].forEach((id) => {
    $(id).addEventListener("input", updateExportReady);
    $(id).addEventListener("change", updateExportReady);
  });
  $("btn-export").addEventListener("click", handleExport);

  window.addEventListener("resize", resizeCanvas);
  resizeCanvas();
  loadState();
})();
</script>
</body>
</html>
"""


# ---------------------------------------------------------------------------
# Isolated Self-Test (`python3 tools/studio.py --self-test`)
# ---------------------------------------------------------------------------


def _make_synthetic_notebook_scan(width: int = 1600, height: int = 1100) -> Image.Image:
    """Create a realistic synthetic notebook scan with scanner cast, bleed-through, ruled lines & ink."""
    img = Image.new("RGB", (width, height), (218, 212, 198))
    draw = ImageDraw.Draw(img)

    # Subtle scanner shadow along left gutter
    for x in range(0, 260, 4):
        shade = int(178 + (x / 260) * 40)
        draw.rectangle([x, 0, x + 4, height], fill=(shade, shade - 5, shade - 14))

    # Faint gray reverse-page bleed-through smudges
    for y in range(180, 920, 68):
        draw.rectangle([240, y, 1360, y + 18], fill=(199, 196, 189))

    # Pale blue ruled notebook lines
    for y in range(120, 1020, 52):
        draw.line([(80, y), (width - 80, y)], fill=(154, 178, 206), width=2)

    # Crisp dark pen handwriting strokes
    for row in range(220, 820, 104):
        for seg in range(200, 1340, 90):
            draw.line([(seg, row), (seg + 54, row - 10), (seg + 72, row + 6)], fill=(28, 34, 48), width=5)

    return img


def run_self_test() -> int:
    """
    Run automated Pillow archival-strip crop + TOML roundtrip + HTTP API test
    inside a temporary directory (zero writes to repo files).
    """
    with tempfile.TemporaryDirectory(prefix="neoxone-studio-selftest-") as tmp_str:
        tmp = Path(tmp_str)
        vault_dir = tmp / "vault"
        pages_dir = vault_dir / "pages" / "test-notebook"
        thumbs_dir = vault_dir / "thumbs" / "test-notebook"
        proposals_dir = vault_dir / "proposals"
        clips_dir = tmp / "static" / "clips"
        clips_toml = tmp / "content" / "clips.toml"

        pages_dir.mkdir(parents=True)
        thumbs_dir.mkdir(parents=True)
        proposals_dir.mkdir(parents=True)
        clips_toml.parent.mkdir(parents=True)

        # 1. Generate synthetic scan + thumb + proposal queue
        scan_path = pages_dir / "page-001.png"
        scan_img = _make_synthetic_notebook_scan()
        scan_img.save(scan_path, format="PNG")
        scan_img.resize((400, 275), Image.Resampling.LANCZOS).save(
            thumbs_dir / "page-001.jpg", format="JPEG", quality=80
        )

        proposal_payload = {
            "proposals": [
                {
                    "title": "Quiet Craft & Attention",
                    "era_span": "2023–2025",
                    "concepts": ["analog", "attention"],
                    "extracts": [
                        {
                            "id": "c-2024-06-15-test-strip",
                            "page": 1,
                            "box": [0.1, 0.15, 0.9, 0.75],
                            "source_date": "2024-06-15",
                            "lang": "fr",
                            "transcription": "L'outil s'efface.\n\"La pensée demeure.\"",
                            "translation": "The tool fades away. Thought remains.",
                            "concepts": ["analog", "attention"],
                            "tilt": -0.4,
                            "note": "Self-test synthetic extract",
                        }
                    ],
                }
            ]
        }
        (proposals_dir / "sample-queue.json").write_text(
            json.dumps(proposal_payload, indent=2), encoding="utf-8"
        )

        # 2. Seed clips.toml with comments and an existing entry
        clips_toml.write_text(
            "# Existing header comment — must survive upsert\n\n"
            "[clips.c-2023-01-01-existing]\n"
            'image = "/clips/c-2023-01-01-existing.webp"\n'
            'source_date = "2023-01-01"\n'
            'lang = "en"\n'
            'transcription = "Keep existing entries intact."\n'
            'concepts = ["analog"]\n'
            "tilt = 0.2\n",
            encoding="utf-8",
        )

        # 3. Direct Pillow archival cleanup check (leveling + width cap + bleed lift)
        cleaned, orig_size = archival_strip_cleanup(
            scan_img,
            box=(0.05, 0.1, 0.95, 0.85),
            max_width=1200,
            cleanup=0.55,
            crispness=0.4,
        )
        assert orig_size == (1440, 825), f"Unexpected crop size: {orig_size}"
        assert cleaned.width == 1200, f"Expected max_width clamp 1200, got {cleaned.width}"
        # Verify white-point brightened compared to raw scan background
        raw_crop, _ = archival_strip_cleanup(
            scan_img, box=(0.05, 0.1, 0.95, 0.85), max_width=1200, raw=True
        )
        raw_p85 = _percentile_from_histogram(raw_crop.convert("L").histogram(), 0.85)
        clean_p85 = _percentile_from_histogram(cleaned.convert("L").histogram(), 0.85)
        assert clean_p85 > raw_p85, (
            f"Expected archival leveling to brighten paper white-point ({clean_p85} <= {raw_p85})"
        )

        # 4. Spin up live ephemeral HTTP server on port 0 to test full API stack
        ctx = StudioContext(vault_dir, clips_dir, clips_toml)
        server = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(ctx))
        port = server.server_address[1]
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()

        try:
            base = f"http://127.0.0.1:{port}"

            # GET / (UI HTML)
            with urllib.request.urlopen(f"{base}/") as resp:
                html = resp.read().decode("utf-8")
                assert resp.status == 200 and "Privacy Approved" in html

            # GET /api/state (pages + proposals)
            with urllib.request.urlopen(f"{base}/api/state") as resp:
                st = json.loads(resp.read().decode("utf-8"))
                assert len(st["pages"]) == 1
                assert len(st["proposals"]) == 1
                assert st["proposals"][0]["groups"][0]["items"][0]["id"] == "c-2024-06-15-test-strip"

            # POST /api/preview
            preview_req = urllib.request.Request(
                f"{base}/api/preview",
                data=json.dumps(
                    {
                        "image": "pages/test-notebook/page-001.png",
                        "box": [0.1, 0.15, 0.9, 0.75],
                        "cleanup": 0.5,
                        "crispness": 0.35,
                    }
                ).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(preview_req) as resp:
                webp_bytes = resp.read()
                assert resp.status == 200
                assert webp_bytes[:4] == b"RIFF" and webp_bytes[8:12] == b"WEBP"

            # POST /api/export MUST reject when privacy_approved is false
            unapproved_payload = {
                "image": "pages/test-notebook/page-001.png",
                "box": [0.1, 0.15, 0.9, 0.75],
                "id": "c-2024-06-15-test-strip",
                "source_date": "2024-06-15",
                "lang": "fr",
                "transcription": "L'outil s'efface.\n\"La pensée demeure.\"",
                "translation": "The tool fades away. Thought remains.",
                "concepts": ["analog", "attention"],
                "tilt": -0.4,
                "note": "Self-test note",
                "privacy_approved": False,
            }
            rejected = False
            try:
                urllib.request.urlopen(
                    urllib.request.Request(
                        f"{base}/api/export",
                        data=json.dumps(unapproved_payload).encode("utf-8"),
                        headers={"Content-Type": "application/json"},
                        method="POST",
                    )
                )
            except urllib.error.HTTPError as err:
                rejected = err.code == 400
            assert rejected, "Export MUST return HTTP 400 when privacy_approved is False"

            # POST /api/export with privacy_approved=True
            approved_payload = {**unapproved_payload, "privacy_approved": True}
            with urllib.request.urlopen(
                urllib.request.Request(
                    f"{base}/api/export",
                    data=json.dumps(approved_payload).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
            ) as resp:
                exp_res = json.loads(resp.read().decode("utf-8"))
                assert exp_res["ok"] is True
                assert exp_res["updated"] is False
                assert exp_res["width"] <= 1200

            exported_webp = clips_dir / "c-2024-06-15-test-strip.webp"
            assert exported_webp.is_file()
            with Image.open(exported_webp) as out_img:
                assert out_img.format == "WEBP"
                assert out_img.width <= 1200

            # Verify TOML roundtrip & existing comment/entry preservation
            toml_text = clips_toml.read_text(encoding="utf-8")
            assert "# Existing header comment — must survive upsert" in toml_text
            parsed = tomllib.loads(toml_text)
            assert "c-2023-01-01-existing" in parsed["clips"]
            assert parsed["clips"]["c-2024-06-15-test-strip"]["lang"] == "fr"
            assert parsed["clips"]["c-2024-06-15-test-strip"]["tilt"] == -0.4
            assert '"La pensée demeure."' in parsed["clips"]["c-2024-06-15-test-strip"]["transcription"]

            # Re-export same ID (upsert in place, no duplicate header)
            approved_payload["tilt"] = 0.6
            approved_payload["note"] = "Updated note"
            with urllib.request.urlopen(
                urllib.request.Request(
                    f"{base}/api/export",
                    data=json.dumps(approved_payload).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
            ) as resp:
                upd_res = json.loads(resp.read().decode("utf-8"))
                assert upd_res["updated"] is True

            toml_text_2 = clips_toml.read_text(encoding="utf-8")
            assert toml_text_2.count("[clips.c-2024-06-15-test-strip]") == 1
            parsed_2 = tomllib.loads(toml_text_2)
            assert parsed_2["clips"]["c-2024-06-15-test-strip"]["tilt"] == 0.6
            assert parsed_2["clips"]["c-2024-06-15-test-strip"]["note"] == "Updated note"
            assert "c-2023-01-01-existing" in parsed_2["clips"]
        finally:
            server.shutdown()
            server.server_close()

    print(
        "studio.py --self-test PASS: archival paper-strip cleanup, WebP export (<=1200px), "
        "privacy gate enforcement, proposal queue loader, and comment-preserving TOML roundtrip verified."
    )
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="studio.py",
        description="Neoxone Local Visual Crop Studio (localhost web UI + archival paper cleanup).",
    )
    parser.add_argument(
        "--host",
        default="127.0.0.1",
        help="Bind address (default: 127.0.0.1 for strict local-only firewall).",
    )
    parser.add_argument(
        "--port",
        type=int,
        default=8787,
        help="Local HTTP port (default: 8787).",
    )
    parser.add_argument(
        "--vault-dir",
        type=Path,
        default=DEFAULT_VAULT_DIR,
        help="Private vault directory (default: vault/).",
    )
    parser.add_argument(
        "--clips-dir",
        type=Path,
        default=DEFAULT_CLIPS_DIR,
        help="Public exported WebP clips directory (default: static/clips/).",
    )
    parser.add_argument(
        "--clips-toml",
        type=Path,
        default=DEFAULT_CLIPS_TOML,
        help="Public clips registry TOML path (default: content/clips.toml).",
    )
    parser.add_argument(
        "--open",
        action="store_true",
        help="Open the Crop Studio automatically in the default browser.",
    )
    parser.add_argument(
        "--self-test",
        action="store_true",
        help="Run isolated automated crop + archival cleanup + TOML roundtrip test in a temp dir.",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.self_test:
        try:
            return run_self_test()
        except AssertionError as exc:
            print(f"studio.py --self-test FAIL: {exc}", file=sys.stderr)
            return 1

    ctx = StudioContext(args.vault_dir, args.clips_dir, args.clips_toml)
    server = ThreadingHTTPServer((args.host, args.port), make_handler(ctx))
    url = f"http://{args.host}:{args.port}"
    print(f"Neoxone Local Crop Studio running at {url}")
    print("Privacy firewall active: serving vault/ locally; exports require Privacy Approval.")
    print("Press Ctrl+C to stop.")

    if args.open:
        threading.Timer(0.4, lambda: webbrowser.open(url)).start()

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopping Crop Studio.")
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
