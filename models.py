"""Database models and query helpers for Teen Titans Sports Club.

Supports SQLite for local development and PostgreSQL for production deployment.
"""

import os
import sqlite3
from werkzeug.security import generate_password_hash

from config import Config


# Optional PostgreSQL drivers (used when DATABASE_URL is configured)
try:
    import psycopg
    from psycopg.rows import dict_row

    PSYCOPG_V3 = True
except ImportError:
    psycopg = None
    dict_row = None
    PSYCOPG_V3 = False

try:
    import psycopg2
    from psycopg2.extras import RealDictCursor

    PSYCOPG2_AVAILABLE = True
except ImportError:
    psycopg2 = None
    RealDictCursor = None
    PSYCOPG2_AVAILABLE = False


# Portable tuple of database IntegrityError classes for concurrent insert handling
_integrity_classes = [sqlite3.IntegrityError]
if PSYCOPG_V3:
    _integrity_classes.append(psycopg.IntegrityError)
if PSYCOPG2_AVAILABLE:
    _integrity_classes.append(psycopg2.IntegrityError)
DB_INTEGRITY_ERRORS = tuple(_integrity_classes)

_PG_INIT_LOCK_ID = 8842101


def is_postgres():
    """Return True if a PostgreSQL DATABASE_URL is configured."""
    return bool(Config.DATABASE_URL)


def get_db_connection():
    """Open and return a database connection (PostgreSQL or SQLite)."""
    if is_postgres():
        if PSYCOPG_V3:
            return psycopg.connect(
                Config.DATABASE_URL, row_factory=dict_row, connect_timeout=10
            )
        if PSYCOPG2_AVAILABLE:
            return psycopg2.connect(
                Config.DATABASE_URL,
                cursor_factory=RealDictCursor,
                connect_timeout=10,
            )
        raise RuntimeError(
            "PostgreSQL DATABASE_URL is set, but neither psycopg nor psycopg2 is installed."
        )

    os.makedirs(os.path.dirname(Config.SQLITE_DB_PATH), exist_ok=True)
    conn = sqlite3.connect(Config.SQLITE_DB_PATH, timeout=15)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


def _adapt_sql(sql):
    """Convert SQLite '?' placeholders to PostgreSQL '%s' placeholders."""
    if is_postgres():
        return sql.replace("?", "%s")
    return sql


def db_fetchall(conn, sql, params=()):
    """Execute a SELECT query and return all rows as a list of dictionaries."""
    cur = conn.cursor()
    cur.execute(_adapt_sql(sql), params)
    rows = cur.fetchall()
    cur.close()
    return [dict(r) for r in rows]


def db_fetchone(conn, sql, params=()):
    """Execute a SELECT query and return a single row dict or None."""
    cur = conn.cursor()
    cur.execute(_adapt_sql(sql), params)
    row = cur.fetchone()
    cur.close()
    return dict(row) if row is not None else None


def db_execute(conn, sql, params=(), returning_id=False):
    """Execute an INSERT, UPDATE, or DELETE statement."""
    adapted = _adapt_sql(sql)
    cur = conn.cursor()

    if returning_id and is_postgres():
        cur.execute(adapted + " RETURNING id", params)
        row = cur.fetchone()
        new_id = row["id"] if row else None
        cur.close()
        return new_id

    cur.execute(adapted, params)
    new_id = cur.lastrowid if returning_id else cur.rowcount
    cur.close()
    return new_id


