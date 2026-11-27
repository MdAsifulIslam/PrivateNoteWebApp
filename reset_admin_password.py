import hashlib
import os
import secrets
import sqlite3
import sys
from contextlib import closing
from getpass import getpass
from pathlib import Path


PASSWORD_HASH_ITERATIONS = 600_000
USER_DATABASE = (
    Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local"))
    / "AsifNotes"
    / "accounts.sqlite3"
)


def reset_admin_password(database_path, password):
    if len(password) < 8:
        raise ValueError("Password must be at least 8 characters.")

    salt = secrets.token_bytes(16)
    password_hash = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        salt,
        PASSWORD_HASH_ITERATIONS,
    )

    with closing(sqlite3.connect(database_path)) as connection:
        with connection:
            account = connection.execute(
                "SELECT user_id FROM users WHERE username = ? COLLATE NOCASE",
                ("admin",),
            ).fetchone()
            if account is None:
                raise LookupError("The admin account was not found.")

            connection.execute(
                """
                UPDATE users
                SET password_salt = ?, password_hash = ?,
                    must_change_password = 0
                WHERE user_id = ?
                """,
                (salt, password_hash, account[0]),
            )


def main():
    if not USER_DATABASE.exists():
        print("The Asif Notes account database was not found.")
        return 1

    password = getpass("New admin password (at least 8 characters): ")
    confirmation = getpass("Confirm new admin password: ")
    if password != confirmation:
        print("Passwords do not match.")
        return 1

    try:
        reset_admin_password(USER_DATABASE, password)
    except (LookupError, ValueError, sqlite3.Error) as error:
        print(f"Could not reset the admin password: {error}")
        return 1

    print("Admin password updated. Sign in with username 'admin'.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
