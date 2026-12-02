"""CloudVault: local-first personal cloud storage demo."""
from __future__ import annotations

import os
import io
import secrets
import sqlite3
import uuid
from datetime import datetime, timezone
from functools import wraps
from pathlib import Path

from flask import (Flask, abort, flash, g, redirect, render_template, request,
                   send_file, session, url_for)
from werkzeug.security import check_password_hash, generate_password_hash
from werkzeug.utils import secure_filename

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    # Keep the local demo runnable when python-dotenv has not been installed.
    env_file = Path(__file__).resolve().parent / ".env"
    if env_file.exists():
        for line in env_file.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                key, value = line.split("=", 1)
                os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))
ROOT = Path(__file__).resolve().parent
INSTANCE = ROOT / "instance"
INSTANCE.mkdir(exist_ok=True)
DATABASE = Path(os.getenv("DATABASE_PATH", str(INSTANCE / "cloudvault.sqlite3")))
OBJECTS = Path(os.getenv("LOCAL_STORAGE_PATH", str(INSTANCE / "objects")))
OBJECTS.mkdir(parents=True, exist_ok=True)
MAX_UPLOAD = int(os.getenv("MAX_UPLOAD_MB", "25")) * 1024 * 1024
DEFAULT_QUOTA = int(os.getenv("DEFAULT_QUOTA_MB", "500")) * 1024 * 1024
STORAGE_BACKEND = os.getenv("STORAGE_BACKEND", "local").lower()

def s3_client():
    import boto3
    return boto3.client("s3", region_name=os.getenv("AWS_REGION"))

def put_object(key, content, content_type):
    if STORAGE_BACKEND == "s3":
        bucket = os.getenv("S3_BUCKET")
        if not bucket: raise RuntimeError("Set S3_BUCKET when STORAGE_BACKEND=s3")
        s3_client().put_object(Bucket=bucket, Key=key, Body=content, ContentType=content_type or "application/octet-stream")
    else:
        (OBJECTS / key).write_bytes(content)

def remove_object(key):
    if STORAGE_BACKEND == "s3":
        s3_client().delete_object(Bucket=os.environ["S3_BUCKET"], Key=key)
    else:
        (OBJECTS / key).unlink(missing_ok=True)

app = Flask(__name__)
app.config.update(SECRET_KEY=os.getenv("SECRET_KEY", "dev-only-change-me"), MAX_CONTENT_LENGTH=MAX_UPLOAD + 1024 * 1024)

SCHEMA = """
PRAGMA foreign_keys = ON;
CREATE TABLE IF NOT EXISTS users (
 id INTEGER PRIMARY KEY, username TEXT NOT NULL UNIQUE COLLATE NOCASE,
 email TEXT NOT NULL UNIQUE COLLATE NOCASE, password_hash TEXT NOT NULL,
 quota_bytes INTEGER NOT NULL, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS folders (
 id INTEGER PRIMARY KEY, owner_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
 name TEXT NOT NULL, parent_id INTEGER REFERENCES folders(id) ON DELETE CASCADE,
 created_at TEXT NOT NULL, UNIQUE(owner_id, parent_id, name)
);
CREATE TABLE IF NOT EXISTS files (
 id INTEGER PRIMARY KEY, owner_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
 folder_id INTEGER REFERENCES folders(id) ON DELETE SET NULL, name TEXT NOT NULL,
 object_key TEXT NOT NULL UNIQUE, size_bytes INTEGER NOT NULL, content_type TEXT,
 created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS shares (
 id INTEGER PRIMARY KEY, file_id INTEGER NOT NULL REFERENCES files(id) ON DELETE CASCADE,
 recipient_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
 permission TEXT NOT NULL CHECK(permission IN ('viewer','editor')),
 created_at TEXT NOT NULL, UNIQUE(file_id, recipient_id)
);
"""

def db():
    if "db" not in g:
        g.db = sqlite3.connect(DATABASE)
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys = ON")
    return g.db

@app.teardown_appcontext
def close_db(_error=None):
    conn = g.pop("db", None)
    if conn is not None:
        conn.close()

def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")

def init_db():
    DATABASE.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DATABASE)
    conn.executescript(SCHEMA)
    conn.close()

