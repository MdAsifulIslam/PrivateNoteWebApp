import re
import shutil
import sqlite3
from pathlib import Path
from tkinter import Label, TclError, filedialog, messagebox

import customtkinter as ctk
from PIL import Image, ImageDraw, ImageOps, ImageTk
from account_store import (
    USERS_FOLDER,
    authenticate_user,
    change_password,
    create_account,
    delete_managed_user,
    initialize_user_store,
    list_managed_users,
    update_managed_user,
)

ctk.set_appearance_mode("dark")
ctk.set_default_color_theme("blue")
initialize_user_store()

app = ctk.CTk()
app.title("Asif Notes")
app.geometry("1100x820")
app.minsize(850, 650)
app.grid_rowconfigure(0, weight=0)
app.grid_rowconfigure(1, weight=1)
app.grid_columnconfigure(0, weight=1)

appearance_mode = ["dark"]
native_theme_labels = []
note_editor_widgets = []


def update_native_theme_label(label):
    is_light = appearance_mode[0] == "light"
    label.configure(
        bg="#f1f5f9" if is_light else "#2b2b2b",
        fg="#202124" if is_light else "white",
    )


def register_native_theme_label(label):
    native_theme_labels.append(label)
    update_native_theme_label(label)


def update_note_editor_theme(frame, textbox):
    is_light = appearance_mode[0] == "light"
    frame.configure(fg_color="#e5e7eb" if is_light else "#1f2937")
    textbox.configure(
        fg_color="#ffffff" if is_light else "#111827",
        text_color="#202124" if is_light else "#f3f4f6",
        border_color="#d1d5db" if is_light else "#374151",
    )


def register_note_editor_widgets(frame, textbox):
    note_editor_widgets.append((frame, textbox))
    update_note_editor_theme(frame, textbox)


def toggle_appearance_mode():
    appearance_mode[0] = "light" if appearance_mode[0] == "dark" else "dark"
    ctk.set_appearance_mode(appearance_mode[0])
    appearance_button.configure(
        text=(
            "Switch to Dark mode"
            if appearance_mode[0] == "light"
            else "Switch to Light mode"
        )
    )
    active_labels = []
    for label in native_theme_labels:
        if label.winfo_exists():
            update_native_theme_label(label)
            active_labels.append(label)
    native_theme_labels[:] = active_labels
    active_editors = []
    for frame, textbox in note_editor_widgets:
        if frame.winfo_exists() and textbox.winfo_exists():
            update_note_editor_theme(frame, textbox)
            active_editors.append((frame, textbox))
    note_editor_widgets[:] = active_editors


appearance_bar = ctk.CTkFrame(app, height=44, fg_color="transparent")
appearance_bar.grid(row=0, column=0, sticky="ew", padx=16, pady=(8, 0))
appearance_bar.grid_columnconfigure(0, weight=1)
appearance_button = ctk.CTkButton(
    appearance_bar,
    text="Switch to Light mode",
    width=160,
    height=32,
    command=toggle_appearance_mode,
)
appearance_button.grid(row=0, column=1, sticky="e")

page_stack = []


def navigate_to(page):
    if page_stack:
        page_stack[-1].grid_remove()
    page.grid(row=1, column=0, sticky="nsew")
    page_stack.append(page)
    page.tkraise()


def replace_current_page(page):
    if page_stack:
        current_page = page_stack.pop()
        current_page.destroy()
    page.grid(row=1, column=0, sticky="nsew")
    page_stack.append(page)
    page.tkraise()


def navigate_back():
    if len(page_stack) < 2:
        return
    current_page = page_stack.pop()
    current_page.destroy()
    previous_page = page_stack[-1]
    previous_page.grid()
    previous_page.tkraise()


login_page = ctk.CTkFrame(app, fg_color="transparent")
login_panel = ctk.CTkFrame(login_page, width=400, height=360)
login_panel.place(relx=0.5, rely=0.5, anchor="center")
login_panel.pack_propagate(False)

title = ctk.CTkLabel(
    login_panel,
    text="Login",
    font=ctk.CTkFont(size=24, weight="bold"),
)
title.pack(pady=(25, 10))

username_entry = ctk.CTkEntry(
    login_panel,
    width=250,
    height=30,
    placeholder_text="Username",
)
username_entry.pack(pady=10)

password_entry = ctk.CTkEntry(
    login_panel,
    width=250,
    height=30,
    placeholder_text="Password",
    show="*",
)
password_entry.pack(pady=10)