def _create_schema_on_connection(conn):
    """Create all required tables if they do not already exist."""
    pk_col = "SERIAL PRIMARY KEY" if is_postgres() else "INTEGER PRIMARY KEY AUTOINCREMENT"

    schema_statements = [
        f"""
        CREATE TABLE IF NOT EXISTS students (
            id {pk_col},
            full_name TEXT NOT NULL,
            register_number TEXT NOT NULL UNIQUE,
            department TEXT NOT NULL,
            academic_year TEXT NOT NULL,
            email TEXT NOT NULL UNIQUE,
            phone TEXT NOT NULL,
            password_hash TEXT NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
        """,
        f"""
        CREATE TABLE IF NOT EXISTS admins (
            id {pk_col},
            full_name TEXT NOT NULL,
            email TEXT NOT NULL UNIQUE,
            password_hash TEXT NOT NULL,
            role TEXT NOT NULL DEFAULT 'admin',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
        """,
        f"""
        CREATE TABLE IF NOT EXISTS sports (
            id {pk_col},
            name TEXT NOT NULL UNIQUE,
            category TEXT NOT NULL,
            description TEXT NOT NULL,
            image_path TEXT NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
        """,
        f"""
        CREATE TABLE IF NOT EXISTS sports_registrations (
            id {pk_col},
            student_id INTEGER NOT NULL,
            sport_id INTEGER NOT NULL,
            student_name TEXT NOT NULL,
            register_number TEXT NOT NULL,
            department TEXT NOT NULL,
            academic_year TEXT NOT NULL,
            email TEXT NOT NULL,
            phone TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'Pending',
            registered_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (student_id) REFERENCES students(id) ON DELETE CASCADE,
            FOREIGN KEY (sport_id) REFERENCES sports(id) ON DELETE CASCADE,
            UNIQUE (student_id, sport_id)
        )
        """,
        f"""
        CREATE TABLE IF NOT EXISTS events (
            id {pk_col},
            event_name TEXT NOT NULL,
            sport_id INTEGER,
            sport_name TEXT NOT NULL,
            event_date TEXT NOT NULL,
            venue TEXT NOT NULL,
            description TEXT NOT NULL,
            registration_info TEXT NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (sport_id) REFERENCES sports(id) ON DELETE SET NULL
        )
        """,
        f"""
        CREATE TABLE IF NOT EXISTS contact_messages (
            id {pk_col},
            name TEXT NOT NULL,
            email TEXT NOT NULL,
            subject TEXT NOT NULL,
            message TEXT NOT NULL,
            is_read INTEGER NOT NULL DEFAULT 0,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
        """,
    ]

    for stmt in schema_statements:
        db_execute(conn, stmt)
    conn.commit()


def init_db():
    """Create all required tables safely (with PostgreSQL advisory lock)."""
    conn = get_db_connection()
    pg_locked = False
    try:
        if is_postgres():
            db_execute(conn, "SELECT pg_advisory_lock(?)", (_PG_INIT_LOCK_ID,))
            pg_locked = True
        _create_schema_on_connection(conn)
    except Exception:
        conn.rollback()
        raise
    finally:
        if pg_locked:
            try:
                db_execute(conn, "SELECT pg_advisory_unlock(?)", (_PG_INIT_LOCK_ID,))
                conn.commit()
            except Exception:
                pass
        conn.close()


