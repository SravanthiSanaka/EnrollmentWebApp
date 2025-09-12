# enrollment_flask.py
import os
from flask import Flask, request, render_template_string, redirect, url_for, session, flash
import pyodbc

# Load .env for local development (ignored if missing)
try:
    from dotenv import load_dotenv
    load_dotenv()
except Exception:
    pass

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "dev-secret-change-me")

# ----- Helpers -----
def must_get(name: str) -> str:
    v = os.environ.get(name)
    if not v:
        raise RuntimeError(
            f"Missing required environment variable: {name}. "
            f"Set it in a local .env for dev and in Azure App Settings for prod."
        )
    return v

def qualify_table(table_value: str) -> str:
    """
    Convert 'schema.table' or 'table' into '[schema].[table]' safely.
    Default schema = dbo if not provided.
    """
    if "." in table_value:
        schema, name = table_value.split(".", 1)
    else:
        schema, name = "dbo", table_value
    schema = schema.strip("[]")
    name = name.strip("[]")
    return f"[{schema}].[{name}]"

# ----- DB configuration -----
SERVER   = os.environ.get("AZURE_SQL_SERVER",   "tcp:farm02.database.windows.net,1433")
DATABASE = os.environ.get("AZURE_SQL_DATABASE", "EnrollmentDB")

# Use your existing table name by default (your DB shows this spelling)
TABLE_RAW = os.environ.get("AZURE_SQL_TABLE", "dbo.students_enrollement")
TABLE_Q   = qualify_table(TABLE_RAW)

UID = must_get("AZURE_SQL_UID")
PWD = must_get("AZURE_SQL_PWD")

# App login (can override via env)
APP_USER = os.environ.get("APP_USER", "sravanthi")
APP_PASS = os.environ.get("APP_PASS", "welcome")

# Wrap UID/PWD to allow special chars (; { } space) in ODBC
CONN_STR = (
    "Driver={ODBC Driver 18 for SQL Server};"
    f"Server={SERVER};Database={DATABASE};"
    f"Uid={{{UID}}};Pwd={{{PWD}}};"
    "Encrypt=yes;TrustServerCertificate=no;Connection Timeout=30;"
)

def get_db():
    return pyodbc.connect(CONN_STR)

# ---------- Templates ----------
TEMPLATE_LOGIN = """
<!doctype html>
<title>Login</title>
<style>
  body{font-family:system-ui,Segoe UI,Arial;margin:2rem}
  .card{max-width:420px;padding:1.25rem;border:1px solid #ddd;border-radius:12px}
  .row{margin:.5rem 0}
  input{width:100%;padding:.6rem;border:1px solid #bbb;border-radius:8px}
  button{padding:.6rem 1rem;border:0;border-radius:8px;cursor:pointer;background:#111;color:#fff}
  .flash{margin:.5rem 0;padding:.6rem;border-radius:8px}
  .error{background:#ffe8e8}
</style>
<h1>Login</h1>
<div class="card">
  {% with messages = get_flashed_messages(with_categories=true) %}
    {% for category, msg in messages %}
      <div class="flash {{category}}">{{ msg }}</div>
    {% endfor %}
  {% endwith %}
  <form method="post">
    <div class="row"><label>User name:</label><input name="username" required></div>
    <div class="row"><label>Password:</label><input name="password" type="password" required></div>
    <div class="row"><button type="submit">Submit</button></div>
  </form>
</div>
"""

TEMPLATE_ENROLL = """
<!doctype html>
<title>Enrollment</title>
<style>
  body{font-family:system-ui,Segoe UI,Arial;margin:2rem}
  .wrap{display:grid;gap:1.25rem;grid-template-columns:1fr 1fr}
  .card{padding:1rem;border:1px solid #ddd;border-radius:12px}
  input{width:100%;padding:.6rem;border:1px solid #bbb;border-radius:8px}
  button{padding:.6rem 1rem;border:0;border-radius:8px;cursor:pointer;background:#111;color:#fff}
  table{width:100%;border-collapse:collapse}
  th,td{padding:.5rem;border-bottom:1px solid #eee;text-align:left}
  .flash{padding:.6rem;border-radius:8px}
  .success{background:#e7f7ee}
  .error{background:#ffe8e8}
  .header{display:flex;justify-content:space-between;align-items:center}
  a{color:#111}
</style>

<div class="header">
  <h1>Enrollment</h1>
  <div>Welcome, <b>{{ user }}</b> &nbsp;|&nbsp; <a href="{{ url_for('logout') }}">Logout</a></div>
</div>

{% with messages = get_flashed_messages(with_categories=true) %}
  {% for category, msg in messages %}
    <div class="flash {{category}}">{{ msg }}</div>
  {% endfor %}
{% endwith %}

<h2>Add/Delete a member</h2>
<div class="wrap">
  <div class="card">
    <h3>Create</h3>
    <form method="post" action="{{ url_for('create') }}">
      <label>id:</label><input name="id" inputmode="numeric" required>
      <label>name:</label><input name="name" required>
      <div style="margin-top:.75rem"><button type="submit">Create</button></div>
    </form>
    <p style="font-size:.9rem;color:#333;margin-top:.75rem">
      Create succeeds only if neither the id nor the name already exist.
    </p>
  </div>

  <div class="card">
    <h3>Delete</h3>
    <form method="post" action="{{ url_for('delete') }}">
      <label>id:</label><input name="id" inputmode="numeric" required>
      <label>name:</label><input name="name" required>
      <div style="margin-top:.75rem"><button type="submit">Delete</button></div>
    </form>
    <p style="font-size:.9rem;color:#333;margin-top:.75rem">
      Deletes only if BOTH id and name match; otherwise "student not found".
    </p>
  </div>
</div>

<div class="card">
  <h3>Current Students</h3>
  <table>
    <thead><tr><th>id</th><th>name</th></tr></thead>
    <tbody>
      {% for s in students %}
        <tr><td>{{ s.id }}</td><td>{{ s.name }}</td></tr>
      {% else %}
        <tr><td colspan="2" style="color:#555">No students yet.</td></tr>
      {% endfor %}
    </tbody>
  </table>
</div>
"""

