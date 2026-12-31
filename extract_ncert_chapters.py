"""
extract_ncert_chapters.py
-------------------------
Utility script to parse locally downloaded NCERT chapter PDFs into the exact JSON
format expected by the NEETprep Admin Portal & FastAPI backend:
  POST /api/chapters/import-ncert

Usage:
  pip install pymupdf
  python extract_ncert_chapters.py ./ncert_pdfs/kebo104.pdf --subject zoology --chapter "Animal Kingdom" --out animal_kingdom.json

How heading hierarchy detection works:
  - Scans PDF spans with font size metadata via PyMuPDF (fitz)
  - Detects numbered NCERT headings (e.g. "6.1 The DNA", "6.1.1 Structure of Polynucleotide Chain")
  - Preserves paragraph blocks and builds the chapter Table of Contents (toc) array
"""

import argparse
import json
import re
from pathlib import Path
from typing import List, Dict, Any

try:
    import fitz  # PyMuPDF
except ImportError:
    raise SystemExit("Please install PyMuPDF first: pip install pymupdf")


HEADING_RE = re.compile(r"^(\d+\.\d+(?:\.\d+)?)\s+(.+)$")


def clean_text(text: str) -> str:
    text = re.sub(r"-\s*\n\s*", "", text)
    text = re.sub(r"\s+", " ", text)
    return text.strip()


def extract_pdf_to_sections(pdf_path: Path, subject: str, chapter_title: str) -> Dict[str, Any]:
    doc = fitz.open(str(pdf_path))
    toc: List[str] = []
    sections: List[Dict[str, Any]] = []
    current_sec: Dict[str, Any] = {
        "id": "sec-intro",
        "title": f"Introduction – {chapter_title}",
        "toc": toc,
        "blocks": [],
        "videos": [],
        "aiNotes": [],
    }

    for page in doc:
        data = page.get_text("dict")
        for block in data.get("blocks", []):
            if block.get("type") != 0:
                continue
            lines_text = []
            max_font = 0.0
            for line in block.get("lines", []):
                spans = line.get("spans", [])
                if not spans:
                    continue
                line_str = "".join(sp.get("text", "") for sp in spans).strip()
                if not line_str:
                    continue
                max_font = max(max_font, max(sp.get("size", 0.0) for sp in spans))
                lines_text.append(line_str)

            para = clean_text(" ".join(lines_text))
            if not para or len(para) < 3:
                continue
            # Skip reprint/page headers
            if re.match(r"^(Reprint\s+\d{4}-\d{2}|\d{1,3})$", para):
                continue

            m = HEADING_RE.match(para)
            if m:
                code, heading = m.group(1), m.group(2).strip()
                full_title = f"{code} {heading}"
                toc.append(full_title)
                if code.count(".") == 1:
                    if current_sec["blocks"]:
                        sections.append(current_sec)
                    current_sec = {
                        "id": f"sec-{code.replace('.', '-')}",
                        "title": full_title,
                        "toc": toc,
                        "blocks": [],
                        "videos": [],
                        "aiNotes": [],
                    }
                else:
                    current_sec["blocks"].append({"type": "h3", "text": full_title})
            elif max_font >= 13.5 and len(para) < 90:
                current_sec["blocks"].append({"type": "h3", "text": para})
            else:
                current_sec["blocks"].append({"type": "p", "text": para, "marks": []})

    if current_sec["blocks"]:
        sections.append(current_sec)

    for sec in sections:
        sec["toc"] = toc

    return {
        "subject": subject,
        "chapter": chapter_title,
        "sections": sections,
    }


def main():
    parser = argparse.ArgumentParser(description="Extract NCERT PDF into NEETprep JSON format")
    parser.add_argument("pdf", type=Path, help="Path to NCERT chapter PDF")
    parser.add_argument("--subject", required=True, choices=["zoology", "botany", "physics", "chemistry"])
    parser.add_argument("--chapter", required=True, help="Exact chapter title")
    parser.add_argument("--out", type=Path, default=Path("chapter_extracted.json"))
    args = parser.parse_args()

    result = extract_pdf_to_sections(args.pdf, args.subject, args.chapter)
    args.out.write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"Extracted {len(result['sections'])} section(s) and {len(result['sections'][0]['toc']) if result['sections'] else 0} TOC headings -> {args.out}")


if __name__ == "__main__":
    main()
