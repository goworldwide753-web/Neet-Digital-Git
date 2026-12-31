import json
import sqlite3
from pathlib import Path
from typing import List, Optional, Dict, Any

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

BASE_DIR = Path(__file__).parent
DB_PATH = BASE_DIR / "neetprep.db"
SCHEMA_PATH = BASE_DIR / "schema.sql"
SEED_PATH = BASE_DIR / "seed_curriculum.json"

app = FastAPI(title="NEETprep Question Bank & NCERT API", version="1.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


def get_conn():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db():
    with get_conn() as conn:
        conn.executescript(SCHEMA_PATH.read_text(encoding="utf-8"))
        count = conn.execute("SELECT COUNT(*) FROM subjects").fetchone()[0]
        if count == 0 and SEED_PATH.exists():
            seed = json.loads(SEED_PATH.read_text(encoding="utf-8"))
            for idx, subj in enumerate(seed.get("subjects", [])):
                conn.execute(
                    "INSERT INTO subjects (id, name, color, group_name, sort_order) VALUES (?, ?, ?, ?, ?)",
                    (subj["id"], subj["name"], subj["color"], subj["group"], idx),
                )
                for c_idx, ch in enumerate(subj.get("chapters", []), start=1):
                    title = ch["title"] if isinstance(ch, dict) else ch
                    cls_lvl = ch.get("class", "11") if isinstance(ch, dict) else "11"
                    conn.execute(
                        "INSERT OR IGNORE INTO chapters (subject_id, chapter_no, class_level, title) VALUES (?, ?, ?, ?)",
                        (subj["id"], c_idx, cls_lvl, title),
                    )
        conn.commit()


@app.on_event("startup")
def on_startup():
    init_db()


# ==================== MODELS ====================
class ChapterCreate(BaseModel):
    subject_id: str
    title: str
    chapter_no: int = 1
    class_level: str = "11"
    edition: str = "2026-27 Rationalised"


class ChapterUpdate(BaseModel):
    title: Optional[str] = None
    chapter_no: Optional[int] = None
    class_level: Optional[str] = None
    edition: Optional[str] = None


class NcertSectionPayload(BaseModel):
    subject_id: str
    chapter_title: str
    sections: List[Dict[str, Any]]


class QuestionPayload(BaseModel):
    id: str
    subject: str
    chapter: str
    topic: str = ""
    source: str = "NCERT"
    examTag: str = ""
    qType: str = "MCQ"
    difficulty: str = "Medium"
    levelText: str = ""
    text: str
    svg: str = ""
    options: List[str] = Field(..., min_length=2, max_length=5)
    correct: int
    dist: List[int] = [25, 25, 25, 25]
    explanation: str = ""
    dissectRef: str = ""
    dissectQuote: str = ""
    pyqs: List[str] = []


class NcertMarkPayload(BaseModel):
    chapter_title: str
    question_id: str
    mark_type: str  # "pyq" | "incorrect"
    snippet: str
    badge: str = "1"


# ==================== ENDPOINTS ====================
@app.get("/api/health")
def health():
    return {"status": "ok", "db": str(DB_PATH.name)}


@app.get("/api/subjects")
def list_subjects():
    with get_conn() as conn:
        subjs = [dict(r) for r in conn.execute("SELECT * FROM subjects ORDER BY sort_order").fetchall()]
        for s in subjs:
            rows = conn.execute(
                "SELECT id, chapter_no, class_level, title, edition FROM chapters WHERE subject_id = ? ORDER BY chapter_no",
                (s["id"],),
            ).fetchall()
            s["chapters"] = [dict(r) for r in rows]
        return {"subjects": subjs}


@app.post("/api/chapters")
def create_chapter(payload: ChapterCreate):
    with get_conn() as conn:
        try:
            cur = conn.execute(
                "INSERT INTO chapters (subject_id, chapter_no, class_level, title, edition) VALUES (?, ?, ?, ?, ?)",
                (payload.subject_id, payload.chapter_no, payload.class_level, payload.title, payload.edition),
            )
            conn.commit()
            return {"id": cur.lastrowid, **payload.dict()}
        except sqlite3.IntegrityError as e:
            raise HTTPException(status_code=400, detail=str(e))


@app.put("/api/chapters/{chapter_id}")
def update_chapter(chapter_id: int, payload: ChapterUpdate):
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM chapters WHERE id = ?", (chapter_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Chapter not found")
        new_title = payload.title if payload.title is not None else row["title"]
        new_no = payload.chapter_no if payload.chapter_no is not None else row["chapter_no"]
        new_cls = payload.class_level if payload.class_level is not None else row["class_level"]
        new_ed = payload.edition if payload.edition is not None else row["edition"]
        conn.execute(
            "UPDATE chapters SET title=?, chapter_no=?, class_level=?, edition=?, updated_at=CURRENT_TIMESTAMP WHERE id=?",
            (new_title, new_no, new_cls, new_ed, chapter_id),
        )
        conn.commit()
        return {"id": chapter_id, "title": new_title, "chapter_no": new_no, "class_level": new_cls, "edition": new_ed}


