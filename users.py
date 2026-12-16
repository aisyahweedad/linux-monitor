import os

from contextlib import closing
from dotenv import load_dotenv
from werkzeug.security import (
    generate_password_hash,
    check_password_hash
)

from database import get_connection
from security import validate_password

load_dotenv()


# ==========================================
# INITIALIZE USER DATABASE
# ==========================================

def init_users():

    with closing(get_connection()) as conn, conn:

        conn.execute("""
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT NOT NULL UNIQUE,
                password_hash TEXT NOT NULL,
                role TEXT NOT NULL DEFAULT 'Viewer'
                    CHECK(role IN ('Admin', 'Viewer')),
                email TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)

        columns = [
            row["name"]
            for row in conn.execute("PRAGMA table_info(users)").fetchall()
        ]
        if "email" not in columns:
            conn.execute("ALTER TABLE users ADD COLUMN email TEXT")

        conn.execute("""
            CREATE TABLE IF NOT EXISTS login_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT NOT NULL,
                action TEXT NOT NULL,
                timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)

    print("User database initialized successfully!")


# ==========================================
# MIGRATE EXISTING ADMIN ACCOUNT
# ==========================================

def migrate_admin():

    username = os.environ["ADMIN_USERNAME"]
    password_hash = os.environ["ADMIN_PASSWORD_HASH"]
    admin_email = os.environ.get("ADMIN_EMAIL", "").strip().lower()

    with closing(get_connection()) as conn, conn:

        conn.execute("BEGIN IMMEDIATE")

        existing_admin = conn.execute("""
            SELECT id
            FROM users
            WHERE role = 'Admin'
            LIMIT 1
        """).fetchone()

        if existing_admin is None:

            conn.execute("""
                INSERT INTO users (
                    username,
                    password_hash,
                    role,
                    email
                )
                VALUES (?, ?, 'Admin', ?)
            """, (username, password_hash, admin_email or None))

            print("Administrator account migrated successfully!")

        else:

            if admin_email:
                conn.execute("""
                    UPDATE users
                    SET email = ?
                    WHERE id = ? AND (email IS NULL OR email = '')
                """, (admin_email, existing_admin["id"]))

            print("Administrator account already exists.")


# ==========================================
# CREATE NEW USER
# ==========================================

def create_user(username, password, role="Viewer", email=""):

    username = username.strip()
    email = (email or "").strip().lower()

    if not username or len(username) > 64:
        return False, "Invalid username."

    valid, message = validate_password(password)

    if not valid:
       return False, message

    if role not in ("Admin", "Viewer"):
        return False, "Invalid user role."

    if email and ("@" not in email or len(email) > 254):
        return False, "Invalid email address."

    password_hash = generate_password_hash(password)

    with closing(get_connection()) as conn, conn:

        conn.execute("BEGIN IMMEDIATE")

        existing = conn.execute("""
            SELECT id
            FROM users
            WHERE username = ?
        """, (username,)).fetchone()

        if existing:
            return False, "Username already exists."

        conn.execute("""
            INSERT INTO users (
                username,
                password_hash,
                role,
                email
            )
            VALUES (?, ?, ?, ?)
        """, (username, password_hash, role, email or None))

    return True, "User created successfully."


# ==========================================
# GET USER BY USERNAME
# ==========================================

def get_user_by_username(username):

    with closing(get_connection()) as conn:

        row = conn.execute("""
            SELECT *
            FROM users
            WHERE username = ?
        """, (username,)).fetchone()

        return dict(row) if row else None


# ==========================================
# GET USER BY ID
# ==========================================

def get_user_by_id(user_id):

    with closing(get_connection()) as conn:

        row = conn.execute("""
            SELECT *
            FROM users
            WHERE id = ?
        """, (user_id,)).fetchone()

        return dict(row) if row else None


# ==========================================
# AUTHENTICATE USER
# ==========================================

def authenticate_user(username, password):

    user = get_user_by_username(username)

    if user and check_password_hash(
        user["password_hash"],
        password
    ):

        return user

    return None


# ==========================================
# GET ALL USERS
# ==========================================

