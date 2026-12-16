# How to Upload StudyAI to Git / GitHub

Your `StudyAI` project already includes all the standard files needed for GitHub:
- `README.md` — Project overview, features, and run instructions
- `.gitignore` — Automatically hides private/generated files from Git
- `.env.example` — Safe template for environment variables (never upload `.env`!)
- `LICENSE` — MIT open-source license
- `backend/requirements.txt` — Python dependencies list
- `docs/ARCHITECTURE_AND_API.md` — System architecture, SQLite schema, and API reference

---

## What TO Upload vs. What NOT to Upload

### Upload these files & folders:
- `.gitignore`
- `.env.example`
- `LICENSE`
- `README.md`
- `GIT_UPLOAD_GUIDE.md`
- `sample_notes.txt`
- `start_studyai.bat`
- `docs/`
- `frontend/` (all files inside `frontend/`)
- `backend/` files: `app.py`, `ai_service.py`, `auth.py`, `config.py`, `database.py`, `pdf_extractor.py`, `requirements.txt`, and `uploads/.gitkeep`

### DO NOT upload these (they are already listed in `.gitignore`):
- `backend/venv/` (virtual environment — huge folder; anyone cloning runs `pip install -r backend/requirements.txt`)
- `backend/__pycache__/` (Python cache files)
- `backend/studyai.db` (your local SQLite database)
- `.env` or `backend/.env` (contains your private `GEMINI_API_KEY`!)
- User-uploaded files inside `backend/uploads/` (except `.gitkeep`)

---

## Method 1: Using Git in Terminal (Recommended)

> Note: `git` is not currently installed on this laptop. Install Git for Windows from https://git-scm.com/downloads first, then restart your terminal.

1. Open PowerShell inside `StudyAI`:
   ```powershell
   cd C:\Users\user\.gemini\antigravity\scratch\StudyAI
   ```
2. Initialize Git and make your first commit (`.gitignore` will automatically skip `venv/`, `studyai.db`, `__pycache__/`, and `.env`):
   ```powershell
   git init
   git add .
   git status
   git commit -m "Initial commit: StudyAI personal AI study companion"
   ```
3. Create a new empty repository on GitHub (named `StudyAI`), then link and push it:
   ```powershell
   git branch -M main
   git remote add origin https://github.com/YOUR_USERNAME/StudyAI.git
   git push -u origin main
   ```

---

## Method 2: Upload via GitHub Website (Without Installing Git)

1. Go to https://github.com and create a **New Repository** named `StudyAI`.
2. Click **uploading an existing file**.
3. Drag and drop the allowed files/folders listed in **"What TO Upload"** above (make sure you **do not** drag `backend/venv/`, `backend/__pycache__/`, `backend/studyai.db`, or `.env`).
4. Click **Commit changes**.
