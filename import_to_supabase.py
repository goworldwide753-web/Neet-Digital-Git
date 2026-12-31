#!/usr/bin/env python3
"""
Bulk importer for NEET Digital questions.json + images/ into Supabase.

Reads:
  - questions.json (exact extractor schema)
  - images/ directory next to questions.json (or passed via --images-dir)

Security:
  - Reads SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY strictly from environment
    variables (NEVER commit service_role keys to GitHub or frontend code).
  - You can also run with --dry-run to inspect normalization and image selection
    without touching Supabase.

Example:
  export SUPABASE_URL="https://qlopqapipiytulovpbpu.supabase.co"
  export SUPABASE_SERVICE_ROLE_KEY="<your-service-role-key>"
  python import_to_supabase.py --json ./questions.json --images-dir ./images
"""

from __future__ import annotations

import argparse
import io
import json
import mimetypes
import os
import re
import sys
from collections import Counter
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import quote

try:
    import requests
except ImportError:
    requests = None  # Only required when uploading/upserting to Supabase

try:
    from PIL import Image
except ImportError:
    Image = None  # Optional; enables WebP/PNG compression for large images


BUCKET_NAME = "question-images"
DEFAULT_BATCH_SIZE = 200
MAX_RAW_IMAGE_BYTES = 180 * 1024  # Compress to WebP/optimized PNG if larger than 180 KB
MAX_IMAGE_WIDTH = 1400

CHAPTER_ALIASES: Dict[str, str] = {
    "motion in a plane": "motion in a plane",
    "work power and energy": "work energy and power",
    "work energy power": "work energy and power",
    "work energy and power": "work energy and power",
    "system of particles and rotational motion": "system of particles and rotational motion",
    "structural organisation in animals": "structural organisation in animals",
    "structural organization in animals": "structural organisation in animals",
    "d and f block elements": "the d and f block elements",
    "the d and f block elements": "the d and f block elements",
    "the d and fblock elements": "the d and f block elements",
    "semiconductor electronics": "semiconductor electronics materials devices and simple circuits",
    "organic chemistry some basic principles and techniques": "organic chemistry some basic principles and techniques",
    "biotechnology principles and processes": "biotechnology principles and processes",
    "biotechnology and its applications": "biotechnology and its applications",
    "cell the unit of life": "cell the unit of life",
}

PROMO_RE = re.compile(
    r"(?:join\s+us\s+from\s+the\s+above\s+link|join\s+(?:our\s+)?telegram|t\.me/\S+|https?://t\.me/\S+).*$",
    re.IGNORECASE | re.DOTALL,
)


def clean_ocr_text(value: Any) -> str:
    """Remove common PDF/OCR artifacts and normalize whitespace."""
    if value is None:
        return ""
    s = str(value)
    s = s.replace("\u2009", " ").replace("\u00a0", " ").replace("\u200b", "")
    s = re.sub(r"\s+", " ", s).strip()
    s = re.sub(r"^vvv\s+", "", s, flags=re.IGNORECASE)
    s = PROMO_RE.sub("", s).strip()
    return s


def normalize_key(text: str) -> str:
    """Case-insensitive normalized lookup key for chapter matching."""
    base = clean_ocr_text(text).lower()
    base = base.replace("&", " and ")
    base = re.sub(r"[^a-z0-9]+", " ", base).strip()
    return CHAPTER_ALIASES.get(base, base)


def load_chapters_from_supabase(url: str, service_key: str) -> List[Dict[str, Any]]:
    assert requests is not None, "Install requests: pip install requests"
    endpoint = f"{url.rstrip('/')}/rest/v1/chapters?select=subject,name&limit=1000"
    resp = requests.get(
        endpoint,
        headers={
            "apikey": service_key,
            "Authorization": f"Bearer {service_key}",
        },
        timeout=30,
    )
    resp.raise_for_status()
    return resp.json()


def load_chapters_from_seed(seed_path: Path) -> List[Dict[str, Any]]:
    seed = json.loads(seed_path.read_text(encoding="utf-8"))
    rows: List[Dict[str, Any]] = []
    for subj in seed.get("subjects", []):
        sid = subj["id"]
        for ch in subj.get("chapters", []):
            title = ch["title"] if isinstance(ch, dict) else str(ch)
            rows.append({"subject": sid, "name": title})
    return rows


