CREATE TABLE IF NOT EXISTS subjects (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    color TEXT NOT NULL DEFAULT '#F59E0B',
    group_name TEXT NOT NULL,
    sort_order INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS chapters (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    subject_id TEXT NOT NULL,
    chapter_no INTEGER NOT NULL,
    class_level TEXT NOT NULL DEFAULT '11',
    title TEXT NOT NULL,
    edition TEXT NOT NULL DEFAULT '2026-27 Rationalised',
    updated_at TEXT DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (subject_id) REFERENCES subjects(id) ON DELETE CASCADE,
    UNIQUE(subject_id, title)
);

CREATE TABLE IF NOT EXISTS ncert_sections (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    chapter_id INTEGER NOT NULL,
    section_code TEXT NOT NULL,
    title TEXT NOT NULL,
    toc_json TEXT NOT NULL DEFAULT '[]',
    blocks_json TEXT NOT NULL DEFAULT '[]',
    videos_json TEXT NOT NULL DEFAULT '[]',
    ai_notes_json TEXT NOT NULL DEFAULT '[]',
    sort_order INTEGER NOT NULL DEFAULT 0,
    FOREIGN KEY (chapter_id) REFERENCES chapters(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS questions (
    id TEXT PRIMARY KEY,
    subject_id TEXT NOT NULL,
    chapter_title TEXT NOT NULL,
    topic TEXT DEFAULT '',
    source TEXT NOT NULL DEFAULT 'NCERT',
    exam_tag TEXT DEFAULT '',
    q_type TEXT NOT NULL DEFAULT 'MCQ',
    difficulty TEXT NOT NULL DEFAULT 'Medium',
    level_text TEXT DEFAULT '',
    question_text TEXT NOT NULL,
    diagram_svg TEXT DEFAULT '',
    options_json TEXT NOT NULL,
    correct_index INTEGER NOT NULL,
    distribution_json TEXT NOT NULL DEFAULT '[25,25,25,25]',
    explanation TEXT DEFAULT '',
    dissect_ref TEXT DEFAULT '',
    dissect_quote TEXT DEFAULT '',
    pyqs_json TEXT NOT NULL DEFAULT '[]',
    created_at TEXT DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (subject_id) REFERENCES subjects(id)
);

CREATE TABLE IF NOT EXISTS ncert_marks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    chapter_title TEXT NOT NULL,
    question_id TEXT NOT NULL,
    mark_type TEXT NOT NULL CHECK(mark_type IN ('pyq', 'incorrect')),
    snippet TEXT NOT NULL,
    badge TEXT DEFAULT '1',
    created_at TEXT DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (question_id) REFERENCES questions(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS user_progress (
    question_id TEXT PRIMARY KEY,
    chosen_index INTEGER,
    is_bookmarked INTEGER NOT NULL DEFAULT 0,
    note TEXT DEFAULT '',
    updated_at TEXT DEFAULT CURRENT_TIMESTAMP
);
