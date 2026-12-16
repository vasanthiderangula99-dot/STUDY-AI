"""StudyAI Flask backend serving the REST API and React frontend."""

import json
import os
import sqlite3
import uuid
from pathlib import Path

from flask import Flask, g, jsonify, request, send_from_directory
from flask_cors import CORS
from werkzeug.utils import secure_filename

import ai_service
from auth import create_auth_token, hash_password, login_required, verify_password
from config import Config, FRONTEND_DIR
from database import get_db_connection, init_db
from pdf_extractor import extract_text_from_file

app = Flask(__name__, static_folder=str(FRONTEND_DIR), static_url_path="")
app.config["SECRET_KEY"] = Config.SECRET_KEY
app.config["MAX_CONTENT_LENGTH"] = Config.MAX_CONTENT_LENGTH
CORS(app)

os.makedirs(Config.UPLOAD_FOLDER, exist_ok=True)
init_db()


def _allowed_file(filename: str) -> bool:
    return "." in filename and filename.rsplit(".", 1)[1].lower() in Config.ALLOWED_EXTENSIONS


def _get_user_document(conn: sqlite3.Connection, doc_id: int, user_id: int):
    return conn.execute(
        "SELECT * FROM documents WHERE id = ? AND user_id = ?",
        (doc_id, user_id),
    ).fetchone()


@app.errorhandler(413)
def file_too_large(_error):
    return jsonify({"error": "File is too large. Please upload a PDF or TXT under 16 MB."}), 413


# ---------------------------------------------------------------------------
# Health & Status
# ---------------------------------------------------------------------------


@app.route("/api/health", methods=["GET"])
def health_check():
    return jsonify(
        {
            "status": "ok",
            "app": "StudyAI",
            "gemini_configured": Config.is_gemini_configured(),
            "gemini_model": Config.GEMINI_MODEL,
        }
    )


# ---------------------------------------------------------------------------
# Authentication Routes
# ---------------------------------------------------------------------------


@app.route("/api/auth/signup", methods=["POST"])
def signup():
    data = request.get_json(silent=True) or {}
    name = str(data.get("name", "")).strip()
    email = str(data.get("email", "")).strip().lower()
    password = str(data.get("password", ""))

    if len(name) < 2:
        return jsonify({"error": "Please enter your full name (at least 2 characters)."}), 400
    if "@" not in email or "." not in email:
        return jsonify({"error": "Please enter a valid email address."}), 400
    if len(password) < 6:
        return jsonify({"error": "Password must be at least 6 characters long."}), 400

    conn = get_db_connection()
    try:
        existing = conn.execute("SELECT id FROM users WHERE email = ?", (email,)).fetchone()
        if existing:
            return jsonify({"error": "An account with this email already exists. Please log in."}), 409

        cursor = conn.execute(
            "INSERT INTO users (name, email, password_hash) VALUES (?, ?, ?)",
            (name, email, hash_password(password)),
        )
        conn.commit()
        user_id = cursor.lastrowid
        user = conn.execute(
            "SELECT id, name, email, created_at FROM users WHERE id = ?",
            (user_id,),
        ).fetchone()
    finally:
        conn.close()

    token = create_auth_token(user_id)
    return jsonify({"token": token, "user": dict(user)}), 201


@app.route("/api/auth/login", methods=["POST"])
def login():
    data = request.get_json(silent=True) or {}
    email = str(data.get("email", "")).strip().lower()
    password = str(data.get("password", ""))

    if not email or not password:
        return jsonify({"error": "Email and password are required."}), 400

    conn = get_db_connection()
    try:
        user = conn.execute("SELECT * FROM users WHERE email = ?", (email,)).fetchone()
    finally:
        conn.close()

    if not user or not verify_password(user["password_hash"], password):
        return jsonify({"error": "Invalid email or password."}), 401

    token = create_auth_token(user["id"])
    return jsonify(
        {
            "token": token,
            "user": {
                "id": user["id"],
                "name": user["name"],
                "email": user["email"],
                "created_at": user["created_at"],
            },
        }
    )


@app.route("/api/auth/me", methods=["GET"])
@login_required
def get_me():
    return jsonify(
        {
            "user": g.current_user,
            "gemini_configured": Config.is_gemini_configured(),
            "gemini_model": Config.GEMINI_MODEL,
        }
    )


# ---------------------------------------------------------------------------
# Student Dashboard
# ---------------------------------------------------------------------------


