#!/usr/bin/env python3
"""
Neoxone Centralized Bibliography Manager (Phase 3 — D-08).

Pure Python 3.12+ stdlib CLI managing `content/library.toml` (`[works.<id>]`):
  - `add`     : Validate and append (or `--update` upsert) a `[works.<id>]` entry.
  - `list`    : Display works with optional `--media`, `--concept`, `--status`, or `--missing-archive` filters.
  - `check`   : Run local HTTP HEAD/GET liveness checks across external URLs.
  - `archive` : Query the Wayback Machine Availability API
                (`https://archive.org/wayback/available?url=...`) to populate
                missing `archive_url` snapshots (supports `--dry-run`).

All writes preserve existing TOML comments and entries and validate with
`tomllib.loads` before atomic replacement.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
import tomllib
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_LIBRARY_TOML = REPO_ROOT / "content" / "library.toml"

VALID_MEDIA = ("book", "essay", "video", "podcast", "paper", "talk", "wiki")
VALID_STATUS = ("live", "archived")
WORK_ID_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{1,80}$")
TABLE_HEADER_RE = re.compile(r"^\s*\[([^\[\]]+)\]\s*(?:#.*)?$")
WAYBACK_API = "https://archive.org/wayback/available"
USER_AGENT = "NeoxoneBibBot/1.0 (+https://neoxone.com; stdlib urllib)"


# ---------------------------------------------------------------------------
# TOML formatting & comment-preserving table upserter (stdlib tomllib checked)
# ---------------------------------------------------------------------------


def slugify(text: str, max_len: int = 40) -> str:
    norm = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode("ascii")
    norm = re.sub(r"[^a-zA-Z0-9]+", "-", norm.lower()).strip("-")
    if len(norm) > max_len:
        norm = norm[:max_len].rstrip("-")
    return norm or "work"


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


def toml_format_value(value: Any) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float):
        return str(value)
    if isinstance(value, str):
        return toml_escape_basic(value.replace("\r\n", "\n").replace("\r", "\n"))
    if isinstance(value, list):
        return "[" + ", ".join(toml_format_value(v) for v in value) + "]"
    return toml_escape_basic(str(value))


def format_work_toml_block(work_id: str, fields: dict[str, Any]) -> str:
    lines = [f"[works.{work_id}]"]
    ordered_keys = [
        "title",
        "creator",
        "year",
        "media",
        "url",
        "archive_url",
        "status",
        "isbn_or_doi",
        "concepts",
        "why",
    ]
    seen: set[str] = set()
    for key in ordered_keys:
        if key not in fields:
            continue
        val = fields[key]
        if key == "isbn_or_doi" and not val:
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
    in_multiline: str | None = None
    start_idx: int | None = None

    for idx, line in enumerate(lines):
        if in_multiline is not None:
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

        pos = 0
        in_quote: str | None = None
        while pos < len(line):
            ch = line[pos]
            if in_quote:
                if in_quote == '"' and ch == "\\":
                    pos += 2
                    continue
                if ch == in_quote:
                    in_quote = None
                pos += 1
                continue
            if ch == "#":
                break
            if line.startswith('"""', pos):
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
                in_quote = ch
            pos += 1

    if start_idx is not None:
        return (start_idx, len(lines))
    return None


def load_library(path: Path) -> dict[str, dict[str, Any]]:
    if not path.is_file():
        return {}
    data = tomllib.loads(path.read_text(encoding="utf-8"))
    works = data.get("works")
    if not isinstance(works, dict):
        return {}
    return {k: v for k, v in works.items() if isinstance(v, dict)}


def upsert_work_toml(
    library_path: Path, work_id: str, fields: dict[str, Any]
) -> tuple[bool, dict[str, Any]]:
    if library_path.is_file():
        original = library_path.read_text(encoding="utf-8")
        tomllib.loads(original)
    else:
        original = (
            "# Neoxone — Centralized Cross-Media Further Readings Registry (D-08)\n"
            "#\n"
            "# Valid media types: book | essay | video | podcast | paper | talk | wiki\n"
            "# Valid status:      live | archived\n"
            "#\n"
            "# Use `python3 tools/bib.py archive` to populate Wayback Machine archive_url snapshots.\n"
        )

    block = format_work_toml_block(work_id, fields)
    lines = original.splitlines(keepends=True)
    span = _find_table_span(lines, "works", work_id)

    if span is not None:
        start, end = span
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

    parsed = tomllib.loads(new_text)

    library_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = library_path.parent / f".{library_path.name}.tmp"
    try:
        tmp_path.write_text(new_text, encoding="utf-8")
        os.replace(tmp_path, library_path)
    finally:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)

    return (updated, parsed)


