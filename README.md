# TEEN TITANS SPORTS CLUB

**Tagline:** *Unleash Your Inner Champion*

A complete, responsive, full-stack College Sports Club Management Web Application built with **HTML5, CSS3, JavaScript, Python Flask, SQLite (local development), and PostgreSQL (production deployment)**.

---

## Key Features

- **Public Portal:** Home page, About Us, Sports Directory (20 seeded sports across 5 categories, auto-updated from the database), Upcoming Events schedule, and Contact Us form saving inquiries directly to the database.
- **Student Authentication & Account Recovery:** Student Sign Up (with duplicate email and duplicate register number prevention), Member Login (with Show/Hide Password and Remember Me), and Password Reset verification.
- **Student Dashboard:** Personalized welcome screen, student profile details, available sports, registered games with live approval status (`Pending` / `Approved` / `Rejected`), pending registration withdrawal, upcoming events, profile editing, and password change.
- **Sports Registration:** Pre-filled student registration form preventing duplicate registrations for the same sport.
- **Separate Secure Admin Portal (`/admin/login` & `/admin/dashboard`):** Role-protected admin dashboard featuring real-time database metrics, student directory search (by Name or Register Number), registration status management, full Sports CRUD with secure image uploads, Events CRUD, and Contact Message inbox.
- **Security Best Practices:** Werkzeug password hashing, Flask `HttpOnly` & `SameSite` sessions, CSRF protection on all forms, parameterized SQL queries, role-based access decorators, strict input validation, and Pillow-verified image uploads.

---

## Project Structure

```text
teen-titans-sports-club/
├── app.py                  # Main Flask routes, auth decorators, validation & CSRF protection
├── models.py               # Dual SQLite/PostgreSQL schema, seeding (20 sports), and query helpers
├── config.py               # Environment config, secret key loading, upload rules, club branding
├── create_admin.py         # Secure CLI script to create an administrator account
├── requirements.txt        # Python dependencies for local and Render deployment
├── Procfile                # Gunicorn startup command for Render
├── render.yaml             # Optional Render Blueprint configuration
├── .env.example            # Template for environment variables
├── .gitignore              # Git ignore rules (keeps .env and local DB private)
├── README.md               # Documentation, local run guide, and deployment instructions
├── templates/
│   ├── base.html
│   ├── index.html
│   ├── about.html
│   ├── sports.html
│   ├── events.html
│   ├── contact.html
│   ├── login.html
│   ├── admin_login.html
│   ├── signup.html
│   ├── forgot_password.html
│   ├── reset_password.html
│   ├── logout_confirm.html
│   ├── registration.html
│   ├── student_dashboard.html
│   ├── admin_dashboard.html
│   └── error.html
└── static/
    ├── css/
    │   ├── style.css
    │   ├── dashboard.css
    │   └── responsive.css
    ├── js/
    │   ├── script.js
    │   └── validation.js
    └── images/
        ├── logo.png
        ├── hero-sports.png
        ├── about-club.png
        ├── sports/
        └── uploads/
```

---

## Running Locally on Your Computer

### 1. Prerequisites
- Python **3.10+** installed (`python --version` or `python3 --version`).

### 2. Open the Project Folder & Create a Virtual Environment
```bash
cd teen-titans-sports-club
python -m venv venv
```

Activate the virtual environment:
- **Windows (PowerShell):**
  ```powershell
  .\venv\Scripts\Activate.ps1
  ```
- **Windows (Command Prompt):**
  ```cmd
  venv\Scripts\activate.bat
  ```
- **macOS / Linux:**
  ```bash
  source venv/bin/activate
  ```

### 3. Install Dependencies
```bash
pip install -r requirements.txt
```

### 4. Initialize Database & Create an Admin Account
The SQLite database (`instance/teen_titans.db`) and the 20 default sports + sample upcoming events are created automatically on startup.

To create your secure administrator account (never hardcoded in source files), run:
```bash
python create_admin.py
```
Follow the prompts to enter your Admin Name, Admin Email, and Password (minimum 8 characters with letters and numbers).