@app.before_request
def load_user():
    g.user = db().execute("SELECT * FROM users WHERE id=?", (session.get("user_id"),)).fetchone() if session.get("user_id") else None

def login_required(fn):
    @wraps(fn)
    def wrapped(*args, **kwargs):
        if not g.user:
            return redirect(url_for("login"))
        return fn(*args, **kwargs)
    return wrapped

def usage(owner_id):
    return db().execute("SELECT COALESCE(SUM(size_bytes),0) FROM files WHERE owner_id=?", (owner_id,)).fetchone()[0]

def file_access(file_id):
    row = db().execute("""SELECT f.*, u.username AS owner_name, s.permission
      FROM files f JOIN users u ON u.id=f.owner_id
      LEFT JOIN shares s ON s.file_id=f.id AND s.recipient_id=? WHERE f.id=?""",
      (g.user["id"], file_id)).fetchone()
    if not row or (row["owner_id"] != g.user["id"] and not row["permission"]):
        abort(404)
    return row

@app.route("/")
def home():
    return redirect(url_for("dashboard" if g.user else "login"))

@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        if len(username) < 3 or len(username) > 40 or "@" not in email or len(password) < 8:
            flash("Use a username of 3–40 characters, a valid email, and a password of at least 8 characters.", "error")
        else:
            try:
                db().execute("INSERT INTO users(username,email,password_hash,quota_bytes,created_at) VALUES(?,?,?,?,?)",
                    (username, email, generate_password_hash(password), DEFAULT_QUOTA, now()))
                db().commit()
                flash("Account created. Sign in to continue.", "success")
                return redirect(url_for("login"))
            except sqlite3.IntegrityError:
                flash("That username or email is already registered.", "error")
    return render_template("auth.html", mode="register")

@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        user = db().execute("SELECT * FROM users WHERE email=?", (request.form.get("email", "").strip().lower(),)).fetchone()
        if user and check_password_hash(user["password_hash"], request.form.get("password", "")):
            session.clear()
            session["user_id"] = user["id"]
            session["csrf"] = secrets.token_urlsafe(24)
            return redirect(url_for("dashboard"))
        flash("Email or password is incorrect.", "error")
    return render_template("auth.html", mode="login")

@app.post("/logout")
@login_required
def logout():
    session.clear()
    return redirect(url_for("login"))

@app.before_request
def csrf_check():
    if request.method == "POST" and request.endpoint not in ("login", "register") and g.user:
        if request.form.get("csrf_token") != session.get("csrf"):
            abort(400, "Invalid form token")

@app.route("/dashboard")
@login_required
def dashboard():
    conn = db()
    folder_id = request.args.get("folder", type=int)
    folder = None
    if folder_id:
        folder = conn.execute("SELECT * FROM folders WHERE id=? AND owner_id=?", (folder_id, g.user["id"])).fetchone()
        if not folder: abort(404)
    files = conn.execute("SELECT * FROM files WHERE owner_id=? AND folder_id IS ? ORDER BY created_at DESC", (g.user["id"], folder_id)).fetchall()
    folders = conn.execute("SELECT * FROM folders WHERE owner_id=? AND parent_id IS ? ORDER BY name COLLATE NOCASE", (g.user["id"], folder_id)).fetchall()
    shared = conn.execute("""SELECT f.*,u.username AS owner_name,s.permission FROM shares s
      JOIN files f ON f.id=s.file_id JOIN users u ON u.id=f.owner_id
      WHERE s.recipient_id=? ORDER BY s.created_at DESC""", (g.user["id"],)).fetchall()
    people = conn.execute("SELECT id,username,email FROM users WHERE id<>? ORDER BY username", (g.user["id"],)).fetchall()
    used = usage(g.user["id"])
    return render_template("dashboard.html", files=files, folders=folders, shared=shared,
        people=people, folder=folder, used=used, quota=g.user["quota_bytes"], max_upload=MAX_UPLOAD)

