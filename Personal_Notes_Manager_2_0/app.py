from functools import wraps
from datetime import datetime
import os
import sqlite3
import secrets

from flask import (
    Flask, render_template, request, redirect, url_for,
    flash, session, abort
)
from werkzeug.security import generate_password_hash, check_password_hash

BASE_DIR = os.path.abspath(os.path.dirname(__file__))
DATABASE = os.path.join(BASE_DIR, "notes.db")

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "change-this-secret-key-for-deployment")


def get_db_connection():
    conn = sqlite3.connect(DATABASE)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db():
    """Create tables and safely add newer columns to an older notes database."""
    conn = get_db_connection()

    conn.execute("""
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT NOT NULL UNIQUE,
            email TEXT NOT NULL UNIQUE,
            password TEXT NOT NULL,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        )
    """)

    conn.execute("""
        CREATE TABLE IF NOT EXISTS notes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL,
            content TEXT NOT NULL
        )
    """)

    existing_columns = {
        row["name"] for row in conn.execute("PRAGMA table_info(notes)").fetchall()
    }

    migrations = {
        "user_id": "INTEGER REFERENCES users(id) ON DELETE CASCADE",
        "category": "TEXT NOT NULL DEFAULT 'Personal'",
        "is_pinned": "INTEGER NOT NULL DEFAULT 0",
        "created_at": "TEXT",
        "updated_at": "TEXT",
    }

    for column, definition in migrations.items():
        if column not in existing_columns:
            conn.execute(f"ALTER TABLE notes ADD COLUMN {column} {definition}")

    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    conn.execute(
        "UPDATE notes SET created_at = COALESCE(created_at, ?), "
        "updated_at = COALESCE(updated_at, ?)",
        (now, now),
    )

    # Preserve older notes by assigning unowned notes to the first account
    # when an account exists. New accounts never see another user's notes.
    first_user = conn.execute("SELECT id FROM users ORDER BY id LIMIT 1").fetchone()
    if first_user:
        conn.execute(
            "UPDATE notes SET user_id = ? WHERE user_id IS NULL",
            (first_user["id"],),
        )

    conn.commit()
    conn.close()


def login_required(view):
    @wraps(view)
    def wrapped_view(**kwargs):
        if "user_id" not in session:
            flash("Please log in to continue.", "error")
            return redirect(url_for("login"))
        return view(**kwargs)
    return wrapped_view


def owned_note(conn, note_id):
    note = conn.execute(
        "SELECT * FROM notes WHERE id = ? AND user_id = ?",
        (note_id, session["user_id"]),
    ).fetchone()
    if note is None:
        abort(404)
    return note


@app.route("/")
@login_required
def home():
    search = request.args.get("search", "").strip()
    category = request.args.get("category", "").strip()
    user_id = session["user_id"]

    query = "SELECT * FROM notes WHERE user_id = ?"
    params = [user_id]

    if search:
        query += " AND (title LIKE ? OR content LIKE ?)"
        params.extend([f"%{search}%", f"%{search}%"])

    if category:
        query += " AND category = ?"
        params.append(category)

    query += " ORDER BY is_pinned DESC, id DESC"

    conn = get_db_connection()
    notes = conn.execute(query, params).fetchall()

    total_notes = conn.execute(
        "SELECT COUNT(*) FROM notes WHERE user_id = ?", (user_id,)
    ).fetchone()[0]
    pinned_notes = conn.execute(
        "SELECT COUNT(*) FROM notes WHERE user_id = ? AND is_pinned = 1",
        (user_id,),
    ).fetchone()[0]
    categories = conn.execute(
        "SELECT DISTINCT category FROM notes WHERE user_id = ? ORDER BY category",
        (user_id,),
    ).fetchall()
    conn.close()

    return render_template(
        "index.html",
        notes=notes,
        total_notes=total_notes,
        pinned_notes=pinned_notes,
        categories=categories,
        search=search,
        selected_category=category,
        edit_note=None,
    )