*(Optional)* You can also copy `.env.example` to `.env` to customize sample college contact details or set `ADMIN_EMAIL` and `ADMIN_PASSWORD`.

### 5. Run the Flask Application
```bash
python app.py
```

### 6. Open in Your Browser
Visit:
- **Website Home:** `http://127.0.0.1:5000`
- **Student Login:** `http://127.0.0.1:5000/login`
- **Admin Login Portal:** `http://127.0.0.1:5000/admin/login`

---

## Online Deployment Guide (GitHub + Render + PostgreSQL)

Follow these steps to publish **TEEN TITANS SPORTS CLUB** online with a persistent PostgreSQL database:

### Step 1: Create a GitHub Account
1. Go to [https://github.com](https://github.com) and click **Sign up**.
2. Complete email verification and choose the free plan.

### Step 2: Create a New GitHub Repository
1. Log in to GitHub and click the **+** icon -> **New repository**.
2. Name it `teen-titans-sports-club`, choose **Public** or **Private**, and click **Create repository** (do not add an extra README if pushing an existing folder).

### Step 3: Upload Project Files to GitHub
Inside the `teen-titans-sports-club` folder:
```bash
git init
git add .
git commit -m "Initial commit: Teen Titans Sports Club web app"
git branch -M main
git remote add origin https://github.com/<YOUR_USERNAME>/teen-titans-sports-club.git
git push -u origin main
```
*(Verify `.env` and `instance/` are NOT uploaded — `.gitignore` automatically excludes them.)*

### Step 4: Create a PostgreSQL Database on Render
1. Sign up / log in at [https://render.com](https://render.com) (you can sign in using your GitHub account).
2. Click **New +** -> **PostgreSQL**.
3. Give it a name (e.g., `teen-titans-db`), select the **Free** plan, and click **Create Database**.
4. Once active, copy the **Internal Database URL** (used by your Render web service in the same account/region).

### Step 5: Connect GitHub Repository to Render Web Service
1. In Render, click **New +** -> **Web Service**.
2. Connect your GitHub account and select the `teen-titans-sports-club` repository.
3. Configure the service settings:
   - **Runtime:** Python 3
   - **Build Command:** `pip install -r requirements.txt`
   - **Start Command:** `gunicorn app:app`
   - **Plan:** Free

### Step 6: Configure Environment Variables in Render
Under **Environment** -> **Add Environment Variable**, add:
- `SECRET_KEY` = *(click **Generate** or paste a long random 32+ character string)*
- `DATABASE_URL` = *(paste the PostgreSQL **Internal Database URL** from Step 4)*
- `FLASK_ENV` = `production`
- `ADMIN_NAME` = `Club Administrator`
- `ADMIN_EMAIL` = *your admin email (e.g., `admin@yourcollege.edu`)*
- `ADMIN_PASSWORD` = *a strong password (min 8 chars, letters + numbers)*

*(Optional)* Also set `CLUB_CONTACT_EMAIL`, `CLUB_CONTACT_PHONE`, and `CLUB_CONTACT_ADDRESS` to replace the sample college contact details.

### Step 7: Deploy & Get Your Public URL
1. Click **Create Web Service** (or **Manual Deploy** -> **Deploy latest commit**).
2. Render builds your app, connects to PostgreSQL, automatically runs table creation (`init_db()`), seeds the 20 sports and sample events, and creates your admin user from the environment variables.
3. Once status shows **Live**, click your Render URL at the top of the dashboard (e.g., `https://teen-titans-sports-club.onrender.com`).

### Step 8: Test the Published Website
1. Open the public URL on both **desktop and mobile**.
2. Sign up as a new student, log in, and register for a sport.
3. Log in at `/admin/login` using your `ADMIN_EMAIL` and `ADMIN_PASSWORD`.
4. Verify approving registrations, adding/editing a sport, adding an event, and viewing contact messages.
5. Refresh/restart the service or re-visit later to confirm data persists in PostgreSQL.