@app.route("/api/dashboard", methods=["GET"])
@login_required
def get_dashboard():
    user_id = g.current_user["id"]
    conn = get_db_connection()
    try:
        docs_count = conn.execute(
            "SELECT COUNT(*) FROM documents WHERE user_id = ?", (user_id,)
        ).fetchone()[0]
        summaries_count = conn.execute(
            "SELECT COUNT(*) FROM summaries WHERE user_id = ?", (user_id,)
        ).fetchone()[0]
        decks_count = conn.execute(
            "SELECT COUNT(*) FROM flashcard_decks WHERE user_id = ?", (user_id,)
        ).fetchone()[0]
        quizzes_count = conn.execute(
            "SELECT COUNT(*) FROM quizzes WHERE user_id = ?", (user_id,)
        ).fetchone()[0]
        attempts_row = conn.execute(
            "SELECT COUNT(*) AS cnt, COALESCE(AVG(percentage), 0) AS avg_pct FROM quiz_attempts WHERE user_id = ?",
            (user_id,),
        ).fetchone()
        schedules_count = conn.execute(
            "SELECT COUNT(*) FROM study_schedules WHERE user_id = ?", (user_id,)
        ).fetchone()[0]

        recent_docs = conn.execute(
            """
            SELECT id, filename, file_type, page_count, word_count, created_at
            FROM documents
            WHERE user_id = ?
            ORDER BY id DESC
            LIMIT 4
            """,
            (user_id,),
        ).fetchall()
    finally:
        conn.close()

    return jsonify(
        {
            "stats": {
                "documents": docs_count,
                "summaries": summaries_count,
                "flashcard_decks": decks_count,
                "quizzes": quizzes_count,
                "completed_quizzes": attempts_row["cnt"],
                "average_score": round(float(attempts_row["avg_pct"]), 1),
                "schedules": schedules_count,
            },
            "recent_documents": [dict(r) for r in recent_docs],
            "gemini_configured": Config.is_gemini_configured(),
            "gemini_model": Config.GEMINI_MODEL,
        }
    )


# ---------------------------------------------------------------------------
# Upload & Document Management
# ---------------------------------------------------------------------------


@app.route("/api/documents", methods=["GET"])
@login_required
def list_documents():
    user_id = g.current_user["id"]
    conn = get_db_connection()
    try:
        rows = conn.execute(
            """
            SELECT id, filename, file_type, file_size, page_count, word_count,
                   substr(extracted_text, 1, 500) AS preview_snippet, created_at
            FROM documents
            WHERE user_id = ?
            ORDER BY id DESC
            """,
            (user_id,),
        ).fetchall()
    finally:
        conn.close()

    return jsonify({"documents": [dict(r) for r in rows]})


