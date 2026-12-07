"""Local Herbalife Artifacts scanner, extractor, and SQLite FTS5 indexer."""
from __future__ import annotations

import hashlib
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from herbaraj.data.database import DEFAULT_DB_PATH, get_connection, init_db
from herbaraj.runtime_paths import resolve_bundle_asset

DEFAULT_ARTIFACTS_DIR = resolve_bundle_asset("Artifacts")
SUPPORTED_EXTS = {".pdf", ".docx", ".xlsx", ".csv", ".txt", ".md"}


def _now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _file_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _clean_text(text: str) -> str:
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def _extract_heading(text: str) -> str:
    for line in text.splitlines():
        s = line.strip()
        if 3 <= len(s) <= 80 and not s.isdigit():
            return s
    return ""


def _extract_pdf_pages(path: Path) -> List[tuple[int, str]]:
    """Extract (1-based page_number, text) from a PDF using pypdfium2 with PyPDF2 fallback."""
    pages: List[tuple[int, str]] = []
    try:
        import pypdfium2 as pdfium
        doc = pdfium.PdfDocument(str(path))
        try:
            for idx in range(len(doc)):
                txt = _clean_text(doc[idx].get_textpage().get_text_range() or "")
                pages.append((idx + 1, txt))
        finally:
            doc.close()
        return pages
    except Exception:
        pass

    import PyPDF2
    with path.open("rb") as f:
        reader = PyPDF2.PdfReader(f)
        for idx, page in enumerate(reader.pages):
            txt = _clean_text(page.extract_text() or "")
            pages.append((idx + 1, txt))
    return pages


def _extract_document_sections(path: Path) -> List[tuple[int, str]]:
    """Return list of (page_or_section_num, text) for supported artifact files."""
    ext = path.suffix.lower()
    if ext == ".pdf":
        return _extract_pdf_pages(path)
    if ext == ".docx":
        import docx
        d = docx.Document(str(path))
        blocks = [p.text.strip() for p in d.paragraphs if p.text.strip()]
        for tbl in d.tables:
            for row in tbl.rows:
                blocks.append(" | ".join(c.text.strip() for c in row.cells if c.text.strip()))
        return [(1, _clean_text("\n".join(blocks)))]
    if ext == ".xlsx":
        import openpyxl
        wb = openpyxl.load_workbook(str(path), data_only=True, read_only=True)
        out: List[tuple[int, str]] = []
        for idx, name in enumerate(wb.sheetnames, start=1):
            ws = wb[name]
            lines = [f"Sheet: {name}"]
            for row in ws.iter_rows(values_only=True):
                vals = [str(v).strip() for v in row if v is not None and str(v).strip()]
                if vals:
                    lines.append(" | ".join(vals))
            out.append((idx, _clean_text("\n".join(lines))))
        wb.close()
        return out
    # .csv, .txt, .md
    raw = path.read_text(encoding="utf-8", errors="replace")
    return [(1, _clean_text(raw))]