@app.post("/folders")
@login_required
def create_folder():
    name = request.form.get("name", "").strip()
    parent = request.form.get("parent_id", type=int)
    if not name or len(name) > 100:
        flash("Folder name must be between 1 and 100 characters.", "error")
    elif parent and not db().execute("SELECT id FROM folders WHERE id=? AND owner_id=?", (parent, g.user["id"])).fetchone():
        abort(404)
    else:
        try:
            db().execute("INSERT INTO folders(owner_id,name,parent_id,created_at) VALUES(?,?,?,?)", (g.user["id"],name,parent,now()))
            db().commit(); flash("Folder created.", "success")
        except sqlite3.IntegrityError:
            flash("A folder with that name already exists here.", "error")
    return redirect(url_for("dashboard", folder=parent) if parent else url_for("dashboard"))

@app.post("/upload")
@login_required
def upload():
    file = request.files.get("file")
    folder_id = request.form.get("folder_id", type=int)
    if not file or not file.filename:
        flash("Choose a file to upload.", "error")
    elif folder_id and not db().execute("SELECT id FROM folders WHERE id=? AND owner_id=?", (folder_id,g.user["id"])).fetchone():
        abort(404)
    else:
        name = secure_filename(file.filename)
        content = file.read(MAX_UPLOAD + 1)
        if len(content) > MAX_UPLOAD:
            flash(f"Files must be {MAX_UPLOAD // (1024*1024)} MB or smaller.", "error")
        elif usage(g.user["id"]) + len(content) > g.user["quota_bytes"]:
            flash("This upload would exceed your storage quota.", "error")
        elif not name:
            flash("That filename is not supported.", "error")
        else:
            key = uuid.uuid4().hex
            try:
                put_object(key, content, file.mimetype)
                db().execute("INSERT INTO files(owner_id,folder_id,name,object_key,size_bytes,content_type,created_at) VALUES(?,?,?,?,?,?,?)",
                    (g.user["id"],folder_id,name,key,len(content),file.mimetype,now()))
                db().commit(); flash("File uploaded.", "success")
            except Exception:
                remove_object(key); raise
    return redirect(url_for("dashboard", folder=folder_id) if folder_id else url_for("dashboard"))

@app.get("/files/<int:file_id>/download")
@login_required
def download(file_id):
    item = file_access(file_id)
    if STORAGE_BACKEND == "s3":
        obj = s3_client().get_object(Bucket=os.environ["S3_BUCKET"], Key=item["object_key"])
        return send_file(io.BytesIO(obj["Body"].read()), as_attachment=True, download_name=item["name"], mimetype=item["content_type"] or "application/octet-stream")
    path = OBJECTS / item["object_key"]
    if not path.is_file(): abort(404)
    return send_file(path, as_attachment=True, download_name=item["name"], mimetype=item["content_type"] or "application/octet-stream")

@app.post("/files/<int:file_id>/delete")
@login_required
def delete_file(file_id):
    item = file_access(file_id)
    if item["owner_id"] != g.user["id"] and item["permission"] != "editor": abort(403)
    db().execute("DELETE FROM files WHERE id=?", (file_id,)); db().commit()
    remove_object(item["object_key"])
    flash("File deleted.", "success")
    return redirect(url_for("dashboard"))

@app.post("/files/<int:file_id>/share")
@login_required
def share_file(file_id):
    item = file_access(file_id)
    if item["owner_id"] != g.user["id"]: abort(403)
    recipient = request.form.get("recipient_id", type=int)
    permission = request.form.get("permission")
    if not recipient or permission not in ("viewer", "editor") or recipient == g.user["id"]:
        flash("Choose another user and a valid permission.", "error")
    elif not db().execute("SELECT id FROM users WHERE id=?", (recipient,)).fetchone():
        flash("That account could not be found.", "error")
    else:
        db().execute("INSERT INTO shares(file_id,recipient_id,permission,created_at) VALUES(?,?,?,?) ON CONFLICT(file_id,recipient_id) DO UPDATE SET permission=excluded.permission,created_at=excluded.created_at",
            (file_id,recipient,permission,now())); db().commit()
        flash("Sharing permissions updated.", "success")
    return redirect(url_for("dashboard"))

def create_app():
    init_db()
    return app

if __name__ == "__main__":
    init_db()
    app.run(debug=os.getenv("FLASK_DEBUG", "false").lower() == "true")