# ---------------------------------------------------------------------------
# Validation & HTTP / Wayback Helpers
# ---------------------------------------------------------------------------


def validate_url(url: str, *, allow_empty: bool = False) -> str:
    cleaned = url.strip()
    if not cleaned:
        if allow_empty:
            return ""
        raise ValueError("URL cannot be empty.")
    parsed = urllib.parse.urlparse(cleaned)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise ValueError(f"Invalid http(s) URL: {cleaned}")
    return cleaned


def validate_work_fields(
    work_id: str,
    *,
    title: str,
    creator: str,
    year_raw: str | int,
    media: str,
    url: str,
    archive_url: str,
    status: str,
    isbn_or_doi: str,
    concepts: list[str],
    why: str,
) -> tuple[str, dict[str, Any]]:
    wid = work_id.strip().lower()
    if not WORK_ID_RE.match(wid):
        raise ValueError(
            f"Invalid work id '{work_id}'. Use lowercase letters, digits, hyphens, or underscores."
        )
    if not title.strip():
        raise ValueError("title is required.")
    if not creator.strip():
        raise ValueError("creator is required.")

    year_str = str(year_raw).strip()
    if not year_str:
        raise ValueError("year is required.")
    if re.fullmatch(r"-?\d{1,4}", year_str):
        year_val: int | str = int(year_str)
    else:
        year_val = year_str

    media_val = media.strip().lower()
    if media_val not in VALID_MEDIA:
        raise ValueError(f"Invalid media '{media}'. Expected one of: {', '.join(VALID_MEDIA)}")

    status_val = status.strip().lower() or "live"
    if status_val not in VALID_STATUS:
        raise ValueError(f"Invalid status '{status}'. Expected one of: {', '.join(VALID_STATUS)}")

    url_val = validate_url(url, allow_empty=False)
    archive_val = validate_url(archive_url, allow_empty=True)
    clean_concepts = list(dict.fromkeys(slugify(c, 36) for c in concepts if c.strip()))

    fields: dict[str, Any] = {
        "title": title.strip(),
        "creator": creator.strip(),
        "year": year_val,
        "media": media_val,
        "url": url_val,
        "archive_url": archive_val,
        "status": status_val,
        "concepts": clean_concepts,
        "why": why.strip(),
    }
    if isbn_or_doi.strip():
        fields["isbn_or_doi"] = isbn_or_doi.strip()
    return (wid, fields)


def check_url(url: str, *, timeout: float = 10.0, retries: int = 1) -> dict[str, Any]:
    """Perform HTTP HEAD with automatic GET fallback on 400/403/405/501."""
    last_error = ""
    for attempt in range(retries + 1):
        for method in ("HEAD", "GET"):
            req = urllib.request.Request(
                url,
                headers={"User-Agent": USER_AGENT, "Accept": "*/*"},
                method=method,
            )
            try:
                with urllib.request.urlopen(req, timeout=timeout) as resp:
                    return {
                        "ok": 200 <= resp.status < 400,
                        "status": resp.status,
                        "method": method,
                        "final_url": resp.geturl(),
                        "error": "",
                    }
            except urllib.error.HTTPError as err:
                if method == "HEAD" and err.code in (400, 403, 405, 501):
                    continue
                last_error = f"HTTP {err.code} {err.reason}"
                if err.code in (429, 500, 502, 503, 504) and attempt < retries:
                    time.sleep(1.0)
                    break
                return {
                    "ok": False,
                    "status": err.code,
                    "method": method,
                    "final_url": err.geturl() or url,
                    "error": last_error,
                }
            except (urllib.error.URLError, TimeoutError, OSError) as err:
                last_error = str(getattr(err, "reason", err))
                if attempt < retries:
                    time.sleep(1.0)
                    break
                return {
                    "ok": False,
                    "status": 0,
                    "method": method,
                    "final_url": url,
                    "error": last_error,
                }
    return {"ok": False, "status": 0, "method": "GET", "final_url": url, "error": last_error}