@app.delete("/api/chapters/{chapter_id}")
def delete_chapter(chapter_id: int):
    with get_conn() as conn:
        conn.execute("DELETE FROM chapters WHERE id = ?", (chapter_id,))
        conn.commit()
        return {"deleted": chapter_id}


@app.post("/api/chapters/import-ncert")
def import_ncert_sections(payload: NcertSectionPayload):
    with get_conn() as conn:
        ch = conn.execute(
            "SELECT id FROM chapters WHERE subject_id = ? AND title = ?",
            (payload.subject_id, payload.chapter_title),
        ).fetchone()
        if not ch:
            max_no = conn.execute("SELECT COALESCE(MAX(chapter_no), 0) FROM chapters WHERE subject_id = ?", (payload.subject_id,)).fetchone()[0]
            cur = conn.execute(
                "INSERT INTO chapters (subject_id, chapter_no, title) VALUES (?, ?, ?)",
                (payload.subject_id, max_no + 1, payload.chapter_title),
            )
            ch_id = cur.lastrowid
        else:
            ch_id = ch["id"]
            conn.execute("DELETE FROM ncert_sections WHERE chapter_id = ?", (ch_id,))

        for idx, sec in enumerate(payload.sections):
            conn.execute(
                """INSERT INTO ncert_sections
                   (chapter_id, section_code, title, toc_json, blocks_json, videos_json, ai_notes_json, sort_order)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    ch_id,
                    sec.get("id", f"sec-{idx+1}"),
                    sec.get("title", f"Section {idx+1}"),
                    json.dumps(sec.get("toc", [])),
                    json.dumps(sec.get("blocks", [])),
                    json.dumps(sec.get("videos", [])),
                    json.dumps(sec.get("aiNotes", [])),
                    idx,
                ),
            )
        conn.commit()
        return {"chapter_id": ch_id, "sections_imported": len(payload.sections)}


@app.get("/api/questions")
def list_questions(subject: Optional[str] = None, chapter: Optional[str] = None):
    with get_conn() as conn:
        q = "SELECT * FROM questions WHERE 1=1"
        params = []
        if subject:
            q += " AND subject_id = ?"
            params.append(subject)
        if chapter:
            q += " AND chapter_title = ?"
            params.append(chapter)
        rows = conn.execute(q, params).fetchall()
        out = []
        for r in rows:
            out.append({
                "id": r["id"],
                "subject": r["subject_id"],
                "chapter": r["chapter_title"],
                "topic": r["topic"],
                "source": r["source"],
                "examTag": r["exam_tag"],
                "qType": r["q_type"],
                "difficulty": r["difficulty"],
                "levelText": r["level_text"],
                "text": r["question_text"],
                "svg": r["diagram_svg"],
                "options": json.loads(r["options_json"]),
                "correct": r["correct_index"],
                "dist": json.loads(r["distribution_json"]),
                "explanation": r["explanation"],
                "dissectRef": r["dissect_ref"],
                "dissectQuote": r["dissect_quote"],
                "pyqs": json.loads(r["pyqs_json"]),
            })
        return {"questions": out}


@app.post("/api/questions/import")
def import_questions(questions: List[QuestionPayload]):
    with get_conn() as conn:
        for q in questions:
            conn.execute(
                """INSERT OR REPLACE INTO questions
                   (id, subject_id, chapter_title, topic, source, exam_tag, q_type, difficulty,
                    level_text, question_text, diagram_svg, options_json, correct_index,
                    distribution_json, explanation, dissect_ref, dissect_quote, pyqs_json)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    q.id, q.subject, q.chapter, q.topic, q.source, q.examTag, q.qType,
                    q.difficulty, q.levelText, q.text, q.svg, json.dumps(q.options),
                    q.correct, json.dumps(q.dist), q.explanation, q.dissectRef,
                    q.dissectQuote, json.dumps(q.pyqs),
                ),
            )
        conn.commit()
        return {"imported": len(questions)}


@app.post("/api/ncert-marks")
def add_ncert_mark(payload: NcertMarkPayload):
    if payload.mark_type not in ("pyq", "incorrect"):
        raise HTTPException(status_code=400, detail="mark_type must be 'pyq' or 'incorrect'")
    with get_conn() as conn:
        cur = conn.execute(
            "INSERT INTO ncert_marks (chapter_title, question_id, mark_type, snippet, badge) VALUES (?, ?, ?, ?, ?)",
            (payload.chapter_title, payload.question_id, payload.mark_type, payload.snippet, payload.badge),
        )
        conn.commit()
        return {"id": cur.lastrowid, **payload.dict()}


@app.get("/api/ncert-marks")
def list_ncert_marks(chapter_title: Optional[str] = None):
    with get_conn() as conn:
        if chapter_title:
            rows = conn.execute("SELECT * FROM ncert_marks WHERE chapter_title = ?", (chapter_title,)).fetchall()
        else:
            rows = conn.execute("SELECT * FROM ncert_marks").fetchall()
        return {"marks": [dict(r) for r in rows]}
