"""Generator Rental Manager: Flask backend."""
import os
import secrets
from datetime import datetime, timedelta
from functools import wraps

import click
from flask import Flask, jsonify, redirect, render_template, request, session, url_for
from werkzeug.security import check_password_hash, generate_password_hash

import db

SHIFTS = ("Morning", "Evening", "Full Day")


def load_secret_key(instance_path):
    """Use SECRET_KEY from the environment, otherwise create one once and keep it in a file."""
    if os.environ.get("SECRET_KEY"):
        return os.environ["SECRET_KEY"]
    path = os.path.join(instance_path, "secret_key")
    if not os.path.exists(path):
        with open(path, "w") as f:
            f.write(secrets.token_hex(32))
    with open(path) as f:
        return f.read().strip()


app = Flask(__name__, instance_relative_config=True)
os.makedirs(app.instance_path, exist_ok=True)
app.config.update(
    SECRET_KEY=load_secret_key(app.instance_path),
    DATABASE=os.path.join(app.instance_path, "rental.db"),
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    SESSION_COOKIE_SECURE=os.environ.get("PRODUCTION") == "1",  # set PRODUCTION=1 when using https
    PERMANENT_SESSION_LIFETIME=timedelta(days=30),
)
db.init_app(app)


# --------------------------------------------------------------------------- errors
class ApiError(Exception):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.message, self.status = message, status


@app.errorhandler(ApiError)
def handle_api_error(e):
    return jsonify(error=e.message), e.status


# --------------------------------------------------------------------------- security
@app.before_request
def block_cross_site_writes():
    """A browser on another website cannot add this header, which stops forged requests."""
    if request.method in ("POST", "PUT", "DELETE") and request.path.startswith("/api/"):
        if request.headers.get("X-Requested-With") != "fetch":
            return jsonify(error="Request blocked."), 403


def login_required(view):
    @wraps(view)
    def wrapper(*args, **kwargs):
        if "user_id" not in session:
            if request.path.startswith("/api/"):
                return jsonify(error="Please sign in again."), 401
            return redirect(url_for("login"))
        return view(*args, **kwargs)
    return wrapper


def admin_required(view):
    @wraps(view)
    @login_required
    def wrapper(*args, **kwargs):
        if session.get("role") != "admin":
            return jsonify(error="Only the owner can do this."), 403
        return view(*args, **kwargs)
    return wrapper


# --------------------------------------------------------------------------- pages
@app.route("/")
@login_required
def index():
    return render_template("index.html", email=session["email"], role=session["role"])


@app.route("/login", methods=["GET", "POST"])
def login():
    error = None
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        user = db.get_db().execute("SELECT * FROM users WHERE email = ?", (email,)).fetchone()
        if user and check_password_hash(user["password_hash"], password):
            session.clear()
            session.permanent = True
            session.update(user_id=user["id"], email=user["email"], role=user["role"])
            return redirect(url_for("index"))
        error = "Wrong email or password."
    return render_template("login.html", error=error)


@app.route("/logout", methods=["POST"])
def logout():
    session.clear()
    return redirect(url_for("login"))


# --------------------------------------------------------------------------- helpers
def booking_dict(row):
    return {
        "id": row["id"],
        "client_name": row["client_name"],
        "phone": row["phone"],
        "date": row["date"],
        "day": datetime.strptime(row["date"], "%Y-%m-%d").strftime("%A"),
        "shift": row["shift"],
        "generator_id": row["generator_id"],
        "generator": row["generator"],
        "rent": row["rent"],
        "paid": row["paid"],
        "left": row["rent"] - row["paid"],
    }


BOOKING_SELECT = """
    SELECT b.*, g.name AS generator
    FROM bookings b JOIN generators g ON g.id = b.generator_id
"""


def get_booking(conn, booking_id):
    row = conn.execute(BOOKING_SELECT + " WHERE b.id = ?", (booking_id,)).fetchone()
    if row is None:
        raise ApiError("Booking not found.", 404)
    return row


