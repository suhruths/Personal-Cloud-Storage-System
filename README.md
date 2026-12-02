# CloudVault — Personal Cloud Storage

A local-first mini Drive built with Flask and SQLite. It includes account registration and sign-in, private file uploads and downloads, folders, per-account storage quotas, sharing with viewer/editor permissions, and file deletion. Actual file contents are stored outside the database under `instance/objects`; SQLite holds metadata and access rules.

## Run it on Windows

Simplest: double-click **Run CloudVault.bat**, wait for the `Running on http://127.0.0.1:5000` message, and open that address in Microsoft Edge or Chrome. Keep the console window open.

1. Install Python 3.10 or newer.
2. Open PowerShell in this folder and run:

   ```powershell
   py -m venv .venv
   .\.venv\Scripts\Activate.ps1
   pip install -r requirements.txt
   Copy-Item .env.example .env
   py app.py
   ```

3. Visit [http://127.0.0.1:5000](http://127.0.0.1:5000) and create an account. Create a second account in another private browser window to try sharing.

If PowerShell prevents environment activation, use `.\.venv\Scripts\python.exe -m pip install -r requirements.txt` and `.\.venv\Scripts\python.exe app.py` instead.

## Features

- Passwords are stored as Werkzeug password hashes; sessions use a configurable secret key.
- Each account starts with a 500 MB quota; individual uploads are capped at 25 MB. Change these defaults in `.env`.
- Owners can create folders, upload, download, delete, and share files with registered users.
- Viewers can download shared files. Editors can download and delete them. Shared files remain charged to the owner's quota.
- Per-user authorization checks protect downloads and sharing. Files are named by random storage keys, not by user-supplied paths.
- Forms that change state use a session token. The development server is debug-off by default.

## Storage and cloud deployment

Local disk is the default, so it runs without an AWS account or charges. To use S3, first install `boto3` (`pip install boto3`), set `STORAGE_BACKEND=s3`, fill in `S3_BUCKET` and `AWS_REGION` in `.env`, and provide AWS credentials through the standard server-side AWS credential chain (for example, an IAM role). The app uses private `PutObject`, `GetObject`, and `DeleteObject` calls; it does not make public links. For deployment, set a strong `SECRET_KEY`, use HTTPS, configure an S3 bucket and IAM policy limited to that bucket, and use a managed database. Do not expose AWS secrets in browser code or commit `.env`.

The application creates its SQLite database automatically on first start. `database/schema.sql` is also provided for inspection.