def build_chapter_lookup(chapters: List[Dict[str, Any]]) -> Tuple[Dict[Tuple[str, str], str], Dict[str, List[Tuple[str, str]]]]:
    by_subj_key: Dict[Tuple[str, str], str] = {}
    by_key: Dict[str, List[Tuple[str, str]]] = {}
    for ch in chapters:
        subj = str(ch["subject"]).lower().strip()
        name = str(ch["name"]).strip()
        key = normalize_key(name)
        by_subj_key[(subj, key)] = name
        by_key.setdefault(key, []).append((subj, name))
    return by_subj_key, by_key


def resolve_subject_and_chapter(
    raw_subject: str,
    raw_chapter: str,
    by_subj_key: Dict[Tuple[str, str], str],
    by_key: Dict[str, List[Tuple[str, str]]],
) -> Tuple[str, str]:
    subj = clean_ocr_text(raw_subject).lower()
    chapter_clean = clean_ocr_text(raw_chapter)
    key = normalize_key(chapter_clean)

    # Auto-route generic "biology" to botany or zoology using chapters table
    if subj in ("", "biology", "bio"):
        candidates = by_key.get(key, [])
        for c_subj, c_name in candidates:
            if c_subj in ("botany", "zoology"):
                return c_subj, c_name
        # Fallback if not matched
        return "botany", chapter_clean

    # Map exact subject + normalized chapter name
    if (subj, key) in by_subj_key:
        return subj, by_subj_key[(subj, key)]

    # Cross-subject fallback only if exact key exists uniquely
    candidates = by_key.get(key, [])
    if len(candidates) == 1:
        return subj if subj in ("zoology", "botany", "physics", "chemistry") else candidates[0][0], candidates[0][1]

    if subj not in ("zoology", "botany", "physics", "chemistry"):
        subj = "botany"
    return subj, chapter_clean


def optimize_image_bytes(local_path: Path) -> Tuple[bytes, str, str]:
    """
    Returns (bytes, content_type, extension).
    Converts large raster images to compressed WebP (or PNG fallback if Pillow missing).
    """
    raw = local_path.read_bytes()
    ext = local_path.suffix.lower().lstrip(".") or "png"
    mime = mimetypes.guess_type(local_path.name)[0] or f"image/{ext}"

    if Image is None or ext == "svg" or len(raw) <= MAX_RAW_IMAGE_BYTES:
        return raw, mime, f".{ext}"

    try:
        with Image.open(io.BytesIO(raw)) as img:
            if img.mode in ("RGBA", "LA", "P"):
                img = img.convert("RGBA")
            else:
                img = img.convert("RGB")
            if img.width > MAX_IMAGE_WIDTH:
                ratio = MAX_IMAGE_WIDTH / float(img.width)
                img = img.resize((MAX_IMAGE_WIDTH, max(1, int(img.height * ratio))), Image.LANCZOS)

            buf = io.BytesIO()
            img.save(buf, format="WEBP", quality=82, method=4)
            webp_bytes = buf.getvalue()
            if len(webp_bytes) < len(raw):
                return webp_bytes, "image/webp", ".webp"

            buf_png = io.BytesIO()
            img.save(buf_png, format="PNG", optimize=True)
            png_bytes = buf_png.getvalue()
            if len(png_bytes) < len(raw):
                return png_bytes, "image/png", ".png"
    except Exception as exc:
        print(f"  [warn] Could not compress {local_path.name}: {exc}")

    return raw, mime, f".{ext}"


def upload_image_to_storage(
    url: str,
    service_key: str,
    local_path: Path,
    object_path: str,
    dry_run: bool = False,
) -> str:
    data, content_type, new_ext = optimize_image_bytes(local_path)
    # Replace extension when converted (e.g. .png -> .webp)
    stem = object_path.rsplit(".", 1)[0] if "." in object_path else object_path
    final_object_path = f"{stem}{new_ext}".lstrip("/")
    encoded_path = quote(final_object_path, safe="/")
    public_url = f"{url.rstrip('/')}/storage/v1/object/public/{BUCKET_NAME}/{encoded_path}"

    if dry_run:
        return public_url

    assert requests is not None, "Install requests: pip install requests"
    upload_url = f"{url.rstrip('/')}/storage/v1/object/{BUCKET_NAME}/{encoded_path}"
    resp = requests.post(
        upload_url,
        headers={
            "apikey": service_key,
            "Authorization": f"Bearer {service_key}",
            "Content-Type": content_type,
            "x-upsert": "true",
        },
        data=data,
        timeout=60,
    )
    if resp.status_code not in (200, 201):
        raise RuntimeError(f"Storage upload failed ({resp.status_code}) for {final_object_path}: {resp.text[:300]}")
    return public_url


