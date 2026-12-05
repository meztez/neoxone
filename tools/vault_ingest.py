#!/usr/bin/env python3
"""
Neoxone Local Private Vault Ingestor (Phase 3 — D-02, D-07).

Renders raw notebook PDFs from gitignored `raw/` into archival 200 DPI page PNGs
(`vault/pages/<doc-stem>/page-001.png`) and fast JPEG thumbnails
(`vault/thumbs/<doc-stem>/page-001.jpg`), scans digital sparks in `vault/inbox/*.md`,
and incrementally creates/updates `vault/index.json` while preserving all existing
human/AI annotations (`dates`, `lang`, `summary`, `themes`, `privacy_flags`, `segments`).

Privacy Invariant (D-02):
  - `raw/` and `vault/` are strictly local-only and gitignored.
  - `--status` reports aggregate vault statistics only and never prints private text.
  - Paths written to `vault/index.json` are repo-relative (never workstation home paths).

Local-only dependencies:
  - `pdftoppm` and `pdfinfo` (`poppler-utils`)
  - Python `Pillow` (`PIL`) for fast JPEG thumbnails
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_RAW_DIR = REPO_ROOT / "raw"
DEFAULT_VAULT_DIR = REPO_ROOT / "vault"

PAGE_NUM_RE = re.compile(r"(\d+)$")
PDFINFO_PAGES_RE = re.compile(r"^Pages:\s*(\d+)\s*$", re.MULTILINE)


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def safe_rel_path(path: Path, base: Path) -> str:
    """Return a clean POSIX path relative to `base`, or basename if outside `base`."""
    try:
        return path.resolve().relative_to(base.resolve()).as_posix()
    except ValueError:
        return path.name


def sanitize_doc_id(stem: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "-", stem.strip()).strip("-")
    return cleaned or "document"


def extract_page_number(stem: str) -> int | None:
    m = PAGE_NUM_RE.search(stem)
    return int(m.group(1)) if m else None


def get_pdf_page_count(pdf_path: Path) -> int | None:
    if not shutil.which("pdfinfo"):
        return None
    proc = subprocess.run(
        ["pdfinfo", str(pdf_path)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    if proc.returncode != 0:
        return None
    m = PDFINFO_PAGES_RE.search(proc.stdout)
    return int(m.group(1)) if m else None


def contiguous_ranges(nums: list[int]) -> list[tuple[int, int]]:
    if not nums:
        return []
    ordered = sorted(set(nums))
    ranges: list[tuple[int, int]] = []
    start = prev = ordered[0]
    for n in ordered[1:]:
        if n == prev + 1:
            prev = n
        else:
            ranges.append((start, prev))
            start = prev = n
    ranges.append((start, prev))
    return ranges


def render_pdf_pages(
    pdf_path: Path,
    pages_dir: Path,
    *,
    dpi: int = 200,
    force: bool = False,
) -> tuple[int, int, int]:
    """
    Incrementally render PDF pages to `pages_dir/page-001.png`..`page-NNN.png`.
    Returns `(rendered_count, skipped_count, total_pages)`.
    """
    if not shutil.which("pdftoppm"):
        raise RuntimeError(
            "Required tool `pdftoppm` was not found in PATH. Install `poppler-utils`."
        )

    pages_dir.mkdir(parents=True, exist_ok=True)
    page_count = get_pdf_page_count(pdf_path)

    if page_count is not None and page_count > 0:
        pad = 4 if page_count >= 1000 else 3
        missing: list[int] = []
        skipped = 0
        for p in range(1, page_count + 1):
            target = pages_dir / f"page-{p:0{pad}d}.png"
            if force or not target.is_file() or target.stat().st_size == 0:
                missing.append(p)
            else:
                skipped += 1

        if not missing:
            return (0, skipped, page_count)

        rendered = 0
        for start, end in contiguous_ranges(missing):
            with tempfile.TemporaryDirectory(
                prefix=".pdftoppm-", dir=str(pages_dir)
            ) as tmp_dir_str:
                tmp_dir = Path(tmp_dir_str)
                prefix = tmp_dir / "page"
                cmd = [
                    "pdftoppm",
                    "-png",
                    "-r",
                    str(dpi),
                    "-f",
                    str(start),
                    "-l",
                    str(end),
                    str(pdf_path),
                    str(prefix),
                ]
                proc = subprocess.run(
                    cmd,
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    check=False,
                )
                if proc.returncode != 0:
                    raise RuntimeError(
                        f"pdftoppm failed on {pdf_path.name} (pages {start}-{end}): "
                        f"{proc.stderr.strip() or proc.stdout.strip()}"
                    )

                generated = sorted(
                    tmp_dir.glob("page-*.png"),
                    key=lambda p: extract_page_number(p.stem) or 0,
                )
                for idx, src in enumerate(generated):
                    page_num = extract_page_number(src.stem)
                    if page_num is None:
                        page_num = start + idx
                    dest = pages_dir / f"page-{page_num:0{pad}d}.png"
                    os.replace(src, dest)
                    rendered += 1

        return (rendered, skipped, page_count)

    # Fallback when `pdfinfo` is unavailable
    existing = sorted(
        pages_dir.glob("page-*.png"),
        key=lambda p: extract_page_number(p.stem) or 0,
    )
    if existing and not force:
        return (0, len(existing), len(existing))

    with tempfile.TemporaryDirectory(prefix=".pdftoppm-", dir=str(pages_dir)) as tmp_dir_str:
        tmp_dir = Path(tmp_dir_str)
        prefix = tmp_dir / "page"
        cmd = ["pdftoppm", "-png", "-r", str(dpi), str(pdf_path), str(prefix)]
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
        if proc.returncode != 0:
            raise RuntimeError(
                f"pdftoppm failed on {pdf_path.name}: {proc.stderr.strip() or proc.stdout.strip()}"
            )
        generated = sorted(
            tmp_dir.glob("page-*.png"),
            key=lambda p: extract_page_number(p.stem) or 0,
        )
        pad = 4 if len(generated) >= 1000 else 3
        for idx, src in enumerate(generated, start=1):
            page_num = extract_page_number(src.stem) or idx
            dest = pages_dir / f"page-{page_num:0{pad}d}.png"
            os.replace(src, dest)
        return (len(generated), 0, len(generated))


def generate_thumbnails(
    pages_dir: Path,
    thumbs_dir: Path,
    *,
    width: int = 400,
    quality: int = 82,
    force: bool = False,
) -> tuple[int, int]:
    """Generate JPEG previews in `thumbs_dir` for all PNGs in `pages_dir`."""
    try:
        from PIL import Image, ImageOps
    except ImportError as exc:
        raise RuntimeError(
            "Pillow is required for thumbnail generation. Install `Pillow` locally."
        ) from exc

    thumbs_dir.mkdir(parents=True, exist_ok=True)
    pngs = sorted(
        pages_dir.glob("page-*.png"),
        key=lambda p: extract_page_number(p.stem) or 0,
    )
    created = 0
    skipped = 0

    for png in pngs:
        thumb_path = thumbs_dir / f"{png.stem}.jpg"
        if (
            not force
            and thumb_path.is_file()
            and thumb_path.stat().st_size > 0
            and thumb_path.stat().st_mtime >= png.stat().st_mtime
        ):
            skipped += 1
            continue

        with Image.open(png) as raw_img:
            img = ImageOps.exif_transpose(raw_img).convert("RGB")
            if img.width > width:
                new_h = max(1, round(img.height * (width / img.width)))
                img = img.resize((width, new_h), Image.Resampling.LANCZOS)
            tmp_thumb = thumbs_dir / f".{thumb_path.name}.tmp"
            try:
                img.save(
                    tmp_thumb,
                    format="JPEG",
                    quality=quality,
                    optimize=True,
                    progressive=True,
                )
                os.replace(tmp_thumb, thumb_path)
            finally:
                if tmp_thumb.exists():
                    tmp_thumb.unlink(missing_ok=True)
        created += 1

    return (created, skipped)


def parse_simple_frontmatter(text: str) -> tuple[dict[str, Any], str]:
    """Minimal stdlib-only YAML-like frontmatter parser for `vault/inbox/*.md`."""
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return ({}, text)

    end_idx = None
    for idx in range(1, len(lines)):
        if lines[idx].strip() == "---":
            end_idx = idx
            break
    if end_idx is None:
        return ({}, text)

    meta: dict[str, Any] = {}
    current_list_key: str | None = None
    for raw_line in lines[1:end_idx]:
        stripped = raw_line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if stripped.startswith("- ") and current_list_key:
            val = stripped[2:].strip().strip("\"'")
            if val:
                meta.setdefault(current_list_key, []).append(val)
            continue

        current_list_key = None
        if ":" not in raw_line:
            continue
        key, val_raw = raw_line.split(":", 1)
        key = key.strip().lower()
        val = val_raw.strip()
        if not val:
            meta[key] = []
            current_list_key = key
        elif val.startswith("[") and val.endswith("]"):
            inner = val[1:-1].strip()
            items = [
                item.strip().strip("\"'")
                for item in inner.split(",")
                if item.strip().strip("\"'")
            ]
            meta[key] = items
        elif val.lower() in ("true", "false"):
            meta[key] = val.lower() == "true"
        else:
            meta[key] = val.strip("\"'")

    body = "\n".join(lines[end_idx + 1 :])
    return (meta, body)


def normalize_str_list(value: Any) -> list[str]:
    if isinstance(value, list):
        return [str(v).strip() for v in value if str(v).strip()]
    if isinstance(value, str) and value.strip():
        return [v.strip() for v in value.split(",") if v.strip()]
    return []


def scan_inbox(inbox_dir: Path, base_root: Path) -> list[dict[str, Any]]:
    """Scan `vault/inbox/*.md` digital sparks without copying private prose into index.json."""
    if not inbox_dir.is_dir():
        return []

    entries: list[dict[str, Any]] = []
    for md_path in sorted(inbox_dir.glob("*.md")):
        if md_path.name.startswith("."):
            continue
        raw_text = md_path.read_text(encoding="utf-8", errors="replace")
        meta, body = parse_simple_frontmatter(raw_text)
        mtime_iso = (
            datetime.fromtimestamp(md_path.stat().st_mtime, tz=timezone.utc)
            .replace(microsecond=0)
            .isoformat()
            .replace("+00:00", "Z")
        )
        date_val = str(meta.get("date") or mtime_iso[:10])
        themes = (
            normalize_str_list(meta.get("themes"))
            or normalize_str_list(meta.get("concepts"))
            or normalize_str_list(meta.get("tags"))
        )
        privacy_flags = normalize_str_list(meta.get("privacy_flags"))
        if meta.get("privacy_flag") is True and "flagged" not in privacy_flags:
            privacy_flags.append("flagged")

        digest = hashlib.sha256(raw_text.encode("utf-8")).hexdigest()[:16]
        words = len(re.findall(r"\S+", body))

        entries.append(
            {
                "id": md_path.stem,
                "path": safe_rel_path(md_path, base_root),
                "date": date_val,
                "lang": str(meta.get("lang") or ""),
                "themes": themes,
                "privacy_flags": privacy_flags,
                "word_count": words,
                "mtime": mtime_iso,
                "sha256": digest,
            }
        )
    return entries


def infer_doc_id_from_image(image_path: str) -> str:
    parts = Path(image_path).parts
    if "pages" in parts:
        idx = parts.index("pages")
        if idx + 1 < len(parts) - 1:
            return parts[idx + 1]
    if len(parts) >= 2:
        return parts[-2]
    return ""


def load_existing_index(index_path: Path) -> dict[str, Any]:
    if not index_path.is_file():
        return {}
    try:
        data = json.loads(index_path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (json.JSONDecodeError, OSError):
        return {}


def normalize_existing_page_map(
    existing: dict[str, Any],
) -> tuple[dict[tuple[str, int], dict[str, Any]], dict[str, dict[str, Any]]]:
    by_doc_page: dict[tuple[str, int], dict[str, Any]] = {}
    by_image: dict[str, dict[str, Any]] = {}
    raw_pages = existing.get("pages")
    if not isinstance(raw_pages, list):
        return (by_doc_page, by_image)

    for rec in raw_pages:
        if not isinstance(rec, dict):
            continue
        img = str(rec.get("image") or "")
        doc_id = str(rec.get("doc_id") or infer_doc_id_from_image(img))
        page_raw = rec.get("page")
        page_num: int | None = None
        if isinstance(page_raw, int):
            page_num = page_raw
        elif isinstance(page_raw, str) and page_raw.isdigit():
            page_num = int(page_raw)
        elif img:
            page_num = extract_page_number(Path(img).stem)

        if doc_id and page_num is not None:
            by_doc_page[(doc_id, page_num)] = rec
        if img:
            by_image[img] = rec
    return (by_doc_page, by_image)


def build_page_record(
    doc_id: str,
    page_num: int,
    image_rel: str,
    thumb_rel: str,
    existing_rec: dict[str, Any] | None,
) -> dict[str, Any]:
    base: dict[str, Any] = {
        "doc_id": doc_id,
        "page": page_num,
        "image": image_rel,
        "thumb": thumb_rel,
        "dates": [],
        "lang": "",
        "summary": "",
        "themes": [],
        "privacy_flags": [],
        "segments": [],
    }
    if not existing_rec:
        return base

    merged = dict(existing_rec)
    merged["doc_id"] = doc_id
    merged["page"] = page_num
    merged["image"] = image_rel
    merged["thumb"] = thumb_rel
    merged.setdefault("dates", [])
    merged.setdefault("lang", "")
    merged.setdefault("summary", "")
    merged.setdefault("themes", [])
    merged.setdefault("privacy_flags", [])
    merged.setdefault("segments", [])
    return merged


def write_json_atomic(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.parent / f".{path.name}.tmp"
    try:
        tmp_path.write_text(
            json.dumps(data, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
        os.replace(tmp_path, path)
    finally:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)


def discover_pdfs(raw_dir: Path, explicit_pdfs: list[str]) -> list[Path]:
    if explicit_pdfs:
        resolved: list[Path] = []
        for item in explicit_pdfs:
            p = Path(item).expanduser()
            if not p.is_file():
                raise FileNotFoundError(f"PDF not found: {item}")
            resolved.append(p)
        return resolved

    if not raw_dir.is_dir():
        return []
    return sorted(
        p for p in raw_dir.iterdir() if p.is_file() and p.suffix.lower() == ".pdf"
    )


def ingest(
    *,
    raw_dir: Path,
    vault_dir: Path,
    explicit_pdfs: list[str],
    dpi: int,
    thumb_width: int,
    thumb_quality: int,
    force: bool,
    skip_render: bool,
) -> dict[str, Any]:
    base_root = vault_dir.parent
    pages_root = vault_dir / "pages"
    thumbs_root = vault_dir / "thumbs"
    inbox_dir = vault_dir / "inbox"
    proposals_dir = vault_dir / "proposals"
    index_path = vault_dir / "index.json"

    for d in (pages_root, thumbs_root, inbox_dir, proposals_dir):
        d.mkdir(parents=True, exist_ok=True)

    existing = load_existing_index(index_path)
    existing_docs = existing.get("documents")
    documents: dict[str, dict[str, Any]] = (
        dict(existing_docs) if isinstance(existing_docs, dict) else {}
    )
    by_doc_page, by_image = normalize_existing_page_map(existing)

    pdfs = discover_pdfs(raw_dir, explicit_pdfs)
    summary_stats: dict[str, Any] = {
        "pdfs_processed": 0,
        "pages_rendered": 0,
        "pages_skipped": 0,
        "thumbs_created": 0,
        "thumbs_skipped": 0,
        "inbox_count": 0,
        "indexed_pages": 0,
    }

    now = utc_now_iso()

    for pdf_path in pdfs:
        doc_id = sanitize_doc_id(pdf_path.stem)
        doc_pages_dir = pages_root / doc_id
        doc_thumbs_dir = thumbs_root / doc_id

        if skip_render:
            doc_pages_dir.mkdir(parents=True, exist_ok=True)
            png_count = len(list(doc_pages_dir.glob("page-*.png")))
            rendered, skipped, total_pages = (0, png_count, png_count)
        else:
            rendered, skipped, total_pages = render_pdf_pages(
                pdf_path, doc_pages_dir, dpi=dpi, force=force
            )

        t_created, t_skipped = generate_thumbnails(
            doc_pages_dir,
            doc_thumbs_dir,
            width=thumb_width,
            quality=thumb_quality,
            force=force,
        )

        prev_doc = documents.get(doc_id, {})
        documents[doc_id] = {
            **prev_doc,
            "doc_id": doc_id,
            "source_pdf": safe_rel_path(pdf_path, base_root),
            "page_count": total_pages,
            "dpi": dpi,
            "pages_dir": safe_rel_path(doc_pages_dir, base_root),
            "thumbs_dir": safe_rel_path(doc_thumbs_dir, base_root),
            "ingested_at": now,
        }

        summary_stats["pdfs_processed"] += 1
        summary_stats["pages_rendered"] += rendered
        summary_stats["pages_skipped"] += skipped
        summary_stats["thumbs_created"] += t_created
        summary_stats["thumbs_skipped"] += t_skipped

    # Also ensure any already-rendered folders under `vault/pages/*` are reflected in index.json
    page_records: list[dict[str, Any]] = []
    if pages_root.is_dir():
        doc_dirs = sorted(
            d for d in pages_root.iterdir() if d.is_dir() and not d.name.startswith(".")
        )
        for doc_dir in doc_dirs:
            doc_id = doc_dir.name
            doc_thumbs_dir = thumbs_root / doc_id
            pngs = sorted(
                doc_dir.glob("page-*.png"),
                key=lambda p: extract_page_number(p.stem) or 0,
            )
            if doc_id not in documents:
                documents[doc_id] = {
                    "doc_id": doc_id,
                    "source_pdf": "",
                    "page_count": len(pngs),
                    "dpi": dpi,
                    "pages_dir": safe_rel_path(doc_dir, base_root),
                    "thumbs_dir": safe_rel_path(doc_thumbs_dir, base_root),
                    "ingested_at": now,
                }
            else:
                documents[doc_id]["page_count"] = max(
                    int(documents[doc_id].get("page_count") or 0), len(pngs)
                )

            for idx, png in enumerate(pngs, start=1):
                page_num = extract_page_number(png.stem) or idx
                image_rel = safe_rel_path(png, base_root)
                thumb_file = doc_thumbs_dir / f"{png.stem}.jpg"
                thumb_rel = (
                    safe_rel_path(thumb_file, base_root)
                    if thumb_file.is_file()
                    else ""
                )
                prev_rec = by_doc_page.get((doc_id, page_num)) or by_image.get(image_rel)
                page_records.append(
                    build_page_record(doc_id, page_num, image_rel, thumb_rel, prev_rec)
                )

    inbox_entries = scan_inbox(inbox_dir, base_root)
    summary_stats["inbox_count"] = len(inbox_entries)
    summary_stats["indexed_pages"] = len(page_records)

    # Preserve any extra top-level metadata fields from existing index.json
    new_index: dict[str, Any] = {
        k: v
        for k, v in existing.items()
        if k not in ("schema_version", "updated_at", "documents", "pages", "inbox")
    }
    new_index = {
        "schema_version": 1,
        "updated_at": now,
        "documents": documents,
        "pages": page_records,
        "inbox": inbox_entries,
        **new_index,
    }
    write_json_atomic(index_path, new_index)
    return summary_stats


def collect_status(raw_dir: Path, vault_dir: Path) -> dict[str, Any]:
    """Compute privacy-safe aggregate vault statistics without reading private text."""
    raw_pdfs = (
        sorted(p.name for p in raw_dir.iterdir() if p.is_file() and p.suffix.lower() == ".pdf")
        if raw_dir.is_dir()
        else []
    )
    pages_root = vault_dir / "pages"
    thumbs_root = vault_dir / "thumbs"
    inbox_dir = vault_dir / "inbox"
    proposals_dir = vault_dir / "proposals"
    index_path = vault_dir / "index.json"

    doc_stats: list[dict[str, Any]] = []
    if pages_root.is_dir():
        for d in sorted(p for p in pages_root.iterdir() if p.is_dir() and not p.name.startswith(".")):
            png_count = len(list(d.glob("page-*.png")))
            thumb_dir = thumbs_root / d.name
            thumb_count = len(list(thumb_dir.glob("page-*.jpg"))) if thumb_dir.is_dir() else 0
            doc_stats.append(
                {
                    "doc_id": d.name,
                    "rendered_pages": png_count,
                    "thumbnails": thumb_count,
                }
            )

    existing = load_existing_index(index_path)
    pages = existing.get("pages") if isinstance(existing.get("pages"), list) else []
    annotated_pages = 0
    privacy_flagged_pages = 0
    segment_count = 0
    for rec in pages:
        if not isinstance(rec, dict):
            continue
        has_annotation = bool(
            rec.get("summary")
            or rec.get("themes")
            or rec.get("dates")
            or rec.get("segments")
        )
        if has_annotation:
            annotated_pages += 1
        flags = rec.get("privacy_flags")
        if rec.get("privacy_flag") is True or (isinstance(flags, list) and len(flags) > 0):
            privacy_flagged_pages += 1
        segs = rec.get("segments")
        if isinstance(segs, list):
            segment_count += len(segs)

    inbox_files = (
        [p for p in inbox_dir.glob("*.md") if not p.name.startswith(".")]
        if inbox_dir.is_dir()
        else []
    )
    proposal_files = (
        sorted(p.name for p in proposals_dir.glob("*.json") if not p.name.startswith("."))
        if proposals_dir.is_dir()
        else []
    )

    return {
        "raw_pdf_count": len(raw_pdfs),
        "documents": doc_stats,
        "index_exists": index_path.is_file(),
        "index_updated_at": str(existing.get("updated_at") or ""),
        "indexed_pages": len(pages),
        "annotated_pages": annotated_pages,
        "privacy_flagged_pages": privacy_flagged_pages,
        "candidate_segments": segment_count,
        "inbox_sparks": len(inbox_files),
        "proposal_files": proposal_files,
    }


def print_status(raw_dir: Path, vault_dir: Path, *, as_json: bool = False) -> None:
    stats = collect_status(raw_dir, vault_dir)
    if as_json:
        print(json.dumps(stats, indent=2))
        return

    print("Neoxone Private Vault Status (aggregate only — zero private text)")
    print("-----------------------------------------------------------------")
    print(f"Raw PDFs discovered   : {stats['raw_pdf_count']}")
    print(f"Vault index present   : {'yes' if stats['index_exists'] else 'no'}")
    if stats["index_updated_at"]:
        print(f"Index last updated    : {stats['index_updated_at']}")
    print(f"Indexed pages         : {stats['indexed_pages']}")
    print(f"Annotated pages       : {stats['annotated_pages']}")
    print(f"Privacy-flagged pages : {stats['privacy_flagged_pages']}")
    print(f"Candidate segments    : {stats['candidate_segments']}")
    print(f"Digital inbox sparks  : {stats['inbox_sparks']}")
    print(f"Proposal queues       : {len(stats['proposal_files'])}")
    if stats["documents"]:
        print("\nDocuments in vault/pages/:")
        for doc in stats["documents"]:
            print(
                f"  - {doc['doc_id']}: {doc['rendered_pages']} PNGs, "
                f"{doc['thumbnails']} thumbnails"
            )
    if stats["proposal_files"]:
        print("\nProposal files in vault/proposals/:")
        for name in stats["proposal_files"]:
            print(f"  - {name}")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="vault_ingest.py",
        description=(
            "Incrementally render raw notebook PDFs into gitignored vault/pages/ & "
            "vault/thumbs/, index vault/inbox/*.md sparks, and maintain vault/index.json."
        ),
    )
    parser.add_argument(
        "pdfs",
        nargs="*",
        help="Optional explicit PDF paths to ingest (defaults to all PDFs in raw/).",
    )
    parser.add_argument(
        "--raw-dir",
        type=Path,
        default=DEFAULT_RAW_DIR,
        help="Directory containing private raw PDFs (default: raw/).",
    )
    parser.add_argument(
        "--vault-dir",
        type=Path,
        default=DEFAULT_VAULT_DIR,
        help="Private vault directory (default: vault/).",
    )
    parser.add_argument(
        "--dpi",
        type=int,
        default=200,
        help="Archival PNG render resolution in DPI (default: 200).",
    )
    parser.add_argument(
        "--thumb-width",
        type=int,
        default=400,
        help="Maximum thumbnail width in pixels (default: 400).",
    )
    parser.add_argument(
        "--thumb-quality",
        type=int,
        default=82,
        help="Thumbnail JPEG quality 1..95 (default: 82).",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Re-render existing page PNGs and thumbnails even if already present.",
    )
    parser.add_argument(
        "--skip-render",
        action="store_true",
        help="Skip pdftoppm rendering; only refresh thumbnails and vault/index.json.",
    )
    parser.add_argument(
        "--status",
        action="store_true",
        help="Print aggregate vault statistics without modifying files or printing private text.",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Output machine-readable JSON (with --status).",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.status:
        print_status(args.raw_dir, args.vault_dir, as_json=args.json)
        return 0

    try:
        stats = ingest(
            raw_dir=args.raw_dir,
            vault_dir=args.vault_dir,
            explicit_pdfs=args.pdfs,
            dpi=args.dpi,
            thumb_width=args.thumb_width,
            thumb_quality=args.thumb_quality,
            force=args.force,
            skip_render=args.skip_render,
        )
    except (FileNotFoundError, RuntimeError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    print(
        f"Vault ingest complete: {stats['pdfs_processed']} PDF(s), "
        f"{stats['pages_rendered']} rendered / {stats['pages_skipped']} skipped pages, "
        f"{stats['thumbs_created']} created / {stats['thumbs_skipped']} skipped thumbs, "
        f"{stats['indexed_pages']} indexed pages, {stats['inbox_count']} inbox sparks."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