INITIAL_SPORTS = [
    (
        "Cricket",
        "Team Sports",
        "Inter-collegiate leather-ball and turf cricket training, net sessions, bowling clinics, and seasonal university tournaments.",
        "images/sports/cricket.png",
    ),
    (
        "Football",
        "Team Sports",
        "11-a-side campus football squads focusing on tactical formation, stamina conditioning, passing drills, and league matches.",
        "images/sports/football.png",
    ),
    (
        "Volleyball",
        "Team Sports",
        "High-energy indoor and outdoor court volleyball sessions covering spiking, setting, blocking, and team rotation strategies.",
        "images/sports/volleyball.png",
    ),
    (
        "Basketball",
        "Team Sports",
        "Full-court basketball practice emphasizing ball handling, defensive teamwork, shooting accuracy, and inter-department cups.",
        "images/sports/basketball.png",
    ),
    (
        "Badminton",
        "Racquet & Net Sports",
        "Singles and doubles indoor badminton coaching focused on footwork, smash technique, net control, and shuttle agility.",
        "images/sports/badminton.png",
    ),
    (
        "Tennis",
        "Racquet & Net Sports",
        "Hard-court lawn tennis sessions covering serve mechanics, baseline rallies, doubles coordination, and collegiate open fixtures.",
        "images/sports/tennis.png",
    ),
    (
        "Table Tennis",
        "Racquet & Net Sports",
        "Fast-paced indoor table tennis training building spin control, quick reflexes, serve variation, and tournament readiness.",
        "images/sports/table_tennis.png",
    ),
    (
        "Kabaddi",
        "Team Sports",
        "Traditional high-intensity contact sport training raid tactics, ankle holds, breath control, and coordinated team defense.",
        "images/sports/kabaddi.png",
    ),
    (
        "Kho-Kho",
        "Team Sports",
        "Classic Indian tag sport developing explosive sprinting, quick turns, dodging skills, and synchronized chasing strategies.",
        "images/sports/kho_kho.png",
    ),
    (
        "Chess",
        "Indoor & Mind Sports",
        "Competitive FIDE-style campus chess club offering opening theory, tactical puzzles, rapid rounds, and classical match analysis.",
        "images/sports/chess.png",
    ),
    (
        "Carrom",
        "Indoor & Mind Sports",
        "Precision strike-and-pocket board sport hosting singles and doubles practice tables for accuracy, rebound shots, and focus.",
        "images/sports/carrom.png",
    ),
    (
        "Athletics",
        "Track & Field",
        "Comprehensive track and field athletics program preparing student-athletes across sprints, relays, hurdles, and field events.",
        "images/sports/athletics.png",
    ),
    (
        "Running",
        "Track & Field",
        "Structured sprint, middle-distance, and cross-country running workouts building endurance, pacing, and starting-block speed.",
        "images/sports/running.png",
    ),
    (
        "Long Jump",
        "Track & Field",
        "Runway approach speed, take-off board timing, flight technique, and sand-pit landing mechanics coached on our track facility.",
        "images/sports/long_jump.png",
    ),
    (
        "High Jump",
        "Track & Field",
        "Vertical leap conditioning, curved J-approach drills, bar clearance technique, and safe mat landings for meet competitors.",
        "images/sports/high_jump.png",
    ),
    (
        "Throwball",
        "Team Sports",
        "Fast-moving non-contact court game promoting clean catch-and-throw coordination, quick court coverage, and team communication.",
        "images/sports/throwball.png",
    ),
    (
        "Handball",
        "Team Sports",
        "Dynamic team court sport blending fast passing, jump shots, goalkeeper drills, and high-tempo offensive plays.",
        "images/sports/handball.png",
    ),
    (
        "Hockey",
        "Team Sports",
        "Field hockey squad training stick skills, penalty-corner routines, turf ball control, and competitive zonal championships.",
        "images/sports/hockey.png",
    ),
    (
        "Swimming",
        "Aquatics & Combat",
        "Lap conditioning and stroke mastery across freestyle, backstroke, breaststroke, and butterfly in structured pool sessions.",
        "images/sports/swimming.png",
    ),
    (
        "Boxing",
        "Aquatics & Combat",
        "Disciplined amateur boxing fitness covering footwork, pad work, defensive guard, bag conditioning, and supervised sparring.",
        "images/sports/boxing.png",
    ),
]


