# StudyAI – Your Personal AI Study Companion

StudyAI is a full-stack educational web application built for college students to prepare for exams. Upload lecture PDFs or TXT notes and convert them into concise summaries, interactive flashcards, multiple-choice quizzes, personalized study schedules, and performance analytics charts.

---

## Tech Stack

- **Frontend:** React 18 (JSX), HTML5, CSS3, JavaScript, Chart.js 4
  *(React, Babel Standalone, and Chart.js are bundled locally inside `frontend/vendor/` so the app runs cleanly with **no Node.js installation** and works even offline in a college lab!)*
- **Backend:** Python 3 + Flask + Flask-Cors
- **AI Integration:** Google Gemini API (`gemini-2.5-flash` via REST API) with a transparent Local Extractive Fallback when no API key is configured
- **Document Processing:** `pypdf` for real PDF text extraction + UTF-8/CP1252 text decoding for `.txt` files
- **Database:** SQLite (`backend/studyai.db`, auto-created on first run)

---

## Project Folder Structure

```text
StudyAI/
├── .env.example                 # Template for your Gemini API key & Flask secret
├── .gitignore
├── README.md                    # Setup, architecture & troubleshooting guide
├── sample_notes.txt             # Sample CS notes to test StudyAI right away
├── start_studyai.bat            # One-click Windows launcher
├── backend/
│   ├── app.py                   # Flask server, REST API routes & frontend serving
│   ├── ai_service.py            # Google Gemini API client + local extractive fallback
│   ├── auth.py                  # Password hashing & signed token authentication
│   ├── config.py                # Loads environment variables from .env
│   ├── database.py              # SQLite schema & connection helpers
│   ├── pdf_extractor.py         # Real PDF and TXT text extraction
│   ├── requirements.txt         # Python package dependencies
│   └── uploads/                 # Stored uploaded PDF/TXT files
└── frontend/
    ├── index.html               # App entry point loading React, Babel, Chart.js & pages
    ├── css/
    │   └── styles.css           # Blue, white & light purple responsive UI theme
    ├── vendor/                  # Offline local copies of React, ReactDOM, Babel & Chart.js
    └── js/
        ├── api.js               # Fetch API wrapper with auth token handling
        ├── App.jsx              # Root React component & navigation
        ├── components/
        │   ├── AuthModal.jsx    # Login & Sign Up modal
        │   ├── Icons.jsx        # SVG icons & StudyAI logo
        │   └── Navbar.jsx       # Navigation bar & AI status badge
        └── pages/
            ├── HomePage.jsx
            ├── DashboardPage.jsx
            ├── UploadPage.jsx
            ├── SummaryPage.jsx
            ├── FlashcardsPage.jsx
            ├── QuizPage.jsx
            ├── SchedulePage.jsx
            └── PerformancePage.jsx
```

---

## Step-by-Step Setup & Running Guide

### 1. Open a Terminal inside `StudyAI`
```powershell
cd C:\Users\user\.gemini\antigravity\scratch\StudyAI
```

### 2. Activate the Virtual Environment (already created) & Verify Packages
If you are setting up on a new laptop, create a virtual environment and install dependencies:
```powershell
python -m venv backend\venv
backend\venv\Scripts\activate
pip install -r backend\requirements.txt
```

### 3. Configure Your Gemini API Key (Optional for Testing, Recommended for Full AI)
1. Get a free API key from Google AI Studio: https://aistudio.google.com/apikey
2. Copy `.env.example` to `.env`:
   ```powershell
   copy .env.example .env
   ```
3. Open `.env` in Notepad or VS Code and replace `your_gemini_api_key_here` with your actual key:
   ```env
   GEMINI_API_KEY=AIzaSyYourRealKeyHere
   GEMINI_MODEL=gemini-2.5-flash
   FLASK_SECRET_KEY=any-random-secret-string
   PORT=5000
   ```

> **Important Note on API Key Security:** Never put your API key inside `frontend/` JavaScript files. StudyAI keeps `GEMINI_API_KEY` strictly on the Python backend inside `.env`.
>
> **What if I don't have a Gemini API key yet?** StudyAI still works! Without `GEMINI_API_KEY`, the app automatically displays a **"Local Mode"** badge and uses real local text extraction/scoring algorithms on your uploaded notes so you can test every single button and feature immediately.

### 4. Start the Application
Run:
```powershell
backend\venv\Scripts\python.exe backend\app.py
```
*(Or simply double-click `start_studyai.bat` on Windows.)*

Then open your web browser and visit:
**http://127.0.0.1:5000**

---

## How to Demo This Project at College

1. **Home Page:** Show the StudyAI landing page (`"Hello, Learner! Your Personal AI Study Companion."`) and click **Sign Up Free** to create a student account.
2. **Student Dashboard:** Show the 6 feature cards and live stats counters.
3. **Upload Study Material:** Upload `sample_notes.txt` (or your own lecture `.pdf`), show the extracted word/page count and live **Document Preview**.
4. **AI Summary Generator:** Generate a summary and show the Concise Summary, Simple Explanation, and Key Takeaways.
5. **Flashcard Generator:** Create a flashcard deck and demonstrate **Show Answer**, **Next**, **Previous**, and **Shuffle Deck**.
6. **AI Quiz Generator:** Generate a 5-question quiz, select answers, submit, and show the automatic score + explanations.
7. **Personalized Study Schedule:** Enter 2–3 subjects with exam dates and daily hours, generate a 7-day timetable, and check off completed sessions.
8. **Performance Tracking:** Open the Performance page to show the **Chart.js** Score Trend line chart, Topic Accuracy bar chart, completed quizzes table, and weak-topic alerts.

---

## Common Errors Explained Simply

- **`No readable text was found in this file`**: Your PDF is likely a scanned image (pictures of pages instead of selectable text). Use a text-based PDF or `.txt` file.
- **`Local Mode` badge instead of `Gemini AI`**: Either `.env` was not created yet, or `GEMINI_API_KEY` still has the placeholder text. Create `.env` from `.env.example`, paste your key, and restart `app.py`.
- **`Gemini API returned HTTP 400 / 403`**: Your `GEMINI_API_KEY` may be copied incorrectly or expired. Generate a fresh key in Google AI Studio and update `.env`.
- **`Address already in use` on port 5000**: Another copy of Flask is already running. Close the old terminal or change `PORT=5001` in `.env`.