def query_wayback_available(url: str, *, timeout: float = 15.0) -> str | None:
    """Query `https://archive.org/wayback/available?url=...` and return closest snapshot URL."""
    endpoint = f"{WAYBACK_API}?{urllib.parse.urlencode({'url': url})}"
    req = urllib.request.Request(endpoint, headers={"User-Agent": USER_AGENT}, method="GET")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    closest = data.get("archived_snapshots", {}).get("closest", {})
    if isinstance(closest, dict) and closest.get("available") and closest.get("url"):
        snap_url = str(closest["url"]).strip()
        if snap_url.startswith("http://web.archive.org/"):
            snap_url = "https://" + snap_url[len("http://") :]
        return snap_url
    return None


# ---------------------------------------------------------------------------
# Subcommand Handlers
# ---------------------------------------------------------------------------


def cmd_add(args: argparse.Namespace) -> int:
    library_path: Path = args.library
    existing = load_library(library_path)

    title = args.title or ""
    creator = args.creator or ""
    year = args.year or ""
    media = args.media or ""
    url = args.url or ""
    archive_url = args.archive_url or ""
    status = args.status or "live"
    isbn_or_doi = args.isbn_or_doi or ""
    concepts_raw = args.concepts or ""
    why = args.why or ""
    work_id = args.id or ""

    if args.interactive:
        print("Interactive add to", library_path)
        title = title or input("Title: ").strip()
        creator = creator or input("Creator / Author: ").strip()
        year = year or input("Year: ").strip()
        media = media or input(f"Media ({'/'.join(VALID_MEDIA)}): ").strip()
        url = url or input("URL (https://...): ").strip()
        archive_url = archive_url or input("Archive URL (optional): ").strip()
        concepts_raw = concepts_raw or input("Concepts (comma-separated): ").strip()
        why = why or input("Why it matters: ").strip()
        isbn_or_doi = isbn_or_doi or input("ISBN or DOI (optional): ").strip()
        default_id = f"{slugify(creator.split()[-1] if creator else 'work', 16)}-{slugify(title, 24)}"
        work_id = work_id or (input(f"Work ID [{default_id}]: ").strip() or default_id)

    if not work_id and title:
        surname = creator.split()[-1] if creator.strip() else "work"
        work_id = f"{slugify(surname, 16)}-{slugify(title, 24)}"

    concepts = [c.strip() for c in concepts_raw.split(",") if c.strip()]

    try:
        wid, fields = validate_work_fields(
            work_id,
            title=title,
            creator=creator,
            year_raw=year,
            media=media,
            url=url,
            archive_url=archive_url,
            status=status,
            isbn_or_doi=isbn_or_doi,
            concepts=concepts,
            why=why,
        )
    except ValueError as exc:
        print(f"Validation error: {exc}", file=sys.stderr)
        return 1

    if wid in existing and not args.update:
        print(
            f"Error: work '[works.{wid}]' already exists in {library_path}. "
            "Pass --update to overwrite it.",
            file=sys.stderr,
        )
        return 1

    if args.fetch_archive and not fields["archive_url"]:
        try:
            snap = query_wayback_available(fields["url"])
            if snap:
                fields["archive_url"] = snap
                print(f"Wayback snapshot found: {snap}")
        except (urllib.error.URLError, TimeoutError, OSError, json.JSONDecodeError) as exc:
            print(f"Warning: Wayback lookup failed ({exc}); saving without archive_url.", file=sys.stderr)

    updated, _ = upsert_work_toml(library_path, wid, fields)
    verb = "Updated" if updated else "Added"
    print(f"{verb} [works.{wid}] in {library_path}")
    return 0