@app.route("/api/documents/upload", methods=["POST"])
@login_required
def upload_document():
    if "file" not in request.files:
        return jsonify({"error": "No file part found in the upload request."}), 400

    file = request.files["file"]
    if not file or not file.filename:
        return jsonify({"error": "Please choose a PDF or TXT file to upload."}), 400

    original_name = secure_filename(file.filename) or "study_material"
    if not _allowed_file(original_name):
        return jsonify({"error": "Only PDF (.pdf) and Text (.txt) files are supported."}), 400

    ext = original_name.rsplit(".", 1)[1].lower()
    stored_name = f"{uuid.uuid4().hex}_{original_name}"
    save_path = str(Path(Config.UPLOAD_FOLDER) / stored_name)
    file.save(save_path)
    file_size = os.path.getsize(save_path)

    try:
        extracted_text, page_count, word_count = extract_text_from_file(save_path, ext)
    except Exception as exc:
        if os.path.exists(save_path):
            os.remove(save_path)
        return jsonify({"error": f"Could not read text from this file: {exc}"}), 400

    if not extracted_text.strip():
        if os.path.exists(save_path):
            os.remove(save_path)
        return jsonify(
            {
                "error": (
                    "No readable text was found in this file. "
                    "If it is a scanned image PDF, please upload a text-based PDF or TXT file."
                )
            }
        ), 400

    user_id = g.current_user["id"]
    conn = get_db_connection()
    try:
        cursor = conn.execute(
            """
            INSERT INTO documents (
                user_id, filename, stored_filename, file_type,
                file_size, page_count, word_count, extracted_text
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                user_id,
                original_name,
                stored_name,
                ext,
                file_size,
                page_count,
                word_count,
                extracted_text,
            ),
        )
        conn.commit()
        doc_id = cursor.lastrowid
        doc = conn.execute("SELECT * FROM documents WHERE id = ?", (doc_id,)).fetchone()
    finally:
        conn.close()

    return jsonify({"document": dict(doc)}), 201


@app.route("/api/documents/<int:doc_id>", methods=["GET"])
@login_required
def get_document(doc_id: int):
    conn = get_db_connection()
    try:
        doc = _get_user_document(conn, doc_id, g.current_user["id"])
    finally:
        conn.close()

    if not doc:
        return jsonify({"error": "Document not found."}), 404
    return jsonify({"document": dict(doc)})


@app.route("/api/documents/<int:doc_id>", methods=["DELETE"])
@login_required
def delete_document(doc_id: int):
    conn = get_db_connection()
    try:
        doc = _get_user_document(conn, doc_id, g.current_user["id"])
        if not doc:
            return jsonify({"error": "Document not found."}), 404

        file_path = Path(Config.UPLOAD_FOLDER) / doc["stored_filename"]
        conn.execute("DELETE FROM documents WHERE id = ?", (doc_id,))
        conn.commit()
    finally:
        conn.close()

    if file_path.exists():
        file_path.unlink(missing_ok=True)
    return jsonify({"message": "Document deleted."})


# ---------------------------------------------------------------------------
# AI Summary Generator
# ---------------------------------------------------------------------------


@app.route("/api/summaries", methods=["GET"])
@login_required
def list_summaries():
    conn = get_db_connection()
    try:
        rows = conn.execute(
            """
            SELECT s.*, d.filename AS document_name
            FROM summaries s
            JOIN documents d ON s.document_id = d.id
            WHERE s.user_id = ?
            ORDER BY s.id DESC
            """,
            (g.current_user["id"],),
        ).fetchall()
    finally:
        conn.close()

    summaries = []
    for r in rows:
        item = dict(r)
        item["key_points"] = json.loads(item.pop("key_points_json", "[]"))
        summaries.append(item)
    return jsonify({"summaries": summaries})


@app.route("/api/summaries/generate", methods=["POST"])
@login_required
def generate_summary():
    data = request.get_json(silent=True) or {}
    doc_id = data.get("document_id")
    style = str(data.get("style", "concise")).lower()
    if not doc_id:
        return jsonify({"error": "Please select an uploaded document first."}), 400

    conn = get_db_connection()
    try:
        doc = _get_user_document(conn, int(doc_id), g.current_user["id"])
        if not doc:
            return jsonify({"error": "Selected document was not found."}), 404

        result = ai_service.generate_summary(doc["extracted_text"], doc["filename"], style=style)

        cursor = conn.execute(
            """
            INSERT INTO summaries (
                user_id, document_id, style, title, summary_text,
                simple_explanation, key_points_json, source_mode
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                g.current_user["id"],
                doc["id"],
                style,
                result["title"],
                result["summary"],
                result["simple_explanation"],
                json.dumps(result["key_points"]),
                result["source_mode"],
            ),
        )
        conn.commit()
        saved = conn.execute(
            """
            SELECT s.*, d.filename AS document_name
            FROM summaries s
            JOIN documents d ON s.document_id = d.id
            WHERE s.id = ?
            """,
            (cursor.lastrowid,),
        ).fetchone()
    finally:
        conn.close()

    summary_obj = dict(saved)
    summary_obj["key_points"] = json.loads(summary_obj.pop("key_points_json", "[]"))
    summary_obj["notice"] = result.get("notice")
    return jsonify({"summary": summary_obj}), 201


@app.route("/api/summaries/<int:summary_id>", methods=["DELETE"])
@login_required
def delete_summary(summary_id: int):
    conn = get_db_connection()
    try:
        res = conn.execute(
            "DELETE FROM summaries WHERE id = ? AND user_id = ?",
            (summary_id, g.current_user["id"]),
        )
        conn.commit()
        if res.rowcount == 0:
            return jsonify({"error": "Summary not found."}), 404
    finally:
        conn.close()
    return jsonify({"message": "Summary deleted."})


# ---------------------------------------------------------------------------
# Flashcard Generator
# ---------------------------------------------------------------------------