def index_artifacts_directory(
    artifacts_dir: Optional[Path] = None,
    db_path: Optional[Path] = None,
    force: bool = False,
) -> Dict[str, Any]:
    """Scan Artifacts/ and index all supported documents into SQLite + FTS5."""
    adir = Path(artifacts_dir) if artifacts_dir else DEFAULT_ARTIFACTS_DIR
    dpath = init_db(db_path or DEFAULT_DB_PATH)

    summary: Dict[str, Any] = {
        "artifacts_dir": str(adir),
        "indexed": [],
        "updated": [],
        "skipped": [],
        "failed": [],
    }
    if not adir.exists():
        return summary

    files = sorted(
        p for p in adir.rglob("*")
        if p.is_file() and p.suffix.lower() in SUPPORTED_EXTS
    )

    with get_connection(dpath) as conn:
        for fpath in files:
            rel_key = str(fpath.resolve())
            mtime = datetime.fromtimestamp(fpath.stat().st_mtime, tz=timezone.utc).replace(microsecond=0).isoformat()
            try:
                fhash = _file_sha256(fpath)
                existing = conn.execute(
                    "SELECT id, file_hash, modified_at, status FROM artifact_documents WHERE file_path=?",
                    (rel_key,),
                ).fetchone()

                if existing and not force:
                    if existing["file_hash"] == fhash and existing["status"] == "indexed":
                        summary["skipped"].append(fpath.name)
                        continue
                    # Never silently replace a newer document with an older version
                    if mtime < existing["modified_at"]:
                        summary["skipped"].append(f"{fpath.name} (older than indexed version)")
                        continue

                sections = _extract_document_sections(fpath)
                non_empty = [(pg, txt) for pg, txt in sections if txt]
                now = _now_iso()

                if existing:
                    doc_id = existing["id"]
                    conn.execute("DELETE FROM artifact_chunks WHERE doc_id=?", (doc_id,))
                    conn.execute(
                        """UPDATE artifact_documents SET filename=?, file_ext=?, file_hash=?,
                           modified_at=?, page_count=?, status=?, status_note=?, indexed_at=? WHERE id=?""",
                        (
                            fpath.name, fpath.suffix.lower(), fhash, mtime, len(sections),
                            "indexed" if non_empty else "empty",
                            "" if non_empty else "No selectable text extracted (image-only PDF).",
                            now, doc_id,
                        ),
                    )
                    bucket = "updated"
                else:
                    cur = conn.execute(
                        """INSERT INTO artifact_documents
                           (filename, file_path, file_ext, file_hash, modified_at, page_count, status, status_note, indexed_at)
                           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                        (
                            fpath.name, rel_key, fpath.suffix.lower(), fhash, mtime, len(sections),
                            "indexed" if non_empty else "empty",
                            "" if non_empty else "No selectable text extracted (image-only PDF).",
                            now,
                        ),
                    )
                    doc_id = cur.lastrowid
                    bucket = "indexed"

                for pg, txt in non_empty:
                    conn.execute(
                        "INSERT INTO artifact_chunks (doc_id, filename, page_number, heading, content) VALUES (?, ?, ?, ?, ?)",
                        (doc_id, fpath.name, pg, _extract_heading(txt), txt),
                    )
                conn.commit()
                summary[bucket].append(f"{fpath.name} ({len(non_empty)}/{len(sections)} pages)")
            except Exception as exc:
                now = _now_iso()
                conn.execute(
                    """INSERT INTO artifact_documents
                       (filename, file_path, file_ext, file_hash, modified_at, page_count, status, status_note, indexed_at)
                       VALUES (?, ?, ?, '', ?, 0, 'failed', ?, ?)
                       ON CONFLICT(file_path) DO UPDATE SET status='failed', status_note=?, indexed_at=?""",
                    (fpath.name, rel_key, fpath.suffix.lower(), mtime, str(exc)[:200], now, str(exc)[:200], now),
                )
                conn.commit()
                summary["failed"].append(f"{fpath.name}: {exc}")

    return summary


def list_indexed_documents(db_path: Optional[Path] = None) -> List[Dict[str, Any]]:
    dpath = init_db(db_path or DEFAULT_DB_PATH)
    with get_connection(dpath) as conn:
        rows = conn.execute(
            "SELECT id, filename, file_ext, modified_at, page_count, status, status_note, indexed_at FROM artifact_documents ORDER BY filename ASC"
        ).fetchall()
        return [dict(r) for r in rows]


def search_artifacts(
    query: str,
    limit: int = 6,
    db_path: Optional[Path] = None,
    auto_index: bool = True,
) -> List[Dict[str, Any]]:
    """Search indexed artifact passages using SQLite FTS5 with LIKE fallback."""
    dpath = init_db(db_path or DEFAULT_DB_PATH)
    if auto_index:
        docs = list_indexed_documents(dpath)
        if not docs and DEFAULT_ARTIFACTS_DIR.exists():
            index_artifacts_directory(DEFAULT_ARTIFACTS_DIR, dpath)

    q = (query or "").strip()
    if not q:
        return []

    tokens = [t for t in re.findall(r"[A-Za-z0-9]+", q) if len(t) >= 2]
    results: List[Dict[str, Any]] = []

    with get_connection(dpath) as conn:
        if tokens:
            for joiner in (" AND ", " OR "):
                if len(tokens) == 1 and joiner == " OR ":
                    continue
                fts_query = joiner.join(f'"{t}"' for t in tokens[:8])
                try:
                    rows = conn.execute(
                        """SELECT c.id, c.filename, c.page_number, c.heading, c.content,
                                  bm25(artifact_chunks_fts) AS rank
                           FROM artifact_chunks_fts f
                           JOIN artifact_chunks c ON c.id = f.rowid
                           WHERE artifact_chunks_fts MATCH ?
                           ORDER BY
                             CASE WHEN c.filename LIKE '%Catalog%' THEN 0 ELSE 1 END,
                             rank ASC
                           LIMIT ?""",
                        (fts_query, limit),
                    ).fetchall()
                    if rows:
                        results = [dict(r) for r in rows]
                        break
                except Exception:
                    continue

        if not results:
            like = f"%{q}%"
            rows = conn.execute(
                """SELECT id, filename, page_number, heading, content
                   FROM artifact_chunks
                   WHERE content LIKE ? OR heading LIKE ?
                   ORDER BY CASE WHEN filename LIKE '%Catalog%' THEN 0 ELSE 1 END, page_number ASC
                   LIMIT ?""",
                (like, like, limit),
            ).fetchall()
            results = [dict(r) for r in rows]

    return results