def cmd_list(args: argparse.Namespace) -> int:
    works = load_library(args.library)
    rows: list[tuple[str, dict[str, Any]]] = []
    for wid, meta in works.items():
        if args.media and str(meta.get("media", "")).lower() != args.media.lower():
            continue
        if args.status and str(meta.get("status", "live")).lower() != args.status.lower():
            continue
        if args.concept:
            work_concepts = [str(c).lower() for c in meta.get("concepts", [])]
            if args.concept.lower() not in work_concepts:
                continue
        if args.missing_archive and str(meta.get("archive_url", "")).strip():
            continue
        rows.append((wid, meta))

    if args.json:
        print(json.dumps({wid: meta for wid, meta in rows}, indent=2, ensure_ascii=False))
        return 0

    if not rows:
        print("No matching works found.")
        return 0

    print(f"{'ID':<32} {'MEDIA':<8} {'YEAR':<6} {'STATUS':<9} {'ARCHIVE':<8} TITLE — CREATOR")
    print("-" * 100)
    for wid, meta in rows:
        has_arch = "yes" if str(meta.get("archive_url", "")).strip() else "missing"
        print(
            f"{wid:<32} {str(meta.get('media', '')):<8} {str(meta.get('year', '')):<6} "
            f"{str(meta.get('status', 'live')):<9} {has_arch:<8} "
            f"{meta.get('title', '')} — {meta.get('creator', '')}"
        )
    print(f"\nTotal: {len(rows)} work(s)")
    return 0


def cmd_check(args: argparse.Namespace) -> int:
    works = load_library(args.library)
    if args.id:
        if args.id not in works:
            print(f"Error: work '{args.id}' not found in {args.library}", file=sys.stderr)
            return 1
        targets = [(args.id, works[args.id])]
    else:
        targets = list(works.items())

    if not targets:
        print("No works to check.")
        return 0

    results: list[dict[str, Any]] = []
    failures = 0

    for wid, meta in targets:
        url = str(meta.get("url") or "").strip()
        archive_url = str(meta.get("archive_url") or "").strip()
        res = check_url(url, timeout=args.timeout, retries=args.retries)
        res["id"] = wid
        res["url"] = url
        res["has_archive"] = bool(archive_url)
        results.append(res)

        if not res["ok"]:
            failures += 1

        if not args.json:
            badge = f"OK {res['status']}" if res["ok"] else f"FAIL {res['status'] or 'ERR'}"
            arch_note = "archived" if archive_url else "no-wayback"
            extra = ""
            if res["error"]:
                extra = f" ({res['error']})"
            elif res["final_url"] and res["final_url"] != url:
                extra = f" -> {res['final_url']}"
            print(f"[{badge:<9}] {wid:<32} ({arch_note:<10}) {url}{extra}")

    if args.json:
        print(json.dumps({"checked": len(results), "failures": failures, "results": results}, indent=2))
    else:
        print(f"\nChecked {len(results)} URL(s): {len(results) - failures} ok, {failures} failed.")

    if args.strict and failures > 0:
        return 1
    return 0