@app.route("/api/flashcards", methods=["GET"])
@login_required
def list_flashcard_decks():
    conn = get_db_connection()
    try:
        decks = conn.execute(
            """
            SELECT fd.*, d.filename AS document_name
            FROM flashcard_decks fd
            JOIN documents d ON fd.document_id = d.id
            WHERE fd.user_id = ?
            ORDER BY fd.id DESC
            """,
            (g.current_user["id"],),
        ).fetchall()

        result = []
        for deck in decks:
            deck_dict = dict(deck)
            cards = conn.execute(
                """
                SELECT id, question, answer, topic, card_order
                FROM flashcards
                WHERE deck_id = ?
                ORDER BY card_order ASC, id ASC
                """,
                (deck["id"],),
            ).fetchall()
            deck_dict["cards"] = [dict(c) for c in cards]
            result.append(deck_dict)
    finally:
        conn.close()

    return jsonify({"decks": result})


@app.route("/api/flashcards/generate", methods=["POST"])
@login_required
def generate_flashcards():
    data = request.get_json(silent=True) or {}
    doc_id = data.get("document_id")
    count = int(data.get("count", 8))
    if not doc_id:
        return jsonify({"error": "Please select an uploaded document first."}), 400

    conn = get_db_connection()
    try:
        doc = _get_user_document(conn, int(doc_id), g.current_user["id"])
        if not doc:
            return jsonify({"error": "Selected document was not found."}), 404

        generated = ai_service.generate_flashcards(doc["extracted_text"], doc["filename"], count=count)
        cursor = conn.execute(
            """
            INSERT INTO flashcard_decks (user_id, document_id, title, source_mode)
            VALUES (?, ?, ?, ?)
            """,
            (g.current_user["id"], doc["id"], generated["title"], generated["source_mode"]),
        )
        deck_id = cursor.lastrowid

        for idx, card in enumerate(generated["cards"]):
            conn.execute(
                """
                INSERT INTO flashcards (deck_id, question, answer, topic, card_order)
                VALUES (?, ?, ?, ?, ?)
                """,
                (deck_id, card["question"], card["answer"], card["topic"], idx),
            )
        conn.commit()

        deck_row = conn.execute(
            """
            SELECT fd.*, d.filename AS document_name
            FROM flashcard_decks fd
            JOIN documents d ON fd.document_id = d.id
            WHERE fd.id = ?
            """,
            (deck_id,),
        ).fetchone()
        cards_rows = conn.execute(
            "SELECT id, question, answer, topic, card_order FROM flashcards WHERE deck_id = ? ORDER BY card_order ASC",
            (deck_id,),
        ).fetchall()
    finally:
        conn.close()

    deck_obj = dict(deck_row)
    deck_obj["cards"] = [dict(c) for c in cards_rows]
    deck_obj["notice"] = generated.get("notice")
    return jsonify({"deck": deck_obj}), 201


@app.route("/api/flashcards/<int:deck_id>", methods=["DELETE"])
@login_required
def delete_flashcard_deck(deck_id: int):
    conn = get_db_connection()
    try:
        res = conn.execute(
            "DELETE FROM flashcard_decks WHERE id = ? AND user_id = ?",
            (deck_id, g.current_user["id"]),
        )
        conn.commit()
        if res.rowcount == 0:
            return jsonify({"error": "Flashcard deck not found."}), 404
    finally:
        conn.close()
    return jsonify({"message": "Flashcard deck deleted."})


# ---------------------------------------------------------------------------
# AI Quiz Generator & Scoring
# ---------------------------------------------------------------------------


@app.route("/api/quizzes", methods=["GET"])
@login_required
def list_quizzes():
    conn = get_db_connection()
    try:
        rows = conn.execute(
            """
            SELECT q.*, d.filename AS document_name
            FROM quizzes q
            JOIN documents d ON q.document_id = d.id
            WHERE q.user_id = ?
            ORDER BY q.id DESC
            """,
            (g.current_user["id"],),
        ).fetchall()
    finally:
        conn.close()

    quizzes = []
    for r in rows:
        item = dict(r)
        item["questions"] = json.loads(item.pop("questions_json", "[]"))
        quizzes.append(item)
    return jsonify({"quizzes": quizzes})


