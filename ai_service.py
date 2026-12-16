"""AI generation service using Google Gemini API with transparent local fallback."""

from __future__ import annotations

import json
import re
from collections import Counter
from datetime import date, datetime, timedelta
from typing import Any

import requests

from config import Config

STOPWORDS = {
    "about", "above", "after", "again", "against", "all", "also", "among", "and",
    "any", "are", "because", "been", "before", "being", "below", "between", "both",
    "but", "can", "could", "did", "does", "doing", "down", "during", "each", "few",
    "for", "from", "further", "had", "has", "have", "having", "here", "how", "into",
    "its", "itself", "just", "more", "most", "much", "must", "not", "now", "off",
    "once", "only", "other", "our", "out", "over", "own", "same", "should", "some",
    "such", "than", "that", "the", "their", "them", "then", "there", "these", "they",
    "this", "those", "through", "under", "until", "very", "was", "were", "what",
    "when", "where", "which", "while", "who", "whom", "why", "will", "with", "would",
    "your", "page", "study", "notes", "chapter", "section", "example", "using",
}

STYLE_GUIDANCE = {
    "concise": "Create a crisp, exam-focused concise summary with clear structure.",
    "beginner": "Explain concepts in very simple, beginner-friendly language with everyday analogies.",
    "revision": "Format as high-yield last-minute exam revision notes highlighting definitions and formulas.",
}


def _strip_json_fences(raw_text: str) -> str:
    """Remove markdown code fences around JSON if a model wraps its output."""
    cleaned = raw_text.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
        cleaned = re.sub(r"\s*```$", "", cleaned)
    return cleaned.strip()


def _call_gemini_json(prompt: str) -> tuple[dict[str, Any] | None, str | None]:
    """
    Call the Google Gemini REST API and parse the JSON response.

    Returns:
        (parsed_json, error_message)
    """
    if not Config.is_gemini_configured():
        return None, (
            "GEMINI_API_KEY is not configured in .env. "
            "Running in transparent Local Extractive Mode instead."
        )

    url = (
        f"https://generativelanguage.googleapis.com/v1beta/models/"
        f"{Config.GEMINI_MODEL}:generateContent"
    )
    payload = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {
            "temperature": 0.35,
            "responseMimeType": "application/json",
        },
    }

    try:
        response = requests.post(
            url,
            params={"key": Config.GEMINI_API_KEY},
            json=payload,
            timeout=45,
        )
        if response.status_code != 200:
            err_detail = response.text[:300]
            try:
                err_json = response.json()
                err_detail = err_json.get("error", {}).get("message", err_detail)
            except ValueError:
                pass
            return None, f"Gemini API returned HTTP {response.status_code}: {err_detail}"

        data = response.json()
        candidates = data.get("candidates", [])
        if not candidates:
            return None, "Gemini API returned no candidates for this prompt."

        parts = candidates[0].get("content", {}).get("parts", [])
        text_out = "".join(part.get("text", "") for part in parts).strip()
        if not text_out:
            return None, "Gemini API returned an empty response."

        parsed = json.loads(_strip_json_fences(text_out))
        if not isinstance(parsed, dict):
            return None, "Gemini API returned unexpected JSON structure."
        return parsed, None
    except requests.RequestException as exc:
        return None, f"Could not reach Gemini API: {exc}"
    except json.JSONDecodeError as exc:
        return None, f"Failed to parse Gemini JSON response: {exc}"


def _prepare_document_excerpt(text: str, max_chars: int = 22000) -> str:
    """Clean page markers slightly and keep text within safe prompt limits."""
    cleaned = re.sub(r"--- Page \d+ ---", "\n", text).strip()
    if len(cleaned) <= max_chars:
        return cleaned
    return cleaned[:max_chars] + "\n\n[Document truncated for length]"


def _split_sentences(text: str) -> list[str]:
    """Split document text into clean, readable sentences."""
    cleaned = re.sub(r"--- Page \d+ ---", " ", text)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    raw_sentences = re.split(r"(?<=[.!?])\s+", cleaned)
    return [s.strip() for s in raw_sentences if len(s.strip().split()) >= 6]