# ---------- Routes ----------
@app.route("/")
def index():
    return redirect(url_for("enrollment") if session.get("user") else url_for("login"))

@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        u = request.form.get("username", "").strip()
        p = request.form.get("password", "").strip()
        if u == APP_USER and p == APP_PASS:
            session["user"] = u
            return redirect(url_for("enrollment"))
        flash("Invalid username or password", "error")
    return render_template_string(TEMPLATE_LOGIN)

@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))

@app.route("/enrollment")
def enrollment():
    if not session.get("user"):
        return redirect(url_for("login"))
    students = []
    try:
        with get_db() as conn:
            with conn.cursor() as cur:
                cur.execute(f"SELECT student_id, student_name FROM {TABLE_Q} ORDER BY student_id;")
                students = [{"id": r[0], "name": r[1]} for r in cur.fetchall()]
    except Exception as e:
        flash(f"DB error: {e}", "error")
    return render_template_string(TEMPLATE_ENROLL, students=students, user=session["user"])

@app.route("/create", methods=["POST"])
def create():
    if not session.get("user"):
        return redirect(url_for("login"))
    sid = request.form.get("id", "").strip()
    name = request.form.get("name", "").strip()
    if not sid.isdigit() or not name:
        flash("Provide a numeric id and a non-empty name.", "error")
        return redirect(url_for("enrollment"))
    sid = int(sid)
    try:
        with get_db() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    f"SELECT COUNT(*) FROM {TABLE_Q} WHERE student_id = ? OR student_name = ?;",
                    (sid, name),
                )
                if cur.fetchone()[0]:
                    flash("ID or name already exists — not created.", "error")
                else:
                    cur.execute(
                        f"INSERT INTO {TABLE_Q} (student_id, student_name) VALUES (?, ?);",
                        (sid, name),
                    )
                    conn.commit()
                    flash("Student created.", "success")
    except Exception as e:
        flash(f"DB error: {e}", "error")
    return redirect(url_for("enrollment"))

@app.route("/delete", methods=["POST"])
def delete():
    if not session.get("user"):
        return redirect(url_for("login"))
    sid = request.form.get("id", "").strip()
    name = request.form.get("name", "").strip()
    if not sid.isdigit() or not name:
        flash("Provide a numeric id and a non-empty name.", "error")
        return redirect(url_for("enrollment"))
    sid = int(sid)
    try:
        with get_db() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    f"SELECT COUNT(*) FROM {TABLE_Q} WHERE student_id = ? AND student_name = ?;",
                    (sid, name),
                )
                if not cur.fetchone()[0]:
                    flash("student not found", "error")
                else:
                    cur.execute(
                        f"DELETE FROM {TABLE_Q} WHERE student_id = ? AND student_name = ?;",
                        (sid, name),
                    )
                    conn.commit()
                    flash("Student deleted.", "success")
    except Exception as e:
        flash(f"DB error: {e}", "error")
    return redirect(url_for("enrollment"))

@app.get("/healthz")
def health():
    try:
        with get_db() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT CONCAT(TABLE_SCHEMA,'.',TABLE_NAME) "
                    "FROM INFORMATION_SCHEMA.TABLES WHERE TABLE_TYPE='BASE TABLE';"
                )
                tables = [r[0] for r in cur.fetchall()]
        return {"ok": True, "using_table": TABLE_RAW, "qualified": TABLE_Q, "all_tables": tables}
    except Exception as e:
        return {"ok": False, "error": str(e)}, 500


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000, debug=True)
