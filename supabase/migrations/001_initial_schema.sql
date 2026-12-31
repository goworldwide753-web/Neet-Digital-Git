-- Supabase migration for NEET Digital Q-Bank
-- Matches project ref: qlopqapipiytulovpbpu
-- Never place service_role keys in frontend code.

-- 1. Chapters table (79 official 2026-27 NCERT chapters)
CREATE TABLE IF NOT EXISTS public.chapters (
  id BIGSERIAL PRIMARY KEY,
  subject TEXT NOT NULL CHECK (subject IN ('zoology', 'botany', 'physics', 'chemistry')),
  name TEXT NOT NULL,
  sort_order INTEGER NOT NULL DEFAULT 0,
  class_level TEXT NOT NULL DEFAULT '11',
  edition TEXT NOT NULL DEFAULT '2026-27 Rationalised NCERT',
  ncert_json JSONB NOT NULL DEFAULT '{}'::jsonb,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  CONSTRAINT chapters_subject_name_key UNIQUE (subject, name)
);

CREATE INDEX IF NOT EXISTS idx_chapters_subject_sort
  ON public.chapters (subject, sort_order);

-- 2. Questions table
CREATE TABLE IF NOT EXISTS public.questions (
  id TEXT PRIMARY KEY,
  subject TEXT NOT NULL CHECK (subject IN ('zoology', 'botany', 'physics', 'chemistry')),
  chapter TEXT NOT NULL,
  topic TEXT NOT NULL DEFAULT '',
  source TEXT NOT NULL DEFAULT 'NCERT' CHECK (source IN ('PYQ', 'NCERT')),
  exam_tag TEXT NOT NULL DEFAULT '',
  q_type TEXT NOT NULL DEFAULT 'MCQ',
  difficulty TEXT NOT NULL DEFAULT 'Medium',
  text TEXT NOT NULL,
  svg TEXT NOT NULL DEFAULT '',
  options JSONB NOT NULL CHECK (jsonb_typeof(options) = 'array' AND jsonb_array_length(options) = 4),
  correct INTEGER NOT NULL CHECK (correct >= 0 AND correct <= 3),
  dist JSONB NOT NULL DEFAULT '[25,25,25,25]'::jsonb,
  explanation TEXT NOT NULL DEFAULT '',
  dissect_ref TEXT NOT NULL DEFAULT '',
  dissect_quote TEXT NOT NULL DEFAULT '',
  pyqs JSONB NOT NULL DEFAULT '[]'::jsonb,
  figures JSONB NOT NULL DEFAULT '[]'::jsonb,
  solution_figures JSONB NOT NULL DEFAULT '[]'::jsonb,
  question_images JSONB NOT NULL DEFAULT '[]'::jsonb,
  solution_images JSONB NOT NULL DEFAULT '[]'::jsonb,
  flags JSONB NOT NULL DEFAULT '[]'::jsonb,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_questions_subject_chapter
  ON public.questions (subject, chapter);

-- 3. Lightweight RPC for exact chapter counts without transferring question payloads
CREATE OR REPLACE FUNCTION public.get_chapter_question_counts()
RETURNS TABLE (subject TEXT, chapter TEXT, question_count BIGINT)
LANGUAGE sql
STABLE
SECURITY INVOKER
SET search_path = ''
AS $$
  SELECT q.subject, q.chapter, COUNT(*)::BIGINT AS question_count
  FROM public.questions AS q
  GROUP BY q.subject, q.chapter
  ORDER BY q.subject, q.chapter;
$$;

-- 4. Explicit Data API grants (RLS enforced below)
GRANT USAGE ON SCHEMA public TO anon, authenticated;
GRANT SELECT ON TABLE public.chapters TO anon, authenticated;
GRANT INSERT, UPDATE, DELETE ON TABLE public.chapters TO authenticated;
GRANT USAGE, SELECT ON SEQUENCE public.chapters_id_seq TO authenticated;
GRANT SELECT ON TABLE public.questions TO anon, authenticated;
GRANT INSERT, UPDATE, DELETE ON TABLE public.questions TO authenticated;
GRANT EXECUTE ON FUNCTION public.get_chapter_question_counts() TO anon, authenticated;

-- 5. Row Level Security (RLS)
ALTER TABLE public.chapters ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.questions ENABLE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS "chapters_public_select" ON public.chapters;
CREATE POLICY "chapters_public_select"
  ON public.chapters
  FOR SELECT
  TO anon, authenticated
  USING (true);

DROP POLICY IF EXISTS "chapters_admin_insert" ON public.chapters;
CREATE POLICY "chapters_admin_insert"
  ON public.chapters
  FOR INSERT
  TO authenticated
  WITH CHECK (((select auth.jwt()) -> 'app_metadata' ->> 'role') = 'admin');

DROP POLICY IF EXISTS "chapters_admin_update" ON public.chapters;
CREATE POLICY "chapters_admin_update"
  ON public.chapters
  FOR UPDATE
  TO authenticated
  USING (((select auth.jwt()) -> 'app_metadata' ->> 'role') = 'admin')
  WITH CHECK (((select auth.jwt()) -> 'app_metadata' ->> 'role') = 'admin');

DROP POLICY IF EXISTS "chapters_admin_delete" ON public.chapters;
CREATE POLICY "chapters_admin_delete"
  ON public.chapters
  FOR DELETE
  TO authenticated
  USING (((select auth.jwt()) -> 'app_metadata' ->> 'role') = 'admin');

DROP POLICY IF EXISTS "questions_public_select" ON public.questions;
CREATE POLICY "questions_public_select"
  ON public.questions
  FOR SELECT
  TO anon, authenticated
  USING (true);

DROP POLICY IF EXISTS "questions_admin_insert" ON public.questions;
CREATE POLICY "questions_admin_insert"
  ON public.questions
  FOR INSERT
  TO authenticated
  WITH CHECK (((select auth.jwt()) -> 'app_metadata' ->> 'role') = 'admin');

DROP POLICY IF EXISTS "questions_admin_update" ON public.questions;
CREATE POLICY "questions_admin_update"
  ON public.questions
  FOR UPDATE
  TO authenticated
  USING (((select auth.jwt()) -> 'app_metadata' ->> 'role') = 'admin')
  WITH CHECK (((select auth.jwt()) -> 'app_metadata' ->> 'role') = 'admin');

DROP POLICY IF EXISTS "questions_admin_delete" ON public.questions;
CREATE POLICY "questions_admin_delete"
  ON public.questions
  FOR DELETE
  TO authenticated
  USING (((select auth.jwt()) -> 'app_metadata' ->> 'role') = 'admin');

-- 6. Public Storage bucket `question-images` + RLS policies
INSERT INTO storage.buckets (id, name, public, file_size_limit, allowed_mime_types)
VALUES (
  'question-images',
  'question-images',
  true,
  5242880,
  ARRAY['image/png', 'image/webp', 'image/jpeg', 'image/svg+xml']
)
ON CONFLICT (id) DO UPDATE SET
  public = EXCLUDED.public,
  file_size_limit = EXCLUDED.file_size_limit,
  allowed_mime_types = EXCLUDED.allowed_mime_types;

DROP POLICY IF EXISTS "question_images_public_select" ON storage.objects;
CREATE POLICY "question_images_public_select"
  ON storage.objects
  FOR SELECT
  TO anon, authenticated
  USING (bucket_id = 'question-images');

DROP POLICY IF EXISTS "question_images_admin_insert" ON storage.objects;
CREATE POLICY "question_images_admin_insert"
  ON storage.objects
  FOR INSERT
  TO authenticated
  WITH CHECK (
    bucket_id = 'question-images'
    AND (((select auth.jwt()) -> 'app_metadata' ->> 'role') = 'admin')
  );

DROP POLICY IF EXISTS "question_images_admin_update" ON storage.objects;
CREATE POLICY "question_images_admin_update"
  ON storage.objects
  FOR UPDATE
  TO authenticated
  USING (
    bucket_id = 'question-images'
    AND (((select auth.jwt()) -> 'app_metadata' ->> 'role') = 'admin')
  )
  WITH CHECK (
    bucket_id = 'question-images'
    AND (((select auth.jwt()) -> 'app_metadata' ->> 'role') = 'admin')
  );

DROP POLICY IF EXISTS "question_images_admin_delete" ON storage.objects;
CREATE POLICY "question_images_admin_delete"
  ON storage.objects
  FOR DELETE
  TO authenticated
  USING (
    bucket_id = 'question-images'
    AND (((select auth.jwt()) -> 'app_metadata' ->> 'role') = 'admin')
  );

-- 7. Auto-promote configured admin email once verified
CREATE OR REPLACE FUNCTION public.promote_configured_admin()
RETURNS trigger
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = ''
AS $$
BEGIN
  IF lower(NEW.email) = 'goworldwide753@gmail.com'
     AND NEW.email_confirmed_at IS NOT NULL THEN
    NEW.raw_app_meta_data := COALESCE(NEW.raw_app_meta_data, '{}'::jsonb) || '{"role":"admin"}'::jsonb;
  END IF;
  RETURN NEW;
END;
$$;

REVOKE EXECUTE ON FUNCTION public.promote_configured_admin() FROM PUBLIC, anon, authenticated;

DROP TRIGGER IF EXISTS trg_promote_configured_admin ON auth.users;
CREATE TRIGGER trg_promote_configured_admin
  BEFORE INSERT OR UPDATE OF email, email_confirmed_at ON auth.users
  FOR EACH ROW
  EXECUTE FUNCTION public.promote_configured_admin();