def normalize_options(raw_options: Any) -> List[str]:
    if not isinstance(raw_options, list):
        return ["", "", "", ""]
    opts = [clean_ocr_text(o) for o in raw_options]
    if len(opts) < 4:
        opts.extend([""] * (4 - len(opts)))
    elif len(opts) > 4:
        opts = opts[:4]
    return opts


def as_list(value: Any) -> List[str]:
    if not isinstance(value, list):
        return []
    return [str(v).strip() for v in value if str(v).strip()]


def is_remote_url(path: str) -> bool:
    return path.startswith("http://") or path.startswith("https://")


def resolve_local_image(rel_path: str, images_dir: Path, json_dir: Path) -> Optional[Path]:
    candidates = [
        images_dir / Path(rel_path).name,
        json_dir / rel_path,
        images_dir / rel_path,
    ]
    for cand in candidates:
        if cand.is_file():
            return cand
    return None


def upsert_batch(url: str, service_key: str, rows: List[Dict[str, Any]]) -> None:
    assert requests is not None, "Install requests: pip install requests"
    endpoint = f"{url.rstrip('/')}/rest/v1/questions?on_conflict=id"
    resp = requests.post(
        endpoint,
        headers={
            "apikey": service_key,
            "Authorization": f"Bearer {service_key}",
            "Content-Type": "application/json",
            "Prefer": "resolution=merge-duplicates,return=minimal",
        },
        json=rows,
        timeout=60,
    )
    if resp.status_code not in (200, 201, 204):
        raise RuntimeError(f"Upsert batch failed ({resp.status_code}): {resp.text[:500]}")