@app.route("/register", methods=["GET", "POST"])
def register():
    if "user_id" in session:
        return redirect(url_for("home"))

    if request.method == "POST":
        username = request.form.get("username", "").strip()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")

        if not username or not email or not password:
            flash("Please fill in every field.", "error")
            return redirect(url_for("register"))
        if len(username) < 3:
            flash("Username must contain at least 3 characters.", "error")
            return redirect(url_for("register"))
        if len(password) < 6:
            flash("Password must contain at least 6 characters.", "error")
            return redirect(url_for("register"))

        conn = get_db_connection()
        try:
            conn.execute(
                "INSERT INTO users (username, email, password) VALUES (?, ?, ?)",
                (username, email, generate_password_hash(password)),
            )
            conn.commit()
            flash("Account created. You can now log in.", "success")
            return redirect(url_for("login"))
        except sqlite3.IntegrityError:
            flash("That username or email is already registered.", "error")
            return redirect(url_for("register"))
        finally:
            conn.close()

    return render_template("register.html")


@app.route("/login", methods=["GET", "POST"])
def login():
    if "user_id" in session:
        return redirect(url_for("home"))

    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")

        conn = get_db_connection()
        user = conn.execute(
            "SELECT * FROM users WHERE email = ?", (email,)
        ).fetchone()
        conn.close()

        if user and check_password_hash(user["password"], password):
            session.clear()
            session["user_id"] = user["id"]
            session["username"] = user["username"]
            session["csrf_token"] = secrets.token_hex(32)
            flash("Welcome back!", "success")
            return redirect(url_for("home"))

        flash("Email or password is incorrect.", "error")
        return redirect(url_for("login"))

    return render_template("login.html")


@app.route("/logout", methods=["POST"])
@login_required
def logout():
    session.clear()
    flash("You have logged out.", "success")
    return redirect(url_for("login"))


@app.before_request
def protect_post_requests():
    # Simple session-based CSRF check for authenticated form submissions.
    if request.method == "POST" and request.endpoint not in {"login", "register"}:
        expected = session.get("csrf_token")
        supplied = request.form.get("csrf_token")
        if not expected or not supplied or not secrets.compare_digest(expected, supplied):
            abort(400, description="Invalid or missing security token. Refresh and try again.")


@app.context_processor
def inject_template_values():
    return {"csrf_token": session.get("csrf_token", "")}


@app.route("/add_note", methods=["POST"])
@login_required
def add_note():
    title = request.form.get("title", "").strip()
    content = request.form.get("content", "").strip()
    category = request.form.get("category", "Personal").strip() or "Personal"

    if not title or not content:
        flash("Title and note content are required.", "error")
        return redirect(url_for("home"))

    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    conn = get_db_connection()
    conn.execute(
        """INSERT INTO notes
           (title, content, user_id, category, is_pinned, created_at, updated_at)
           VALUES (?, ?, ?, ?, 0, ?, ?)""",
        (title, content, session["user_id"], category, now, now),
    )
    conn.commit()
    conn.close()
    flash("Note saved successfully.", "success")
    return redirect(url_for("home"))


@app.route("/edit_note/<int:note_id>")
@login_required
def edit_note(note_id):
    conn = get_db_connection()
    selected = owned_note(conn, note_id)
    notes = conn.execute(
        "SELECT * FROM notes WHERE user_id = ? ORDER BY is_pinned DESC, id DESC",
        (session["user_id"],),
    ).fetchall()
    total = len(notes)
    pinned = sum(note["is_pinned"] for note in notes)
    categories = conn.execute(
        "SELECT DISTINCT category FROM notes WHERE user_id = ? ORDER BY category",
        (session["user_id"],),
    ).fetchall()
    conn.close()
    return render_template(
        "index.html", notes=notes, total_notes=total, pinned_notes=pinned,
        categories=categories, search="", selected_category="",
        edit_note=selected,
    )