def cmd_archive(args: argparse.Namespace) -> int:
    library_path: Path = args.library
    works = load_library(library_path)

    if args.id:
        if args.id not in works:
            print(f"Error: work '{args.id}' not found in {library_path}", file=sys.stderr)
            return 1
        targets = [(args.id, works[args.id])]
    else:
        targets = list(works.items())

    updated_count = 0
    found_count = 0
    skipped_count = 0
    missing_count = 0

    for idx, (wid, meta) in enumerate(targets):
        existing_arch = str(meta.get("archive_url") or "").strip()
        if existing_arch and not args.all:
            skipped_count += 1
            continue

        url = str(meta.get("url") or "").strip()
        if not url:
            skipped_count += 1
            continue

        if idx > 0 and args.delay > 0:
            time.sleep(args.delay)

        try:
            snap = query_wayback_available(url, timeout=args.timeout)
        except (urllib.error.URLError, TimeoutError, OSError, json.JSONDecodeError) as exc:
            print(f"[ERR     ] {wid:<32} Wayback lookup failed: {exc}", file=sys.stderr)
            missing_count += 1
            continue

        if not snap:
            print(
                f"[NO SNAP ] {wid:<32} {url}\n"
                f"           Manual save: https://web.archive.org/save/{url}"
            )
            missing_count += 1
            continue

        found_count += 1
        if args.dry_run:
            print(f"[DRY-RUN ] {wid:<32} -> {snap}")
        else:
            new_fields = dict(meta)
            new_fields["archive_url"] = snap
            upsert_work_toml(library_path, wid, new_fields)
            updated_count += 1
            print(f"[ARCHIVED] {wid:<32} -> {snap}")

    mode = "dry-run" if args.dry_run else "write"
    print(
        f"\nWayback archive ({mode}): {found_count} found, {updated_count} written, "
        f"{missing_count} unavailable, {skipped_count} skipped."
    )
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="bib.py",
        description="Manage Neoxone's centralized bibliography in content/library.toml (D-08).",
    )
    parser.add_argument(
        "--library",
        type=Path,
        default=DEFAULT_LIBRARY_TOML,
        help="Path to library TOML file (default: content/library.toml).",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    # add
    p_add = sub.add_parser("add", help="Validate and add (or update) a [works.<id>] entry.")
    p_add.add_argument("--id", help="Stable work slug (auto-generated from creator + title if omitted).")
    p_add.add_argument("--title", help="Work title.")
    p_add.add_argument("--creator", help="Author, speaker, or creator.")
    p_add.add_argument("--year", help="Publication year (e.g. 1945).")
    p_add.add_argument("--media", choices=VALID_MEDIA, help="Cross-media work type.")
    p_add.add_argument("--url", help="Canonical URL (http:// or https://).")
    p_add.add_argument("--archive-url", default="", help="Optional Wayback Machine snapshot URL.")
    p_add.add_argument("--status", choices=VALID_STATUS, default="live", help="Link status (default: live).")
    p_add.add_argument("--isbn-or-doi", default="", help="Optional ISBN or DOI.")
    p_add.add_argument("--concepts", default="", help="Comma-separated Egregore concept slugs.")
    p_add.add_argument("--why", default="", help="Short note on why this work belongs in Neoxone.")
    p_add.add_argument("--update", action="store_true", help="Allow updating an existing work ID in place.")
    p_add.add_argument(
        "--fetch-archive",
        action="store_true",
        help="Query Wayback Machine automatically if --archive-url is empty.",
    )
    p_add.add_argument(
        "--interactive",
        action="store_true",
        help="Prompt interactively for missing fields.",
    )
    p_add.set_defaults(func=cmd_add)

    # list
    p_list = sub.add_parser("list", help="List works in content/library.toml.")
    p_list.add_argument("--media", choices=VALID_MEDIA, help="Filter by media type.")
    p_list.add_argument("--concept", help="Filter by concept slug.")
    p_list.add_argument("--status", choices=VALID_STATUS, help="Filter by status.")
    p_list.add_argument(
        "--missing-archive",
        action="store_true",
        help="Show only works missing an archive_url.",
    )
    p_list.add_argument("--json", action="store_true", help="Output JSON.")
    p_list.set_defaults(func=cmd_list)

    # check
    p_check = sub.add_parser("check", help="Check HTTP liveness of bibliography URLs locally.")
    p_check.add_argument("--id", help="Check a single work ID.")
    p_check.add_argument("--timeout", type=float, default=10.0, help="HTTP timeout in seconds (default: 10).")
    p_check.add_argument("--retries", type=int, default=1, help="Retries on transient errors (default: 1).")
    p_check.add_argument("--strict", action="store_true", help="Exit 1 if any checked URL fails.")
    p_check.add_argument("--json", action="store_true", help="Output JSON report.")
    p_check.set_defaults(func=cmd_check)

    # archive
    p_arch = sub.add_parser(
        "archive",
        help="Fill missing archive_url fields via archive.org Wayback Availability API.",
    )
    p_arch.add_argument("--id", help="Query Wayback only for a single work ID.")
    p_arch.add_argument("--all", action="store_true", help="Recheck even works that already have archive_url.")
    p_arch.add_argument("--dry-run", action="store_true", help="Preview found snapshots without editing TOML.")
    p_arch.add_argument("--timeout", type=float, default=15.0, help="API timeout in seconds (default: 15).")
    p_arch.add_argument("--delay", type=float, default=0.5, help="Seconds to wait between Wayback queries.")
    p_arch.set_defaults(func=cmd_archive)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