@app.route("/api/quizzes/generate", methods=["POST"])
@login_required
def generate_quiz():
    data = request.get_json(silent=True) or {}
    doc_id = data.get("document_id")
    num_questions = int(data.get("num_questions", 5))
    if not doc_id:
        return jsonify({"error": "Please select an uploaded document first."}), 400

    conn = get_db_connection()
    try:
        doc = _get_user_document(conn, int(doc_id), g.current_user["id"])
        if not doc:
            return jsonify({"error": "Selected document was not found."}), 404

        generated = ai_service.generate_quiz(
            doc["extracted_text"], doc["filename"], num_questions=num_questions
        )
        cursor = conn.execute(
            """
            INSERT INTO quizzes (user_id, document_id, title, questions_json, source_mode)
            VALUES (?, ?, ?, ?, ?)
            """,
            (
                g.current_user["id"],
                doc["id"],
                generated["title"],
                json.dumps(generated["questions"]),
                generated["source_mode"],
            ),
        )
        conn.commit()
        saved = conn.execute(
            """
            SELECT q.*, d.filename AS document_name
            FROM quizzes q
            JOIN documents d ON q.document_id = d.id
            WHERE q.id = ?
            """,
            (cursor.lastrowid,),
        ).fetchone()
    finally:
        conn.close()

    quiz_obj = dict(saved)
    quiz_obj["questions"] = json.loads(quiz_obj.pop("questions_json", "[]"))
    quiz_obj["notice"] = generated.get("notice")
    return jsonify({"quiz": quiz_obj}), 201


