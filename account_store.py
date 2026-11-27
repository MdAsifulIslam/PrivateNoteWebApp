import hashlib
import hmac
import os
import re
import secrets
import shutil
import sqlite3
import time
import uuid
from contextlib import closing
from pathlib import Path


configured_data_folder = os.environ.get("ASIF_NOTES_DATA_DIR")
if configured_data_folder:
    APP_DATA_FOLDER = Path(configured_data_folder).expanduser()
else:
    APP_DATA_FOLDER = (
        Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local"))
        / "AsifNotes"
    )
USERS_FOLDER = APP_DATA_FOLDER / "users"
USER_DATABASE = APP_DATA_FOLDER / "accounts.sqlite3"
PASSWORD_HASH_ITERATIONS = 600_000
LOGIN_ATTEMPT_LIMIT = 10
LOGIN_ATTEMPT_WINDOW_SECONDS = 15 * 60


def initialize_user_store(database_path=USER_DATABASE, initial_admin_password="admin"):
    database_path = Path(database_path)
    database_path.parent.mkdir(parents=True, exist_ok=True)
    if database_path == USER_DATABASE:
        USERS_FOLDER.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(database_path)) as connection:
        with connection:
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS users (
                    username TEXT NOT NULL COLLATE NOCASE UNIQUE,
                    user_id TEXT NOT NULL UNIQUE,
                    password_salt BLOB NOT NULL,
                    password_hash BLOB NOT NULL,
                    role TEXT NOT NULL DEFAULT 'user',
                    must_change_password INTEGER NOT NULL DEFAULT 0
                )
                """
            )
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS login_attempts (
                    client_address TEXT PRIMARY KEY,
                    attempts INTEGER NOT NULL,
                    window_started_at INTEGER NOT NULL,
                    blocked_until INTEGER NOT NULL DEFAULT 0
                )
                """
            )
            connection.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_login_attempts_window
                ON login_attempts(window_started_at)
                """
            )
            columns = {
                row[1] for row in connection.execute("PRAGMA table_info(users)")
            }
            if "role" not in columns:
                connection.execute(
                    "ALTER TABLE users ADD COLUMN role TEXT NOT NULL DEFAULT 'user'"
                )
            if "must_change_password" not in columns:
                connection.execute(
                    """
                    ALTER TABLE users
                    ADD COLUMN must_change_password INTEGER NOT NULL DEFAULT 0
                    """
                )

            admin = connection.execute(
                "SELECT role FROM users WHERE username = ?",
                ("admin",),
            ).fetchone()
            if admin is None:
                if initial_admin_password is None:
                    raise RuntimeError(
                        "Set ASIF_NOTES_INITIAL_ADMIN_PASSWORD before first production startup."
                    )
                salt = secrets.token_bytes(16)
                password_hash = hashlib.pbkdf2_hmac(
                    "sha256",
                    initial_admin_password.encode("utf-8"),
                    salt,
                    PASSWORD_HASH_ITERATIONS,
                )
                connection.execute(
                    """
                    INSERT INTO users (
                        username, user_id, password_salt, password_hash,
                        role, must_change_password
                    )
                    VALUES (?, ?, ?, ?, 'admin', 1)
                    """,
                    ("admin", str(uuid.uuid4()), salt, password_hash),
                )
            elif admin[0] != "admin":
                connection.execute(
                    """
                    UPDATE users
                    SET role = 'admin', must_change_password = 1
                    WHERE username = ?
                    """,
                    ("admin",),
                )


def validate_username(username):
    if not re.fullmatch(r"[A-Za-z0-9_.-]{3,32}", username):
        raise ValueError(
            "Username must be 3-32 characters using letters, numbers, '.', '_' or '-'."
        )
    return username


def create_account(
    username,
    password,
    must_change_password=False,
    database_path=USER_DATABASE,
):
    username = validate_username(username.strip())
    if len(password) < 8:
        raise ValueError("Password must be at least 8 characters.")

    salt = secrets.token_bytes(16)
    password_hash = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        salt,
        PASSWORD_HASH_ITERATIONS,
    )
    user_id = str(uuid.uuid4())

    try:
        with closing(sqlite3.connect(database_path)) as connection:
            with connection:
                connection.execute(
                    """
                    INSERT INTO users (
                        username, user_id, password_salt, password_hash,
                        role, must_change_password
                    )
                    VALUES (?, ?, ?, ?, 'user', ?)
                    """,
                    (
                        username,
                        user_id,
                        salt,
                        password_hash,
                        int(must_change_password),
                    ),
                )
    except sqlite3.IntegrityError as error:
        raise ValueError("That username is already registered.") from error


def list_managed_users(database_path=USER_DATABASE):
    with closing(sqlite3.connect(database_path)) as connection:
        return connection.execute(
            "SELECT username, user_id FROM users WHERE role = 'user' ORDER BY username"
        ).fetchall()


def update_managed_user(
    user_id,
    username,
    temporary_password="",
    database_path=USER_DATABASE,
):
    username = validate_username(username.strip())
    if temporary_password and len(temporary_password) < 8:
        raise ValueError("Temporary password must be at least 8 characters.")

    try:
        with closing(sqlite3.connect(database_path)) as connection:
            with connection:
                if temporary_password:
                    salt = secrets.token_bytes(16)
                    password_hash = hashlib.pbkdf2_hmac(
                        "sha256",
                        temporary_password.encode("utf-8"),
                        salt,
                        PASSWORD_HASH_ITERATIONS,
                    )
                    result = connection.execute(
                        """
                        UPDATE users
                        SET username = ?, password_salt = ?, password_hash = ?,
                            must_change_password = 1
                        WHERE user_id = ? AND role = 'user'
                        """,
                        (username, salt, password_hash, user_id),
                    )
                else:
                    result = connection.execute(
                        """
                        UPDATE users
                        SET username = ?
                        WHERE user_id = ? AND role = 'user'
                        """,
                        (username, user_id),
                    )
    except sqlite3.IntegrityError as error:
        raise ValueError("That username is already registered.") from error
    return result.rowcount == 1


def delete_managed_user(
    user_id,
    database_path=USER_DATABASE,
    users_folder=USERS_FOLDER,
):
    with closing(sqlite3.connect(database_path)) as connection:
        with connection:
            account = connection.execute(
                "SELECT role FROM users WHERE user_id = ?",
                (user_id,),
            ).fetchone()
            if account is None or account[0] != "user":
                return False
            connection.execute(
                "DELETE FROM users WHERE user_id = ? AND role = 'user'",
                (user_id,),
            )

    user_folder = Path(users_folder) / user_id
    try:
        if user_folder.exists():
            shutil.rmtree(user_folder)
    except OSError as error:
        raise OSError(
            f"Account was deleted, but its files could not be removed: {error}"
        ) from error
    return True


def authenticate_user(username, password, database_path=USER_DATABASE):
    with closing(sqlite3.connect(database_path)) as connection:
        account = connection.execute(
            """
            SELECT username, user_id, password_salt, password_hash,
                   role, must_change_password
            FROM users
            WHERE username = ?
            """,
            (username.strip(),),
        ).fetchone()

    if account is None:
        return None

    stored_username, user_id, salt, expected_hash, role, must_change_password = account
    actual_hash = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        salt,
        PASSWORD_HASH_ITERATIONS,
    )
    if not hmac.compare_digest(actual_hash, expected_hash):
        return None
    return stored_username, user_id, role, bool(must_change_password)


def allow_login_attempt(client_address, database_path=USER_DATABASE):
    client_address = client_address or "unknown"
    now = int(time.time())
    with closing(sqlite3.connect(database_path, timeout=5)) as connection:
        with connection:
            connection.execute("BEGIN IMMEDIATE")
            connection.execute(
                """
                DELETE FROM login_attempts
                WHERE window_started_at < ? AND blocked_until <= ?
                """,
                (now - LOGIN_ATTEMPT_WINDOW_SECONDS, now),
            )
            attempt = connection.execute(
                """
                SELECT attempts, window_started_at, blocked_until
                FROM login_attempts
                WHERE client_address = ?
                """,
                (client_address,),
            ).fetchone()
            if attempt is None:
                connection.execute(
                    """
                    INSERT INTO login_attempts (
                        client_address, attempts, window_started_at
                    )
                    VALUES (?, 1, ?)
                    """,
                    (client_address, now),
                )
                return True

            attempts, window_started_at, blocked_until = attempt
            if blocked_until > now:
                return False
            if now - window_started_at >= LOGIN_ATTEMPT_WINDOW_SECONDS:
                connection.execute(
                    """
                    UPDATE login_attempts
                    SET attempts = 1, window_started_at = ?, blocked_until = 0
                    WHERE client_address = ?
                    """,
                    (now, client_address),
                )
                return True
            if attempts >= LOGIN_ATTEMPT_LIMIT:
                connection.execute(
                    """
                    UPDATE login_attempts
                    SET blocked_until = ?
                    WHERE client_address = ?
                    """,
                    (window_started_at + LOGIN_ATTEMPT_WINDOW_SECONDS, client_address),
                )
                return False

            connection.execute(
                """
                UPDATE login_attempts
                SET attempts = attempts + 1
                WHERE client_address = ?
                """,
                (client_address,),
            )
            return True


def clear_login_attempts(client_address, database_path=USER_DATABASE):
    client_address = client_address or "unknown"
    with closing(sqlite3.connect(database_path, timeout=5)) as connection:
        with connection:
            connection.execute(
                "DELETE FROM login_attempts WHERE client_address = ?",
                (client_address,),
            )


def get_account_by_id(user_id, database_path=USER_DATABASE):
    with closing(sqlite3.connect(database_path)) as connection:
        account = connection.execute(
            """
            SELECT username, user_id, role, must_change_password
            FROM users
            WHERE user_id = ?
            """,
            (user_id,),
        ).fetchone()
    if account is None:
        return None
    username, account_id, role, must_change_password = account
    return username, account_id, role, bool(must_change_password)


def change_password(
    user_id,
    current_password,
    new_password,
    database_path=USER_DATABASE,
):
    if len(new_password) < 8:
        raise ValueError("New password must be at least 8 characters.")

    with closing(sqlite3.connect(database_path)) as connection:
        account = connection.execute(
            "SELECT password_salt, password_hash FROM users WHERE user_id = ?",
            (user_id,),
        ).fetchone()
        if account is None:
            return False

        current_salt, expected_hash = account
        current_hash = hashlib.pbkdf2_hmac(
            "sha256",
            current_password.encode("utf-8"),
            current_salt,
            PASSWORD_HASH_ITERATIONS,
        )
        if not hmac.compare_digest(current_hash, expected_hash):
            return False

        new_salt = secrets.token_bytes(16)
        new_hash = hashlib.pbkdf2_hmac(
            "sha256",
            new_password.encode("utf-8"),
            new_salt,
            PASSWORD_HASH_ITERATIONS,
        )
        with connection:
            connection.execute(
                """
                UPDATE users
                SET password_salt = ?, password_hash = ?, must_change_password = 0
                WHERE user_id = ?
                """,
                (new_salt, new_hash, user_id),
            )
    return True