def find_clash(conn, generator_id, date, shift, exclude_id=0):
    """Same generator + same date, and the shifts overlap (Full Day overlaps everything)."""
    return conn.execute(
        BOOKING_SELECT + """
        WHERE b.generator_id = ? AND b.date = ? AND b.id != ?
          AND (b.shift = ? OR b.shift = 'Full Day' OR ? = 'Full Day')
        LIMIT 1""",
        (generator_id, date, exclude_id, shift, shift),
    ).fetchone()


def clash_message(clash):
    return (f"Already booked: {clash['generator']} on {clash['date']} "
            f"({clash['shift']}) for {clash['client_name']}.")


def to_int(value, field):
    try:
        number = int(float(value))
    except (TypeError, ValueError):
        raise ApiError(f"{field} must be a number.")
    return number


def clean_booking(data):
    if not isinstance(data, dict):
        raise ApiError("Invalid data.")
    name = str(data.get("client_name", "")).strip()
    phone = str(data.get("phone", "")).strip()
    date = str(data.get("date", "")).strip()
    shift = data.get("shift")
    if not name:
        raise ApiError("Client name is required.")
    if len(name) > 100 or len(phone) > 30:
        raise ApiError("Name or phone is too long.")
    try:
        datetime.strptime(date, "%Y-%m-%d")
    except ValueError:
        raise ApiError("Please choose a valid date.")
    if shift not in SHIFTS:
        raise ApiError("Please choose Morning, Evening or Full Day.")
    generator_id = to_int(data.get("generator_id"), "Generator")
    rent = to_int(data.get("rent"), "Rent")
    paid = to_int(data.get("paid", 0), "Money received")
    if rent <= 0:
        raise ApiError("Rent must be more than 0.")
    if paid < 0:
        raise ApiError("Money received can't be negative.")
    if paid > rent:
        raise ApiError("Money received can't be more than the rent.")
    return dict(client_name=name, phone=phone, date=date, shift=shift,
                generator_id=generator_id, rent=rent, paid=paid)


def ensure_generator(conn, generator_id):
    if conn.execute("SELECT 1 FROM generators WHERE id = ?", (generator_id,)).fetchone() is None:
        raise ApiError("That generator doesn't exist.")


# --------------------------------------------------------------------------- bookings API
@app.get("/api/bookings")
@login_required
def list_bookings():
    rows = db.get_db().execute(BOOKING_SELECT + " ORDER BY b.date DESC, b.id DESC").fetchall()
    return jsonify([booking_dict(r) for r in rows])


@app.post("/api/bookings")
@login_required
def create_booking():
    d = clean_booking(request.get_json(silent=True))
    with db.transaction() as conn:
        ensure_generator(conn, d["generator_id"])
        clash = find_clash(conn, d["generator_id"], d["date"], d["shift"])
        if clash:
            raise ApiError(clash_message(clash), 409)
        cur = conn.execute(
            """INSERT INTO bookings (client_name, phone, date, shift, generator_id, rent, paid)
               VALUES (:client_name, :phone, :date, :shift, :generator_id, :rent, :paid)""", d)
        row = get_booking(conn, cur.lastrowid)
    return jsonify(booking_dict(row)), 201


@app.put("/api/bookings/<int:booking_id>")
@login_required
def update_booking(booking_id):
    d = clean_booking(request.get_json(silent=True))
    with db.transaction() as conn:
        get_booking(conn, booking_id)
        ensure_generator(conn, d["generator_id"])
        clash = find_clash(conn, d["generator_id"], d["date"], d["shift"], exclude_id=booking_id)
        if clash:
            raise ApiError(clash_message(clash), 409)
        conn.execute(
            """UPDATE bookings SET client_name=:client_name, phone=:phone, date=:date, shift=:shift,
               generator_id=:generator_id, rent=:rent, paid=:paid WHERE id=:id""",
            dict(d, id=booking_id))
        row = get_booking(conn, booking_id)
    return jsonify(booking_dict(row))


@app.delete("/api/bookings/<int:booking_id>")
@admin_required
def delete_booking(booking_id):
    with db.transaction() as conn:
        get_booking(conn, booking_id)
        conn.execute("DELETE FROM bookings WHERE id = ?", (booking_id,))
    return jsonify(ok=True)


