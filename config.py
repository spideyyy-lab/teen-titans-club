"""Configuration settings for Teen Titans Sports Club."""

from datetime import timedelta
import os
import secrets

try:
    from dotenv import load_dotenv

    load_dotenv()
except ImportError:
    # python-dotenv is optional in local runs when env vars are set directly
    pass


BASE_DIR = os.path.abspath(os.path.dirname(__file__))
INSTANCE_DIR = os.path.join(BASE_DIR, "instance")
os.makedirs(INSTANCE_DIR, exist_ok=True)


def _get_or_create_secret_key():
    """Load SECRET_KEY from environment or persist a local/instance fallback key."""
    env_key = os.environ.get("SECRET_KEY", "").strip()
    if env_key:
        return env_key

    is_production = bool(
        os.environ.get("RENDER") or os.environ.get("FLASK_ENV") == "production"
    )
    if is_production:
        print(
            "[WARNING] SECRET_KEY environment variable is not set. "
            "Using a generated instance key. Please add SECRET_KEY in Render Environment Variables."
        )

    local_key_file = os.path.join(INSTANCE_DIR, ".secret_key")
    if os.path.exists(local_key_file):
        with open(local_key_file, "r", encoding="utf-8") as f:
            stored = f.read().strip()
            if stored:
                return stored

    generated = secrets.token_hex(32)
    tmp_key_file = f"{local_key_file}.{os.getpid()}.tmp"
    with open(tmp_key_file, "w", encoding="utf-8") as f:
        f.write(generated)
    os.replace(tmp_key_file, local_key_file)
    return generated


def _normalize_database_url(url):
    """Ensure PostgreSQL URLs use postgresql:// and SSL for external Render hosts."""
    if not url:
        return url
    if url.startswith("postgres://"):
        url = "postgresql://" + url[len("postgres://") :]
    if ".render.com" in url and "sslmode=" not in url:
        separator = "&" if "?" in url else "?"
        url = f"{url}{separator}sslmode=require"
    return url


class Config:
    """Application configuration shared across local and production environments."""

    SECRET_KEY = _get_or_create_secret_key()

    # Database: SQLite locally, PostgreSQL when DATABASE_URL is provided
    SQLITE_DB_PATH = os.path.join(INSTANCE_DIR, "teen_titans.db")
    DATABASE_URL = _normalize_database_url(
        os.environ.get("DATABASE_URL", "").strip()
    )

    # File upload settings for sport images
    UPLOAD_FOLDER = os.path.join(BASE_DIR, "static", "images", "uploads")
    ALLOWED_IMAGE_EXTENSIONS = {"png", "jpg", "jpeg", "webp"}
    MAX_CONTENT_LENGTH = 5 * 1024 * 1024  # 5 MB upload cap

    # Flask Session security
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    SESSION_COOKIE_SECURE = bool(
        os.environ.get("RENDER")
        or os.environ.get("RENDER_EXTERNAL_URL")
        or os.environ.get("FORCE_HTTPS") == "1"
    )
    PERMANENT_SESSION_LIFETIME = timedelta(days=7)

    # Branding constants
    CLUB_NAME = "TEEN TITANS SPORTS CLUB"
    CLUB_SHORT_NAME = "TEEN TITANS"
    CLUB_TAGLINE = "Unleash Your Inner Champion"

    # Clearly editable sample college contact details (override via env vars when ready)
    COLLEGE_CONTACT = {
        "email": os.environ.get(
            "CLUB_CONTACT_EMAIL", "sportsclub@samplecollege.edu"
        ),
        "phone": os.environ.get(
            "CLUB_CONTACT_PHONE", "+91 00000 00000 (Sample)"
        ),
        "address": os.environ.get(
            "CLUB_CONTACT_ADDRESS",
            "Department of Physical Education, Sample College Campus, Main Road, City - 000000",
        ),
        "hours": os.environ.get(
            "CLUB_OFFICE_HOURS", "Monday - Saturday: 6:00 AM - 7:00 PM"
        ),
    }

    SPORT_CATEGORIES = [
        "Team Sports",
        "Racquet & Net Sports",
        "Indoor & Mind Sports",
        "Track & Field",
        "Aquatics & Combat",
    ]

    ACADEMIC_YEARS = [
        "1st Year",
        "2nd Year",
        "3rd Year",
        "4th Year",
        "Postgraduate",
    ]

    DEPARTMENTS = [
        "Computer Science & Engineering",
        "Information Technology",
        "Electronics & Communication",
        "Electrical & Electronics",
        "Mechanical Engineering",
        "Civil Engineering",
        "Commerce & Business Administration",
        "Science & Humanities",
    ]