@app.route("/api/quizzes/<int:quiz_id>/submit", methods=["POST"])
@login_required
def submit_quiz(quiz_id: int):
    data = request.get_json(silent=True) or {}
    user_answers = data.get("answers")
    if not isinstance(user_answers, dict) and not isinstance(user_answers, list):
        return jsonify({"error": "Please answer the quiz questions before submitting."}), 400

    conn = get_db_connection()
    try:
        quiz = conn.execute(
            """
            SELECT q.*, d.filename AS document_name
            FROM quizzes q
            JOIN documents d ON q.document_id = d.id
            WHERE q.id = ? AND q.user_id = ?
            """,
            (quiz_id, g.current_user["id"]),
        ).fetchone()
        if not quiz:
            return jsonify({"error": "Quiz not found."}), 404

        questions = json.loads(quiz["questions_json"])
        total = len(questions)
        if total == 0:
            return jsonify({"error": "This quiz has no questions."}), 400

        score = 0
        detailed_results = []
        topic_stats: dict[str, dict[str, int]] = {}

        for idx, q in enumerate(questions):
            if isinstance(user_answers, list):
                selected = user_answers[idx] if idx < len(user_answers) else None
            else:
                selected = user_answers.get(str(idx))

            selected_idx = int(selected) if selected is not None else None
            correct_idx = int(q["correct_index"])
            is_correct = selected_idx == correct_idx
            if is_correct:
                score += 1

            topic = str(q.get("topic") or "General")
            if topic not in topic_stats:
                topic_stats[topic] = {"correct": 0, "total": 0}
            topic_stats[topic]["total"] += 1
            if is_correct:
                topic_stats[topic]["correct"] += 1

            detailed_results.append(
                {
                    "index": idx,
                    "question": q["question"],
                    "options": q["options"],
                    "selected_index": selected_idx,
                    "correct_index": correct_idx,
                    "is_correct": is_correct,
                    "explanation": q.get("explanation", ""),
                    "topic": topic,
                }
            )

        percentage = round((score / total) * 100.0, 1)

        cursor = conn.execute(
            """
            INSERT INTO quiz_attempts (
                user_id, quiz_id, score, total_questions, percentage,
                answers_json, topic_breakdown_json
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                g.current_user["id"],
                quiz_id,
                score,
                total,
                percentage,
                json.dumps(detailed_results),
                json.dumps(topic_stats),
            ),
        )
        conn.commit()
        attempt_id = cursor.lastrowid
    finally:
        conn.close()

    return jsonify(
        {
            "attempt": {
                "id": attempt_id,
                "quiz_id": quiz_id,
                "quiz_title": quiz["title"],
                "document_name": quiz["document_name"],
                "score": score,
                "total_questions": total,
                "percentage": percentage,
                "results": detailed_results,
                "topic_breakdown": topic_stats,
            }
        }
    ), 201


@app.route("/api/quizzes/<int:quiz_id>", methods=["DELETE"])
@login_required
def delete_quiz(quiz_id: int):
    conn = get_db_connection()
    try:
        res = conn.execute(
            "DELETE FROM quizzes WHERE id = ? AND user_id = ?",
            (quiz_id, g.current_user["id"]),
        )
        conn.commit()
        if res.rowcount == 0:
            return jsonify({"error": "Quiz not found."}), 404
    finally:
        conn.close()
    return jsonify({"message": "Quiz deleted."})


# ---------------------------------------------------------------------------
# Personalized Study Schedule
# ---------------------------------------------------------------------------


@app.route("/api/schedules", methods=["GET"])
@login_required
def list_schedules():
    conn = get_db_connection()
    try:
        rows = conn.execute(
            "SELECT * FROM study_schedules WHERE user_id = ? ORDER BY id DESC",
            (g.current_user["id"],),
        ).fetchall()
    finally:
        conn.close()

    schedules = []
    for r in rows:
        item = dict(r)
        item["subjects"] = json.loads(item.pop("subjects_json", "[]"))
        schedule_data = json.loads(item.pop("schedule_json", "{}"))
        item["overview"] = schedule_data.get("overview", "")
        item["days"] = schedule_data.get("days", [])
        schedules.append(item)
    return jsonify({"schedules": schedules})


@app.route("/api/schedules/generate", methods=["POST"])
@login_required
def generate_schedule():
    data = request.get_json(silent=True) or {}
    subjects = data.get("subjects")
    daily_hours = data.get("daily_hours", 3)

    if not isinstance(subjects, list) or len(subjects) == 0:
        return jsonify({"error": "Please add at least one subject with an exam date."}), 400

    cleaned_subjects = []
    for s in subjects:
        if isinstance(s, dict) and str(s.get("name", "")).strip():
            cleaned_subjects.append(
                {
                    "name": str(s["name"]).strip(),
                    "exam_date": str(s.get("exam_date", "")).strip(),
                    "priority": str(s.get("priority", "medium")).lower(),
                    "focus_topic": str(s.get("focus_topic", "")).strip(),
                }
            )

    if not cleaned_subjects:
        return jsonify({"error": "Each subject must have a valid subject name."}), 400

    try:
        hours_val = float(daily_hours)
    except (TypeError, ValueError):
        return jsonify({"error": "Daily study hours must be a valid number."}), 400

    generated = ai_service.generate_study_schedule(cleaned_subjects, hours_val)
    schedule_payload = {
        "overview": generated["overview"],
        "days": generated["days"],
    }

    conn = get_db_connection()
    try:
        cursor = conn.execute(
            """
            INSERT INTO study_schedules (
                user_id, title, daily_hours, subjects_json, schedule_json, source_mode
            ) VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                g.current_user["id"],
                generated["title"],
                hours_val,
                json.dumps(cleaned_subjects),
                json.dumps(schedule_payload),
                generated["source_mode"],
            ),
        )
        conn.commit()
        saved = conn.execute(
            "SELECT * FROM study_schedules WHERE id = ?", (cursor.lastrowid,)
        ).fetchone()
    finally:
        conn.close()

    schedule_obj = dict(saved)
    schedule_obj["subjects"] = json.loads(schedule_obj.pop("subjects_json", "[]"))
    parsed_sched = json.loads(schedule_obj.pop("schedule_json", "{}"))
    schedule_obj["overview"] = parsed_sched.get("overview", "")
    schedule_obj["days"] = parsed_sched.get("days", [])
    schedule_obj["notice"] = generated.get("notice")
    return jsonify({"schedule": schedule_obj}), 201


@app.route("/api/schedules/<int:schedule_id>/toggle", methods=["PATCH"])
@login_required
def toggle_schedule_session(schedule_id: int):
    data = request.get_json(silent=True) or {}
    day_index = data.get("day_index")
    session_index = data.get("session_index")

    conn = get_db_connection()
    try:
        row = conn.execute(
            "SELECT * FROM study_schedules WHERE id = ? AND user_id = ?",
            (schedule_id, g.current_user["id"]),
        ).fetchone()
        if not row:
            return jsonify({"error": "Study schedule not found."}), 404

        sched_data = json.loads(row["schedule_json"])
        days = sched_data.get("days", [])
        if (
            not isinstance(day_index, int)
            or not isinstance(session_index, int)
            or not (0 <= day_index < len(days))
            or not (0 <= session_index < len(days[day_index].get("sessions", [])))
        ):
            return jsonify({"error": "Invalid session index."}), 400

        session = days[day_index]["sessions"][session_index]
        session["completed"] = not bool(session.get("completed", False))

        conn.execute(
            "UPDATE study_schedules SET schedule_json = ? WHERE id = ?",
            (json.dumps(sched_data), schedule_id),
        )
        conn.commit()
    finally:
        conn.close()

    return jsonify({"days": days})