@app.post("/api/bookings/<int:booking_id>/payment")
@login_required
def add_payment(booking_id):
    data = request.get_json(silent=True) or {}
    amount = to_int(data.get("amount"), "Amount")
    if amount <= 0:
        raise ApiError("Enter an amount more than 0.")
    with db.transaction() as conn:
        row = get_booking(conn, booking_id)
        if row["paid"] + amount > row["rent"]:
            raise ApiError(f"Only ₹{row['rent'] - row['paid']} is left to pay on this booking.")
        conn.execute("UPDATE bookings SET paid = paid + ? WHERE id = ?", (amount, booking_id))
        row = get_booking(conn, booking_id)
    return jsonify(booking_dict(row))


@app.get("/api/check")
@login_required
def check_availability():
    """Live 'is this generator free?' check used by the booking form."""
    generator_id = request.args.get("generator_id", type=int)
    date = request.args.get("date", "")
    shift = request.args.get("shift", "")
    exclude_id = request.args.get("exclude_id", default=0, type=int)
    if not generator_id or shift not in SHIFTS:
        return jsonify(free=True)
    try:
        datetime.strptime(date, "%Y-%m-%d")
    except ValueError:
        return jsonify(free=True)
    clash = find_clash(db.get_db(), generator_id, date, shift, exclude_id)
    if clash:
        return jsonify(free=False, message=clash_message(clash))
    return jsonify(free=True)


@app.get("/api/pending")
@login_required
def pending():
    conn = db.get_db()
    clients = conn.execute(
        """SELECT MIN(client_name) AS client, COUNT(*) AS bookings, SUM(rent - paid) AS due
           FROM bookings WHERE rent > paid
           GROUP BY LOWER(TRIM(client_name)) ORDER BY due DESC""").fetchall()
    total = conn.execute("SELECT COALESCE(SUM(rent - paid), 0) FROM bookings").fetchone()[0]
    return jsonify(clients=[dict(c) for c in clients], total=total)


# --------------------------------------------------------------------------- generators API
@app.get("/api/generators")
@login_required
def list_generators():
    rows = db.get_db().execute("SELECT id, name FROM generators ORDER BY name").fetchall()
    return jsonify([dict(r) for r in rows])


@app.post("/api/generators")
@login_required
def add_generator():
    name = str((request.get_json(silent=True) or {}).get("name", "")).strip()
    if not name or len(name) > 80:
        raise ApiError("Enter a generator name.")
    with db.transaction() as conn:
        if conn.execute("SELECT 1 FROM generators WHERE LOWER(name) = LOWER(?)", (name,)).fetchone():
            raise ApiError("That generator already exists.", 409)
        cur = conn.execute("INSERT INTO generators (name) VALUES (?)", (name,))
    return jsonify(id=cur.lastrowid, name=name), 201


@app.delete("/api/generators/<int:generator_id>")
@admin_required
def delete_generator(generator_id):
    with db.transaction() as conn:
        if conn.execute("SELECT 1 FROM bookings WHERE generator_id = ?", (generator_id,)).fetchone():
            raise ApiError("This generator has bookings, so it can't be removed.", 409)
        conn.execute("DELETE FROM generators WHERE id = ?", (generator_id,))
    return jsonify(ok=True)


# --------------------------------------------------------------------------- command line
@app.cli.command("create-user")
@click.argument("email")
@click.option("--role", type=click.Choice(["admin", "staff"]), default="staff", show_default=True)
@click.option("--password", prompt=True, hide_input=True, confirmation_prompt=True)
def create_user(email, role, password):
    """Create (or reset the password of) a login. Example: flask --app app create-user me@mail.com --role admin"""
    email = email.strip().lower()
    if len(password) < 6:
        raise click.ClickException("Password must be at least 6 characters.")
    conn = db.get_db()
    conn.execute(
        """INSERT INTO users (email, password_hash, role) VALUES (?, ?, ?)
           ON CONFLICT(email) DO UPDATE SET password_hash = excluded.password_hash, role = excluded.role""",
        (email, generate_password_hash(password), role))
    click.echo(f"Saved {role} login for {email}")


@app.cli.command("list-users")
def list_users():
    """Show all logins."""
    for u in db.get_db().execute("SELECT email, role FROM users ORDER BY role, email"):
        click.echo(f"{u['role']:6}  {u['email']}")


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5000, debug=False)
