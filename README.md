# NEETprep Full-Stack (Separated Frontend + Backend + Admin Portal)

## Folder Structure
- `backend/server.py` — FastAPI REST server backed by SQLite (`neetprep.db`)
- `backend/schema.sql` — Normalized schema for subjects, chapters, NCERT sections, questions, PYQ marks, and user progress
- `backend/seed_curriculum.json` — Official 2026-27 rationalised NCERT chapter lists for Zoology (15), Botany (17), Physics (28), and Chemistry (19)
- `backend/extract_ncert_chapters.py` — Local CLI script to convert NCERT chapter PDFs into heading-hierarchy JSON ready for the Admin Portal
- `frontend/index.html` — Single-file frontend with Home Dashboard, Question Bank, Chapter Detail, NCERT Reader (`PYQ Marked` / `Incorrect Qs`), CBT Player, and **Admin Portal**

## Run Locally
```bash
cd backend
pip install -r requirements.txt
uvicorn server:app --reload --port 8000
```
Open `frontend/index.html` in a browser, go to **Profile → Admin Portal**, and optionally set your backend API URL (`http://localhost:8000`) to sync changes directly with SQLite.

## Extract an NCERT PDF Chapter
```bash
python backend/extract_ncert_chapters.py path/to/chapter.pdf \
  --subject botany \
  --chapter "Molecular Basis of Inheritance" \
  --out molecular_basis.json
```
Then upload or paste `molecular_basis.json` in **Admin Portal → NCERT Chapters**.