INITIAL_EVENTS = [
    (
        "Teen Titans Annual Inter-Department Cricket Cup",
        "Cricket",
        "2027-01-18",
        "Main College Cricket Ground",
        "20-over knockout championship featuring department teams battling for the Teen Titans Champions Trophy.",
        "Open to registered Cricket club members. Squad lists close 5 days prior.",
    ),
    (
        "Campus Floodlight Football League",
        "Football",
        "2027-01-29",
        "University Football Turf",
        "Evening 11-a-side football tournament testing tactical endurance, teamwork, and campus spirit.",
        "Register through the Sports Registration page under Football before Jan 22.",
    ),
    (
        "Titans Open Badminton & Table Tennis Classic",
        "Badminton",
        "2027-02-08",
        "Indoor Sports Complex - Court A & B",
        "Men's and Women's singles and doubles championship across indoor synthetic courts.",
        "Valid college ID and approved Badminton registration required.",
    ),
    (
        "Annual Track & Field Athletics Meet",
        "Athletics",
        "2027-02-20",
        "400m Synthetic Athletics Stadium",
        "Full-day track and field meet featuring 100m, 400m, relay races, Long Jump, and High Jump finals.",
        "Students registered in Athletics, Running, Long Jump, or High Jump are eligible.",
    ),
    (
        "Inter-Collegiate Chess & Carrom Invitational",
        "Chess",
        "2027-03-04",
        "Student Activity Hall - Floor 2",
        "Swiss-system rapid chess tournament and doubles carrom championship welcoming regional college teams.",
        "Pre-registration required via Student Portal at least 48 hours before event day.",
    ),
    (
        "Spring Aquatics & Combat Showcase",
        "Swimming",
        "2027-03-16",
        "Olympic Pool & Combat Training Arena",
        "Timed freestyle & medley swimming heats alongside exhibition amateur boxing bouts.",
        "Medical fitness clearance and approved club registration mandatory.",
    ),
]


