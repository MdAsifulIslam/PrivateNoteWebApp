# Asif Notes PWA

The browser app is an installable, responsive companion to the existing desktop app. It uses the same local account database and per-user document/profile folders; the desktop app remains available.

Admin user creation has its own page, separate from the existing-user management list.

Both versions have a dark/light appearance toggle. The browser app remembers its choice in that browser; the desktop app uses the selected mode until it is closed.

## Run locally

From this folder, install the project requirements if needed, then run:

```powershell
python web_app.py
```

Open `http://127.0.0.1:5000` in a browser. The server binds to localhost only and does not expose account data to other devices on your network. Sign in with an existing Asif Notes account or create one from the sign-in page.

In a supported desktop browser, use its install-app option to install Asif Notes. The service worker caches only static app assets; sign-in pages, notes, profile data, and images are not cached.

Sign-in attempts are limited to 10 per client IP address in a 15-minute window. A successful sign-in clears that address's failed-attempt count. When deploying behind a reverse proxy, configure the WSGI/proxy setup so Flask receives the real client address; do not trust arbitrary client-supplied forwarding headers.

## Build the Windows desktop executable

From this folder, install PyInstaller and build the desktop app:

```powershell
python -m pip install PyInstaller
python -m PyInstaller --noconfirm --clean --windowed --onefile --name AsifNotes --collect-all customtkinter loginscreen.py
```

The executable is created at `dist\AsifNotes.exe`. It is the desktop application, not a packaged Flask web server. Account data remains in `%LOCALAPPDATA%\AsifNotes` unless `ASIF_NOTES_DATA_DIR` is set. On a fresh data folder, change the seeded administrator password at first sign-in before sharing the executable.

## Phone access

The layout adapts to phone, tablet, laptop, and desktop screens. This local-only setup cannot be installed on a separate phone. Phone installation requires serving the app over HTTPS from a trusted host; network exposure or hosting has not been configured.
