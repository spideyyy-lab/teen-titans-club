"""Main Flask application for TEEN TITANS SPORTS CLUB."""

from datetime import datetime
import hmac
from io import BytesIO
import os
import re
import secrets
from urllib.parse import urlparse
import uuid
from functools import wraps

from flask import (
    Flask,
    abort,
    flash,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer
from PIL import Image, UnidentifiedImageError
from werkzeug.middleware.proxy_fix import ProxyFix
from werkzeug.security import check_password_hash
from werkzeug.utils import secure_filename

from config import Config
import models


app = Flask(__name__)
app.config.from_object(Config)
app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1, x_prefix=1)

# Ensure upload folder exists
os.makedirs(app.config["UPLOAD_FOLDER"], exist_ok=True)

# Initialize database schema and seed initial 20 sports & sample events safely
models.initialize_database()

if models.count_admins() == 0:
    print(
        "[INFO] No admin account exists yet. Run 'python3.14 create_admin.py' "
        "(or set ADMIN_EMAIL and ADMIN_PASSWORD env vars) to create an admin account."
    )


# ---------------------------------------------------------------------------
# Template helpers & filters
# ---------------------------------------------------------------------------

@app.context_processor
def inject_globals():
    """Inject club branding, current user context, and CSRF helper into all templates."""
    if "_csrf_token" not in session:
        session["_csrf_token"] = secrets.token_hex(32)

    current_user = None
    if session.get("user_id") and session.get("user_role"):
        current_user = {
            "id": session.get("user_id"),
            "role": session.get("user_role"),
            "name": session.get("user_name"),
            "email": session.get("user_email"),
        }

    return {
        "club_name": app.config["CLUB_NAME"],
        "club_short_name": app.config["CLUB_SHORT_NAME"],
        "club_tagline": app.config["CLUB_TAGLINE"],
        "college_contact": app.config["COLLEGE_CONTACT"],
        "sport_categories": app.config["SPORT_CATEGORIES"],
        "academic_years": app.config["ACADEMIC_YEARS"],
        "departments": app.config["DEPARTMENTS"],
        "current_user": current_user,
        "csrf_token": lambda: session["_csrf_token"],
    }


@app.template_filter("short_date")
def short_date_filter(value):
    """Format SQLite string timestamps or PostgreSQL datetime objects cleanly."""
    if not value:
        return ""
    if hasattr(value, "strftime"):
        return value.strftime("%d %b %Y")
    text = str(value).strip()
    try:
        dt = datetime.strptime(text[:10], "%Y-%m-%d")
        return dt.strftime("%d %b %Y")
    except ValueError:
        return text[:10]


@app.template_filter("format_event_date")
def format_event_date_filter(value):
    """Format YYYY-MM-DD event date into readable DD Mon YYYY format."""
    if not value:
        return ""
    try:
        dt = datetime.strptime(str(value)[:10], "%Y-%m-%d")
        return dt.strftime("%d %b %Y")
    except ValueError:
        return str(value)


# ---------------------------------------------------------------------------
# Request Security Hooks (CSRF + Security Headers)
# ---------------------------------------------------------------------------

@app.before_request
def verify_csrf_token():
    """Validate CSRF token on all state-changing HTTP requests."""
    if request.method in ("POST", "PUT", "PATCH", "DELETE"):
        session_token = session.get("_csrf_token")
        form_token = request.form.get("csrf_token") or request.headers.get(
            "X-CSRFToken"
        )
        if (
            not session_token
            or not form_token
            or not hmac.compare_digest(str(session_token), str(form_token))
        ):
            abort(403, description="CSRF token missing or invalid.")


@app.after_request
def add_security_headers(response):
    """Attach standard browser security headers to every response."""
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "SAMEORIGIN"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    return response


@app.errorhandler(403)
def forbidden_error(error):
    return render_template("error.html", code=403, message=str(error.description)), 403


@app.errorhandler(404)
def not_found_error(_error):
    return (
        render_template(
            "error.html",
            code=404,
            message="The page you are looking for could not be found.",
        ),
        404,
    )


@app.errorhandler(413)
def file_too_large_error(_error):
    flash("Uploaded file is too large. Maximum allowed image size is 5 MB.", "error")
    return redirect(request.referrer or url_for("index"))


# ---------------------------------------------------------------------------
# Validation & Security Utilities
# ---------------------------------------------------------------------------