status_label = ctk.CTkLabel(login_panel, text="", width=250)
status_label.pack(pady=(5, 0))
login_page.grid(row=1, column=0, sticky="nsew")
page_stack.append(login_page)


def login():
    username = username_entry.get().strip()
    password = password_entry.get()

    if not username:
        status_label.configure(text="Please enter a username.", text_color="orange")
        username_entry.focus_set()
        return

    if not password:
        status_label.configure(text="Please enter a password.", text_color="orange")
        password_entry.focus_set()
        return

    try:
        account = authenticate_user(username, password)
    except sqlite3.Error as error:
        status_label.configure(
            text=f"Could not access accounts: {error}",
            text_color="orange",
        )
        return

    if account is None:
        status_label.configure(
            text="Invalid username or password.",
            text_color="orange",
        )
        password_entry.delete(0, "end")
        password_entry.focus_set()
        return

    saved_username, user_id, role, must_change_password = account
    status_label.configure(text=f"Welcome, {saved_username}!", text_color="lightgreen")
    password_entry.delete(0, "end")
    if must_change_password:
        require_password_change(saved_username, user_id, role, password)
    else:
        open_welcome_page(saved_username, user_id, role)


def require_password_change(username, user_id, role, current_password):
    change_page = ctk.CTkFrame(app, fg_color="transparent")
    change_panel = ctk.CTkFrame(change_page, width=440, height=360)
    change_panel.place(relx=0.5, rely=0.5, anchor="center")
    change_panel.pack_propagate(False)

    ctk.CTkLabel(
        change_panel,
        text="Set a new password",
        font=ctk.CTkFont(size=23, weight="bold"),
    ).pack(pady=(24, 10))
    ctk.CTkLabel(
        change_panel,
        text="Change the temporary password before continuing.",
        wraplength=350,
    ).pack(pady=(0, 10))

    new_password_entry = ctk.CTkEntry(
        change_panel,
        width=300,
        placeholder_text="New password (at least 8 characters)",
        show="*",
    )
    new_password_entry.pack(pady=8)
    confirm_password_entry = ctk.CTkEntry(
        change_panel,
        width=300,
        placeholder_text="Confirm new password",
        show="*",
    )
    confirm_password_entry.pack(pady=8)
    change_status = ctk.CTkLabel(change_panel, text="", width=360, wraplength=350)
    change_status.pack(pady=6)

    def save_new_password():
        new_password = new_password_entry.get()
        if new_password != confirm_password_entry.get():
            change_status.configure(
                text="The new passwords do not match.",
                text_color="orange",
            )
            confirm_password_entry.focus_set()
            return

        try:
            changed = change_password(user_id, current_password, new_password)
        except ValueError as error:
            change_status.configure(text=str(error), text_color="orange")
            return
        except sqlite3.Error as error:
            change_status.configure(
                text=f"Could not update password: {error}",
                text_color="orange",
            )
            return

        if not changed:
            change_status.configure(
                text="Could not verify the current account. Please log in again.",
                text_color="orange",
            )
            return

        open_welcome_page(username, user_id, role, replace_current=True)

    ctk.CTkButton(
        change_panel,
        text="Save new password",
        width=180,
        command=save_new_password,
    ).pack(pady=(8, 12))
    navigate_to(change_page)
    new_password_entry.focus_set()


def register():
    register_page = ctk.CTkFrame(app, fg_color="transparent")
    register_panel = ctk.CTkFrame(register_page, width=440, height=500)
    register_panel.place(relx=0.5, rely=0.5, anchor="center")
    register_panel.pack_propagate(False)

    ctk.CTkLabel(
        register_panel,
        text="Create an account",
        font=ctk.CTkFont(size=23, weight="bold"),
    ).pack(pady=(24, 12))

    new_username_entry = ctk.CTkEntry(
        register_panel,
        width=280,
        height=34,
        placeholder_text="Username (3-32 characters)",
    )
    new_username_entry.pack(pady=9)
    new_password_entry = ctk.CTkEntry(
        register_panel,
        width=280,
        height=34,
        placeholder_text="Password (at least 8 characters)",
        show="*",
    )
    new_password_entry.pack(pady=9)
    confirm_password_entry = ctk.CTkEntry(
        register_panel,
        width=280,
        height=34,
        placeholder_text="Confirm password",
        show="*",
    )
    confirm_password_entry.pack(pady=9)
    register_status = ctk.CTkLabel(
        register_panel,
        text="Usernames may contain letters, numbers, '.', '_' and '-'.",
        width=340,
        wraplength=330,
    )
    register_status.pack(pady=(5, 10))

    def submit_registration():
        new_username = new_username_entry.get().strip()
        new_password = new_password_entry.get()
        confirmation = confirm_password_entry.get()

        if new_password != confirmation:
            register_status.configure(
                text="The passwords do not match.",
                text_color="orange",
            )
            confirm_password_entry.focus_set()
            return

        try:
            create_account(new_username, new_password)
        except ValueError as error:
            register_status.configure(text=str(error), text_color="orange")
            return
        except sqlite3.Error as error:
            register_status.configure(
                text=f"Could not create account: {error}",
                text_color="orange",
            )
            return

        username_entry.delete(0, "end")
        username_entry.insert(0, new_username)
        password_entry.delete(0, "end")
        status_label.configure(
            text="Account created. Please log in.",
            text_color="lightgreen",
        )
        navigate_back()
        password_entry.focus_set()

    registration_actions = ctk.CTkFrame(register_panel, fg_color="transparent")
    registration_actions.pack(pady=10)
    ctk.CTkButton(
        registration_actions,
        text="Create account",
        width=150,
        command=submit_registration,
    ).pack(side="left", padx=5)
    ctk.CTkButton(
        registration_actions,
        text="Logout",
        width=130,
        command=navigate_back,
    ).pack(side="left", padx=5)
    navigate_to(register_page)
    new_username_entry.focus_set()


