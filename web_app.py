import os
import re
import secrets
import sqlite3
from functools import wraps
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace

from flask import (
    Flask,
    abort,
    flash,
    g,
    redirect,
    render_template,
    request,
    send_file,
    session,
    url_for,
)
from PIL import Image, ImageOps, UnidentifiedImageError

from account_store import (
    USER_DATABASE,
    USERS_FOLDER,
    allow_login_attempt,
    authenticate_user,
    change_password,
    clear_login_attempts,
    create_account,
    delete_managed_user,
    get_account_by_id,
    initialize_user_store,
    list_managed_users,
    update_managed_user,
)


def create_app(test_config=None):
    app = Flask(__name__)
    production = os.environ.get("ASIF_NOTES_ENV", "").casefold() == "production"
    secret_key = os.environ.get("ASIF_NOTES_SECRET")
    if production and not secret_key:
        raise RuntimeError("Set ASIF_NOTES_SECRET in the production environment.")
    if not secret_key:
        secret_key = secrets.token_hex(32)

    app.config.from_mapping(
        SECRET_KEY=secret_key,
        DATABASE=USER_DATABASE,
        USERS_FOLDER=USERS_FOLDER,
        MAX_CONTENT_LENGTH=4 * 1024 * 1024,
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_SECURE=production,
    )
    if test_config:
        app.config.update(test_config)

    initial_admin_password = (
        os.environ.get("ASIF_NOTES_INITIAL_ADMIN_PASSWORD")
        if production
        else "admin"
    )
    if production and initial_admin_password and len(initial_admin_password) < 8:
        raise RuntimeError(
            "ASIF_NOTES_INITIAL_ADMIN_PASSWORD must be at least 8 characters."
        )
    initialize_user_store(app.config["DATABASE"], initial_admin_password)

    def csrf_token():
        token = session.get("_csrf_token")
        if token is None:
            token = secrets.token_urlsafe(32)
            session["_csrf_token"] = token
        return token

    app.jinja_env.globals["csrf_token"] = csrf_token

    @app.before_request
    def load_current_account():
        g.user = None
        user_id = session.get("user_id")
        if user_id:
            account = get_account_by_id(user_id, app.config["DATABASE"])
            if account is None:
                session.clear()
            else:
                username, account_id, role, must_change_password = account
                g.user = SimpleNamespace(
                    username=username,
                    user_id=account_id,
                    role=role,
                    must_change_password=must_change_password,
                )
                if (
                    must_change_password
                    and request.endpoint
                    not in ("change_required", "logout", "service_worker", "static")
                ):
                    return redirect(url_for("change_required"))

        if request.method in ("POST", "PUT", "PATCH", "DELETE"):
            expected = session.get("_csrf_token", "")
            supplied = request.form.get("_csrf_token", "")
            if not expected or not secrets.compare_digest(expected, supplied):
                abort(400, description="Invalid or missing form token.")

    @app.after_request
    def prevent_private_page_caching(response):
        if request.endpoint != "static":
            response.headers["Cache-Control"] = "no-store"
            response.headers["Pragma"] = "no-cache"
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
        response.headers.setdefault("Referrer-Policy", "same-origin")
        return response

    def login_required(view):
        @wraps(view)
        def wrapped(*args, **kwargs):
            if g.user is None:
                return redirect(url_for("login"))
            return view(*args, **kwargs)

        return wrapped

    def admin_required(view):
        @wraps(view)
        def wrapped(*args, **kwargs):
            if g.user is None:
                return redirect(url_for("login"))
            if g.user.role != "admin":
                abort(403)
            return view(*args, **kwargs)

        return wrapped

    def user_folder():
        return Path(app.config["USERS_FOLDER"]) / g.user.user_id

    def notes_folder():
        folder = user_folder() / "documents"
        folder.mkdir(parents=True, exist_ok=True)
        return folder

    def safe_document_title(value):
        title = re.sub(r'[\x00-\x1f<>:"/\\|?*]', "-", value.strip())
        title = re.sub(r"\s+", " ", title).strip(" .")
        title = title[:100] or "Untitled"
        reserved_names = {
            "CON",
            "PRN",
            "AUX",
            "NUL",
            *(f"COM{number}" for number in range(1, 10)),
            *(f"LPT{number}" for number in range(1, 10)),
        }
        if title.split(".", 1)[0].upper() in reserved_names:
            title = f"_{title}"
        return title

    def note_paths():
        return sorted(notes_folder().glob("*.md"), key=lambda path: path.stem.lower())

    def profile_picture_path():
        folder = user_folder()
        for extension in (".png", ".jpg", ".jpeg", ".gif"):
            path = folder / f"profile_picture{extension}"
            if path.is_file():
                return path
        return None

    @app.get("/sw.js")
    def service_worker():
        response = send_file(
            Path(app.static_folder) / "sw.js",
            mimetype="application/javascript",
        )
        response.headers["Service-Worker-Allowed"] = "/"
        return response

    @app.route("/")
    @login_required
    def workspace():
        paths = note_paths()
        selected_title = request.args.get("note", "")
        selected_path = next(
            (path for path in paths if path.stem == selected_title),
            None,
        )
        content = ""
        if selected_path is not None:
            try:
                content = selected_path.read_text(encoding="utf-8")
            except OSError:
                app.logger.exception("Unable to read a user's note.")
                flash("Could not open that document.", "error")
                selected_path = None
        return render_template(
            "workspace.html",
            notes=paths,
            selected_path=selected_path,
            content=content,
        )

    @app.route("/login", methods=("GET", "POST"))
    def login():
        if g.user is not None:
            return redirect(url_for("workspace"))
        if request.method == "POST":
            client_address = request.remote_addr
            try:
                if not allow_login_attempt(client_address, app.config["DATABASE"]):
                    flash("Too many sign-in attempts. Try again later.", "error")
                    return render_template("login.html"), 429
            except sqlite3.Error:
                app.logger.exception("Unable to check sign-in attempt limits.")
                flash("Could not sign in. Please try again.", "error")
                return render_template("login.html"), 503

            username = request.form.get("username", "").strip()
            password = request.form.get("password", "")
            try:
                account = authenticate_user(
                    username,
                    password,
                    app.config["DATABASE"],
                )
            except sqlite3.Error:
                app.logger.exception("Unable to access the account database.")
                flash("Could not access accounts. Please try again.", "error")
            else:
                if account is None:
                    flash("Invalid username or password.", "error")
                else:
                    try:
                        clear_login_attempts(
                            client_address,
                            app.config["DATABASE"],
                        )
                    except sqlite3.Error:
                        app.logger.exception("Unable to clear sign-in attempt limits.")
                        flash("Could not sign in. Please try again.", "error")
                        return render_template("login.html"), 503
                    stored_username, user_id, _, must_change_password = account
                    session.clear()
                    session["user_id"] = user_id
                    session["username"] = stored_username
                    csrf_token()
                    if must_change_password:
                        return redirect(url_for("change_required"))
                    return redirect(url_for("workspace"))
        return render_template("login.html")

    @app.route("/register", methods=("GET", "POST"))
    def register():
        if g.user is not None:
            return redirect(url_for("workspace"))
        if request.method == "POST":
            username = request.form.get("username", "").strip()
            password = request.form.get("password", "")
            confirmation = request.form.get("confirm_password", "")
            if password != confirmation:
                flash("The passwords do not match.", "error")
            else:
                try:
                    create_account(username, password, database_path=app.config["DATABASE"])
                except ValueError as error:
                    flash(str(error), "error")
                except sqlite3.Error:
                    app.logger.exception("Unable to create a user account.")
                    flash("Could not create the account. Please try again.", "error")
                else:
                    flash("Account created. You can now sign in.", "success")
                    return redirect(url_for("login"))
        return render_template("register.html")

    @app.route("/password/change-required", methods=("GET", "POST"))
    @login_required
    def change_required():
        if not g.user.must_change_password:
            return redirect(url_for("workspace"))
        if request.method == "POST":
            new_password = request.form.get("new_password", "")
            confirmation = request.form.get("confirm_password", "")
            if new_password != confirmation:
                flash("The new passwords do not match.", "error")
            else:
                try:
                    changed = change_password(
                        g.user.user_id,
                        request.form.get("current_password", ""),
                        new_password,
                        app.config["DATABASE"],
                    )
                except ValueError as error:
                    flash(str(error), "error")
                except sqlite3.Error:
                    app.logger.exception("Unable to change a user's password.")
                    flash("Could not update the password. Please try again.", "error")
                else:
                    if changed:
                        flash("Password updated. Welcome to Asif Notes!", "success")
                        return redirect(url_for("workspace"))
                    flash("Could not verify the current password.", "error")
        return render_template("change_password.html", forced=True)

    @app.post("/logout")
    def logout():
        session.clear()
        flash("You have been signed out.", "success")
        return redirect(url_for("login"))

    @app.route("/notes/save", methods=("POST",))
    @login_required
    def save_note():
        title = safe_document_title(request.form.get("title", ""))
        current_title = request.form.get("current_title", "").strip()
        content = request.form.get("content", "")
        folder = notes_folder()
        target = folder / f"{title}.md"
        current_path = None

        if current_title:
            current_path = folder / f"{safe_document_title(current_title)}.md"
            if not current_path.is_file():
                flash("That document no longer exists.", "error")
                return redirect(url_for("workspace"))
        if target.exists() and target != current_path:
            flash("A document with that title already exists.", "error")
            return redirect(url_for("workspace", note=current_title))

        try:
            target.write_text(content, encoding="utf-8")
        except OSError:
            app.logger.exception("Unable to save a user's note.")
            flash("Could not save the document.", "error")
            return redirect(url_for("workspace", note=current_title))
        if current_path is not None and current_path != target:
            try:
                current_path.unlink()
            except OSError as error:
                app.logger.exception("Saved a renamed note but could not remove its old file.")
                flash(f"Saved as '{title}', but could not remove the old file: {error}", "error")
                return redirect(url_for("workspace", note=title))
        flash("Document saved.", "success")
        return redirect(url_for("workspace", note=title))

    @app.post("/notes/delete")
    @login_required
    def delete_note():
        title = safe_document_title(request.form.get("title", ""))
        path = notes_folder() / f"{title}.md"
        if not path.is_file():
            flash("That document no longer exists.", "error")
        else:
            try:
                path.unlink()
            except OSError:
                app.logger.exception("Unable to delete a user's note.")
                flash("Could not delete the document.", "error")
            else:
                flash("Document deleted.", "success")
        return redirect(url_for("workspace"))

    @app.route("/profile", methods=("GET", "POST"))
    @login_required
    def profile():
        if request.method == "POST":
            current_password = request.form.get("current_password", "")
            new_password = request.form.get("new_password", "")
            if new_password != request.form.get("confirm_password", ""):
                flash("The new passwords do not match.", "error")
            else:
                try:
                    changed = change_password(
                        g.user.user_id,
                        current_password,
                        new_password,
                        app.config["DATABASE"],
                    )
                except ValueError as error:
                    flash(str(error), "error")
                except sqlite3.Error:
                    app.logger.exception("Unable to change a user's password.")
                    flash("Could not update the password. Please try again.", "error")
                else:
                    if changed:
                        flash("Password updated successfully.", "success")
                        return redirect(url_for("profile"))
                    flash("The current password is incorrect.", "error")
        return render_template(
            "profile.html",
            has_profile_photo=profile_picture_path() is not None,
        )

    @app.post("/profile/photo")
    @login_required
    def upload_profile_photo():
        upload = request.files.get("photo")
        if upload is None or not upload.filename:
            flash("Choose an image to upload.", "error")
            return redirect(url_for("profile"))
        try:
            with Image.open(upload.stream) as source:
                if source.format not in ("JPEG", "PNG", "GIF"):
                    raise ValueError("Choose a JPG, PNG or GIF image.")
                if source.width * source.height > 25_000_000:
                    raise ValueError("The image must be smaller than 25 megapixels.")
                image = ImageOps.exif_transpose(source).convert("RGBA")
                image.thumbnail((1024, 1024), Image.Resampling.LANCZOS)
                output = BytesIO()
                image.save(output, format="PNG", optimize=True)
        except (OSError, ValueError, UnidentifiedImageError, Image.DecompressionBombError) as error:
            flash(str(error) or "The selected file is not a valid image.", "error")
            return redirect(url_for("profile"))

        folder = user_folder()
        folder.mkdir(parents=True, exist_ok=True)
        destination = folder / "profile_picture.png"
        temporary_path = folder / f".profile_picture-{secrets.token_hex(8)}.tmp"
        try:
            temporary_path.write_bytes(output.getvalue())
            temporary_path.replace(destination)
        except OSError:
            try:
                temporary_path.unlink()
            except FileNotFoundError:
                pass
            except OSError:
                app.logger.exception("Could not clean up a temporary profile image.")
            app.logger.exception("Unable to save a user's profile image.")
            flash("Could not save the profile picture.", "error")
            return redirect(url_for("profile"))

        cleanup_failed = False
        for extension in (".jpg", ".jpeg", ".gif"):
            old_picture = folder / f"profile_picture{extension}"
            if old_picture.exists():
                try:
                    old_picture.unlink()
                except OSError:
                    cleanup_failed = True
                    app.logger.exception("Could not remove an older profile image.")
        if cleanup_failed:
            flash(
                "Picture updated, but an older picture could not be removed.",
                "error",
            )
        else:
            flash("Profile picture updated.", "success")
        return redirect(url_for("profile"))

    @app.get("/profile/photo")
    @login_required
    def profile_photo():
        path = profile_picture_path()
        if path is None:
            abort(404)
        return send_file(path, conditional=True, max_age=0)

    @app.route("/admin/users/create", methods=("GET", "POST"))
    @admin_required
    def admin_create_user():
        if request.method == "POST":
            username = request.form.get("username", "").strip()
            temporary_password = request.form.get("temporary_password", "")
            if not temporary_password:
                flash("Enter a temporary password for the new user.", "error")
                return render_template("admin_create_user.html")
            try:
                create_account(
                    username,
                    temporary_password,
                    must_change_password=True,
                    database_path=app.config["DATABASE"],
                )
            except ValueError as error:
                flash(str(error), "error")
            except sqlite3.Error:
                app.logger.exception("Unable to create a user account.")
                flash("Could not create the user. Please try again.", "error")
            else:
                flash(
                    "User created. They must change the temporary password at login.",
                    "success",
                )
            return redirect(url_for("admin_users"))
        return render_template("admin_create_user.html")

    @app.route("/admin/users", methods=("GET", "POST"))
    @admin_required
    def admin_users():
        if request.method == "POST":
            action = request.form.get("action", "")
            user_id = request.form.get("user_id", "")
            username = request.form.get("username", "").strip()
            temporary_password = request.form.get("temporary_password", "")
            try:
                if action == "update":
                    updated = update_managed_user(
                        user_id,
                        username,
                        temporary_password,
                        app.config["DATABASE"],
                    )
                    if not updated:
                        flash("The selected user no longer exists.", "error")
                    elif temporary_password:
                        flash(
                            "User updated. They must change their password at login.",
                            "success",
                        )
                    else:
                        flash("Username updated.", "success")
                elif action == "delete":
                    deleted = delete_managed_user(
                        user_id,
                        app.config["DATABASE"],
                        app.config["USERS_FOLDER"],
                    )
                    if not deleted:
                        flash("The selected user no longer exists.", "error")
                    else:
                        flash("User and their files were deleted.", "success")
                else:
                    abort(400, description="Unknown user-management action.")
            except ValueError as error:
                flash(str(error), "error")
            except OSError as error:
                app.logger.exception("Unable to manage a user account.")
                flash(str(error), "error")
            except sqlite3.Error:
                app.logger.exception("Unable to manage a user account.")
                flash("Could not complete the user-management action.", "error")
            return redirect(url_for("admin_users"))
        try:
            users = list_managed_users(app.config["DATABASE"])
        except sqlite3.Error:
            app.logger.exception("Unable to list user accounts.")
            flash("Could not load the user list.", "error")
            users = []
        return render_template("admin_users.html", users=users)

    return app


if __name__ == "__main__":
    create_app().run(host="127.0.0.1", port=5000, debug=False)