def _seed_data_on_connection(conn):
    """Populate initial 20 sports, sample events, and optional env-based admin safely."""
    # 1. Seed 20 default sports if table is empty (conflict-safe)
    sport_count = db_fetchone(conn, "SELECT COUNT(*) AS cnt FROM sports")["cnt"]
    if sport_count == 0:
        insert_sport_sql = (
            "INSERT INTO sports (name, category, description, image_path) "
            "VALUES (?, ?, ?, ?) ON CONFLICT (name) DO NOTHING"
            if is_postgres()
            else "INSERT OR IGNORE INTO sports (name, category, description, image_path) VALUES (?, ?, ?, ?)"
        )
        for name, category, description, image_path in INITIAL_SPORTS:
            db_execute(
                conn,
                insert_sport_sql,
                (name, category, description, image_path),
            )
        conn.commit()

    # 2. Seed initial events if table is empty
    event_count = db_fetchone(conn, "SELECT COUNT(*) AS cnt FROM events")["cnt"]
    if event_count == 0:
        for (
            event_name,
            sport_name,
            event_date,
            venue,
            description,
            registration_info,
        ) in INITIAL_EVENTS:
            sport_row = db_fetchone(
                conn, "SELECT id FROM sports WHERE name = ?", (sport_name,)
            )
            sport_id = sport_row["id"] if sport_row else None
            db_execute(
                conn,
                """
                INSERT INTO events (event_name, sport_id, sport_name, event_date, venue, description, registration_info)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    event_name,
                    sport_id,
                    sport_name,
                    event_date,
                    venue,
                    description,
                    registration_info,
                ),
            )
        conn.commit()

    # 3. Seed an admin only if explicitly supplied via environment variables
    admin_email = os.environ.get("ADMIN_EMAIL", "").strip().lower()
    admin_password = os.environ.get("ADMIN_PASSWORD", "").strip()
    admin_name = os.environ.get("ADMIN_NAME", "Club Administrator").strip()
    if admin_email and admin_password:
        existing_admin = db_fetchone(
            conn,
            "SELECT id FROM admins WHERE LOWER(email) = LOWER(?)",
            (admin_email,),
        )
        if not existing_admin:
            insert_admin_sql = (
                "INSERT INTO admins (full_name, email, password_hash, role) "
                "VALUES (?, ?, ?, 'admin') ON CONFLICT (email) DO NOTHING"
                if is_postgres()
                else "INSERT OR IGNORE INTO admins (full_name, email, password_hash, role) VALUES (?, ?, ?, 'admin')"
            )
            db_execute(
                conn,
                insert_admin_sql,
                (admin_name, admin_email, generate_password_hash(admin_password)),
            )
            conn.commit()


def seed_initial_data():
    """Populate initial sports, events, and optional env-based admin safely."""
    conn = get_db_connection()
    pg_locked = False
    try:
        if is_postgres():
            db_execute(conn, "SELECT pg_advisory_lock(?)", (_PG_INIT_LOCK_ID,))
            pg_locked = True
        _seed_data_on_connection(conn)
    except Exception:
        conn.rollback()
        raise
    finally:
        if pg_locked:
            try:
                db_execute(conn, "SELECT pg_advisory_unlock(?)", (_PG_INIT_LOCK_ID,))
                conn.commit()
            except Exception:
                pass
        conn.close()


def initialize_database():
    """Atomically initialize schema and seed data once (multi-worker safe)."""
    try:
        conn = get_db_connection()
    except Exception as exc:
        print(f"[ERROR] Failed to connect to database: {exc}")
        raise
    pg_locked = False
    try:
        if is_postgres():
            db_execute(conn, "SELECT pg_advisory_lock(?)", (_PG_INIT_LOCK_ID,))
            pg_locked = True
        _create_schema_on_connection(conn)
        _seed_data_on_connection(conn)
    except Exception as exc:
        print(f"[ERROR] Database initialization failed: {exc}")
        conn.rollback()
        raise
    finally:
        if pg_locked:
            try:
                db_execute(conn, "SELECT pg_advisory_unlock(?)", (_PG_INIT_LOCK_ID,))
                conn.commit()
            except Exception:
                pass
        conn.close()


# ---------------------------------------------------------------------------
# Student helpers
# ---------------------------------------------------------------------------

def get_student_by_email(email):
    conn = get_db_connection()
    try:
        return db_fetchone(
            conn, "SELECT * FROM students WHERE LOWER(email) = LOWER(?)", (email,)
        )
    finally:
        conn.close()


def get_student_by_register_number(register_number):
    conn = get_db_connection()
    try:
        return db_fetchone(
            conn,
            "SELECT * FROM students WHERE LOWER(register_number) = LOWER(?)",
            (register_number,),
        )
    finally:
        conn.close()


def get_student_by_id(student_id):
    conn = get_db_connection()
    try:
        return db_fetchone(conn, "SELECT * FROM students WHERE id = ?", (student_id,))
    finally:
        conn.close()


def create_student(
    full_name, register_number, department, academic_year, email, phone, password
):
    conn = get_db_connection()
    try:
        password_hash = generate_password_hash(password)
        student_id = db_execute(
            conn,
            """
            INSERT INTO students (
                full_name, register_number, department, academic_year, email, phone, password_hash
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                full_name,
                register_number.upper(),
                department,
                academic_year,
                email.lower(),
                phone,
                password_hash,
            ),
            returning_id=True,
        )
        conn.commit()
        return student_id
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def update_student_profile(student_id, full_name, department, academic_year, phone):
    conn = get_db_connection()
    try:
        db_execute(
            conn,
            """
            UPDATE students
            SET full_name = ?, department = ?, academic_year = ?, phone = ?
            WHERE id = ?
            """,
            (full_name, department, academic_year, phone, student_id),
        )
        # Keep student details synchronized on existing registrations
        db_execute(
            conn,
            """
            UPDATE sports_registrations
            SET student_name = ?, department = ?, academic_year = ?, phone = ?
            WHERE student_id = ?
            """,
            (full_name, department, academic_year, phone, student_id),
        )
        conn.commit()
    finally:
        conn.close()


def update_student_password(student_id, new_password):
    conn = get_db_connection()
    try:
        db_execute(
            conn,
            "UPDATE students SET password_hash = ? WHERE id = ?",
            (generate_password_hash(new_password), student_id),
        )
        conn.commit()
    finally:
        conn.close()