def open_welcome_page(username, user_id, role, replace_current=False):
    user_folder = USERS_FOLDER / user_id
    notes_folder = user_folder / "documents"
    user_folder.mkdir(parents=True, exist_ok=True)
    notes_folder.mkdir(parents=True, exist_ok=True)

    workspace_page = ctk.CTkFrame(app)

    workspace_page.grid_columnconfigure(1, weight=1)
    workspace_page.grid_rowconfigure(1, weight=1)

    heading = ctk.CTkFrame(workspace_page, fg_color="transparent")
    heading.grid(row=0, column=0, columnspan=2, sticky="ew", padx=20, pady=(16, 10))
    heading.grid_columnconfigure(0, weight=1)
    welcome_text = ctk.CTkFrame(heading, fg_color="transparent")
    welcome_text.grid(row=0, column=0, sticky="w")
    welcome_message = "Welcome Boss!"
    welcome_heading = ctk.CTkLabel(
        welcome_text,
        text="",
        width=250,
        anchor="w",
        font=ctk.CTkFont(size=25, weight="bold"),
    )
    welcome_heading.pack(anchor="w")
    ctk.CTkLabel(
        welcome_text,
        text=f"How are you today, {username}?",
        font=ctk.CTkFont(size=15),
    ).pack(anchor="w", pady=(2, 0))

    def animate_welcome_heading(index=1):
        if not welcome_heading.winfo_exists():
            return
        welcome_heading.configure(text=welcome_message[:index])
        if index < len(welcome_message):
            workspace_page.after(
                45,
                lambda: animate_welcome_heading(index + 1),
            )

    animate_welcome_heading()
    profile_photo_ref = [None]
    avatar_label = Label(
        heading,
        text="No photo",
        bg="#2b2b2b",
        fg="white",
    )
    register_native_theme_label(avatar_label)
    avatar_label.grid(row=0, column=1, padx=(8, 10))
    ctk.CTkButton(
        heading,
        text="Profile",
        width=90,
        command=lambda: open_profile(),
    ).grid(row=0, column=2, padx=(0, 4))

    sidebar = ctk.CTkFrame(workspace_page, width=245, corner_radius=10)
    sidebar.grid(row=1, column=0, sticky="nsew", padx=(18, 8), pady=(0, 18))
    sidebar.grid_propagate(False)
    documents_title_row = 1
    if role == "admin":
        ctk.CTkButton(
            sidebar,
            text="Manage Users",
            anchor="w",
            height=36,
            command=lambda: open_user_management(),
        ).grid(row=1, column=0, sticky="ew", padx=10, pady=(0, 8))
        documents_title_row = 2
    sidebar.grid_rowconfigure(documents_title_row + 2, weight=1)
    ctk.CTkButton(
        sidebar,
        text="My Profile",
        anchor="w",
        height=36,
        command=lambda: open_profile(),
    ).grid(row=0, column=0, sticky="ew", padx=10, pady=(12, 8))
    ctk.CTkLabel(
        sidebar,
        text="My Documents",
        font=ctk.CTkFont(size=18, weight="bold"),
    ).grid(row=documents_title_row, column=0, sticky="w", padx=14, pady=(8, 10))

    current_note_path = [None]
    dirty = [False]

    def note_names():
        return sorted(
            (path.stem for path in notes_folder.glob("*.md")),
            key=str.lower,
        )

    def safe_filename(title):
        filename = re.sub(r'[<>:"/\\|?*]', "-", title.strip())
        filename = re.sub(r"\s+", " ", filename).strip(" .")
        return filename[:100] or "Untitled"

    def set_status(text, color="gray70"):
        note_status.configure(text=text, text_color=color)

    def profile_image_path():
        for extension in (".png", ".jpg", ".jpeg", ".gif"):
            path = user_folder / f"profile_picture{extension}"
            if path.exists():
                return path
        return None

    def scaled_profile_photo(path, max_size=100):
        with Image.open(path) as source:
            image = ImageOps.fit(
                ImageOps.exif_transpose(source).convert("RGBA"),
                (max_size, max_size),
                method=Image.Resampling.LANCZOS,
            )
        circle_mask = Image.new("L", image.size, 0)
        ImageDraw.Draw(circle_mask).ellipse(
            (0, 0, max_size - 1, max_size - 1),
            fill=255,
        )
        image.putalpha(circle_mask)
        return ImageTk.PhotoImage(image)

    def display_profile_photo(path):
        if path is None:
            profile_photo_ref[0] = None
            avatar_label.configure(image="", text="No photo")
            return None

        try:
            image = scaled_profile_photo(path)
        except (OSError, TclError) as error:
            profile_photo_ref[0] = None
            avatar_label.configure(image="", text="Photo unavailable")
            return error

        profile_photo_ref[0] = image
        avatar_label.configure(image=image, text="")
        return None

    def open_profile():
        profile_page = ctk.CTkScrollableFrame(app)

        ctk.CTkLabel(
            profile_page,
            text="Your profile",
            font=ctk.CTkFont(size=24, weight="bold"),
        ).pack(pady=(20, 12))

        preview = Label(
            profile_page,
            text="No photo",
            bg="#2b2b2b",
            fg="white",
        )
        register_native_theme_label(preview)
        preview.pack(pady=(0, 8))
        preview_photo_ref = [None]

        profile_status = ctk.CTkLabel(
            profile_page,
            text="Choose a JPG, JPEG, PNG or GIF image.",
            width=360,
            wraplength=350,
        )
        profile_status.pack(pady=(0, 8))

        saved_picture = profile_image_path()
        if saved_picture is not None:
            try:
                preview_photo_ref[0] = scaled_profile_photo(saved_picture, 460)
                preview.configure(image=preview_photo_ref[0], text="")
            except (OSError, TclError) as error:
                profile_status.configure(
                    text=f"Could not load profile picture: {error}",
                    text_color="orange",
                )

        def choose_profile_picture():
            selected = filedialog.askopenfilename(
                parent=profile_page,
                title="Choose a profile picture",
                filetypes=[
                    ("JPG, JPEG, PNG and GIF images", "*.jpg *.jpeg *.png *.gif"),
                    ("JPEG images", "*.jpg *.jpeg"),
                    ("PNG images", "*.png"),
                    ("GIF images", "*.gif"),
                ],
            )
            if not selected:
                return

            source = Path(selected)
            extension = source.suffix.lower()
            if extension not in (".jpg", ".jpeg", ".png", ".gif"):
                profile_status.configure(
                    text="Choose a JPG, JPEG, PNG or GIF image.",
                    text_color="orange",
                )
                return

            try:
                with Image.open(source) as source_image:
                    image_format = source_image.format
                extension_by_format = {
                    "JPEG": ".jpg",
                    "PNG": ".png",
                    "GIF": ".gif",
                }
                stored_extension = extension_by_format.get(image_format)
                if stored_extension is None:
                    profile_status.configure(
                        text="The selected file is not a supported image.",
                        text_color="orange",
                    )
                    return

                image = scaled_profile_photo(source)
                preview_image = scaled_profile_photo(source, 460)
                destination = user_folder / f"profile_picture{stored_extension}"
                if source.resolve() != destination.resolve():
                    shutil.copyfile(source, destination)
                for old_extension in (".jpg", ".jpeg", ".png", ".gif"):
                    old_picture = user_folder / f"profile_picture{old_extension}"
                    if old_picture != destination and old_picture.exists():
                        old_picture.unlink()
            except (OSError, TclError) as error:
                profile_status.configure(
                    text=f"Could not update profile picture: {error}",
                    text_color="orange",
                )
                return

            profile_photo_ref[0] = image
            preview_photo_ref[0] = preview_image
            avatar_label.configure(image=image, text="")
            preview.configure(image=preview_image, text="")
            profile_status.configure(
                text="Profile picture updated.",
                text_color="lightgreen",
            )
            set_status("Profile picture updated.", "lightgreen")

        ctk.CTkButton(
            profile_page,
            text="Choose profile picture",
            width=190,
            command=choose_profile_picture,
        ).pack(pady=(0, 16))

        ctk.CTkLabel(
            profile_page,
            text="Change password",
            font=ctk.CTkFont(size=18, weight="bold"),
        ).pack(pady=(4, 8))
        current_password_entry = ctk.CTkEntry(
            profile_page,
            width=300,
            placeholder_text="Current password",
            show="*",
        )
        current_password_entry.pack(pady=6)
        new_password_entry = ctk.CTkEntry(
            profile_page,
            width=300,
            placeholder_text="New password (at least 8 characters)",
            show="*",
        )
        new_password_entry.pack(pady=6)
        confirm_password_entry = ctk.CTkEntry(
            profile_page,
            width=300,
            placeholder_text="Confirm new password",
            show="*",
        )
        confirm_password_entry.pack(pady=6)

        def submit_password_change():
            new_password = new_password_entry.get()
            if new_password != confirm_password_entry.get():
                profile_status.configure(
                    text="The new passwords do not match.",
                    text_color="orange",
                )
                confirm_password_entry.focus_set()
                return

            try:
                changed = change_password(
                    user_id,
                    current_password_entry.get(),
                    new_password,
                )
            except ValueError as error:
                profile_status.configure(text=str(error), text_color="orange")
                return
            except sqlite3.Error as error:
                profile_status.configure(
                    text=f"Could not update password: {error}",
                    text_color="orange",
                )
                return

            if not changed:
                profile_status.configure(
                    text="The current password is incorrect.",
                    text_color="orange",
                )
                current_password_entry.focus_set()
                return

            for entry in (
                current_password_entry,
                new_password_entry,
                confirm_password_entry,
            ):
                entry.delete(0, "end")
            profile_status.configure(
                text="Password updated successfully.",
                text_color="lightgreen",
            )
            set_status("Password updated.", "lightgreen")

        ctk.CTkButton(
            profile_page,
            text="Update password",
            width=160,
            command=submit_password_change,
        ).pack(pady=(10, 4))

        ctk.CTkButton(
            profile_page,
            text="Back",
            width=100,
            command=navigate_back,
        ).pack(pady=(5, 12))
        navigate_to(profile_page)

    def open_user_management():
        if role != "admin":
            return

        management_page = ctk.CTkFrame(app)
        management_page.grid_columnconfigure(1, weight=1)
        management_page.grid_rowconfigure(1, weight=1)

        ctk.CTkLabel(
            management_page,
            text="Manage user accounts",
            font=ctk.CTkFont(size=23, weight="bold"),
        ).grid(row=0, column=0, columnspan=2, sticky="w", padx=18, pady=14)

        account_panel = ctk.CTkFrame(management_page, width=260)
        account_panel.grid(row=1, column=0, sticky="nsew", padx=(18, 8), pady=(0, 18))
        account_panel.grid_propagate(False)
        account_panel.grid_rowconfigure(2, weight=1)
        ctk.CTkLabel(
            account_panel,
            text="Registered users",
            font=ctk.CTkFont(size=17, weight="bold"),
        ).grid(row=0, column=0, sticky="w", padx=12, pady=(12, 8))
        ctk.CTkButton(
            account_panel,
            text="New user",
            anchor="w",
            command=lambda: clear_form(),
        ).grid(row=1, column=0, sticky="ew", padx=10, pady=(0, 8))
        account_list = ctk.CTkScrollableFrame(account_panel, fg_color="transparent")
        account_list.grid(row=2, column=0, sticky="nsew", padx=5, pady=(0, 8))

        editor = ctk.CTkFrame(management_page)
        editor.grid(row=1, column=1, sticky="nsew", padx=(8, 18), pady=(0, 18))
        editor.grid_columnconfigure(0, weight=1)
        ctk.CTkLabel(
            editor,
            text="User details",
            font=ctk.CTkFont(size=17, weight="bold"),
        ).grid(row=0, column=0, sticky="w", padx=18, pady=(18, 14))
        managed_username_entry = ctk.CTkEntry(
            editor,
            height=36,
            placeholder_text="Username",
        )
        managed_username_entry.grid(row=1, column=0, sticky="ew", padx=18, pady=8)
        temporary_password_entry = ctk.CTkEntry(
            editor,
            height=36,
            placeholder_text="Temporary password (at least 8 characters)",
            show="*",
        )
        temporary_password_entry.grid(
            row=2,
            column=0,
            sticky="ew",
            padx=18,
            pady=8,
        )
        ctk.CTkLabel(
            editor,
            text=(
                "Creating a user or resetting their password requires them "
                "to change it at their next login. Leave the password blank "
                "to update only the username."
            ),
            wraplength=480,
            justify="left",
        ).grid(row=3, column=0, sticky="w", padx=18, pady=(5, 14))
        user_status = ctk.CTkLabel(editor, text="", anchor="w", wraplength=480)
        user_status.grid(row=4, column=0, sticky="ew", padx=18, pady=(0, 8))

        selected_user_id = [None]
        actions = ctk.CTkFrame(editor, fg_color="transparent")
        actions.grid(row=5, column=0, sticky="w", padx=12, pady=(0, 14))

        def set_user_status(text, color="gray70"):
            user_status.configure(text=text, text_color=color)

        def refresh_users(selected_id=None):
            for child in account_list.winfo_children():
                child.destroy()

            try:
                users = list_managed_users()
            except sqlite3.Error as error:
                set_user_status(f"Could not load users: {error}", "orange")
                return

            if not users:
                ctk.CTkLabel(
                    account_list,
                    text="No registered users",
                    text_color="gray70",
                ).pack(anchor="w", padx=8, pady=10)
                return

            for account_name, account_id in users:
                ctk.CTkButton(
                    account_list,
                    text=account_name,
                    anchor="w",
                    fg_color=(
                        ("gray75", "gray25")
                        if account_id == selected_id
                        else "transparent"
                    ),
                    text_color=("gray10", "gray90"),
                    hover_color=("gray80", "gray30"),
                    command=lambda name=account_name, uid=account_id: select_user(
                        name, uid
                    ),
                ).pack(fill="x", padx=3, pady=2)

        def clear_form():
            selected_user_id[0] = None
            managed_username_entry.delete(0, "end")
            temporary_password_entry.delete(0, "end")
            save_user_button.configure(text="Create user")
            delete_user_button.configure(state="disabled")
            set_user_status("A new user will need to change their temporary password.")
            refresh_users()
            managed_username_entry.focus_set()

        def select_user(account_name, account_id):
            selected_user_id[0] = account_id
            managed_username_entry.delete(0, "end")
            managed_username_entry.insert(0, account_name)
            temporary_password_entry.delete(0, "end")
            save_user_button.configure(text="Save changes")
            delete_user_button.configure(state="normal")
            set_user_status(
                "Leave the password blank to keep the current password."
            )
            refresh_users(account_id)

        def save_user():
            account_name = managed_username_entry.get().strip()
            temporary_password = temporary_password_entry.get()
            account_id = selected_user_id[0]

            try:
                if account_id is None:
                    if not temporary_password:
                        set_user_status(
                            "Enter a temporary password for the new user.",
                            "orange",
                        )
                        return
                    create_account(
                        account_name,
                        temporary_password,
                        must_change_password=True,
                    )
                    created_user = next(
                        (
                            (name, uid)
                            for name, uid in list_managed_users()
                            if name.casefold() == account_name.casefold()
                        ),
                        None,
                    )
                    if created_user is None:
                        set_user_status("User was created but could not be loaded.")
                        refresh_users()
                        return
                    select_user(*created_user)
                    set_user_status(
                        "User created. They must change the temporary password at login.",
                        "lightgreen",
                    )
                    temporary_password_entry.delete(0, "end")
                    return

                updated = update_managed_user(
                    account_id,
                    account_name,
                    temporary_password,
                )
            except ValueError as error:
                set_user_status(str(error), "orange")
                return
            except sqlite3.Error as error:
                set_user_status(f"Could not save user: {error}", "orange")
                return

            if not updated:
                set_user_status("The selected user no longer exists.", "orange")
                refresh_users()
                return

            temporary_password_entry.delete(0, "end")
            refresh_users(account_id)
            if temporary_password:
                set_user_status(
                    "User updated. They must change the temporary password at login.",
                    "lightgreen",
                )
            else:
                set_user_status("Username updated.", "lightgreen")

        def delete_user():
            account_id = selected_user_id[0]
            if account_id is None:
                set_user_status("Select a user before deleting.", "orange")
                return
            account_name = managed_username_entry.get().strip()
            if not messagebox.askyesno(
                "Delete user",
                f"Delete '{account_name}' and their documents/profile picture?",
                parent=management_page,
            ):
                return

            try:
                deleted = delete_managed_user(account_id)
            except (OSError, sqlite3.Error) as error:
                set_user_status(str(error), "orange")
                refresh_users()
                return

            if not deleted:
                set_user_status("The selected user no longer exists.", "orange")
                refresh_users()
                return

            clear_form()
            set_user_status("User and their files were deleted.", "lightgreen")

        save_user_button = ctk.CTkButton(
            actions,
            text="Create user",
            width=135,
            command=save_user,
        )
        save_user_button.pack(side="left", padx=6)
        delete_user_button = ctk.CTkButton(
            actions,
            text="Delete user",
            width=120,
            fg_color="#a83232",
            hover_color="#842626",
            command=delete_user,
            state="disabled",
        )
        delete_user_button.pack(side="left", padx=6)
        ctk.CTkButton(
            actions,
            text="Back",
            width=100,
            command=navigate_back,
        ).pack(side="left", padx=6)

        refresh_users()
        navigate_to(management_page)
        managed_username_entry.focus_set()

    picture_error = display_profile_photo(profile_image_path())
    if picture_error:
        set_status(f"Could not load profile picture: {picture_error}", "orange")

    ctk.CTkButton(
        sidebar,
        text="+  New document",
        anchor="w",
        command=lambda: new_note(),
    ).grid(row=documents_title_row + 1, column=0, sticky="ew", padx=10, pady=(0, 10))

    document_list = ctk.CTkScrollableFrame(sidebar, fg_color="transparent")
    document_list.grid(
        row=documents_title_row + 2,
        column=0,
        sticky="nsew",
        padx=5,
        pady=(0, 8),
    )

    editor_panel = ctk.CTkFrame(workspace_page, corner_radius=10)
    editor_panel.grid(row=1, column=1, sticky="nsew", padx=(8, 18), pady=(0, 18))
    editor_panel.grid_columnconfigure(0, weight=1)
    editor_panel.grid_rowconfigure(2, weight=1)

    ctk.CTkLabel(
        editor_panel,
        text="Document editor",
        font=ctk.CTkFont(size=17, weight="bold"),
    ).grid(row=0, column=0, sticky="w", padx=18, pady=(14, 8))

    note_title_entry = ctk.CTkEntry(
        editor_panel,
        height=38,
        placeholder_text="Document title",
        font=ctk.CTkFont(size=18, weight="bold"),
    )
    note_title_entry.grid(row=1, column=0, sticky="ew", padx=18, pady=(0, 12))

    page_frame = ctk.CTkFrame(editor_panel, fg_color="#e5e7eb", corner_radius=5)
    page_frame.grid(row=2, column=0, sticky="nsew", padx=18, pady=(0, 10))
    page_frame.grid_columnconfigure(0, weight=1)
    page_frame.grid_rowconfigure(0, weight=1)
    note_text = ctk.CTkTextbox(
        page_frame,
        wrap="word",
        fg_color="#ffffff",
        text_color="#202124",
        border_width=1,
        border_color="#d1d5db",
        corner_radius=2,
        font=ctk.CTkFont(size=15),
        activate_scrollbars=True,
    )
    register_note_editor_widgets(page_frame, note_text)
    note_text.grid(row=0, column=0, sticky="nsew", padx=20, pady=18)

    bottom_bar = ctk.CTkFrame(editor_panel, fg_color="transparent")
    bottom_bar.grid(row=3, column=0, sticky="ew", padx=18, pady=(0, 14))
    bottom_bar.grid_columnconfigure(0, weight=1)
    note_status = ctk.CTkLabel(bottom_bar, text="", anchor="w")
    note_status.grid(row=0, column=0, sticky="ew")

    def save_note():
        title = safe_filename(note_title_entry.get())
        note_path = notes_folder / f"{title}.md"
        previous_path = current_note_path[0]

        if note_path.exists() and note_path != previous_path:
            set_status("A document with that title already exists.", "orange")
            return False

        try:
            note_path.write_text(note_text.get("1.0", "end-1c"), encoding="utf-8")
        except OSError as error:
            set_status(f"Could not save document: {error}", "orange")
            return False

        if previous_path and previous_path != note_path:
            try:
                previous_path.unlink()
            except OSError as error:
                current_note_path[0] = note_path
                dirty[0] = False
                refresh_notes(title)
                set_status(
                    f"Saved as '{title}', but could not remove old file: {error}",
                    "orange",
                )
                return True

        current_note_path[0] = note_path
        dirty[0] = False
        note_title_entry.delete(0, "end")
        note_title_entry.insert(0, title)
        refresh_notes(title)
        set_status(f"Saved in your private documents", "lightgreen")
        return True

    def confirm_discard_changes():
        if not dirty[0]:
            return True
        choice = messagebox.askyesnocancel(
            "Unsaved changes",
            "Save changes to this document before continuing?",
            parent=workspace_page,
        )
        if choice is None:
            return False
        if choice:
            return save_note()
        return True

    def close_documents_window():
        if not confirm_discard_changes():
            return
        navigate_back()

    def load_note(note_path):
        if not confirm_discard_changes():
            return
        try:
            content = note_path.read_text(encoding="utf-8")
        except OSError as error:
            set_status(f"Could not open document: {error}", "orange")
            refresh_notes()
            return

        current_note_path[0] = note_path
        note_title_entry.delete(0, "end")
        note_title_entry.insert(0, note_path.stem)
        note_text.delete("1.0", "end")
        note_text.insert("1.0", content)
        note_text.edit_modified(False)
        dirty[0] = False
        set_status(f"Opened {note_path.name}")
        refresh_notes(note_path.stem)

    def refresh_notes(selected_name=None):
        for child in document_list.winfo_children():
            child.destroy()

        names = note_names()
        if not names:
            ctk.CTkLabel(
                document_list,
                text="No saved documents yet",
                text_color="gray70",
                wraplength=190,
            ).pack(anchor="w", padx=8, pady=10)
            return

        for name in names:
            is_selected = name == selected_name
            ctk.CTkButton(
                document_list,
                text=name,
                anchor="w",
                fg_color=("gray75", "gray25") if is_selected else "transparent",
                text_color=("gray10", "gray90"),
                hover_color=("gray80", "gray30"),
                command=lambda title=name: load_note(notes_folder / f"{title}.md"),
            ).pack(fill="x", padx=3, pady=2)

    def new_note():
        if not confirm_discard_changes():
            return
        current_note_path[0] = None
        note_title_entry.delete(0, "end")
        note_text.delete("1.0", "end")
        note_text.edit_modified(False)
        dirty[0] = False
        refresh_notes()
        set_status("New document")
        note_title_entry.focus_set()

    def delete_note():
        note_path = current_note_path[0]
        if note_path is None or not note_path.exists():
            set_status("Open a saved document before deleting it.", "orange")
            return
        if not messagebox.askyesno(
            "Delete document",
            f"Delete '{note_path.stem}'?",
            parent=workspace_page,
        ):
            return
        try:
            note_path.unlink()
        except OSError as error:
            set_status(f"Could not delete document: {error}", "orange")
            return
        current_note_path[0] = None
        note_title_entry.delete(0, "end")
        note_text.delete("1.0", "end")
        note_text.edit_modified(False)
        dirty[0] = False
        refresh_notes()
        set_status("Document deleted")

    def mark_text_changed(_event=None):
        if note_text.edit_modified():
            dirty[0] = True
            note_text.edit_modified(False)

    def mark_title_changed(_event=None):
        if current_note_path[0] is not None:
            dirty[0] = True

    note_text.bind("<<Modified>>", mark_text_changed)
    note_title_entry.bind("<KeyRelease>", mark_title_changed)

    actions = ctk.CTkFrame(bottom_bar, fg_color="transparent")
    actions.grid(row=0, column=1, sticky="e")
    ctk.CTkButton(actions, text="Save", width=90, command=save_note).pack(
        side="left", padx=(8, 0)
    )
    ctk.CTkButton(actions, text="Delete", width=90, command=delete_note).pack(
        side="left", padx=(8, 0)
    )
    ctk.CTkButton(
        actions,
        text="Logout",
        width=90,
        command=close_documents_window,
    ).pack(side="left", padx=(8, 0))

    refresh_notes()
    if note_names():
        load_note(notes_folder / f"{note_names()[0]}.md")
    if replace_current:
        replace_current_page(workspace_page)
    else:
        navigate_to(workspace_page)


button_frame = ctk.CTkFrame(login_panel, fg_color="transparent")
button_frame.pack(pady=(12, 20))
login_button = ctk.CTkButton(
    button_frame,
    text="Login",
    width=110,
    height=32,
    command=login,
)
login_button.pack(side="left", padx=6)
ctk.CTkButton(
    button_frame,
    text="Register",
    width=110,
    height=32,
    command=register,
).pack(side="left", padx=6)

username_entry.bind("<Return>", lambda _event: password_entry.focus_set())
password_entry.bind("<Return>", lambda _event: login())

username_entry.focus_set()

app.mainloop()