EMAIL_REGEX = re.compile(r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$")
REG_NO_REGEX = re.compile(r"^[A-Za-z0-9-]{4,20}$")


def is_valid_email(email):
    return bool(email and len(email) <= 120 and EMAIL_REGEX.match(email))


def is_valid_phone(phone):
    cleaned = re.sub(r"[\s\-()]", "", phone or "")
    if cleaned.startswith("+"):
        cleaned = cleaned[1:]
    return cleaned.isdigit() and 10 <= len(cleaned) <= 15


def is_valid_register_number(reg_no):
    return bool(reg_no and REG_NO_REGEX.match(reg_no.strip()))


def is_strong_password(password):
    if not password or len(password) < 8:
        return False
    has_letter = any(ch.isalpha() for ch in password)
    has_digit = any(ch.isdigit() for ch in password)
    return has_letter and has_digit


def is_safe_redirect(target):
    if not target:
        return False
    parsed = urlparse(target)
    return parsed.scheme == "" and parsed.netloc == "" and target.startswith("/")


def save_uploaded_sport_image(file_storage):
    """Validate and save an uploaded sport image securely."""
    if not file_storage or not file_storage.filename:
        return None

    filename = secure_filename(file_storage.filename)
    if "." not in filename:
        raise ValueError("Uploaded image must have a valid file extension.")

    ext = filename.rsplit(".", 1)[1].lower()
    if ext not in app.config["ALLOWED_IMAGE_EXTENSIONS"]:
        raise ValueError("Allowed image formats are PNG, JPG, JPEG, and WEBP.")

    raw_bytes = file_storage.read()
    if not raw_bytes:
        raise ValueError("Uploaded image file is empty.")
    if len(raw_bytes) > app.config["MAX_CONTENT_LENGTH"]:
        raise ValueError("Uploaded image exceeds the 5 MB size limit.")

    try:
        with Image.open(BytesIO(raw_bytes)) as img:
            img.verify()
        with Image.open(BytesIO(raw_bytes)) as img2:
            img_format = (img2.format or "").lower()
            if img_format not in {"png", "jpeg", "webp"}:
                raise ValueError("Invalid image content detected.")
    except (UnidentifiedImageError, OSError, ValueError) as exc:
        raise ValueError("Uploaded file is not a valid image.") from exc

    unique_name = f"{uuid.uuid4().hex[:12]}_{filename}"
    save_path = os.path.join(app.config["UPLOAD_FOLDER"], unique_name)
    with open(save_path, "wb") as f:
        f.write(raw_bytes)

    return f"images/uploads/{unique_name}"


def get_reset_serializer():
    return URLSafeTimedSerializer(app.config["SECRET_KEY"], salt="student-password-reset")


# ---------------------------------------------------------------------------
# Role-Based Authentication Decorators
# ---------------------------------------------------------------------------

def student_required(view_func):
    """Restrict access to authenticated student accounts only."""

    @wraps(view_func)
    def wrapped(*args, **kwargs):
        role = session.get("user_role")
        user_id = session.get("user_id")
        if not user_id or not role:
            flash("Please log in with your student account to continue.", "warning")
            return redirect(url_for("login", next=request.full_path.rstrip("?")))

        if role == "admin":
            flash(
                "Student portal pages are restricted to student accounts.",
                "warning",
            )
            return redirect(url_for("admin_dashboard"))

        student = models.get_student_by_id(user_id)
        if not student:
            session.clear()
            flash("Your session expired. Please log in again.", "warning")
            return redirect(url_for("login"))

        return view_func(*args, **kwargs)

    return wrapped


def admin_required(view_func):
    """Restrict access to authenticated administrator accounts only."""

    @wraps(view_func)
    def wrapped(*args, **kwargs):
        role = session.get("user_role")
        user_id = session.get("user_id")
        if not user_id or not role:
            flash("Please log in with administrator credentials.", "warning")
            return redirect(url_for("admin_login", next=request.full_path.rstrip("?")))

        if role != "admin":
            abort(
                403,
                description="Unauthorized access. Administrator privileges are required to view this page.",
            )

        admin = models.get_admin_by_id(user_id)
        if not admin:
            session.clear()
            flash("Administrator session expired. Please log in again.", "warning")
            return redirect(url_for("admin_login"))

        return view_func(*args, **kwargs)

    return wrapped


# ---------------------------------------------------------------------------
# Public Website Routes
# ---------------------------------------------------------------------------

@app.route("/healthz")
def healthz():
    """Lightweight health check endpoint for Render."""
    return {
        "status": "ok",
        "database": "postgresql" if models.is_postgres() else "sqlite",
    }, 200


@app.route("/")
def index():
    featured_sports = models.get_featured_sports(limit=6)
    upcoming_events = models.get_upcoming_events(limit=3)
    stats = models.get_dashboard_stats()
    return render_template(
        "index.html",
        featured_sports=featured_sports,
        upcoming_events=upcoming_events,
        stats=stats,
    )


@app.route("/about")
def about():
    sports = models.get_all_sports()
    stats = models.get_dashboard_stats()
    return render_template("about.html", sports=sports, stats=stats)


@app.route("/sports")
def sports_page():
    selected_category = request.args.get("category", "All").strip()
    search_query = request.args.get("q", "").strip()
    sports_list = models.get_all_sports(
        category=selected_category, search=search_query
    )

    registered_sport_ids = set()
    if session.get("user_role") == "student" and session.get("user_id"):
        regs = models.get_registrations_by_student(session["user_id"])
        registered_sport_ids = {r["sport_id"] for r in regs}

    return render_template(
        "sports.html",
        sports=sports_list,
        selected_category=selected_category,
        search_query=search_query,
        registered_sport_ids=registered_sport_ids,
    )


@app.route("/events")
def events_page():
    selected_sport = request.args.get("sport", "All").strip()
    events_list = models.get_all_events(sport_filter=selected_sport)
    sports_list = models.get_all_sports()
    return render_template(
        "events.html",
        events=events_list,
        sports=sports_list,
        selected_sport=selected_sport,
    )


@app.route("/contact", methods=["GET", "POST"])
def contact():
    form_data = {"name": "", "email": "", "subject": "", "message": ""}

    if request.method == "POST":
        name = request.form.get("name", "").strip()
        email = request.form.get("email", "").strip()
        subject = request.form.get("subject", "").strip()
        message = request.form.get("message", "").strip()

        form_data = {
            "name": name,
            "email": email,
            "subject": subject,
            "message": message,
        }

        errors = []
        if len(name) < 2 or len(name) > 100:
            errors.append("Please enter your full name (2-100 characters).")
        if not is_valid_email(email):
            errors.append("Please enter a valid email address.")
        if len(subject) < 3 or len(subject) > 150:
            errors.append("Subject must be between 3 and 150 characters.")
        if len(message) < 10 or len(message) > 2000:
            errors.append("Message must be between 10 and 2000 characters.")

        if errors:
            for err in errors:
                flash(err, "error")
        else:
            models.create_contact_message(name, email, subject, message)
            flash(
                "Thank you for reaching out! Your message has been saved and our sports club team will respond soon.",
                "success",
            )
            return redirect(url_for("contact"))

    return render_template("contact.html", form_data=form_data)


# ---------------------------------------------------------------------------
# Authentication Routes
# ---------------------------------------------------------------------------

@app.route("/signup", methods=["GET", "POST"])
def signup():
    if session.get("user_id"):
        if session.get("user_role") == "admin":
            return redirect(url_for("admin_dashboard"))
        return redirect(url_for("student_dashboard"))

    form_data = {
        "full_name": "",
        "register_number": "",
        "department": "",
        "academic_year": "",
        "email": "",
        "phone": "",
    }

    if request.method == "POST":
        full_name = request.form.get("full_name", "").strip()
        register_number = request.form.get("register_number", "").strip().upper()
        department = request.form.get("department", "").strip()
        academic_year = request.form.get("academic_year", "").strip()
        email = request.form.get("email", "").strip().lower()
        phone = request.form.get("phone", "").strip()
        password = request.form.get("password", "")
        confirm_password = request.form.get("confirm_password", "")

        form_data = {
            "full_name": full_name,
            "register_number": register_number,
            "department": department,
            "academic_year": academic_year,
            "email": email,
            "phone": phone,
        }

        errors = []
        if len(full_name) < 2 or len(full_name) > 100:
            errors.append("Full Name must be between 2 and 100 characters.")
        if not is_valid_register_number(register_number):
            errors.append(
                "Register Number must be 4-20 alphanumeric characters (hyphens allowed)."
            )
        if not department:
            errors.append("Please select your Department.")
        if not academic_year:
            errors.append("Please select your Academic Year.")
        if not is_valid_email(email):
            errors.append("Please enter a valid Email Address.")
        if not is_valid_phone(phone):
            errors.append("Please enter a valid Phone Number (10-15 digits).")
        if not is_strong_password(password):
            errors.append(
                "Password must be at least 8 characters and include both letters and numbers."
            )
        if password != confirm_password:
            errors.append("Password and Confirm Password do not match.")

        if not errors:
            if models.get_student_by_email(email) or models.get_admin_by_email(email):
                errors.append(
                    "An account with this email address already exists. Please log in."
                )
            if models.get_student_by_register_number(register_number):
                errors.append(
                    "This Register Number is already registered. Duplicate accounts are not allowed."
                )

        if errors:
            for err in errors:
                flash(err, "error")
        else:
            try:
                models.create_student(
                    full_name=full_name,
                    register_number=register_number,
                    department=department,
                    academic_year=academic_year,
                    email=email,
                    phone=phone,
                    password=password,
                )
            except models.DB_INTEGRITY_ERRORS:
                flash(
                    "An account with this email or register number already exists.",
                    "error",
                )
                return render_template("signup.html", form_data=form_data)

            flash(
                "Student account created successfully! Please log in to access your dashboard.",
                "success",
            )
            return redirect(url_for("login"))

    return render_template("signup.html", form_data=form_data)


@app.route("/login", methods=["GET", "POST"])
def login():
    if session.get("user_id"):
        if session.get("user_role") == "admin":
            return redirect(url_for("admin_dashboard"))
        return redirect(url_for("student_dashboard"))

    email_value = ""
    next_url = request.args.get("next", "")

    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        remember = request.form.get("remember") == "on"
        next_url = request.form.get("next", "")
        email_value = email

        if not is_valid_email(email) or not password:
            flash("Please enter a valid email address and password.", "error")
            return render_template("login.html", email_value=email_value, next_url=next_url)

        # Check student account first, then admin account
        student = models.get_student_by_email(email)
        if student and check_password_hash(student["password_hash"], password):
            csrf_keep = session.get("_csrf_token") or secrets.token_hex(32)
            session.clear()
            session["_csrf_token"] = csrf_keep
            session["user_id"] = student["id"]
            session["user_role"] = "student"
            session["user_name"] = student["full_name"]
            session["user_email"] = student["email"]
            session.permanent = remember
            flash(f"Welcome back, {student['full_name']}!", "success")
            if is_safe_redirect(next_url):
                return redirect(next_url)
            return redirect(url_for("student_dashboard"))

        admin = models.get_admin_by_email(email)
        if admin and check_password_hash(admin["password_hash"], password):
            csrf_keep = session.get("_csrf_token") or secrets.token_hex(32)
            session.clear()
            session["_csrf_token"] = csrf_keep
            session["user_id"] = admin["id"]
            session["user_role"] = "admin"
            session["user_name"] = admin["full_name"]
            session["user_email"] = admin["email"]
            session.permanent = remember
            flash(f"Welcome back, {admin['full_name']} (Admin).", "success")
            if is_safe_redirect(next_url) and next_url.startswith("/admin"):
                return redirect(next_url)
            return redirect(url_for("admin_dashboard"))

        flash("Invalid email address or password. Please try again.", "error")

    return render_template("login.html", email_value=email_value, next_url=next_url)


@app.route("/admin/login", methods=["GET", "POST"])
def admin_login():
    if session.get("user_id"):
        if session.get("user_role") == "admin":
            return redirect(url_for("admin_dashboard"))
        flash("You are currently logged in as a student.", "warning")
        return redirect(url_for("student_dashboard"))

    email_value = ""
    next_url = request.args.get("next", "")

    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        remember = request.form.get("remember") == "on"
        next_url = request.form.get("next", "")
        email_value = email

        if not is_valid_email(email) or not password:
            flash("Please enter your administrator email and password.", "error")
            return render_template(
                "admin_login.html", email_value=email_value, next_url=next_url
            )

        admin = models.get_admin_by_email(email)
        if admin and check_password_hash(admin["password_hash"], password):
            csrf_keep = session.get("_csrf_token") or secrets.token_hex(32)
            session.clear()
            session["_csrf_token"] = csrf_keep
            session["user_id"] = admin["id"]
            session["user_role"] = "admin"
            session["user_name"] = admin["full_name"]
            session["user_email"] = admin["email"]
            session.permanent = remember
            flash(f"Administrator sign-in successful. Welcome, {admin['full_name']}.", "success")
            if is_safe_redirect(next_url) and next_url.startswith("/admin"):
                return redirect(next_url)
            return redirect(url_for("admin_dashboard"))

        flash("Invalid administrator credentials or unauthorized account.", "error")

    return render_template(
        "admin_login.html", email_value=email_value, next_url=next_url
    )


@app.route("/forgot-password", methods=["GET", "POST"])
def forgot_password():
    """Verify student identity (Email + Register Number + Phone) to allow password reset."""
    if session.get("user_id"):
        return redirect(url_for("index"))

    form_data = {"email": "", "register_number": "", "phone": ""}

    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        register_number = request.form.get("register_number", "").strip().upper()
        phone = request.form.get("phone", "").strip()
        form_data = {
            "email": email,
            "register_number": register_number,
            "phone": phone,
        }

        student = models.get_student_by_email(email)
        cleaned_input_phone = re.sub(r"[\s\-()]", "", phone)
        cleaned_stored_phone = (
            re.sub(r"[\s\-()]", "", student["phone"]) if student else ""
        )

        if (
            student
            and student["register_number"].upper() == register_number
            and cleaned_stored_phone == cleaned_input_phone
        ):
            token = get_reset_serializer().dumps(student["id"])
            flash(
                "Identity verified! Please create a new password below.",
                "success",
            )
            return redirect(url_for("reset_password", token=token))

        flash(
            "Verification failed. Please ensure Email, Register Number, and Phone Number match your student account.",
            "error",
        )

    return render_template("forgot_password.html", form_data=form_data)


@app.route("/reset-password/<token>", methods=["GET", "POST"])
def reset_password(token):
    try:
        student_id = get_reset_serializer().loads(token, max_age=900)
    except (SignatureExpired, BadSignature):
        flash("Password reset link is invalid or has expired. Please verify again.", "error")
        return redirect(url_for("forgot_password"))

    student = models.get_student_by_id(student_id)
    if not student:
        flash("Student account not found.", "error")
        return redirect(url_for("forgot_password"))

    if request.method == "POST":
        password = request.form.get("password", "")
        confirm_password = request.form.get("confirm_password", "")
        if not is_strong_password(password):
            flash(
                "Password must be at least 8 characters and contain both letters and numbers.",
                "error",
            )
        elif password != confirm_password:
            flash("Passwords do not match.", "error")
        else:
            models.update_student_password(student_id, password)
            flash("Password updated successfully! You can now log in.", "success")
            return redirect(url_for("login"))

    return render_template("reset_password.html", student=student, token=token)


@app.route("/logout", methods=["GET", "POST"])
def logout():
    if request.method == "POST":
        session.clear()
        flash("You have been logged out successfully.", "success")
        return redirect(url_for("login"))

    if not session.get("user_id"):
        return redirect(url_for("login"))
    return render_template("logout_confirm.html")


# ---------------------------------------------------------------------------
# Student Portal & Sports Registration Routes
# ---------------------------------------------------------------------------

@app.route("/student/dashboard")
@student_required
def student_dashboard():
    student = models.get_student_by_id(session["user_id"])
    registrations = models.get_registrations_by_student(student["id"])
    sports_list = models.get_all_sports()
    upcoming_events = models.get_upcoming_events(limit=6)

    registered_sport_ids = {r["sport_id"] for r in registrations}
    approved_count = sum(1 for r in registrations if r["status"] == "Approved")
    pending_count = sum(1 for r in registrations if r["status"] == "Pending")

    return render_template(
        "student_dashboard.html",
        student=student,
        registrations=registrations,
        sports=sports_list,
        upcoming_events=upcoming_events,
        registered_sport_ids=registered_sport_ids,
        approved_count=approved_count,
        pending_count=pending_count,
    )


@app.route("/student/profile/update", methods=["POST"])
@student_required
def update_student_profile():
    student_id = session["user_id"]
    full_name = request.form.get("full_name", "").strip()
    department = request.form.get("department", "").strip()
    academic_year = request.form.get("academic_year", "").strip()
    phone = request.form.get("phone", "").strip()

    errors = []
    if len(full_name) < 2 or len(full_name) > 100:
        errors.append("Full Name must be between 2 and 100 characters.")
    if not department:
        errors.append("Department cannot be empty.")
    if not academic_year:
        errors.append("Academic Year cannot be empty.")
    if not is_valid_phone(phone):
        errors.append("Please enter a valid Phone Number (10-15 digits).")

    if errors:
        for err in errors:
            flash(err, "error")
    else:
        models.update_student_profile(
            student_id, full_name, department, academic_year, phone
        )
        session["user_name"] = full_name
        flash("Your profile has been updated successfully.", "success")

    return redirect(url_for("student_dashboard"))


@app.route("/student/password/update", methods=["POST"])
@student_required
def update_student_password():
    student = models.get_student_by_id(session["user_id"])
    current_password = request.form.get("current_password", "")
    new_password = request.form.get("new_password", "")
    confirm_password = request.form.get("confirm_password", "")

    if not check_password_hash(student["password_hash"], current_password):
        flash("Current password is incorrect.", "error")
    elif not is_strong_password(new_password):
        flash(
            "New password must be at least 8 characters and include letters and numbers.",
            "error",
        )
    elif new_password != confirm_password:
        flash("New password and confirmation do not match.", "error")
    else:
        models.update_student_password(student["id"], new_password)
        flash("Password changed successfully.", "success")

    return redirect(url_for("student_dashboard"))


@app.route("/student/registrations/<int:reg_id>/withdraw", methods=["POST"])
@student_required
def withdraw_registration(reg_id):
    student_id = session["user_id"]
    registrations = models.get_registrations_by_student(student_id)
    target = next((r for r in registrations if r["id"] == reg_id), None)
    if not target:
        flash("Registration record not found.", "error")
    elif target["status"] != "Pending":
        flash("Only pending registrations can be withdrawn.", "warning")
    else:
        models.delete_registration(reg_id, student_id=student_id)
        flash(f"Registration for {target['sport_name']} has been withdrawn.", "success")

    return redirect(url_for("student_dashboard"))


@app.route("/register-sport", methods=["GET", "POST"])
@student_required
def register_sport():
    student = models.get_student_by_id(session["user_id"])
    sports_list = models.get_all_sports()
    my_registrations = models.get_registrations_by_student(student["id"])
    selected_sport_id = request.args.get("sport_id", "").strip()

    form_data = {
        "student_name": student["full_name"],
        "register_number": student["register_number"],
        "department": student["department"],
        "academic_year": student["academic_year"],
        "email": student["email"],
        "phone": student["phone"],
        "sport_id": selected_sport_id,
    }

    if request.method == "POST":
        student_name = request.form.get("student_name", "").strip()
        register_number = request.form.get("register_number", "").strip().upper()
        department = request.form.get("department", "").strip()
        academic_year = request.form.get("academic_year", "").strip()
        email = request.form.get("email", "").strip().lower()
        phone = request.form.get("phone", "").strip()
        sport_id_raw = request.form.get("sport_id", "").strip()

        form_data = {
            "student_name": student_name,
            "register_number": register_number,
            "department": department,
            "academic_year": academic_year,
            "email": email,
            "phone": phone,
            "sport_id": sport_id_raw,
        }

        errors = []
        if len(student_name) < 2:
            errors.append("Student Name is required.")
        if not is_valid_register_number(register_number):
            errors.append("Valid Register Number is required.")
        if not department:
            errors.append("Department is required.")
        if not academic_year:
            errors.append("Academic Year is required.")
        if not is_valid_email(email):
            errors.append("Valid Email Address is required.")
        if not is_valid_phone(phone):
            errors.append("Valid Phone Number is required.")

        sport = None
        if not sport_id_raw.isdigit():
            errors.append("Please select a sport from the list.")
        else:
            sport = models.get_sport_by_id(int(sport_id_raw))
            if not sport:
                errors.append("The selected sport could not be found.")

        if not errors and sport:
            existing = models.get_registration_by_student_and_sport(
                student["id"], sport["id"]
            )
            if existing:
                errors.append(
                    f"You have already registered for {sport['name']} (Status: {existing['status']}). Duplicate registration for the same sport is not allowed."
                )

        if errors:
            for err in errors:
                flash(err, "error")
        else:
            try:
                models.create_registration(
                    student_id=student["id"],
                    sport_id=sport["id"],
                    student_name=student_name,
                    register_number=register_number,
                    department=department,
                    academic_year=academic_year,
                    email=email,
                    phone=phone,
                )
            except models.DB_INTEGRITY_ERRORS:
                flash(
                    f"You have already registered for {sport['name']}. Duplicate registration for the same sport is not allowed.",
                    "error",
                )
                return redirect(url_for("register_sport"))

            flash(
                f"Registration submitted for {sport['name']}! Current status: Pending.",
                "success",
            )
            return redirect(url_for("register_sport"))

    return render_template(
        "registration.html",
        student=student,
        sports=sports_list,
        my_registrations=my_registrations,
        form_data=form_data,
    )


# ---------------------------------------------------------------------------
# Admin Dashboard & Management Routes
# ---------------------------------------------------------------------------

@app.route("/admin/dashboard")
@admin_required
def admin_dashboard():
    admin = models.get_admin_by_id(session["user_id"])
    active_tab = request.args.get("tab", "overview").strip()

    student_search = request.args.get("student_search", "").strip()
    search_by = request.args.get("search_by", "all").strip()
    reg_status = request.args.get("reg_status", "All").strip()
    reg_sport = request.args.get("reg_sport", "All").strip()

    stats = models.get_dashboard_stats()
    students = models.search_students(search_term=student_search, search_by=search_by)
    sports_list = models.get_all_sports()
    registrations = models.get_all_registrations(
        status_filter=reg_status, sport_filter=reg_sport
    )
    events_list = models.get_all_events()
    messages = models.get_all_contact_messages()

    return render_template(
        "admin_dashboard.html",
        admin=admin,
        active_tab=active_tab,
        stats=stats,
        students=students,
        sports=sports_list,
        registrations=registrations,
        events=events_list,
        messages=messages,
        student_search=student_search,
        search_by=search_by,
        reg_status=reg_status,
        reg_sport=reg_sport,
    )


@app.route("/admin/students/<int:student_id>/delete", methods=["POST"])
@admin_required
def admin_delete_student(student_id):
    student = models.get_student_by_id(student_id)
    if not student:
        flash("Student account not found.", "error")
    else:
        models.delete_student(student_id)
        flash(f"Student '{student['full_name']}' and their registrations were removed.", "success")
    return redirect(url_for("admin_dashboard", tab="students"))


@app.route("/admin/registrations/<int:reg_id>/status", methods=["POST"])
@admin_required
def admin_update_registration_status(reg_id):
    new_status = request.form.get("status", "").strip()
    if new_status not in ("Pending", "Approved", "Rejected"):
        flash("Invalid registration status selected.", "error")
    else:
        models.update_registration_status(reg_id, new_status)
        flash(f"Registration status updated to {new_status}.", "success")
    return redirect(url_for("admin_dashboard", tab="registrations"))


@app.route("/admin/sports/add", methods=["POST"])
@admin_required
def admin_add_sport():
    name = request.form.get("name", "").strip()
    category = request.form.get("category", "").strip()
    description = request.form.get("description", "").strip()
    image_file = request.files.get("image")

    if len(name) < 2 or len(name) > 80:
        flash("Sport Name must be between 2 and 80 characters.", "error")
        return redirect(url_for("admin_dashboard", tab="sports"))
    if category not in app.config["SPORT_CATEGORIES"]:
        flash("Please choose a valid sport category.", "error")
        return redirect(url_for("admin_dashboard", tab="sports"))
    if len(description) < 10 or len(description) > 600:
        flash("Description must be between 10 and 600 characters.", "error")
        return redirect(url_for("admin_dashboard", tab="sports"))
    if models.get_sport_by_name(name):
        flash(f"A sport named '{name}' already exists.", "error")
        return redirect(url_for("admin_dashboard", tab="sports"))

    image_path = "images/sports/default_sport.png"
    if image_file and image_file.filename:
        try:
            image_path = save_uploaded_sport_image(image_file)
        except ValueError as exc:
            flash(str(exc), "error")
            return redirect(url_for("admin_dashboard", tab="sports"))

    models.create_sport(name, category, description, image_path)
    flash(f"Sport '{name}' added successfully and is now live on the Sports page.", "success")
    return redirect(url_for("admin_dashboard", tab="sports"))


@app.route("/admin/sports/<int:sport_id>/edit", methods=["POST"])
@admin_required
def admin_edit_sport(sport_id):
    sport = models.get_sport_by_id(sport_id)
    if not sport:
        flash("Sport not found.", "error")
        return redirect(url_for("admin_dashboard", tab="sports"))

    name = request.form.get("name", "").strip()
    category = request.form.get("category", "").strip()
    description = request.form.get("description", "").strip()
    image_file = request.files.get("image")

    if len(name) < 2 or len(name) > 80:
        flash("Sport Name must be between 2 and 80 characters.", "error")
        return redirect(url_for("admin_dashboard", tab="sports"))
    if category not in app.config["SPORT_CATEGORIES"]:
        flash("Please choose a valid sport category.", "error")
        return redirect(url_for("admin_dashboard", tab="sports"))
    if len(description) < 10 or len(description) > 600:
        flash("Description must be between 10 and 600 characters.", "error")
        return redirect(url_for("admin_dashboard", tab="sports"))

    duplicate = models.get_sport_by_name(name)
    if duplicate and duplicate["id"] != sport_id:
        flash(f"Another sport named '{name}' already exists.", "error")
        return redirect(url_for("admin_dashboard", tab="sports"))

    image_path = sport["image_path"]
    if image_file and image_file.filename:
        try:
            image_path = save_uploaded_sport_image(image_file)
        except ValueError as exc:
            flash(str(exc), "error")
            return redirect(url_for("admin_dashboard", tab="sports"))

    models.update_sport(sport_id, name, category, description, image_path)
    flash(f"Sport '{name}' updated successfully.", "success")
    return redirect(url_for("admin_dashboard", tab="sports"))


@app.route("/admin/sports/<int:sport_id>/delete", methods=["POST"])
@admin_required
def admin_delete_sport(sport_id):
    sport = models.get_sport_by_id(sport_id)
    if not sport:
        flash("Sport not found.", "error")
    else:
        models.delete_sport(sport_id)
        flash(f"Sport '{sport['name']}' has been deleted.", "success")
    return redirect(url_for("admin_dashboard", tab="sports"))


@app.route("/admin/events/add", methods=["POST"])
@admin_required
def admin_add_event():
    event_name = request.form.get("event_name", "").strip()
    sport_name = request.form.get("sport_name", "").strip()
    event_date = request.form.get("event_date", "").strip()
    venue = request.form.get("venue", "").strip()
    description = request.form.get("description", "").strip()
    registration_info = request.form.get("registration_info", "").strip()

    errors = []
    if len(event_name) < 3 or len(event_name) > 150:
        errors.append("Event Name must be between 3 and 150 characters.")
    if not sport_name:
        errors.append("Sport Name is required.")
    try:
        datetime.strptime(event_date, "%Y-%m-%d")
    except ValueError:
        errors.append("Please enter a valid Event Date (YYYY-MM-DD).")
    if len(venue) < 3 or len(venue) > 150:
        errors.append("Venue must be between 3 and 150 characters.")
    if len(description) < 10 or len(description) > 800:
        errors.append("Description must be between 10 and 800 characters.")
    if len(registration_info) < 5 or len(registration_info) > 400:
        errors.append("Registration Information must be between 5 and 400 characters.")

    if errors:
        for err in errors:
            flash(err, "error")
    else:
        sport_row = models.get_sport_by_name(sport_name)
        sport_id = sport_row["id"] if sport_row else None
        models.create_event(
            event_name,
            sport_id,
            sport_name,
            event_date,
            venue,
            description,
            registration_info,
        )
        flash(f"Event '{event_name}' published successfully.", "success")

    return redirect(url_for("admin_dashboard", tab="events"))


@app.route("/admin/events/<int:event_id>/edit", methods=["POST"])
@admin_required
def admin_edit_event(event_id):
    event = models.get_event_by_id(event_id)
    if not event:
        flash("Event not found.", "error")
        return redirect(url_for("admin_dashboard", tab="events"))

    event_name = request.form.get("event_name", "").strip()
    sport_name = request.form.get("sport_name", "").strip()
    event_date = request.form.get("event_date", "").strip()
    venue = request.form.get("venue", "").strip()
    description = request.form.get("description", "").strip()
    registration_info = request.form.get("registration_info", "").strip()

    errors = []
    if len(event_name) < 3 or len(event_name) > 150:
        errors.append("Event Name must be between 3 and 150 characters.")
    if not sport_name:
        errors.append("Sport Name is required.")
    try:
        datetime.strptime(event_date, "%Y-%m-%d")
    except ValueError:
        errors.append("Please enter a valid Event Date (YYYY-MM-DD).")
    if len(venue) < 3 or len(venue) > 150:
        errors.append("Venue is required.")
    if len(description) < 10 or len(description) > 800:
        errors.append("Description must be at least 10 characters.")
    if len(registration_info) < 5 or len(registration_info) > 400:
        errors.append("Registration Information is required.")

    if errors:
        for err in errors:
            flash(err, "error")
    else:
        sport_row = models.get_sport_by_name(sport_name)
        sport_id = sport_row["id"] if sport_row else None
        models.update_event(
            event_id,
            event_name,
            sport_id,
            sport_name,
            event_date,
            venue,
            description,
            registration_info,
        )
        flash(f"Event '{event_name}' updated successfully.", "success")

    return redirect(url_for("admin_dashboard", tab="events"))


@app.route("/admin/events/<int:event_id>/delete", methods=["POST"])
@admin_required
def admin_delete_event(event_id):
    event = models.get_event_by_id(event_id)
    if not event:
        flash("Event not found.", "error")
    else:
        models.delete_event(event_id)
        flash(f"Event '{event['event_name']}' deleted.", "success")
    return redirect(url_for("admin_dashboard", tab="events"))


@app.route("/admin/messages/<int:msg_id>/read", methods=["POST"])
@admin_required
def admin_mark_message_read(msg_id):
    models.mark_contact_message_read(msg_id)
    flash("Contact message marked as read.", "success")
    return redirect(url_for("admin_dashboard", tab="messages"))


@app.route("/admin/messages/<int:msg_id>/delete", methods=["POST"])
@admin_required
def admin_delete_message(msg_id):
    models.delete_contact_message(msg_id)
    flash("Contact message deleted.", "success")
    return redirect(url_for("admin_dashboard", tab="messages"))


# ---------------------------------------------------------------------------
# CLI Commands
# ---------------------------------------------------------------------------

@app.cli.command("init-db")
def init_db_command():
    """Initialize database tables and seed default sports and events."""
    models.init_db()
    models.seed_initial_data()
    print("Database initialized and seeded successfully.")


if __name__ == "__main__":
    debug_mode = os.environ.get("FLASK_DEBUG", "1") == "1"
    port = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=port, debug=debug_mode)