def search_students(search_term="", search_by="all"):
    conn = get_db_connection()
    try:
        base_sql = """
            SELECT s.*,
                   (SELECT COUNT(*) FROM sports_registrations r WHERE r.student_id = s.id) AS registration_count
            FROM students s
        """
        term = search_term.strip()
        if term:
            pattern = f"%{term}%"
            if search_by == "name":
                sql = (
                    base_sql
                    + " WHERE LOWER(s.full_name) LIKE LOWER(?) ORDER BY s.created_at DESC"
                )
                return db_fetchall(conn, sql, (pattern,))
            if search_by == "register_number":
                sql = (
                    base_sql
                    + " WHERE LOWER(s.register_number) LIKE LOWER(?) ORDER BY s.created_at DESC"
                )
                return db_fetchall(conn, sql, (pattern,))
            sql = (
                base_sql
                + " WHERE LOWER(s.full_name) LIKE LOWER(?) OR LOWER(s.register_number) LIKE LOWER(?)"
                + " ORDER BY s.created_at DESC"
            )
            return db_fetchall(conn, sql, (pattern, pattern))

        sql = base_sql + " ORDER BY s.created_at DESC"
        return db_fetchall(conn, sql)
    finally:
        conn.close()


def delete_student(student_id):
    conn = get_db_connection()
    try:
        db_execute(conn, "DELETE FROM students WHERE id = ?", (student_id,))
        conn.commit()
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# Admin helpers
# ---------------------------------------------------------------------------

def get_admin_by_email(email):
    conn = get_db_connection()
    try:
        return db_fetchone(
            conn, "SELECT * FROM admins WHERE LOWER(email) = LOWER(?)", (email,)
        )
    finally:
        conn.close()


def get_admin_by_id(admin_id):
    conn = get_db_connection()
    try:
        return db_fetchone(conn, "SELECT * FROM admins WHERE id = ?", (admin_id,))
    finally:
        conn.close()


def create_admin(full_name, email, password):
    conn = get_db_connection()
    try:
        new_id = db_execute(
            conn,
            "INSERT INTO admins (full_name, email, password_hash, role) VALUES (?, ?, ?, 'admin')",
            (full_name, email.lower(), generate_password_hash(password)),
            returning_id=True,
        )
        conn.commit()
        return new_id
    finally:
        conn.close()


def count_admins():
    conn = get_db_connection()
    try:
        row = db_fetchone(conn, "SELECT COUNT(*) AS cnt FROM admins")
        return row["cnt"] if row else 0
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# Sports helpers
# ---------------------------------------------------------------------------

def get_all_sports(category=None, search=None):
    conn = get_db_connection()
    try:
        conditions = []
        params = []
        if category and category != "All":
            conditions.append("category = ?")
            params.append(category)
        if search:
            conditions.append(
                "(LOWER(name) LIKE LOWER(?) OR LOWER(description) LIKE LOWER(?))"
            )
            like_q = f"%{search.strip()}%"
            params.extend([like_q, like_q])

        sql = "SELECT * FROM sports"
        if conditions:
            sql += " WHERE " + " AND ".join(conditions)
        sql += " ORDER BY id ASC"
        return db_fetchall(conn, sql, tuple(params))
    finally:
        conn.close()


def get_featured_sports(limit=6):
    conn = get_db_connection()
    try:
        return db_fetchall(
            conn, "SELECT * FROM sports ORDER BY id ASC LIMIT ?", (limit,)
        )
    finally:
        conn.close()


def get_sport_by_id(sport_id):
    conn = get_db_connection()
    try:
        return db_fetchone(conn, "SELECT * FROM sports WHERE id = ?", (sport_id,))
    finally:
        conn.close()


def get_sport_by_name(name):
    conn = get_db_connection()
    try:
        return db_fetchone(
            conn, "SELECT * FROM sports WHERE LOWER(name) = LOWER(?)", (name,)
        )
    finally:
        conn.close()


def create_sport(name, category, description, image_path):
    conn = get_db_connection()
    try:
        new_id = db_execute(
            conn,
            "INSERT INTO sports (name, category, description, image_path) VALUES (?, ?, ?, ?)",
            (name, category, description, image_path),
            returning_id=True,
        )
        conn.commit()
        return new_id
    finally:
        conn.close()


def update_sport(sport_id, name, category, description, image_path):
    conn = get_db_connection()
    try:
        db_execute(
            conn,
            """
            UPDATE sports
            SET name = ?, category = ?, description = ?, image_path = ?
            WHERE id = ?
            """,
            (name, category, description, image_path, sport_id),
        )
        # Keep sport_name aligned on linked events
        db_execute(
            conn,
            "UPDATE events SET sport_name = ? WHERE sport_id = ?",
            (name, sport_id),
        )
        conn.commit()
    finally:
        conn.close()