@app.route("/update_note/<int:note_id>", methods=["POST"])
@login_required
def update_note(note_id):
    title = request.form.get("title", "").strip()
    content = request.form.get("content", "").strip()
    category = request.form.get("category", "Personal").strip() or "Personal"

    if not title or not content:
        flash("Title and note content cannot be empty.", "error")
        return redirect(url_for("edit_note", note_id=note_id))

    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    conn = get_db_connection()
    owned_note(conn, note_id)
    conn.execute(
        """UPDATE notes SET title = ?, content = ?, category = ?, updated_at = ?
           WHERE id = ? AND user_id = ?""",
        (title, content, category, now, note_id, session["user_id"]),
    )
    conn.commit()
    conn.close()
    flash("Note updated successfully.", "success")
    return redirect(url_for("home"))


@app.route("/delete_note/<int:note_id>", methods=["POST"])
@login_required
def delete_note(note_id):
    conn = get_db_connection()
    owned_note(conn, note_id)
    conn.execute(
        "DELETE FROM notes WHERE id = ? AND user_id = ?",
        (note_id, session["user_id"]),
    )
    conn.commit()
    conn.close()
    flash("Note deleted.", "success")
    return redirect(url_for("home"))


@app.route("/pin_note/<int:note_id>", methods=["POST"])
@login_required
def pin_note(note_id):
    conn = get_db_connection()
    note = owned_note(conn, note_id)
    new_value = 0 if note["is_pinned"] else 1
    conn.execute(
        "UPDATE notes SET is_pinned = ?, updated_at = ? WHERE id = ? AND user_id = ?",
        (new_value, datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
         note_id, session["user_id"]),
    )
    conn.commit()
    conn.close()
    flash("Note pin updated.", "success")
    return redirect(url_for("home"))


@app.route("/profile", methods=["GET", "POST"])
@login_required
def profile():
    conn = get_db_connection()
    user = conn.execute(
        "SELECT id, username, email, created_at FROM users WHERE id = ?",
        (session["user_id"],),
    ).fetchone()

    if request.method == "POST":
        username = request.form.get("username", "").strip()
        email = request.form.get("email", "").strip().lower()
        current_password = request.form.get("current_password", "")
        new_password = request.form.get("new_password", "")

        stored = conn.execute(
            "SELECT password FROM users WHERE id = ?", (session["user_id"],)
        ).fetchone()

        if not username or not email:
            flash("Username and email are required.", "error")
        elif not check_password_hash(stored["password"], current_password):
            flash("Current password is incorrect.", "error")
        elif new_password and len(new_password) < 6:
            flash("New password must contain at least 6 characters.", "error")
        else:
            try:
                if new_password:
                    conn.execute(
                        "UPDATE users SET username = ?, email = ?, password = ? WHERE id = ?",
                        (username, email, generate_password_hash(new_password), session["user_id"]),
                    )
                else:
                    conn.execute(
                        "UPDATE users SET username = ?, email = ? WHERE id = ?",
                        (username, email, session["user_id"]),
                    )
                conn.commit()
                session["username"] = username
                flash("Profile updated successfully.", "success")
                conn.close()
                return redirect(url_for("profile"))
            except sqlite3.IntegrityError:
                flash("That username or email is already in use.", "error")

        user = conn.execute(
            "SELECT id, username, email, created_at FROM users WHERE id = ?",
            (session["user_id"],),
        ).fetchone()

    conn.close()
    return render_template("profile.html", user=user)


@app.errorhandler(404)
def not_found(error):
    return render_template("error.html", code=404, message="Page or note not found."), 404


@app.errorhandler(400)
def bad_request(error):
    return render_template("error.html", code=400, message="Invalid form submission. Refresh the page and try again."), 400


if __name__ == "__main__":
    init_db()
    app.run(debug=True)
