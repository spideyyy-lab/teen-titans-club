"""Interactive CLI script to create an administrator account securely.

Usage:
    python create_admin.py
    # Or non-interactively via ADMIN_EMAIL / ADMIN_PASSWORD / ADMIN_NAME env vars.
"""

from getpass import getpass
import os
import re
import sys

import models


EMAIL_REGEX = re.compile(r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$")


def main():
    models.init_db()

    full_name = os.environ.get("ADMIN_NAME", "").strip()
    email = os.environ.get("ADMIN_EMAIL", "").strip().lower()
    password = os.environ.get("ADMIN_PASSWORD", "").strip()

    if not email or not password:
        print("=== TEEN TITANS SPORTS CLUB - Admin Account Setup ===")
        full_name = input("Admin Full Name [Club Administrator]: ").strip() or "Club Administrator"
        email = input("Admin Email Address: ").strip().lower()
        if not EMAIL_REGEX.match(email):
            print("Error: Please enter a valid email address.")
            sys.exit(1)

        password = getpass("Admin Password (min 8 chars, letters + numbers): ")
        confirm = getpass("Confirm Admin Password: ")
        if password != confirm:
            print("Error: Passwords do not match.")
            sys.exit(1)
    else:
        if not full_name:
            full_name = "Club Administrator"

    if len(password) < 8 or not any(c.isalpha() for c in password) or not any(c.isdigit() for c in password):
        print("Error: Password must be at least 8 characters with letters and numbers.")
        sys.exit(1)

    if models.get_admin_by_email(email) or models.get_student_by_email(email):
        print(f"Error: An account with email '{email}' already exists.")
        sys.exit(1)

    admin_id = models.create_admin(full_name, email, password)
    print(f"Admin account created successfully (ID: {admin_id}, Email: {email}).")


if __name__ == "__main__":
    main()
