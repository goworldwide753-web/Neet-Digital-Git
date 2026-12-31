# NEET Digital — Supabase-Backed NEET Exam Prep App

Live NEETprep-inspired exam prep web app powered by **Supabase** (Postgres + Auth + Storage + RLS) with zero local Python server required.

## What's Included
- `index.html` — Single-page frontend connected to Supabase via CDN (`@supabase/supabase-js@2`). Loads only the 79 official 2026–27 NCERT chapters and lightweight question counts on initial boot; fetches questions on demand per chapter/test.
- `assets/mentorship-banner.webp` — Optimized WebP home carousel banner (reduced from 1.4 MB inline PNG to 46 KB).
- `supabase/migrations/001_initial_schema.sql` — Tables (`chapters`, `questions`), composite index `(subject, chapter)`, `get_chapter_question_counts()` RPC, public `question-images` Storage bucket, RLS policies, and verified-email admin auto-promotion trigger.
- `seed_curriculum.json` — Official 2026–27 NCERT chapter list (79 chapters: Zoology 15, Botany 17, Physics 28, Chemistry 19).
- `import_to_supabase.py` — Bulk importer for `questions.json` + `images/` (OCR cleanup, `biology` → `botany`/`zoology` auto-routing, chapter aliases, duplicate ID disambiguation, WebP/PNG compression, selective diagram uploads, batched 200-row upserts).
- `import_to_supabase.ipynb` — Google Colab version of the bulk importer.

## Security Rules
- Only the **Project URL** and **public publishable/anon key** live in `index.html`.
- **Never** commit `SUPABASE_SERVICE_ROLE_KEY` to GitHub or frontend code.
- Writes to `chapters`, `questions`, and `question-images` require an authenticated user with `app_metadata.role = 'admin'`.

## Bulk Import (`questions.json` + `images/`)
```bash
pip install -r requirements.txt
export SUPABASE_URL="https://qlopqapipiytulovpbpu.supabase.co"
export SUPABASE_SERVICE_ROLE_KEY="<your-service-role-key>"

# Preview normalization & image count first
python import_to_supabase.py --json ./questions.json --images-dir ./images --dry-run

# Upload referenced images & batch-upsert rows
python import_to_supabase.py --json ./questions.json --images-dir ./images --batch-size 200
```
Or open `import_to_supabase.ipynb` in Google Colab and add `SUPABASE_SERVICE_ROLE_KEY` in Colab Secrets.

## Deploy
- **Vercel (Personal):** Import `goworldwide753-web/Neet-Digital-Git` → Framework Preset: **Other** → Build Command: *(empty)* → Output Directory: `.` → Deploy.
- **Netlify (Commercial):** Import `goworldwide753-web/Neet-Digital-Git` → Build command: *(empty)* → Publish directory: `.` → Deploy site.