def delete_sport(sport_id):
    conn = get_db_connection()
    try:
        db_execute(conn, "DELETE FROM sports WHERE id = ?", (sport_id,))
        conn.commit()
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# Sports Registrations helpers
# ---------------------------------------------------------------------------

def get_registration_by_student_and_sport(student_id, sport_id):
    conn = get_db_connection()
    try:
        return db_fetchone(
            conn,
            "SELECT * FROM sports_registrations WHERE student_id = ? AND sport_id = ?",
            (student_id, sport_id),
        )
    finally:
        conn.close()


def create_registration(
    student_id,
    sport_id,
    student_name,
    register_number,
    department,
    academic_year,
    email,
    phone,
):
    conn = get_db_connection()
    try:
        new_id = db_execute(
            conn,
            """
            INSERT INTO sports_registrations (
                student_id, sport_id, student_name, register_number,
                department, academic_year, email, phone, status
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'Pending')
            """,
            (
                student_id,
                sport_id,
                student_name,
                register_number.upper(),
                department,
                academic_year,
                email.lower(),
                phone,
            ),
            returning_id=True,
        )
        conn.commit()
        return new_id
    finally:
        conn.close()


def get_registrations_by_student(student_id):
    conn = get_db_connection()
    try:
        return db_fetchall(
            conn,
            """
            SELECT r.*, sp.name AS sport_name, sp.category AS sport_category, sp.image_path AS sport_image
            FROM sports_registrations r
            JOIN sports sp ON r.sport_id = sp.id
            WHERE r.student_id = ?
            ORDER BY r.registered_at DESC
            """,
            (student_id,),
        )
    finally:
        conn.close()


def get_all_registrations(status_filter=None, sport_filter=None):
    conn = get_db_connection()
    try:
        conditions = []
        params = []
        if status_filter and status_filter != "All":
            conditions.append("r.status = ?")
            params.append(status_filter)
        if sport_filter and str(sport_filter) != "All" and str(sport_filter).isdigit():
            conditions.append("r.sport_id = ?")
            params.append(int(sport_filter))

        sql = """
            SELECT r.*, sp.name AS sport_name, sp.category AS sport_category
            FROM sports_registrations r
            JOIN sports sp ON r.sport_id = sp.id
        """
        if conditions:
            sql += " WHERE " + " AND ".join(conditions)
        sql += " ORDER BY r.registered_at DESC"
        return db_fetchall(conn, sql, tuple(params))
    finally:
        conn.close()


def update_registration_status(registration_id, status):
    conn = get_db_connection()
    try:
        db_execute(
            conn,
            "UPDATE sports_registrations SET status = ? WHERE id = ?",
            (status, registration_id),
        )
        conn.commit()
    finally:
        conn.close()


def delete_registration(registration_id, student_id=None):
    conn = get_db_connection()
    try:
        if student_id is not None:
            db_execute(
                conn,
                "DELETE FROM sports_registrations WHERE id = ? AND student_id = ?",
                (registration_id, student_id),
            )
        else:
            db_execute(
                conn,
                "DELETE FROM sports_registrations WHERE id = ?",
                (registration_id,),
            )
        conn.commit()
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# Events helpers
# ---------------------------------------------------------------------------

def get_all_events(sport_filter=None):
    conn = get_db_connection()
    try:
        if sport_filter and sport_filter != "All":
            return db_fetchall(
                conn,
                "SELECT * FROM events WHERE LOWER(sport_name) = LOWER(?) ORDER BY event_date ASC",
                (sport_filter,),
            )
        return db_fetchall(conn, "SELECT * FROM events ORDER BY event_date ASC")
    finally:
        conn.close()