def process_import(
    json_path: Path,
    images_dir: Path,
    supabase_url: str,
    service_key: str,
    batch_size: int = DEFAULT_BATCH_SIZE,
    dry_run: bool = False,
    seed_fallback: Optional[Path] = None,
    sql_out: Optional[Path] = None,
    skip_missing_answer: bool = False,
) -> Dict[str, Any]:
    raw_items = json.loads(json_path.read_text(encoding="utf-8"))
    if isinstance(raw_items, dict) and "questions" in raw_items:
        raw_items = raw_items["questions"]
    if not isinstance(raw_items, list):
        raise ValueError("Expected a JSON array of questions.")

    # Load chapters lookup
    if dry_run and (not supabase_url or not service_key):
        if not seed_fallback or not seed_fallback.is_file():
            raise FileNotFoundError("Provide --seed for --dry-run without Supabase credentials.")
        chapters = load_chapters_from_seed(seed_fallback)
    else:
        try:
            chapters = load_chapters_from_supabase(supabase_url, service_key)
        except Exception as exc:
            if seed_fallback and seed_fallback.is_file():
                print(f"[warn] Falling back to local seed chapters ({exc})")
                chapters = load_chapters_from_seed(seed_fallback)
            else:
                raise

    by_subj_key, by_key = build_chapter_lookup(chapters)
    uploaded_cache: Dict[str, str] = {}
    missing_images: List[str] = []
    skipped_rows = 0
    missing_answer_count = 0
    table_flag_count = 0
    chapter_counts: Counter[str] = Counter()
    normalized_rows: List[Dict[str, Any]] = []
    json_dir = json_path.parent
    url_base = supabase_url or "https://qlopqapipiytulovpbpu.supabase.co"

    def maybe_upload(ref: str, subject: str) -> str:
        if is_remote_url(ref):
            return ref
        if ref in uploaded_cache:
            return uploaded_cache[ref]
        local = resolve_local_image(ref, images_dir, json_dir)
        if local is None:
            missing_images.append(ref)
            return ref
        object_path = f"{subject}/{local.name}"
        public_url = upload_image_to_storage(url_base, service_key, local, object_path, dry_run=dry_run)
        uploaded_cache[ref] = public_url
        return public_url

    raw_id_counts = Counter(
        str(q.get("id") or "").strip()
        for q in raw_items
        if isinstance(q, dict) and str(q.get("id") or "").strip()
    )
    duplicate_ids = {k for k, v in raw_id_counts.items() if v > 1}
    seen_final_ids: Dict[str, int] = {}

    for idx, q in enumerate(raw_items, start=1):
        if not isinstance(q, dict):
            skipped_rows += 1
            continue

        raw_qid = str(q.get("id") or f"q-{idx}").strip()
        q_text = clean_ocr_text(q.get("question") if "question" in q else q.get("text", ""))
        if not q_text:
            skipped_rows += 1
            continue

        subject, chapter = resolve_subject_and_chapter(
            str(q.get("subject", "")),
            str(q.get("chapter", "")),
            by_subj_key,
            by_key,
        )

        if raw_qid in duplicate_ids:
            ch_slug = re.sub(r"[^a-z0-9]+", "-", chapter.lower()).strip("-")[:24]
            candidate_id = f"{raw_qid}-{ch_slug}"
            count_seen = seen_final_ids.get(candidate_id, 0) + 1
            seen_final_ids[candidate_id] = count_seen
            qid = candidate_id if count_seen == 1 else f"{candidate_id}-{count_seen}"
        else:
            qid = raw_qid

        # Schema mapping: raw `source` -> `exam_tag`; DB `source` = 'PYQ' if non-empty else 'NCERT'
        is_native = any(k in q for k in ("question", "answer_index", "solution"))
        raw_exam_tag = clean_ocr_text(q.get("source", "") if is_native else q.get("exam_tag", q.get("examTag", "")))
        db_source = "PYQ" if (is_native and raw_exam_tag) else (
            q.get("source", "NCERT") if q.get("source") in ("PYQ", "NCERT") else ("PYQ" if raw_exam_tag else "NCERT")
        )

        flags = as_list(q.get("flags"))
        raw_ans = q.get("answer_index") if "answer_index" in q else q.get("correct")
        if raw_ans not in (0, 1, 2, 3, "0", "1", "2", "3"):
            missing_answer_count += 1
            if skip_missing_answer:
                skipped_rows += 1
                continue
            correct_idx = 0
            if "missing_answer" not in flags:
                flags.append("missing_answer")
        else:
            correct_idx = int(raw_ans)

        use_table_image = "table_use_image" in flags
        if use_table_image:
            table_flag_count += 1

        raw_figures = as_list(q.get("figures"))
        raw_sol_figures = as_list(q.get("solution_figures"))
        raw_q_images = as_list(q.get("question_images"))
        raw_sol_images = as_list(q.get("solution_images"))

        # Upload ONLY referenced figures, solution_figures, or table_use_image fallbacks
        figures = [maybe_upload(p, subject) for p in raw_figures]
        solution_figures = [maybe_upload(p, subject) for p in raw_sol_figures]
        if use_table_image:
            question_images = [maybe_upload(p, subject) for p in raw_q_images]
            solution_images = [maybe_upload(p, subject) for p in raw_sol_images]
        else:
            # Keep empty unless needed in Storage so regular text questions never pull un-uploaded local paths
            question_images = []
            solution_images = []

        topic = clean_ocr_text(q.get("topic", ""))
        explanation = clean_ocr_text(q.get("solution") if "solution" in q else q.get("explanation", ""))
        ch_no = q.get("chapter_no")
        ref_prefix = f"Ch. {ch_no} · " if ch_no else ""
        dissect_ref = clean_ocr_text(q.get("dissect_ref") or q.get("dissectRef") or f"{chapter} · {ref_prefix}{topic}".strip(" ·"))
        dissect_quote = clean_ocr_text(q.get("dissect_quote") or q.get("dissectQuote") or q_text)
        pyqs = q.get("pyqs") if isinstance(q.get("pyqs"), list) else ([f"{raw_exam_tag} – {chapter}"] if raw_exam_tag else [])
        dist = q.get("dist") if isinstance(q.get("dist"), list) and len(q.get("dist")) == 4 else [25, 25, 25, 25]

        row = {
            "id": qid,
            "subject": subject,
            "chapter": chapter,
            "topic": topic,
            "source": db_source,
            "exam_tag": raw_exam_tag,
            "q_type": clean_ocr_text(q.get("q_type") or q.get("qType") or "MCQ") or "MCQ",
            "difficulty": clean_ocr_text(q.get("difficulty") or "Medium") or "Medium",
            "text": q_text,
            "svg": str(q.get("svg") or ""),
            "options": normalize_options(q.get("options")),
            "correct": correct_idx,
            "dist": dist,
            "explanation": explanation,
            "dissect_ref": dissect_ref,
            "dissect_quote": dissect_quote,
            "pyqs": pyqs,
            "figures": figures,
            "solution_figures": solution_figures,
            "question_images": question_images,
            "solution_images": solution_images,
            "flags": flags,
        }
        normalized_rows.append(row)
        chapter_counts[f"{subject} :: {chapter}"] += 1

    # Optional SQL export (useful for manual review or seeding via SQL editor)
    if sql_out is not None:
        write_upsert_sql(normalized_rows, sql_out)

    # Batch upsert to Supabase
    if not dry_run:
        for i in range(0, len(normalized_rows), batch_size):
            batch = normalized_rows[i : i + batch_size]
            upsert_batch(supabase_url, service_key, batch)
            print(f"  Upserted batch {i // batch_size + 1}: {len(batch)} rows ({min(i + batch_size, len(normalized_rows))}/{len(normalized_rows)})")

    report = {
        "total_input": len(raw_items),
        "total_prepared": len(normalized_rows),
        "skipped_rows": skipped_rows,
        "missing_answer_count": missing_answer_count,
        "table_use_image_count": table_flag_count,
        "unique_images_uploaded": len(uploaded_cache),
        "missing_images": sorted(set(missing_images)),
        "chapters": dict(sorted(chapter_counts.items())),
        "dry_run": dry_run,
    }
    print_report(report)
    return report


