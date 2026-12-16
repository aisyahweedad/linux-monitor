import time

from contextlib import closing
from database import get_connection


# ==========================================
# SECURITY CONFIGURATION
# ==========================================

MAX_LOGIN_ATTEMPTS = 5

LOCKOUT_DURATION = 15 * 60

SESSION_TIMEOUT = 30 * 60

MIN_PASSWORD_LENGTH = 12

ATTEMPT_WINDOW = 15 * 60


# ==========================================
# INITIALIZE SECURITY DATABASE
# ==========================================

def init_security():

    with closing(get_connection()) as conn, conn:

        conn.execute("""
            CREATE TABLE IF NOT EXISTS login_attempts (
                username TEXT PRIMARY KEY,
                failed_attempts INTEGER DEFAULT 0,
                locked_until INTEGER DEFAULT 0,
                last_attempt INTEGER DEFAULT 0
            )
        """)

    print("Security database initialized successfully!")


# ==========================================
# CHECK ACCOUNT LOCKOUT
# ==========================================

def is_account_locked(username):

    username = username.strip()

    current_time = int(time.time())

    with closing(get_connection()) as conn:

        row = conn.execute("""
            SELECT locked_until
            FROM login_attempts
            WHERE username = ?
        """, (username,)).fetchone()

        if row is None:

            return False

        return row["locked_until"] > current_time


# ==========================================
# RECORD FAILED LOGIN ATTEMPT
# ==========================================

def record_failed_attempt(username):

    username = username.strip()

    current_time = int(time.time())

    with closing(get_connection()) as conn, conn:

        conn.execute("BEGIN IMMEDIATE")

        row = conn.execute("""
            SELECT *
            FROM login_attempts
            WHERE username = ?
        """, (username,)).fetchone()

        if row and row["locked_until"] > current_time:

            return True

        if (
            row is None
            or row["locked_until"] > 0
            or current_time - row["last_attempt"] >= ATTEMPT_WINDOW
        ):

            attempts = 1

        else:

            attempts = row["failed_attempts"] + 1

        locked_until = 0

        if attempts >= MAX_LOGIN_ATTEMPTS:

            locked_until = current_time + LOCKOUT_DURATION

        conn.execute("""
            INSERT INTO login_attempts (
                username,
                failed_attempts,
                locked_until,
                last_attempt
            )
            VALUES (?, ?, ?, ?)

            ON CONFLICT(username) DO UPDATE SET
                failed_attempts = excluded.failed_attempts,
                locked_until = excluded.locked_until,
                last_attempt = excluded.last_attempt

        """, (
            username,
            attempts,
            locked_until,
            current_time
        ))

    return locked_until > current_time


# ==========================================
# RESET FAILED LOGIN ATTEMPTS
# ==========================================

def reset_login_attempts(username):

    with closing(get_connection()) as conn, conn:

        conn.execute("""
            DELETE FROM login_attempts
            WHERE username = ?
        """, (username.strip(),))


# ==========================================
# PASSWORD VALIDATION
# ==========================================

def validate_password(password):

    if len(password) < MIN_PASSWORD_LENGTH:

        return False, (
            "Password must contain at least "
            "12 characters."
        )

    if len(password) > 128:

        return False, (
            "Password cannot exceed 128 characters."
        )

    if not any(char.isupper() for char in password):

        return False, (
            "Password must contain an uppercase letter."
        )

    if not any(char.islower() for char in password):

        return False, (
            "Password must contain a lowercase letter."
        )

    if not any(char.isdigit() for char in password):

        return False, (
            "Password must contain a number."
        )

    if not any(
        not char.isalnum() and not char.isspace()
        for char in password
    ):

        return False, (
            "Password must contain a special character."
        )

    return True, "Password meets security requirements."


# ==========================================
# MAIN PROGRAM
# ==========================================

if __name__ == "__main__":

    init_security()

    print("=" * 50)
    print("SECURITY CONFIGURATION")
    print("=" * 50)

    print("Maximum failed attempts:", MAX_LOGIN_ATTEMPTS)

    print(
        "Lockout duration:",
        LOCKOUT_DURATION // 60,
        "minutes"
    )

    print(
        "Session timeout:",
        SESSION_TIMEOUT // 60,
        "minutes"
    )

    print(
        "Minimum password length:",
        MIN_PASSWORD_LENGTH
    )

    print("\nSecurity module initialized successfully!")