@app.route("/api/schedules/<int:schedule_id>", methods=["DELETE"])
@login_required
def delete_schedule(schedule_id: int):
    conn = get_db_connection()
    try:
        res = conn.execute(
            "DELETE FROM study_schedules WHERE id = ? AND user_id = ?",
            (schedule_id, g.current_user["id"]),
        )
        conn.commit()
        if res.rowcount == 0:
            return jsonify({"error": "Study schedule not found."}), 404
    finally:
        conn.close()
    return jsonify({"message": "Study schedule deleted."})


# ---------------------------------------------------------------------------
# Performance Tracking & Analytics
# ---------------------------------------------------------------------------


@app.route("/api/performance", methods=["GET"])
@login_required
def get_performance():
    user_id = g.current_user["id"]
    conn = get_db_connection()
    try:
        attempts = conn.execute(
            """
            SELECT qa.id, qa.quiz_id, qa.score, qa.total_questions, qa.percentage,
                   qa.topic_breakdown_json, qa.created_at,
                   q.title AS quiz_title, d.filename AS document_name
            FROM quiz_attempts qa
            JOIN quizzes q ON qa.quiz_id = q.id
            JOIN documents d ON q.document_id = d.id
            WHERE qa.user_id = ?
            ORDER BY qa.id ASC
            """,
            (user_id,),
        ).fetchall()
    finally:
        conn.close()

    history = []
    topic_totals: dict[str, dict[str, int]] = {}

    for row in attempts:
        breakdown = json.loads(row["topic_breakdown_json"] or "{}")
        for topic, stats in breakdown.items():
            if topic not in topic_totals:
                topic_totals[topic] = {"correct": 0, "total": 0}
            topic_totals[topic]["correct"] += int(stats.get("correct", 0))
            topic_totals[topic]["total"] += int(stats.get("total", 0))

        history.append(
            {
                "id": row["id"],
                "quiz_id": row["quiz_id"],
                "quiz_title": row["quiz_title"],
                "document_name": row["document_name"],
                "score": row["score"],
                "total_questions": row["total_questions"],
                "percentage": row["percentage"],
                "created_at": row["created_at"],
            }
        )

    topic_performance = []
    for topic, stats in topic_totals.items():
        total = stats["total"] or 1
        accuracy = round((stats["correct"] / total) * 100.0, 1)
        topic_performance.append(
            {
                "topic": topic,
                "correct": stats["correct"],
                "total": stats["total"],
                "accuracy": accuracy,
            }
        )

    topic_performance.sort(key=lambda t: t["accuracy"])
    weak_topics = [t for t in topic_performance if t["accuracy"] < 70.0]

    total_quizzes = len(history)
    avg_score = (
        round(sum(h["percentage"] for h in history) / total_quizzes, 1) if total_quizzes else 0.0
    )
    best_score = max((h["percentage"] for h in history), default=0.0)

    return jsonify(
        {
            "summary": {
                "completed_quizzes": total_quizzes,
                "average_score": avg_score,
                "best_score": best_score,
                "weak_topic_count": len(weak_topics),
            },
            "attempts": list(reversed(history)),  # newest first for tables
            "trend": history,  # chronological for charts
            "topic_performance": topic_performance,
            "weak_topics": weak_topics,
        }
    )


# ---------------------------------------------------------------------------
# Serve React Frontend (SPA)
# ---------------------------------------------------------------------------


@app.route("/", defaults={"path": ""})
@app.route("/<path:path>")
def serve_frontend(path: str):
    if path.startswith("api/"):
        return jsonify({"error": "API endpoint not found."}), 404

    target = FRONTEND_DIR / path
    if path and target.exists() and target.is_file():
        return send_from_directory(str(FRONTEND_DIR), path)
    return send_from_directory(str(FRONTEND_DIR), "index.html")


if __name__ == "__main__":
    print(f"Starting StudyAI on http://127.0.0.1:{Config.PORT}")
    print(
        "Gemini AI status:",
        f"CONNECTED ({Config.GEMINI_MODEL})"
        if Config.is_gemini_configured()
        else "NOT CONFIGURED (Running in Local Extractive Mode — add GEMINI_API_KEY in .env)",
    )
    app.run(host="127.0.0.1", port=Config.PORT, debug=True, use_reloader=False)