def _extract_keywords(text: str, limit: int = 25) -> list[str]:
    """Extract the most frequent meaningful terms from the document."""
    words = re.findall(r"\b[A-Za-z][A-Za-z0-9\-]{3,}\b", text)
    counts = Counter(w for w in words if w.lower() not in STOPWORDS)
    return [word for word, _ in counts.most_common(limit)]


def _score_sentences(sentences: list[str], keywords: list[str]) -> list[tuple[float, int, str]]:
    """Score sentences by keyword density for extractive summarization."""
    kw_weights = {kw.lower(): len(keywords) - idx for idx, kw in enumerate(keywords)}
    scored = []
    for idx, sent in enumerate(sentences):
        tokens = re.findall(r"\b[A-Za-z][A-Za-z0-9\-]{3,}\b", sent.lower())
        score = sum(kw_weights.get(tok, 0) for tok in tokens) / max(len(tokens), 1)
        if 8 <= len(sent.split()) <= 38:
            score += 2.0
        scored.append((score, idx, sent))
    return scored


def generate_summary(text: str, filename: str, style: str = "concise") -> dict[str, Any]:
    """Generate a summary, simple explanation, and key points from document text."""
    excerpt = _prepare_document_excerpt(text)
    style_key = style if style in STYLE_GUIDANCE else "concise"

    prompt = f"""
You are StudyAI, an expert college tutor. Analyze the study material below from "{filename}".
{STYLE_GUIDANCE[style_key]}

Return ONLY valid JSON with this exact schema:
{{
  "title": "Short descriptive title for these study notes",
  "summary": "A clear, well-organized 2-3 paragraph summary of the material.",
  "simple_explanation": "A beginner-friendly explanation in plain, easy-to-understand words.",
  "key_points": ["Key takeaway 1", "Key takeaway 2", "Key takeaway 3", "Key takeaway 4", "Key takeaway 5"]
}}

STUDY MATERIAL:
{excerpt}
""".strip()

    ai_data, err = _call_gemini_json(prompt)
    if ai_data and ai_data.get("summary"):
        key_points = ai_data.get("key_points") or []
        if not isinstance(key_points, list):
            key_points = [str(key_points)]
        return {
            "title": str(ai_data.get("title") or f"Summary: {filename}"),
            "summary": str(ai_data["summary"]),
            "simple_explanation": str(ai_data.get("simple_explanation") or ai_data["summary"]),
            "key_points": [str(p) for p in key_points[:8]],
            "source_mode": "gemini",
            "notice": None,
        }

    # Transparent local extractive fallback based directly on the uploaded document text.
    sentences = _split_sentences(text)
    keywords = _extract_keywords(text)
    if not sentences:
        snippet = excerpt[:600] if excerpt else "No readable text found in document."
        return {
            "title": f"Summary: {filename}",
            "summary": snippet,
            "simple_explanation": "This document has very short or non-sentence text, so its raw excerpt is shown above.",
            "key_points": [snippet[:140]] if snippet else [],
            "source_mode": "local_fallback",
            "notice": err,
        }

    scored = sorted(_score_sentences(sentences, keywords), key=lambda item: item[0], reverse=True)
    top_count = min(6, max(2, len(sentences) // 3))
    top_selected = sorted(scored[:top_count], key=lambda item: item[1])
    summary_text = " ".join(item[2] for item in top_selected)

    top_terms = ", ".join(keywords[:6]) if keywords else "the core concepts in your file"
    simple_explanation = (
        f"In simple terms, '{filename}' focuses on {top_terms}. "
        f"Start by understanding how each of these core ideas connects: {top_selected[0][2]}"
    )
    key_points = [item[2] for item in top_selected[:5]]

    return {
        "title": f"Extractive Summary: {filename}",
        "summary": summary_text,
        "simple_explanation": simple_explanation,
        "key_points": key_points,
        "source_mode": "local_fallback",
        "notice": err,
    }


def generate_flashcards(text: str, filename: str, count: int = 8) -> dict[str, Any]:
    """Generate question-and-answer flashcards from document text."""
    count = max(3, min(int(count), 15))
    excerpt = _prepare_document_excerpt(text)

    prompt = f"""
You are StudyAI, a college exam coach. Create {count} study flashcards from "{filename}".
Each flashcard should test an important concept, definition, formula, or fact from the material.

Return ONLY valid JSON with this exact schema:
{{
  "title": "Flashcard deck title",
  "cards": [
    {{
      "question": "Clear, specific question?",
      "answer": "Concise, accurate answer.",
      "topic": "Short 1-3 word topic tag"
    }}
  ]
}}

STUDY MATERIAL:
{excerpt}
""".strip()

    ai_data, err = _call_gemini_json(prompt)
    if ai_data and isinstance(ai_data.get("cards"), list) and len(ai_data["cards"]) > 0:
        cleaned_cards = []
        for card in ai_data["cards"][:count]:
            if isinstance(card, dict) and card.get("question") and card.get("answer"):
                cleaned_cards.append(
                    {
                        "question": str(card["question"]).strip(),
                        "answer": str(card["answer"]).strip(),
                        "topic": str(card.get("topic") or "General").strip(),
                    }
                )
        if cleaned_cards:
            return {
                "title": str(ai_data.get("title") or f"Flashcards: {filename}"),
                "cards": cleaned_cards,
                "source_mode": "gemini",
                "notice": None,
            }

    # Local extractive flashcard builder from definitions and key sentences in the uploaded text.
    sentences = _split_sentences(text)
    keywords = _extract_keywords(text, limit=30)
    cards = []
    used_sentences = set()

    # Pass 1: Look for "Term is/means/refers to Definition" patterns.
    def_pattern = re.compile(
        r"^([A-Z][A-Za-z0-9\s\-/]{2,45}?)\s+(?:is|are|means|refers to|defined as)\s+(.+)$"
    )
    for sent in sentences:
        if len(cards) >= count:
            break
        match = def_pattern.match(sent)
        if match:
            term = match.group(1).strip()
            definition = match.group(2).strip()
            if len(term.split()) <= 6 and len(definition.split()) >= 4:
                cards.append(
                    {
                        "question": f"What is {term}?",
                        "answer": sent,
                        "topic": term.split()[0].title(),
                    }
                )
                used_sentences.add(sent)

    # Pass 2: Build concept-review cards from highest-scoring remaining sentences.
    scored = sorted(_score_sentences(sentences, keywords), key=lambda item: item[0], reverse=True)
    for _, _, sent in scored:
        if len(cards) >= count:
            break
        if sent in used_sentences:
            continue
        matched_kw = next(
            (kw for kw in keywords if re.search(rf"\b{re.escape(kw)}\b", sent, re.IGNORECASE)),
            "Core Concept",
        )
        cards.append(
            {
                "question": f"Explain the key point regarding '{matched_kw}' from {filename}.",
                "answer": sent,
                "topic": matched_kw.title(),
            }
        )
        used_sentences.add(sent)

    if not cards:
        cards.append(
            {
                "question": f"What is the main content of {filename}?",
                "answer": excerpt[:300] or "No readable text was found in this file.",
                "topic": "Overview",
            }
        )

    return {
        "title": f"Flashcards: {filename}",
        "cards": cards,
        "source_mode": "local_fallback",
        "notice": err,
    }


def generate_quiz(text: str, filename: str, num_questions: int = 5) -> dict[str, Any]:
    """Generate multiple-choice questions (4 options each) from document text."""
    num_questions = max(3, min(int(num_questions), 15))
    excerpt = _prepare_document_excerpt(text)

    prompt = f"""
You are StudyAI, an exam generator for college students.
Create {num_questions} multiple-choice questions based ONLY on the study material below from "{filename}".
Every question must have exactly 4 distinct options, one correct_index (0-3), a helpful explanation, and a short topic name.

Return ONLY valid JSON with this exact schema:
{{
  "title": "Quiz title",
  "questions": [
    {{
      "question": "Question text?",
      "options": ["Option A", "Option B", "Option C", "Option D"],
      "correct_index": 0,
      "explanation": "Why this option is correct based on the notes.",
      "topic": "Short Topic Name"
    }}
  ]
}}

STUDY MATERIAL:
{excerpt}
""".strip()

    ai_data, err = _call_gemini_json(prompt)
    if ai_data and isinstance(ai_data.get("questions"), list):
        valid_questions = []
        for q in ai_data["questions"][:num_questions]:
            if not isinstance(q, dict):
                continue
            options = q.get("options")
            correct_idx = q.get("correct_index")
            if (
                q.get("question")
                and isinstance(options, list)
                and len(options) == 4
                and isinstance(correct_idx, int)
                and 0 <= correct_idx <= 3
            ):
                valid_questions.append(
                    {
                        "question": str(q["question"]).strip(),
                        "options": [str(opt).strip() for opt in options],
                        "correct_index": correct_idx,
                        "explanation": str(q.get("explanation") or "Review the corresponding section in your notes.").strip(),
                        "topic": str(q.get("topic") or "General").strip(),
                    }
                )
        if valid_questions:
            return {
                "title": str(ai_data.get("title") or f"Quiz: {filename}"),
                "questions": valid_questions,
                "source_mode": "gemini",
                "notice": None,
            }

    # Local fallback: build real term-completion MCQs from actual sentences & vocabulary in the document.
    sentences = _split_sentences(text)
    keywords = _extract_keywords(text, limit=40)
    scored = sorted(_score_sentences(sentences, keywords), key=lambda item: item[0], reverse=True)

    fallback_pool = ["Algorithm", "Protocol", "Architecture", "Framework", "Database", "Variable", "Function", "Memory"]
    vocab = list(dict.fromkeys([kw for kw in keywords] + fallback_pool))

    questions = []
    for _, _, sent in scored:
        if len(questions) >= num_questions:
            break
        target_kw = None
        for kw in keywords:
            if re.search(rf"\b{re.escape(kw)}\b", sent, re.IGNORECASE):
                target_kw = kw
                break
        if not target_kw:
            continue

        blanked = re.sub(
            rf"\b{re.escape(target_kw)}\b",
            "________",
            sent,
            count=1,
            flags=re.IGNORECASE,
        )
        distractors = [w for w in vocab if w.lower() != target_kw.lower()][:3]
        if len(distractors) < 3:
            continue

        # Deterministic rotation so correct option isn't always index 0.
        correct_idx = len(questions) % 4
        options = distractors.copy()
        options.insert(correct_idx, target_kw)

        questions.append(
            {
                "question": f"Fill in the blank based on your study notes: \"{blanked}\"",
                "options": options,
                "correct_index": correct_idx,
                "explanation": f"From your document: \"{sent}\"",
                "topic": target_kw.title(),
            }
        )

    if not questions:
        questions.append(
            {
                "question": f"Which file is currently being studied?",
                "options": [filename, "Unrelated Notes.txt", "Blank Worksheet.pdf", "Sample Draft.txt"],
                "correct_index": 0,
                "explanation": "Add more detailed sentences to your document or configure GEMINI_API_KEY for richer conceptual quizzes.",
                "topic": "Document Overview",
            }
        )

    return {
        "title": f"Concept Check Quiz: {filename}",
        "questions": questions,
        "source_mode": "local_fallback",
        "notice": err,
    }


def generate_study_schedule(subjects: list[dict[str, Any]], daily_hours: float) -> dict[str, Any]:
    """Generate a personalized study timetable given subjects, exam dates, and daily hours."""
    daily_hours = max(0.5, min(float(daily_hours), 16.0))
    today_str = date.today().isoformat()

    prompt = f"""
You are StudyAI, an academic study planner. Today's date is {today_str}.
A student has {daily_hours} hours available per day to study these subjects:
{json.dumps(subjects, indent=2)}

Create a practical, balanced 7-day personalized study timetable starting today ({today_str}).
Allocate more study time to subjects with closer exam dates and higher priority.
Include active recall, practice quizzes, and revision breaks.

Return ONLY valid JSON with this exact schema:
{{
  "title": "Personalized Study Plan",
  "overview": "2-sentence strategy summary explaining how time was prioritized.",
  "days": [
    {{
      "day": "Day 1",
      "date": "YYYY-MM-DD",
      "sessions": [
        {{
          "subject": "Subject Name",
          "topic": "Specific focus or revision activity",
          "hours": 1.5,
          "activity": "Concept Review / Flashcards / Practice Quiz",
          "completed": false
        }}
      ]
    }}
  ]
}}
""".strip()

    ai_data, err = _call_gemini_json(prompt)
    if ai_data and isinstance(ai_data.get("days"), list) and len(ai_data["days"]) > 0:
        normalized_days = []
        for idx, day_item in enumerate(ai_data["days"][:14]):
            if not isinstance(day_item, dict):
                continue
            sessions = []
            for s in day_item.get("sessions", []):
                if isinstance(s, dict) and s.get("subject"):
                    sessions.append(
                        {
                            "subject": str(s["subject"]),
                            "topic": str(s.get("topic") or "Core Concepts & Notes"),
                            "hours": round(float(s.get("hours") or 1.0), 1),
                            "activity": str(s.get("activity") or "Focused Study"),
                            "completed": False,
                        }
                    )
            if sessions:
                normalized_days.append(
                    {
                        "day": str(day_item.get("day") or f"Day {idx + 1}"),
                        "date": str(day_item.get("date") or (date.today() + timedelta(days=idx)).isoformat()),
                        "sessions": sessions,
                    }
                )
        if normalized_days:
            return {
                "title": str(ai_data.get("title") or "AI Personalized Study Schedule"),
                "overview": str(ai_data.get("overview") or "Schedule prioritized by exam proximity and subject difficulty."),
                "days": normalized_days,
                "source_mode": "gemini",
                "notice": None,
            }

    # Deadline-weighted local planner fallback.
    today = date.today()
    priority_weights = {"high": 1.5, "medium": 1.0, "low": 0.7}
    enriched = []
    for subj in subjects:
        name = str(subj.get("name", "Subject")).strip() or "Subject"
        exam_str = str(subj.get("exam_date", "")).strip()
        priority = str(subj.get("priority", "medium")).lower()
        focus_note = str(subj.get("focus_topic", "")).strip() or "Core chapters & problem sets"

        days_left = 14
        if exam_str:
            try:
                exam_dt = datetime.strptime(exam_str, "%Y-%m-%d").date()
                days_left = max(1, (exam_dt - today).days)
            except ValueError:
                days_left = 14

        urgency = (1.0 / min(days_left, 30)) * 10.0
        weight = urgency * priority_weights.get(priority, 1.0)
        enriched.append(
            {
                "name": name,
                "exam_date": exam_str or "Upcoming",
                "days_left": days_left,
                "priority": priority,
                "focus_note": focus_note,
                "weight": weight,
            }
        )

    enriched.sort(key=lambda item: item["weight"], reverse=True)
    activities = [
        "Concept Reading & Summary",
        "Flashcards & Active Recall",
        "Practice Questions & Past Papers",
        "Weak Topic Revision & Quiz",
    ]

    days = []
    num_days = 7
    for day_idx in range(num_days):
        current_date = (today + timedelta(days=day_idx)).isoformat()
        # Pick up to 3 subjects per day, rotating through enriched list so urgent ones appear more often.
        sessions_per_day = min(len(enriched), 3 if daily_hours >= 3 else 2 if daily_hours >= 1.5 else 1)
        chosen = []
        for s_idx in range(sessions_per_day):
            subj = enriched[(day_idx + s_idx) % len(enriched)]
            chosen.append(subj)

        total_w = sum(s["weight"] for s in chosen) or 1.0
        sessions = []
        allocated_sum = 0.0
        for idx_s, subj in enumerate(chosen):
            if idx_s == len(chosen) - 1:
                hrs = round(max(0.5, daily_hours - allocated_sum), 1)
            else:
                hrs = round(max(0.5, (subj["weight"] / total_w) * daily_hours), 1)
                allocated_sum += hrs
            sessions.append(
                {
                    "subject": subj["name"],
                    "topic": f"{subj['focus_note']} (Exam: {subj['exam_date']})",
                    "hours": hrs,
                    "activity": activities[(day_idx + idx_s) % len(activities)],
                    "completed": False,
                }
            )

        days.append(
            {
                "day": f"Day {day_idx + 1}",
                "date": current_date,
                "sessions": sessions,
            }
        )

    top_subj = enriched[0]["name"] if enriched else "your subjects"
    return {
        "title": "Personalized 7-Day Study Timetable",
        "overview": (
            f"Time is weighted by exam proximity and priority across {len(enriched)} subject(s), "
            f"with extra focus on {top_subj} over {daily_hours} daily study hours."
        ),
        "days": days,
        "source_mode": "local_fallback",
        "notice": err,
    }