def get_all_users():

    with closing(get_connection()) as conn:

        rows = conn.execute("""
            SELECT
                id,
                username,
                role,
                email,
                created_at
            FROM users
            ORDER BY id
        """).fetchall()

        return [dict(row) for row in rows]


# ==========================================
# UPDATE USER ROLE
# ==========================================

def update_user_role(user_id, new_role):

    if new_role not in ("Admin", "Viewer"):
        return False, "Invalid role."

    with closing(get_connection()) as conn, conn:

        conn.execute("BEGIN IMMEDIATE")

        user = conn.execute("""
            SELECT *
            FROM users
            WHERE id = ?
        """, (user_id,)).fetchone()

        if user is None:
            return False, "User not found."

        if user["role"] == "Admin" and new_role == "Viewer":

            count = conn.execute("""
                SELECT COUNT(*)
                FROM users
                WHERE role = 'Admin'
            """).fetchone()[0]

            if count <= 1:
                return False, "Cannot demote the last administrator."

        conn.execute("""
            UPDATE users
            SET role = ?
            WHERE id = ?
        """, (new_role, user_id))

    return True, "User role updated successfully."


# ==========================================
# DELETE USER
# ==========================================

def delete_user(user_id):

    with closing(get_connection()) as conn, conn:

        conn.execute("BEGIN IMMEDIATE")

        user = conn.execute("""
            SELECT *
            FROM users
            WHERE id = ?
        """, (user_id,)).fetchone()

        if user is None:
            return False, "User not found."

        if user["role"] == "Admin":

            count = conn.execute("""
                SELECT COUNT(*)
                FROM users
                WHERE role = 'Admin'
            """).fetchone()[0]

            if count <= 1:
                return False, "Cannot delete the last administrator."

        conn.execute("""
            DELETE FROM users
            WHERE id = ?
        """, (user_id,))

    return True, "User deleted successfully."


# ==========================================
# RECORD LOGIN ACTIVITY
# ==========================================

def record_login_activity(username, action):

    with closing(get_connection()) as conn, conn:

        conn.execute("""
            INSERT INTO login_logs (
                username,
                action
            )
            VALUES (?, ?)
        """, (username[:64], action))


# ==========================================
# GET LOGIN ACTIVITY
# ==========================================

def get_login_logs(limit=100):

    with closing(get_connection()) as conn:

        rows = conn.execute("""
            SELECT *
            FROM login_logs
            ORDER BY id DESC
            LIMIT ?
        """, (limit,)).fetchall()

        return [dict(row) for row in rows]

# ==========================================
# CHANGE USER PASSWORD
# ==========================================

def change_user_password(
    user_id,
    current_password,
    new_password
):

    if len(current_password) > 128:
        return False, "Invalid current password."

    valid, message = validate_password(new_password)

    if not valid:
        return False, message

    with closing(get_connection()) as conn, conn:

        conn.execute("BEGIN IMMEDIATE")

        user = conn.execute("""
            SELECT *
            FROM users
            WHERE id = ?
        """, (user_id,)).fetchone()

        if user is None:

            return False, "User account not found."

        # Verify current password
        if not check_password_hash(
            user["password_hash"],
            current_password
        ):

            return False, "Current password is incorrect."

        # Prevent reuse of current password
        if check_password_hash(
            user["password_hash"],
            new_password
        ):

            return False, (
                "New password must be different "
                "from your current password."
            )

        # Generate secure password hash
        new_password_hash = generate_password_hash(
            new_password
        )

        # Update password in database
        conn.execute("""
            UPDATE users
            SET password_hash = ?
            WHERE id = ?
        """, (
            new_password_hash,
            user_id
        ))

        # Record password change activity
        conn.execute("""
            INSERT INTO login_logs (
                username,
                action
            )
            VALUES (?, ?)
        """, (
            user["username"],
            "Password Changed"
        ))

    return True, "Password changed successfully."

# ==========================================
# MAIN PROGRAM
# ==========================================

if __name__ == "__main__":

    init_users()
    migrate_admin()

    print("\nREGISTERED USERS")
    print("=" * 50)

    for user in get_all_users():

        print(f"ID       : {user['id']}")
        print(f"Username : {user['username']}")
        print(f"Role     : {user['role']}")
        print(f"Created  : {user['created_at']}")
        print("-" * 50)