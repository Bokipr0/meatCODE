-- 0044 · 2026-12-10 · Claude (Fable 5.2) · Each uploaded file is stored in the column of its own format.
-- Lior, 2026-12-10: the full file must sit, in its own format, in a specific column of the table. 0043 kept every file
-- in one column (content). This adds one column per format; a row fills exactly the one that matches file_format:
--   pdf_file   the complete .pdf        docx_file  the complete .docx      xlsx_file  the complete .xlsx
--   png_file   the complete .png        jpg_file   the complete .jpg
-- Rows stored before this (13 test files on staging) are copied into their column. `content` stays, no longer
-- required and no longer written: nothing is dropped here. Applies to both research-log databases. Additive only.
BEGIN;
SET LOCAL lock_timeout='3s';
SET LOCAL statement_timeout='60s';

ALTER TABLE user_research.uploaded_files
 ADD COLUMN IF NOT EXISTS
 pdf_file bytea,
 ADD COLUMN IF NOT EXISTS
 docx_file bytea,
 ADD COLUMN IF NOT EXISTS
 xlsx_file bytea,
 ADD COLUMN IF NOT EXISTS
 png_file bytea,
 ADD COLUMN IF NOT EXISTS
 jpg_file bytea;
ALTER TABLE user_research.uploaded_files ALTER COLUMN content DROP NOT NULL;

UPDATE user_research.uploaded_files SET
 pdf_file  = CASE WHEN file_format = 'pdf'  THEN content END,
 docx_file = CASE WHEN file_format = 'docx' THEN content END,
 xlsx_file = CASE WHEN file_format = 'xlsx' THEN content END,
 png_file  = CASE WHEN file_format = 'png'  THEN content END,
 jpg_file  = CASE WHEN file_format = 'jpg'  THEN content END
WHERE content IS NOT NULL AND num_nonnulls(pdf_file, docx_file, xlsx_file, png_file, jpg_file) = 0;

DO $one$ BEGIN
 IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'uploaded_files_file_in_its_column') THEN
  ALTER TABLE user_research.uploaded_files ADD CONSTRAINT uploaded_files_file_in_its_column CHECK (
   (pdf_file  IS NULL OR file_format = 'pdf')  AND (docx_file IS NULL OR file_format = 'docx') AND
   (xlsx_file IS NULL OR file_format = 'xlsx') AND (png_file  IS NULL OR file_format = 'png')  AND
   (jpg_file  IS NULL OR file_format = 'jpg')  AND
   (content IS NOT NULL OR num_nonnulls(pdf_file, docx_file, xlsx_file, png_file, jpg_file) = 1));
 END IF;
END $one$;
COMMENT ON COLUMN user_research.uploaded_files.pdf_file IS 'The complete original .pdf file (filled only when file_format = pdf).';
COMMENT ON COLUMN user_research.uploaded_files.docx_file IS 'The complete original .docx file (filled only when file_format = docx).';
COMMENT ON COLUMN user_research.uploaded_files.xlsx_file IS 'The complete original .xlsx file (filled only when file_format = xlsx).';
COMMENT ON COLUMN user_research.uploaded_files.png_file IS 'The complete original .png file (filled only when file_format = png).';
COMMENT ON COLUMN user_research.uploaded_files.jpg_file IS 'The complete original .jpg file (filled only when file_format = jpg).';
COMMENT ON COLUMN user_research.uploaded_files.content IS 'First version only (before migration 0044): the file, whatever its format. New rows leave it empty; the file is in its format column.';
COMMIT;