def get_upcoming_events(limit=4):
    conn = get_db_connection()
    try:
        return db_fetchall(
            conn, "SELECT * FROM events ORDER BY event_date ASC LIMIT ?", (limit,)
        )
    finally:
        conn.close()


def get_event_by_id(event_id):
    conn = get_db_connection()
    try:
        return db_fetchone(conn, "SELECT * FROM events WHERE id = ?", (event_id,))
    finally:
        conn.close()


def create_event(
    event_name, sport_id, sport_name, event_date, venue, description, registration_info
):
    conn = get_db_connection()
    try:
        new_id = db_execute(
            conn,
            """
            INSERT INTO events (
                event_name, sport_id, sport_name, event_date, venue, description, registration_info
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                event_name,
                sport_id,
                sport_name,
                event_date,
                venue,
                description,
                registration_info,
            ),
            returning_id=True,
        )
        conn.commit()
        return new_id
    finally:
        conn.close()


def update_event(
    event_id,
    event_name,
    sport_id,
    sport_name,
    event_date,
    venue,
    description,
    registration_info,
):
    conn = get_db_connection()
    try:
        db_execute(
            conn,
            """
            UPDATE events
            SET event_name = ?, sport_id = ?, sport_name = ?, event_date = ?,
                venue = ?, description = ?, registration_info = ?
            WHERE id = ?
            """,
            (
                event_name,
                sport_id,
                sport_name,
                event_date,
                venue,
                description,
                registration_info,
                event_id,
            ),
        )
        conn.commit()
    finally:
        conn.close()


def delete_event(event_id):
    conn = get_db_connection()
    try:
        db_execute(conn, "DELETE FROM events WHERE id = ?", (event_id,))
        conn.commit()
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# Contact Messages helpers
# ---------------------------------------------------------------------------

def create_contact_message(name, email, subject, message):
    conn = get_db_connection()
    try:
        new_id = db_execute(
            conn,
            "INSERT INTO contact_messages (name, email, subject, message) VALUES (?, ?, ?, ?)",
            (name, email.lower(), subject, message),
            returning_id=True,
        )
        conn.commit()
        return new_id
    finally:
        conn.close()


def get_all_contact_messages():
    conn = get_db_connection()
    try:
        return db_fetchall(
            conn, "SELECT * FROM contact_messages ORDER BY created_at DESC"
        )
    finally:
        conn.close()


def mark_contact_message_read(message_id):
    conn = get_db_connection()
    try:
        db_execute(
            conn,
            "UPDATE contact_messages SET is_read = 1 WHERE id = ?",
            (message_id,),
        )
        conn.commit()
    finally:
        conn.close()


def delete_contact_message(message_id):
    conn = get_db_connection()
    try:
        db_execute(
            conn, "DELETE FROM contact_messages WHERE id = ?", (message_id,)
        )
        conn.commit()
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# Dashboard Stats helper
# ---------------------------------------------------------------------------

def get_dashboard_stats():
    conn = get_db_connection()
    try:
        total_students = db_fetchone(
            conn, "SELECT COUNT(*) AS cnt FROM students"
        )["cnt"]
        total_sports = db_fetchone(
            conn, "SELECT COUNT(*) AS cnt FROM sports"
        )["cnt"]
        total_registrations = db_fetchone(
            conn, "SELECT COUNT(*) AS cnt FROM sports_registrations"
        )["cnt"]
        total_events = db_fetchone(
            conn, "SELECT COUNT(*) AS cnt FROM events"
        )["cnt"]
        pending_registrations = db_fetchone(
            conn,
            "SELECT COUNT(*) AS cnt FROM sports_registrations WHERE status = 'Pending'",
        )["cnt"]
        unread_messages = db_fetchone(
            conn,
            "SELECT COUNT(*) AS cnt FROM contact_messages WHERE is_read = 0",
        )["cnt"]
        return {
            "total_students": total_students,
            "total_sports": total_sports,
            "total_registrations": total_registrations,
            "total_events": total_events,
            "pending_registrations": pending_registrations,
            "unread_messages": unread_messages,
        }
    finally:
        conn.close()