def sql_literal(val: Any) -> str:
    if val is None:
        return "NULL"
    if isinstance(val, bool):
        return "true" if val else "false"
    if isinstance(val, (int, float)):
        return str(val)
    if isinstance(val, (list, dict)):
        dumped = json.dumps(val, ensure_ascii=False).replace("'", "''")
        return f"'{dumped}'::jsonb"
    escaped = str(val).replace("'", "''")
    return f"'{escaped}'"


def write_upsert_sql(rows: List[Dict[str, Any]], out_path: Path) -> None:
    cols = [
        "id", "subject", "chapter", "topic", "source", "exam_tag", "q_type", "difficulty",
        "text", "svg", "options", "correct", "dist", "explanation", "dissect_ref",
        "dissect_quote", "pyqs", "figures", "solution_figures", "question_images",
        "solution_images", "flags",
    ]
    lines: List[str] = []
    for i in range(0, len(rows), 100):
        chunk = rows[i : i + 100]
        values_sql = ",\n".join(
            "  (" + ", ".join(sql_literal(r[c]) for c in cols) + ")" for r in chunk
        )
        updates = ", ".join(f"{c} = EXCLUDED.{c}" for c in cols if c != "id")
        lines.append(
            f"INSERT INTO public.questions ({', '.join(cols)}) VALUES\n{values_sql}\n"
            f"ON CONFLICT (id) DO UPDATE SET {updates};\n"
        )
    out_path.write_text("\n".join(lines), encoding="utf-8")


def print_report(report: Dict[str, Any]) -> None:
    mode = "DRY RUN" if report["dry_run"] else "LIVE IMPORT"
    print(f"\n=== {mode} REPORT ===")
    print(f"Input rows:             {report['total_input']}")
    print(f"Prepared/upserted rows: {report['total_prepared']}")
    print(f"Skipped rows:           {report['skipped_rows']}")
    print(f"Missing answer_index:   {report['missing_answer_count']}")
    print(f"table_use_image flagged:{report['table_use_image_count']}")
    print(f"Images referenced/sent: {report['unique_images_uploaded']}")
    if report["missing_images"]:
        print(f"Missing local images:   {len(report['missing_images'])} (e.g. {report['missing_images'][:5]})")
    print("\nRows per chapter:")
    for ch_key, cnt in report["chapters"].items():
        print(f"  - {ch_key}: {cnt}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Bulk import NEET questions.json + images/ into Supabase")
    parser.add_argument("--json", type=Path, required=True, help="Path to questions.json")
    parser.add_argument("--images-dir", type=Path, default=None, help="Directory containing image files (defaults to <json_dir>/images)")
    parser.add_argument("--batch-size", type=int, default=DEFAULT_BATCH_SIZE, help="Rows per upsert batch (default: 200)")
    parser.add_argument("--seed", type=Path, default=Path(__file__).parent / "seed_curriculum.json", help="Fallback seed_curriculum.json")
    parser.add_argument("--sql-out", type=Path, default=None, help="Optional path to write SQL upsert script")
    parser.add_argument("--skip-missing-answer", action="store_true", help="Skip rows without valid answer_index (0..3)")
    parser.add_argument("--dry-run", action="store_true", help="Normalize and print report without writing to Supabase")
    args = parser.parse_args()

    images_dir = args.images_dir or (args.json.parent / "images")
    supabase_url = os.environ.get("SUPABASE_URL", "").strip()
    service_key = os.environ.get("SUPABASE_SERVICE_ROLE_KEY", "").strip()

    if not args.dry_run and (not supabase_url or not service_key):
        sys.exit("Missing SUPABASE_URL or SUPABASE_SERVICE_ROLE_KEY environment variable.")

    process_import(
        json_path=args.json,
        images_dir=images_dir,
        supabase_url=supabase_url,
        service_key=service_key,
        batch_size=args.batch_size,
        dry_run=args.dry_run,
        seed_fallback=args.seed,
        sql_out=args.sql_out,
        skip_missing_answer=args.skip_missing_answer,
    )


if __name__ == "__main__":
    main()
