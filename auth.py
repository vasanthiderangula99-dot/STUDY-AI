"""Authentication helpers using password hashing and signed bearer tokens."""

from functools import wraps
from flask import g, jsonify, request
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer
from werkzeug.security import check_password_hash, generate_password_hash

from config import Config
from database import get_db_connection

TOKEN_SALT = "studyai-auth-token"
TOKEN_MAX_AGE_SECONDS = 60 * 60 * 24 * 7  # 7 days


def _get_serializer() -> URLSafeTimedSerializer:
    return URLSafeTimedSerializer(Config.SECRET_KEY, salt=TOKEN_SALT)


def hash_password(password: str) -> str:
    """Hash a plaintext password securely."""
    return generate_password_hash(password)


def verify_password(password_hash: str, password: str) -> bool:
    """Verify a plaintext password against its stored hash."""
    return check_password_hash(password_hash, password)


def create_auth_token(user_id: int) -> str:
    """Create a signed token encoding the user's ID."""
    return _get_serializer().dumps({"user_id": user_id})


def decode_auth_token(token: str) -> int | None:
    """Validate a signed token and return the user ID, or None if invalid/expired."""
    try:
        data = _get_serializer().loads(token, max_age=TOKEN_MAX_AGE_SECONDS)
        return int(data["user_id"])
    except (BadSignature, SignatureExpired, KeyError, TypeError, ValueError):
        return None


def login_required(view_func):
    """Protect API endpoints by requiring a valid Bearer token."""

    @wraps(view_func)
    def wrapped(*args, **kwargs):
        auth_header = request.headers.get("Authorization", "")
        if not auth_header.startswith("Bearer "):
            return jsonify({"error": "Authentication required. Please log in."}), 401

        token = auth_header.split(" ", 1)[1].strip()
        user_id = decode_auth_token(token)
        if user_id is None:
            return jsonify({"error": "Your session expired or is invalid. Please log in again."}), 401

        conn = get_db_connection()
        try:
            user = conn.execute(
                "SELECT id, name, email, created_at FROM users WHERE id = ?",
                (user_id,),
            ).fetchone()
        finally:
            conn.close()

        if user is None:
            return jsonify({"error": "Account not found. Please log in again."}), 401

        g.current_user = dict(user)
        return view_func(*args, **kwargs)

    return wrapped
