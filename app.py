"""
Harvard Hinge: a matchmaking app for Harvard students.

Features:
  1. The daily like. Send one like a day (with an optional note) to anyone,
     found on the Search tab. They can chat back (text, GIFs, voice messages,
     voice calls, date plans), but the admirer stays anonymous until they
     reveal themselves, or until it's mutual (a match reveals both).
  2. Weekly matching. A three-question weekly quiz, combined with the
     personality quiz and preferences test everyone takes at sign-up, pairs
     each person with their most compatible match (see compat.py, match.py).
  3. Recommendations. The home page suggests people based on compatibility
     and on who the user has shown interest in.

AI citation: this file was generated with the help of Claude (Anthropic).
The register/login/logout routes follow the structure of CS50's Finance.
"""

import hashlib
import os
from datetime import date, datetime, timedelta, timezone
import secrets
import threading
from functools import wraps
from urllib.parse import quote

from cs50 import SQL
from flask import (
    Flask, Response, abort, flash, g, has_request_context, jsonify, redirect, render_template, request,
    send_from_directory, session, url_for,
)
from flask_session import Session
from werkzeug.middleware.proxy_fix import ProxyFix
from werkzeug.security import check_password_hash, generate_password_hash

from compat import compatibility, load_people, load_weekly, recommend, shared_interests
from dates import date_ideas
from helpers import (
    GENDERS, GIFS, HASH_METHOD, HIDEABLE, SEEKING, THEMES, TIMEZONE, current_week, is_compatible,
    is_harvard_email, local_date, login_required, now, public_view, today, yesterday,
)
from questions import (
    ALL_CONCENTRATIONS, AREAS, BELIEFS, DIMENSIONS, HEIGHTS, MBTI_ITEMS, POLITICS,
    VALUE_ITEMS, ZODIAC, ZODIAC_SYMBOL, format_height, get_weekly_questions, score_mbti,
)
import gcal
import harvardkey
import invites
import push
import spotify
import match as weekly_matching
from interests import (SOURCES, clean_username, import_feed, load_interests, save_items, strava_activities,
                       strava_authorization_url, strava_configured, strava_connect)

app = Flask(__name__)

# cs50.dev serves the app over https through a proxy; this lets url_for()
# build correct https:// links (needed for the Google sign-in callback).
app.wsgi_app = ProxyFix(app.wsgi_app, x_proto=1, x_host=1)

# ---------------------------------------------------------------------------
# Beta mode: real Harvard students and the demo, side by side.
#
# Without BETA=1 (a local copy, cs50.dev, the free demo link) there is one
# world: hinge.db, filled with fake students by seed.py, which the demo
# resets at every demo login.
#
# With BETA=1 there are two worlds that never meet:
#   - the demo world: hinge.db and uploads/ as above. "Try the demo" and
#     the fake students' email-and-password logins use it, and it still
#     resets at every demo login.
#   - the real world: beta.db and beta_uploads/ in DATA_DIR (put that on
#     a persistent disk). Only people who sign in with HarvardKey are here,
#     so they only ever see real students, and nothing ever resets it.
# Each browser's session remembers its world (session["world"]), and `db`
# (WorldDB below) sends every query to that world's database.
# ---------------------------------------------------------------------------
BETA = os.environ.get("BETA") == "1"
DATA_DIR = os.environ.get("DATA_DIR") or app.root_path
DEMO_DB = os.path.join(app.root_path, "hinge.db")
REAL_DB = os.path.join(DATA_DIR, "beta.db")


def world():
    """"demo" or "real": which world this request belongs to."""
    if not BETA:
        return "demo"
    if has_request_context():
        return session.get("world", "real")
    return "real"


# Store sessions on the server's filesystem (as in Finance), not in cookies.
# In beta mode they live in DATA_DIR too, so people stay signed in across deploys.
app.config["SESSION_PERMANENT"] = False
app.config["SESSION_TYPE"] = "filesystem"
if BETA:
    app.config["SESSION_FILE_DIR"] = os.path.join(DATA_DIR, "flask_session")
# Browsers may reuse CSS, scripts, and images in static/ for 10 minutes
# instead of asking for them again on every page.
app.config["SEND_FILE_MAX_AGE_DEFAULT"] = 600
Session(app)

# Photos are saved here, outside static/, so they're only served through
# the /photo route, which checks that the viewer is logged in and that the
# owner hasn't hidden their photo.
# Each world has its own folder (see "Beta mode" above).
DEMO_UPLOADS = os.path.join(app.root_path, "uploads")
REAL_UPLOADS = os.path.join(DATA_DIR, "beta_uploads")
for folder in [DEMO_UPLOADS] + ([REAL_UPLOADS] if BETA else []):
    os.makedirs(os.path.join(folder, "voice"), exist_ok=True)
app.config["MAX_CONTENT_LENGTH"] = 5 * 1024 * 1024  # reject uploads over 5 MB


def uploads_folder():
    """This request's world's folder of photos (and voice/ for voice messages)."""
    return REAL_UPLOADS if world() == "real" else DEMO_UPLOADS


def voice_folder():
    return os.path.join(uploads_folder(), "voice")


if BETA and not os.path.exists(REAL_DB):
    # The real world starts empty: just the tables, no fake students.
    import sqlite3
    with open(os.path.join(app.root_path, "schema.sql")) as f, sqlite3.connect(REAL_DB) as fresh:
        fresh.executescript(f.read())


class WorldDB:
    """Looks like cs50's SQL (db.execute(...)) but runs each query on this
    request's world's database (see "Beta mode" above)."""

    def __init__(self):
        self.demo = SQL(f"sqlite:///{DEMO_DB}")
        self.real = SQL(f"sqlite:///{REAL_DB}") if BETA else None

    def current(self):
        """This request's world's database itself (for work done in a
        background thread, which has no request to tell the world by)."""
        return self.real if world() == "real" else self.demo

    def execute(self, sql, *args, **kwargs):
        return self.current().execute(sql, *args, **kwargs)


def upgrade_database(path):
    """Add tables that were added to schema.sql after a database was made
    (everything from "-- Push notifications" on, written as IF NOT EXISTS),
    so a real database keeps its data across updates."""
    import sqlite3
    with open(os.path.join(app.root_path, "schema.sql")) as f:
        schema = f.read()
    with sqlite3.connect(path) as connection:
        connection.executescript(schema[schema.index("-- Push notifications"):])


for path in [DEMO_DB] + ([REAL_DB] if BETA else []):
    if os.path.exists(path):
        upgrade_database(path)

db = WorldDB()

MAX_NOTE_LENGTH = 280
MAX_STATUS_LENGTH = 60     # Instagram-style notes on the Roster
STATUS_HOURS = 24          # ...which disappear after a day
MAX_MESSAGE_LENGTH = 1000
MAX_FREE_RESPONSE = 500
MAX_ABOUT_LENGTH = 500

# Where each unfinished sign-up step lives (see users.setup_step).
SETUP_ROUTES = {0: "/setup/profile", 1: "/setup/preferences", 2: "/setup/personality"}
SETUP_DONE = 3
DEMO_EMAIL = "demo@college.harvard.edu"   # the seeded demo account ("Try the demo")

# Make these available in every template.
app.jinja_env.globals.update(format_height=format_height, POLITICS=POLITICS, beta=BETA)


def on_air(user_id):
    """True if user_id is listening to something right now on a Spotify they
    show (avatars get a crimson aura). Looked up once per page, not per picture."""
    if "listening_now" not in g:
        g.listening_now = spotify.listening_now(db)
    return user_id in g.listening_now


app.jinja_env.globals["on_air"] = on_air



@app.template_filter("friendly_date")
def friendly_date(day):
    """'2026-12-05' -> 'Today', 'Yesterday', or 'Dec 3'."""
    if day == today():
        return "Today"
    if day == yesterday():
        return "Yesterday"
    d = date.fromisoformat(day)
    return f"{d:%b} {d.day}"


@app.template_filter("week_label")
def week_label(week):
    """'2026-W49' -> 'Week of Nov 30' (the Monday that week starts)."""
    year, number = week.split("-W")
    monday = date.fromisocalendar(int(year), int(number), 1)
    return f"Week of {monday:%b} {monday.day}"


@app.after_request
def after_request(response):
    """Don't cache responses, so pages always show current data."""
    response.headers["Cache-Control"] = "no-cache, no-store, must-revalidate"
    response.headers["Expires"] = 0
    response.headers["Pragma"] = "no-cache"
    return response


@app.before_request
def load_user():
    """Look up the logged-in user once per request and keep it in g.user."""
    g.user = None
    if session.get("user_id"):
        rows = db.execute("SELECT * FROM users WHERE id = ?", session["user_id"])
        if rows and session.get("stamp") == login_stamp(rows[0]["hash"]):
            g.user = rows[0]
        else:
            # The account is gone, or it isn't the account they logged in to:
            # re-seeding makes a new demo account with a new password hash, so
            # an old login ends and the home page shows again.
            session.clear()


def log_in(user_id):
    """Start a fresh session for user_id, stamped with their password hash."""
    here = session.get("world")
    session.clear()
    if here:
        session["world"] = here   # which database this account is in (see "Beta mode")
    session["user_id"] = user_id
    session["stamp"] = login_stamp(db.execute("SELECT hash FROM users WHERE id = ?", user_id)[0]["hash"])


def login_stamp(password_hash):
    """A short fingerprint of a password hash (never the hash itself)."""
    return hashlib.sha256(password_hash.encode()).hexdigest()[:16]


# Pages that are never wrapped in the listening shell (files, sign-in redirects, JSON).
# Date ideas in the chat's date planner: classic Harvard Square spots.
DATE_SPOTS = ["Tatte in Harvard Square", "Felipe's Taqueria", "Pinocchio's Pizza", "Cafe Gato Rojo",
              "Mr. Bartley's", "Toscanini's", "Harvard Art Museums", "a walk along the Charles"]

SHELL_SKIP = ("/auth/", "/demo", "/static/", "/photo/", "/voice/", "/date/", "/spotify/", "/calendar/", "/strava/", "/listen/",
              "/logout", "/login", "/register", "/people.json", "/notifications/", "/calls/")


@app.before_request
def listening_shell():
    """While you're listening along with someone, keep the music playing as
    you move around the app. A whole new page would reload Spotify's player
    and stop the song, so top-level page loads get a small "shell" instead:
    the listen-along bar, plus the real page in a full-screen frame below it.
    Moving between pages then only reloads the frame. Browsers mark top-level
    page loads with the header Sec-Fetch-Dest: document (frames say iframe)."""
    if (request.method != "GET" or request.headers.get("Sec-Fetch-Dest") != "document"
            or not g.user or g.user["setup_step"] < 3 or request.args.get("embed") == "1"
            or request.path.startswith(SHELL_SKIP)):
        return None
    host = listening_host(g.user["id"])
    if host is None:
        return None
    src = request.full_path.rstrip("?")
    return render_template("shell.html", src=src, listening_with=host)


def setup_required(f):
    """Like login_required, but also sends users who haven't finished
    sign-up back to the step they're on."""

    @wraps(f)
    def decorated_function(*args, **kwargs):
        if g.user is None:
            return redirect("/login")
        if g.user["setup_step"] < SETUP_DONE:
            return redirect(SETUP_ROUTES[g.user["setup_step"]])
        # New users see the welcome walkthrough once before anything else.
        if not g.user["onboarded"] and request.endpoint != "welcome":
            return redirect("/welcome")
        return f(*args, **kwargs)

    return decorated_function


@app.errorhandler(413)
def too_large(error):
    flash("That photo is too big. Please upload one under 5 MB.", "danger")
    return redirect(request.path)


# ---------------------------------------------------------------------------
# Small helpers used by several routes
# ---------------------------------------------------------------------------

def matching_has_run(week):
    """True if match.py has already run for this week (so the quiz is closed)."""
    return bool(db.execute("SELECT 1 FROM match_runs WHERE week = ?", week))


def count_received(user_id, day=None):
    """How many notes user_id has received: on one day, or ever if day is None."""
    if day:
        return db.execute("SELECT COUNT(*) AS n FROM notes WHERE recipient_id = ? AND sent_on = ? AND kind = 'like'",
                          user_id, day)[0]["n"]
    return db.execute("SELECT COUNT(*) AS n FROM notes WHERE recipient_id = ? AND kind = 'like'", user_id)[0]["n"]


def count_dates(user_id):
    """How many dates user_id has planned: date invites (in any of their chats)
    that were accepted."""
    return db.execute(
        """SELECT COUNT(*) AS n FROM messages JOIN notes ON notes.id = messages.note_id
           WHERE messages.kind = 'date' AND messages.date_status = 'accepted'
             AND (notes.sender_id = ? OR notes.recipient_id = ?)""", user_id, user_id)[0]["n"]


def note_sent_today(user_id):
    """Today's note from user_id (with recipient name), or None."""
    rows = db.execute(
        """
        SELECT notes.id, notes.recipient_id, users.name FROM notes JOIN users ON users.id = notes.recipient_id
        WHERE notes.sender_id = ? AND notes.sent_on = ? AND notes.kind = 'like'
        """,
        user_id, today(),
    )
    return rows[0] if rows else None


def save_photo(file, user_id):
    """Save an uploaded image to uploads/ and return its new filename.

    Returns None if the file isn't a JPEG, PNG, or WebP. We check the file's
    first bytes (its "magic number") rather than trusting the filename, so a
    renamed non-image can't get through.
    """
    header = file.stream.read(12)
    file.stream.seek(0)
    if header[:3] == b"\xff\xd8\xff":
        extension = "jpg"
    elif header[:8] == b"\x89PNG\r\n\x1a\n":
        extension = "png"
    elif header[:4] == b"RIFF" and header[8:12] == b"WEBP":
        extension = "webp"
    else:
        return None

    # A random filename means nobody can guess other users' photo URLs, and
    # it never contains anything from the user's original filename.
    filename = f"{user_id}-{secrets.token_hex(8)}.{extension}"
    file.save(os.path.join(uploads_folder(), filename))
    return filename


def int_in(value, low, high):
    """Return value as an int if it's a whole number in [low, high], else None."""
    try:
        number = int(value)
    except (TypeError, ValueError):
        return None
    return number if low <= number <= high else None


# ---------------------------------------------------------------------------
# Accounts
# ---------------------------------------------------------------------------

@app.route("/register", methods=["GET", "POST"])
def register():
    """New accounts come from "Sign up with HarvardKey" (harvard_login). This
    email-and-password form is the fallback for servers without HarvardKey
    set up, such as a local demo."""
    if BETA:
        # Real students join with HarvardKey only, so every account is a verified Harvard student.
        flash("Sign up with HarvardKey to join.", "info")
        return redirect("/login")
    if request.method == "GET":
        return render_template("register.html", harvardkey=harvardkey.is_configured(), invited_by=inviter_name())

    name = request.form.get("name", "").strip()
    email = request.form.get("email", "").strip().lower()
    password = request.form.get("password", "")
    confirmation = request.form.get("confirmation", "")

    error = None
    if not name or len(name) > 60:
        error = "Please enter your name."
    elif not is_harvard_email(email):
        error = "Please use your harvard.edu email address."
    elif len(password) < 8:
        error = "Password must be at least 8 characters."
    elif password != confirmation:
        error = "Passwords don't match."
    if error:
        flash(error, "danger")
        return render_template("register.html", form=request.form, harvardkey=harvardkey.is_configured()), 400

    try:
        user_id = db.execute(
            "INSERT INTO users (name, email, hash) VALUES (?, ?, ?)",
            name, email, generate_password_hash(password, method=HASH_METHOD),
        )
    except ValueError:
        # The cs50 library raises ValueError when UNIQUE(email) fails.
        flash("An account with that email already exists.", "danger")
        return render_template("register.html", form=request.form, harvardkey=harvardkey.is_configured()), 400

    invites.credit_signup(db, user_id, email, session.get("invite"))   # before session.clear() forgets the link
    log_in(user_id)
    return redirect("/setup/profile")


@app.route("/login", methods=["GET", "POST"])
def login():
    """Log in: "Sign in with HarvardKey" (below), or, for the demo accounts,
    an email and password."""
    messages = session.get("_flashes")   # keep any message that sent us here (e.g. from HarvardKey)
    invite = session.get("invite")       # and the invite link they came from
    session.clear()
    if messages:
        session["_flashes"] = messages
    if invite:
        session["invite"] = invite
    if request.method == "GET":
        return render_template("login.html", harvardkey=harvardkey.is_configured())

    email = request.form.get("email", "").strip().lower()
    password = request.form.get("password", "")
    if BETA:
        session["world"] = "demo"   # only the demo's fake students have passwords
    rows = db.execute("SELECT * FROM users WHERE email = ?", email)
    if len(rows) != 1 or not check_password_hash(rows[0]["hash"], password):
        flash("Invalid email or password.", "danger")
        return render_template("login.html", email=email, harvardkey=harvardkey.is_configured()), 403

    if email == DEMO_EMAIL:
        return demo_login()   # the demo starts fresh every time (reset_demo())
    session["user_id"] = rows[0]["id"]
    session["stamp"] = login_stamp(rows[0]["hash"])
    return redirect("/")


@app.route("/logout")
def logout():
    session.clear()
    return redirect("/")


def harvard_redirect_uri():
    return os.environ.get("HARVARD_REDIRECT_URI") or url_for("harvard_callback", _external=True)


@app.route("/auth/harvard")
def harvard_login():
    """Send people to the official HarvardKey sign-in (see harvardkey.py)."""
    if not harvardkey.is_configured():
        flash("HarvardKey sign-in isn't set up on this server yet (see the README). "
              "You can try the demo account instead.", "warning")
        return redirect("/login")
    state = secrets.token_urlsafe(16)
    invite = session.get("invite")
    session.clear()
    session["harvard_state"] = state
    if invite:
        session["invite"] = invite   # so the friend who invited them gets credit
    return redirect(harvardkey.authorization_url(harvard_redirect_uri(), state))


@app.route("/auth/harvard/callback")
def harvard_callback():
    """HarvardKey sends people back here. Log them in, or make their account
    (with their Harvard name and email) and start sign-up."""
    expected = session.pop("harvard_state", None)
    if BETA:
        session["world"] = "real"   # HarvardKey sign-ins are real students (see "Beta mode")
    if not expected or request.args.get("state") != expected or not request.args.get("code"):
        flash("Sign-in didn't finish. Please try again.", "warning")
        return redirect("/login")
    person = harvardkey.identify(request.args["code"], harvard_redirect_uri())
    if person is None:
        flash("Please sign in with your Harvard account (harvard.edu).", "danger")
        return redirect("/login")
    rows = db.execute("SELECT id FROM users WHERE email = ?", person["email"])
    if rows:
        user_id = rows[0]["id"]
    else:
        # No password: they always sign in through HarvardKey. The hash is of a random
        # secret nobody knows, so the email-and-password form can never log in as them.
        user_id = db.execute("INSERT INTO users (name, email, hash) VALUES (?, ?, ?)", person["name"], person["email"],
                             generate_password_hash(secrets.token_hex(32), method=HASH_METHOD))
        invites.credit_signup(db, user_id, person["email"], session.get("invite"))
    log_in(user_id)
    return redirect("/")


DEMO_SNAPSHOT = os.path.join(app.root_path, "demo_snapshot.db")
DEMO_LOCK = threading.Lock()


def reset_demo():
    """Put the whole site back the way seed.py leaves it, so every time
    someone logs in as the demo it starts fresh: today's like unsent, no
    listening along, every opening animation waiting. (Made for recording
    demos one after another.)

    Seeding takes a moment, so it happens once a day: the result is saved
    to demo_snapshot.db, and later demo logins just copy that snapshot back
    into hinge.db with SQLite's backup, which is safe while the server runs."""
    import sqlite3
    import seed
    database = DEMO_DB
    with DEMO_LOCK:
        fresh = False
        if os.path.exists(DEMO_SNAPSHOT):
            with sqlite3.connect(DEMO_SNAPSHOT) as snap:
                made = snap.execute("SELECT value FROM demo_meta WHERE key = 'day'").fetchone()
            fresh = made is not None and made[0] == today()
        if not fresh:
            seed.DATABASE = database
            seed.UPLOADS = DEMO_UPLOADS
            seed.main()
            # Run any weekly matching that's due now, so it's in the snapshot.
            week = current_week()
            for w in (previous_week(week), week):
                if now() >= reveal_time(w) and not matching_has_run(w):
                    weekly_matching.run(db, w)
            source = sqlite3.connect(database)
            target = sqlite3.connect(DEMO_SNAPSHOT)
            source.backup(target)
            source.close()
            target.execute("CREATE TABLE IF NOT EXISTS demo_meta (key TEXT PRIMARY KEY, value TEXT)")
            target.execute("INSERT OR REPLACE INTO demo_meta VALUES ('day', ?)", (today(),))
            target.commit()
            target.close()
        else:
            snap = sqlite3.connect(DEMO_SNAPSHOT)
            target = sqlite3.connect(database)
            snap.backup(target)
            target.execute("DROP TABLE IF EXISTS demo_meta")
            target.commit()
            snap.close()
            target.close()
        # The restored database decides what has run.
        MATCHED_WEEKS.difference_update({key for key in MATCHED_WEEKS if key[0] == "demo"})


@app.route("/demo", methods=["POST"])
def demo_login():
    """"Try the demo" on the home page: log in as the seeded demo account,
    after resetting everything (reset_demo()). In beta mode it's the demo
    world, which never touches real students' data."""
    session["world"] = "demo"
    reset_demo()
    rows = db.execute("SELECT id FROM users WHERE email = ?", DEMO_EMAIL)
    if not rows:
        flash("There's no demo account on this server. Run python seed.py to make one.", "warning")
        return redirect("/login")
    demo_id = rows[0]["id"]
    log_in(demo_id)
    # Every time someone tries the demo, it opens with the full-screen
    # moments: "You have 1 like left today", then the newest match, then the
    # newest secret admirer (the rest are already in Updates).
    db.execute("UPDATE users SET last_intro_seen = NULL WHERE id = ?", demo_id)
    for kind in ("match", "like"):
        db.execute(
            """UPDATE notifications SET seen = 0, pushed = 1 WHERE id = (
                   SELECT MAX(id) FROM notifications WHERE user_id = ? AND kind = ?)""", demo_id, kind)
    return redirect("/")


# ---------------------------------------------------------------------------
# Sign-up steps: profile -> preferences test -> personality quiz.
# The same pages are reused later to edit answers.
# ---------------------------------------------------------------------------

def finish_step(step):
    """Advance setup_step past `step` (if the user was on it) and pick where to go next."""
    if g.user["setup_step"] == step:
        db.execute("UPDATE users SET setup_step = ? WHERE id = ?", step + 1, g.user["id"])
        if step + 1 < SETUP_DONE:
            return redirect(SETUP_ROUTES[step + 1])
        return redirect("/welcome")  # the walkthrough
    flash("Saved.", "success")
    return redirect("/settings")


def wrong_step(step):
    """If the user hasn't reached this setup step yet, redirect them to the one they're on."""
    if g.user["setup_step"] < step:
        return redirect(SETUP_ROUTES[g.user["setup_step"]])
    return None


@app.route("/setup/profile", methods=["GET", "POST"])
@login_required
def setup_profile():
    """Step 1 (and later "Edit bio"): photo, year, concentration, hometown,
    intended career, Dream Huzz, politics, and what to hide.
    Your height is on My type, with the heights you're looking for."""
    editing = g.user["setup_step"] >= SETUP_DONE

    def show_form(form=None, status=200):
        return render_template(
            "setup_profile.html", user=g.user, form=form, editing=editing,
            concentrations=ALL_CONCENTRATIONS, hideable=HIDEABLE, max_about=MAX_ABOUT_LENGTH,
        ), status

    if request.method == "GET":
        return show_form()

    form = request.form
    class_year = int_in(form.get("class_year"), 2020, 2035)
    politics = int_in(form.get("politics"), 1, 5)
    concentration = form.get("concentration")
    hometown = form.get("hometown", "").strip()
    intended_job = form.get("intended_job", "").strip()
    about = form.get("about", "").strip()
    photo = request.files.get("photo")
    has_new_photo = photo is not None and photo.filename != ""

    error = None
    # A photo is optional: without one, your initials show instead.
    if class_year is None:
        error = "Please enter a valid class year."
    elif concentration not in ALL_CONCENTRATIONS:
        error = "Please choose your concentration."
    elif not hometown or len(hometown) > 60:
        error = "Please enter your hometown."
    elif len(about) > MAX_ABOUT_LENGTH:
        error = f"Please keep your About me under {MAX_ABOUT_LENGTH} characters."
    elif len(intended_job) > 60:
        error = "Please keep your intended career under 60 characters."
    elif politics is None:
        error = "Please choose your political leaning."
    if error:
        flash(error, "danger")
        return show_form(form, 400)

    filename = g.user["photo"]
    if has_new_photo:
        filename = save_photo(photo, g.user["id"])
        if filename is None:
            flash("Photos must be JPEG, PNG, or WebP images.", "danger")
            return show_form(form, 400)
        # Delete the old photo so replaced headshots don't pile up on disk.
        if g.user["photo"]:
            old = os.path.join(uploads_folder(), g.user["photo"])
            if os.path.exists(old):
                os.remove(old)

    # Unchecked checkboxes aren't sent at all, so "in form" means "show it".
    shown = {field: int(f"show_{field}" in form) for field in HIDEABLE}
    db.execute(
        """
        UPDATE users SET photo = ?, class_year = ?, concentration = ?, hometown = ?, intended_job = ?, about = ?,
               politics = ?, show_photo = ?, show_year = ?,
               show_concentration = ?, show_hometown = ?, show_politics = ?, show_job = ?, show_about = ?
        WHERE id = ?
        """,
        filename, class_year, concentration, hometown, intended_job or None, about or None, politics,
        shown["photo"], shown["year"], shown["concentration"], shown["hometown"], shown["politics"], shown["job"],
        shown["about"],
        g.user["id"],
    )
    return finish_step(0)


@app.route("/setup/preferences", methods=["GET", "POST"])
@login_required
def setup_preferences():
    """Step 2: the preferences test (sexuality, your height and the heights you
    like, concentration area, beliefs, politics)."""
    redirect_to = wrong_step(1)
    if redirect_to:
        return redirect_to

    rows = db.execute("SELECT * FROM preferences WHERE user_id = ?", g.user["id"])
    existing = rows[0] if rows else {}

    def show_form(status=200):
        return render_template(
            "setup_preferences.html", user=g.user, prefs=existing,
            editing=g.user["setup_step"] >= SETUP_DONE, genders=GENDERS, seeking=SEEKING,
            heights=HEIGHTS, areas=AREAS, beliefs=BELIEFS,
        ), status

    if request.method == "GET":
        return show_form()

    form = request.form
    gender = form.get("gender")
    seeking = form.get("seeking")
    height = int_in(form.get("height_in"), HEIGHTS[0], HEIGHTS[-1])
    # An empty height means "no preference" and is stored as NULL.
    height_min = int_in(form.get("height_min"), HEIGHTS[0], HEIGHTS[-1]) if form.get("height_min") else None
    height_max = int_in(form.get("height_max"), HEIGHTS[0], HEIGHTS[-1]) if form.get("height_max") else None
    area = form.get("concentration_area")
    religion = form.get("religion")
    religion_importance = int_in(form.get("religion_importance"), 1, 5)
    politics_importance = int_in(form.get("politics_importance"), 1, 5)

    error = None
    if gender not in GENDERS or seeking not in SEEKING:
        error = "Please tell us your gender and who you're interested in."
    elif height is None:
        error = "Please choose your height."
    elif height_min and height_max and height_min > height_max:
        error = "Your minimum height is taller than your maximum."
    elif area != "any" and area not in AREAS:
        error = "Please choose a concentration preference."
    elif religion not in BELIEFS:
        error = "Please choose your beliefs."
    elif religion_importance is None or politics_importance is None:
        error = "Please answer every question."
    if error:
        flash(error, "danger")
        return show_form(400)

    db.execute("UPDATE users SET gender = ?, seeking = ?, height_in = ?, show_beliefs = ? WHERE id = ?",
               gender, seeking, height, int("show_beliefs" in form), g.user["id"])
    db.execute(
        """
        INSERT INTO preferences (user_id, height_min, height_max, concentration_area,
                                 religion, religion_importance, politics_importance)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT (user_id) DO UPDATE SET
            height_min = excluded.height_min, height_max = excluded.height_max,
            concentration_area = excluded.concentration_area, religion = excluded.religion,
            religion_importance = excluded.religion_importance,
            politics_importance = excluded.politics_importance
        """,
        g.user["id"], height_min, height_max, area, religion, religion_importance, politics_importance,
    )
    return finish_step(1)


@app.route("/setup/personality", methods=["GET", "POST"])
@login_required
def setup_personality():
    """Step 3: the personality quiz (MBTI-style type + relationship values),
    plus an optional star sign. Whether the type and the sign count toward
    compatibility is up to each person (see personality_score in compat.py)."""
    redirect_to = wrong_step(2)
    if redirect_to:
        return redirect_to

    if request.method == "GET":
        rows = db.execute("SELECT zodiac, use_mbti, use_zodiac FROM personality WHERE user_id = ?", g.user["id"])
        return render_template(
            "setup_personality.html", editing=g.user["setup_step"] >= SETUP_DONE,
            mbti_items=MBTI_ITEMS, value_items=VALUE_ITEMS, zodiac_signs=ZODIAC,
            saved=rows[0] if rows else {"zodiac": None, "use_mbti": 1, "use_zodiac": 0},
        )

    answers = [int_in(request.form.get(f"p{i}"), 1, 7) for i in range(len(MBTI_ITEMS))]
    values = {item["key"]: int_in(request.form.get(item["key"]), 1, 5) for item in VALUE_ITEMS}
    if None in answers or None in values.values():
        flash("Please answer every question.", "danger")
        return redirect("/setup/personality")
    # Optional: a star sign, and whether the type and sign count toward matching.
    zodiac = request.form.get("zodiac") or None
    if zodiac not in ZODIAC_SYMBOL and zodiac is not None:
        abort(400)
    use_mbti = 1 if request.form.get("use_mbti") else 0
    use_zodiac = 1 if request.form.get("use_zodiac") and zodiac else 0

    scores, mbti = score_mbti(answers)
    db.execute(
        """
        INSERT INTO personality (user_id, ei, sn, tf, jp, mbti, goal, together_time, conflict,
                                 zodiac, use_mbti, use_zodiac)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT (user_id) DO UPDATE SET
            ei = excluded.ei, sn = excluded.sn, tf = excluded.tf, jp = excluded.jp, mbti = excluded.mbti,
            goal = excluded.goal, together_time = excluded.together_time, conflict = excluded.conflict,
            zodiac = excluded.zodiac, use_mbti = excluded.use_mbti, use_zodiac = excluded.use_zodiac
        """,
        g.user["id"], scores["ei"], scores["sn"], scores["tf"], scores["jp"], mbti,
        values["goal"], values["together_time"], values["conflict"], zodiac, use_mbti, use_zodiac,
    )
    if g.user["setup_step"] >= SETUP_DONE:
        flash(f"Saved. Your type is {mbti}.", "success")
    return finish_step(2)


@app.route("/settings", methods=["GET", "POST"])
@setup_required
def settings():
    """Settings: links to editing your profile, personality quiz, My type
    (preferences), Linked accounts, Notifications, and Appearance. POST saves
    the Appearance page (theme, reduce motion, pausing your profile)."""
    if request.method == "POST":
        theme = request.form.get("theme")
        if theme not in THEMES:
            abort(400)
        db.execute(
            "UPDATE users SET theme = ?, reduce_motion = ?, paused = ? WHERE id = ?",
            theme, int("reduce_motion" in request.form), int("paused" in request.form), g.user["id"],
        )
        flash("Settings saved.", "success")
        return redirect("/settings/appearance")
    return render_template("settings.html")


@app.route("/settings/appearance")
@setup_required
def settings_appearance():
    """Theme, reduce motion, and pausing your profile."""
    return render_template("settings_appearance.html", themes=THEMES)


@app.route("/settings/notifications", methods=["GET", "POST"])
@setup_required
def settings_notifications():
    """Turning on browser notifications, and notification sounds on or off."""
    if request.method == "POST":
        db.execute("UPDATE users SET sounds = ? WHERE id = ?", int("sounds" in request.form), g.user["id"])
        flash("Saved.", "success")
        return redirect("/settings/notifications")
    return render_template("settings_notifications.html")


@app.route("/photo/<int:user_id>")
@login_required
def photo(user_id):
    """Serve a user's headshot, unless they've hidden it from others."""
    rows = db.execute("SELECT photo, show_photo FROM users WHERE id = ?", user_id)
    if not rows or not rows[0]["photo"]:
        abort(404)
    if not rows[0]["show_photo"] and user_id != g.user["id"]:
        abort(404)
    # ?sm=1 (round pictures in lists): the small copy, if there is one
    # (seed.py makes them for the sample headshots), about a quarter the size.
    filename = rows[0]["photo"]
    small = os.path.splitext(filename)[0] + "-sm.jpg"
    if request.args.get("sm") and os.path.exists(os.path.join(uploads_folder(), small)):
        filename = small
    # The URL changes with each new photo (?v= in public_view), so the browser
    # can keep it for a day instead of downloading it again on every page.
    # "private": only this browser, never a shared cache, since it needs a login.
    response = send_from_directory(uploads_folder(), filename, max_age=86400)
    response.cache_control.private = True
    response.cache_control.public = False
    return response


# ---------------------------------------------------------------------------
# Search (the first tab), your profile, other profiles, and the daily recap
# ---------------------------------------------------------------------------

def count_mutual(user_id):
    """How many people user_id has matched with: they sent each other a like on the same day."""
    return db.execute(
        """
        SELECT COUNT(DISTINCT mine.recipient_id) AS n FROM notes AS mine
        WHERE mine.sender_id = ? AND mine.kind = 'like' AND EXISTS (
            SELECT 1 FROM notes AS theirs
            WHERE theirs.sender_id = mine.recipient_id AND theirs.recipient_id = mine.sender_id
              AND theirs.kind = 'like' AND theirs.sent_on = mine.sent_on)
        """,
        user_id,
    )[0]["n"]


def notify(user_id, kind, actor_id=None, chat_id=None, seen=False, note_id=None):
    """Create a notification ('like', 'match', 'huzz', or 'connect') for user_id.

    The browser shows it (static/notify.js), and the next time they open the
    app, unseen ones become the "You matched!" / "N new likes" screen.
    seen=True records it without either (e.g. for the person who just saw
    the match screen themselves). note_id is the like behind a 'like' notification,
    so its screen can show the message.
    """
    db.execute(
        "INSERT INTO notifications (user_id, kind, actor_id, chat_id, note_id, pushed, seen) VALUES (?, ?, ?, ?, ?, ?, ?)",
        user_id, kind, actor_id, chat_id, note_id, int(seen), int(seen),
    )
    if not seen:
        # Also to their phone or computer, even if the app is closed (push.py).
        names = {}
        if actor_id:
            names[actor_id] = db.execute("SELECT name FROM users WHERE id = ?", actor_id)[0]["name"]
        push.send(db.current(), user_id, "Harvard Hinge", notification_text({"kind": kind, "actor_id": actor_id}, names))


def push_new_message(other_id, notes, chat_id, preview):
    """Tell the other person in a chat about a new message, by name only if
    they already know who the sender is (a secret admirer stays secret)."""
    sender = g.user["name"].split()[0] if describe_pair(other_id, notes)[2] else "Your secret admirer"
    push.send(db.current(), other_id, sender, preview, f"/chat/{chat_id}")


def notification_text(n, names):
    """What a notification says. names maps user id -> name. A like only
    names its sender if they were already revealed when they sent it."""
    actor = names.get(n["actor_id"])
    if n["kind"] == "match":
        return f"It's a match! You and {actor} liked each other on the same day."
    if n["kind"] == "huzz":
        return "Your Weekly Match is here 👀" if actor else "This week's matches are in."
    if n["kind"] == "connect":
        return f"{actor}, your Weekly Match, wants to chat."
    return f"{actor} sent you another like ❤️" if actor else "You have a new secret admirer 💌"


def notification_names(rows):
    ids = list({n["actor_id"] for n in rows if n["actor_id"]})
    return {u["id"]: u["name"] for u in db.execute("SELECT id, name FROM users WHERE id IN (?)", ids)} if ids else {}


def suggestions(user_id, limit):
    """Recommended people, ready for templates: profile (hidden fields removed), % match, and why."""
    show = perk_lock("compat", user_id) is None
    return [
        {"profile": public_view(r["person"], user_id), "score": r["score"] if show else None, "reason": r["reason"]}
        for r in recommend(db, user_id, current_week(), limit)
    ]


CAROUSEL_SIZE = 6


def browse(user_id, exclude):
    """Everyone user_id could match with (gender and seeking fit, not paused or
    dismissed), except the ids in exclude, best compatibility first."""
    people = load_people(db)
    me = people[user_id]
    dismissed = {row["dismissed_id"] for row in db.execute(
        "SELECT dismissed_id FROM dismissed WHERE user_id = ?", user_id)}
    found = []
    for other in people.values():
        if other["id"] == user_id or other["id"] in exclude or other["id"] in dismissed or other["paused"]:
            continue
        if is_compatible(me, other):
            found.append((compatibility(me, other)["total"], public_view(other, user_id), facets(other)))
    # Sorted by compatibility either way; the number only shows with the
    # Compatibility calculation perk.
    show = perk_lock("compat", user_id) is None
    return [{"profile": profile, "score": score if show else None, "facets": facet}
            for score, profile, facet in sorted(found, key=lambda f: -f[0])]


# Huzz Hunter's filters: (key, label, Bootstrap icon), in the order they show.
FILTERS = [
    ("concentration", "Concentration", "bi-book"),
    ("year", "Year", "bi-mortarboard"),
    ("beliefs", "Religious beliefs", "bi-moon-stars"),
    ("politics", "Politics", "bi-bank"),
    ("hometown", "Hometown", "bi-geo-alt"),
    ("mbti", "MBTI", "bi-person-badge"),
    ("zodiac", "Star sign", "bi-stars"),
]


def facets(person):
    """What Huzz Hunter can filter this person by: only what their profile
    shows (a hidden field is None, so hiding it also hides you from that
    filter, and nobody can find out a hidden answer by filtering)."""
    religion = person["religion"] if person["show_beliefs"] and person["religion"] != "Prefer not to say" else None
    return {
        "concentration": person["concentration"] if person["show_concentration"] else None,
        "year": str(person["class_year"]) if person["show_year"] and person["class_year"] else None,
        "beliefs": religion,
        "politics": POLITICS.get(person["politics"]) if person["show_politics"] else None,
        "hometown": person["hometown"] if person["show_hometown"] else None,
        "mbti": person["mbti"],
        "zodiac": person["zodiac"],
    }


def apply_filters(people, chosen):
    """Keep the people matching every chosen filter ({key: value})."""
    return [p for p in people if all(p["facets"][key] == value for key, value in chosen.items())]


def profile_details(user, viewer_id):
    """Everything a full profile page shows: public_view() plus beliefs
    and interests, with anything the owner hid
    removed (unless the viewer is the owner, who sees hidden items marked)."""
    view = public_view(user, viewer_id)
    is_self = user["id"] == viewer_id

    prefs = db.execute("SELECT religion FROM preferences WHERE user_id = ?", user["id"])
    religion = prefs[0]["religion"] if prefs else None
    if religion == "Prefer not to say" or not (is_self or user["show_beliefs"]):
        religion = None
    view["beliefs"] = religion

    view["interests"] = load_interests(db, user["id"], viewer_id)
    personality = db.execute("SELECT mbti, zodiac FROM personality WHERE user_id = ?", user["id"])
    view["mbti"] = personality[0]["mbti"] if personality else None
    view["zodiac"] = personality[0]["zodiac"] if personality else None
    view["zodiac_symbol"] = ZODIAC_SYMBOL.get(view["zodiac"])

    # "What I'm listening to" (Spotify), unless they hid it. Your own profile
    # also lists who's listening along with you.
    music = spotify.account(db, user["id"])
    view["spotify"] = bool(music)
    view["listening"] = spotify.now_playing(db, user["id"]) if music and (is_self or music["shown"]) else None
    view["listening_hidden"] = bool(music and not music["shown"])
    view["listeners"] = [row["name"] for row in db.execute(
        "SELECT users.name FROM listening JOIN users ON users.id = listening.listener_id WHERE host_id = ?",
        user["id"])] if is_self else []
    return view


@app.context_processor
def inject_globals():
    """Every page gets: unread notifications (the heart in the top bar), the
    user's own avatar (Profile tab), and the tab bar's red dots: today's like
    still unsent, this week's quiz not taken, and unread messages."""
    if g.get("user") and g.user["setup_step"] >= SETUP_DONE:
        return {
            "notification_badge": db.execute(
                "SELECT COUNT(*) AS n FROM notifications WHERE user_id = ? AND seen = 0", g.user["id"])[0]["n"],
            "my_avatar": public_view(g.user, g.user["id"]),
            "like_left": note_sent_today(g.user["id"]) is None,   # a dot on the Today's Like tab
            "quiz_waiting": quiz_waiting(g.user),                 # a dot on the Weekly Match tab
            "roster_unread": bool(unread_chats(g.user["id"])),    # a dot on the Roster tab
            "max_note_length": MAX_NOTE_LENGTH,                   # for the like pop-up
            "listening_with": listening_host(g.user["id"]),        # the "Listening along" bar
        }
    return {"listening_with": None, "notification_badge": 0, "my_avatar": None, "like_left": False,
            "quiz_waiting": False, "roster_unread": False, "max_note_length": MAX_NOTE_LENGTH}


def quiz_waiting(user):
    """True if this week's quiz is open and the user hasn't taken it (and isn't
    keeping their Weekly Match, which sits out the quiz)."""
    week = current_week()
    if user["huzz_hold"] or matching_has_run(week):
        return False
    return not db.execute("SELECT 1 FROM answers WHERE user_id = ? AND week = ? LIMIT 1", user["id"], week)


def unread_chats(user_id):
    """The ids of user_id's conversations with a message from the other person
    newer than the last one user_id saw there."""
    anchor = {}   # note id -> its conversation's id (see split_threads)
    by_person = {}
    for n in db.execute("SELECT * FROM notes WHERE sender_id = ? OR recipient_id = ? ORDER BY id", user_id, user_id):
        by_person.setdefault(n["recipient_id"] if n["sender_id"] == user_id else n["sender_id"], []).append(n)
    for notes in by_person.values():
        for thread in split_threads(notes):
            for n in thread:
                anchor[n["id"]] = thread[0]["id"]
    if not anchor:
        return set()
    newest = {}
    for m in db.execute("SELECT note_id, MAX(id) AS newest FROM messages WHERE sender_id != ? AND note_id IN (?) GROUP BY note_id",
                        user_id, list(anchor)):
        chat_id = anchor[m["note_id"]]
        newest[chat_id] = max(newest.get(chat_id, 0), m["newest"])
    reads = {r["chat_id"]: r["last_read_id"]
             for r in db.execute("SELECT chat_id, last_read_id FROM chat_reads WHERE user_id = ?", user_id)}
    return {chat_id for chat_id, last in newest.items() if last > reads.get(chat_id, 0)}


def fresh_status(user):
    """A user's Instagram-style note, if they posted one in the last 24 hours."""
    if not user["note"] or not user["note_at"]:
        return None
    posted = datetime.fromisoformat(str(user["note_at"]))
    # SQLite's CURRENT_TIMESTAMP is UTC without a time zone, so compare it with
    # the current UTC time, also without one. (Not datetime.utcnow(): Python
    # 3.12 deprecates it, and the cs50 library briefly turns every warning
    # into an error while it runs a query, which crashed pages on Render.)
    utc_now = datetime.now(timezone.utc).replace(tzinfo=None)
    return user["note"] if utc_now - posted < timedelta(hours=STATUS_HOURS) else None


def has_unseen(user_id, kinds):
    return bool(db.execute("SELECT 1 FROM notifications WHERE user_id = ? AND seen = 0 AND kind IN (?) LIMIT 1",
                           user_id, kinds))


def new_quiz_waiting(user):
    """True if a new weekly quiz opened that this user hasn't been shown yet."""
    week = current_week()
    if user["huzz_hold"] or user["quiz_intro_week"] == week or matching_has_run(week):
        return False
    return not db.execute("SELECT 1 FROM answers WHERE user_id = ? AND week = ? LIMIT 1", user["id"], week)


@app.route("/")
def index():
    """Signed out: the home page that shows how Harvard Hinge works (a
    clickable tour) before you sign in. Signed in: Today's Like."""
    if g.user is None:
        midnight = datetime.combine(now().date() + timedelta(days=1), datetime.min.time(), tzinfo=TIMEZONE)
        return render_template("landing.html", harvardkey=harvardkey.is_configured(), midnight=midnight.isoformat(),
                               invited_by=inviter_name(),
                               reveal_at=next_reveal().isoformat())
    return home()


@setup_required
def home():
    """Home: Today's Like, the tab the app opens to.

    Opening the app can first show full-screen moments, in this order:
      0. "You have 1 like left today" (once a day, if it's unsent).
      1. Your Weekly Match was just revealed (/huzz/reveal).
      2. Something happened since your last visit (/recap), one screen per
         notification: matches first, then each secret admirer.
    (A new weekly quiz doesn't interrupt: the Weekly Match tab gets a red dot.)
    Then the page: one card on top with today's like and the countdown
    to midnight (when it expires), your all-time matches and likes,
    "Suggested for you", then your matches and secret admirers (notifications).
    """
    me_id = g.user["id"]
    sent = note_sent_today(me_id)
    if not sent and g.user["last_intro_seen"] != today():
        db.execute("UPDATE users SET last_intro_seen = ? WHERE id = ?", today(), me_id)
        if not g.user["reduce_motion"]:
            # "Next" only shows if more full-screen moments are waiting after this one.
            more = has_unseen(me_id, ["huzz", "like", "match", "connect"])
            return render_template("intro.html", more=more)
    if has_unseen(me_id, ["huzz"]):
        return redirect("/huzz/reveal")
    if has_unseen(me_id, ["like", "match", "connect"]):
        return redirect("/recap")

    liked = None
    if sent:
        person = db.execute("SELECT * FROM users WHERE id = ?", sent["recipient_id"])[0]
        notes = pair_notes(me_id, person["id"])
        message = db.execute("SELECT message FROM notes WHERE id = ?", sent["id"])[0]["message"]
        liked = {"profile": public_view(person, me_id), "message": message,
                 "chat_id": thread_with(notes, sent["id"])[0]["id"], "matched": is_match(notes)}
    midnight = datetime.combine(now().date() + timedelta(days=1), datetime.min.time(), tzinfo=TIMEZONE)
    return render_template(
        "love_note.html", liked=liked, resets_at=midnight.isoformat(),
        matches=count_mutual(me_id), likes=count_received(me_id), dates=count_dates(me_id),
        suggested=suggestions(me_id, CAROUSEL_SIZE), sent_today=sent,
        notifications=notification_items(me_id, ("match", "like"), 8),
    )


@app.route("/search")
@setup_required
def search():
    """Search: live search plus a grid of everyone who fits your preferences."""
    query = request.args.get("q", "").strip()
    me_id = g.user["id"]
    everyone = [] if query else browse(me_id, set())
    # Filters (?concentration=...&year=...): each lists only the answers
    # someone in your Everyone grid actually has.
    chosen = {key: request.args[key] for key, _, _ in FILTERS if request.args.get(key)}
    # "Listening now": only people playing something on a Spotify they show.
    listening = request.args.get("listening") == "1"
    if listening:
        everyone_listening = [p for p in everyone if on_air(p["profile"]["id"])]
    filters = []
    for key, label, icon in FILTERS:
        values = {p["facets"][key] for p in everyone if p["facets"][key]}
        order = (lambda v: -int(v)) if key == "year" else (
            (lambda v: list(POLITICS.values()).index(v)) if key == "politics" else (
                (lambda v: [z[0] for z in ZODIAC].index(v)) if key == "zodiac" else str))
        filters.append({"key": key, "label": label, "icon": icon,
                        "options": sorted(values, key=order), "chosen": chosen.get(key)})
    shown = apply_filters(everyone_listening if listening else everyone, chosen)
    # Everyone's notes sit in the row on top, next to yours.
    return render_template(
        "explore.html", query=query, results=search_people(query) if query else [],
        everyone=shown, total=len(everyone), filters=filters, chosen=chosen, listening=listening,
        statuses=everyones_notes(me_id), my_status={"text": fresh_status(g.user), "profile": public_view(g.user, me_id)},
        max_status=MAX_STATUS_LENGTH,
    )


def everyones_notes(me_id):
    """Everyone else's notes from the last 24 hours, newest first, for Huzz Hunter."""
    rows = db.execute(
        """SELECT * FROM users WHERE setup_step >= ? AND id != ? AND paused = 0 AND note IS NOT NULL
           ORDER BY note_at DESC""", SETUP_DONE, me_id)
    return [{"text": fresh_status(u), "profile": public_view(u, me_id)} for u in rows if fresh_status(u)]


def search_people(query):
    """People whose name contains query (first names first), as public profiles."""
    rows = db.execute(
        """
        SELECT * FROM users
        WHERE setup_step >= ? AND id != ? AND paused = 0 AND name LIKE ?
        ORDER BY name LIKE ? DESC, name LIMIT 25
        """,
        SETUP_DONE, g.user["id"], f"%{query}%", f"{query}%",
    )
    return [public_view(row, g.user["id"]) for row in rows]


@app.route("/people.json")
@setup_required
def people_json():
    """Live search: the Search page calls this as you type."""
    query = request.args.get("q", "").strip()[:60]
    results = search_people(query) if query else []
    return jsonify([
        {"id": p["id"], "name": p["name"], "initials": p["initials"], "photo_url": p["photo_url"]}   # just names, no preview
        for p in results
    ])


@app.route("/suggested")
def old_suggested_url():
    """Suggestions live on the Today's Like tab (home)."""
    return redirect("/")


def moment_for(n):
    """What one notification's full-screen moment shows: who (for a match,
    or a like from someone already revealed) and the like's message.
    An anonymous like has no actor_id, so nothing here can name its sender."""
    me_id = g.user["id"]
    actor = db.execute("SELECT * FROM users WHERE id = ?", n["actor_id"]) if n["actor_id"] else []
    message, same_day = None, False
    if n["note_id"]:
        note = db.execute("SELECT message, sent_on FROM notes WHERE id = ? AND recipient_id = ?", n["note_id"], me_id)
        message = note[0]["message"] if note else None
        same_day = bool(note) and note[0]["sent_on"] == today()
    return {"id": n["id"], "kind": n["kind"], "chat_id": n["chat_id"], "message": message, "same_day": same_day,
            "profile": public_view(actor[0], me_id) if actor else None}


@app.route("/recap")
@setup_required
def recap():
    """Everything that happened since you last opened the app, ONE screen per
    notification: matches (and Huzz connections) first, then a "secret admirer
    liked you" screen for each like. Each one marks itself seen and
    its Next button goes back to "/", which sends you here again until none
    are left."""
    me_id = g.user["id"]
    rows = db.execute(
        """
        SELECT * FROM notifications WHERE user_id = ? AND seen = 0 AND kind IN ('like', 'match', 'connect')
        ORDER BY kind = 'like', id
        """,
        me_id,
    )
    if not rows:
        return redirect("/")
    db.execute("UPDATE notifications SET seen = 1, pushed = 1 WHERE id = ?", rows[0]["id"])
    return render_template("recap.html", me=public_view(g.user, me_id), moment=moment_for(rows[0]),
                           remaining=len(rows) - 1, replay=False)


@app.route("/n/<int:notification_id>")
@setup_required
def replay_notification(notification_id):
    """Tapping a notification in the list plays its animation again."""
    rows = db.execute("SELECT * FROM notifications WHERE id = ? AND user_id = ?", notification_id, g.user["id"])
    if not rows:
        abort(404)
    n = rows[0]
    if n["kind"] == "huzz":
        return redirect("/huzz/reveal")
    db.execute("UPDATE notifications SET seen = 1, pushed = 1 WHERE id = ?", n["id"])
    return render_template("recap.html", me=public_view(g.user, g.user["id"]), moment=moment_for(n),
                           remaining=0, replay=True)


@app.route("/activity")
@setup_required
def activity():
    """Every notification, newest first (the bell on the Search page).
    Tapping one replays its animation (/n/<id>)."""
    items = notification_items(g.user["id"])
    db.execute("UPDATE notifications SET seen = 1, pushed = 1 WHERE user_id = ? AND kind != 'huzz'", g.user["id"])
    return render_template("activity.html", items=items)


def notification_items(user_id, kinds=("like", "match", "huzz", "connect"), limit=50):
    """Notifications for a list, newest first: {text, kind, new, when, link}."""
    rows = db.execute("SELECT * FROM notifications WHERE user_id = ? AND kind IN (?) ORDER BY id DESC LIMIT ?",
                      user_id, list(kinds), limit)
    names = notification_names(rows)
    return [{"text": notification_text(n, names), "kind": n["kind"], "new": not n["seen"],
             "when": friendly_date(local_date(n["created_at"])),
             "link": f"/n/{n['id']}"} for n in rows]


@app.route("/notifications/poll")
@setup_required
def poll_notifications():
    """New notifications for the browser to pop up (static/notify.js checks
    this every few seconds). Each one is only sent once."""
    rows = db.execute("SELECT * FROM notifications WHERE user_id = ? AND pushed = 0 ORDER BY id", g.user["id"])
    if rows:
        db.execute("UPDATE notifications SET pushed = 1 WHERE id IN (?)", [n["id"] for n in rows])
    names = notification_names(rows)
    return jsonify([{"id": n["id"], "kind": n["kind"], "text": notification_text(n, names)} for n in rows])


@app.route("/welcome", methods=["GET", "POST"])
@setup_required
def welcome():
    """The walkthrough new users see once, right after sign-up."""
    if request.method == "POST":
        db.execute("UPDATE users SET onboarded = 1, quiz_intro_week = ? WHERE id = ?", current_week(), g.user["id"])
        return redirect("/")
    return render_template("welcome.html", reveal=huzz_reveal_label())


@app.route("/love-note")
@app.route("/today")
def old_love_note_urls():
    """Today's Like is home."""
    return redirect("/")


@app.route("/suggested/<int:user_id>/dismiss", methods=["POST"])
@setup_required
def dismiss(user_id):
    """"Not interested": stop suggesting this person."""
    db.execute("INSERT OR IGNORE INTO dismissed (user_id, dismissed_id) VALUES (?, ?)", g.user["id"], user_id)
    flash("Got it. We won't suggest them again.", "success")
    return redirect("/")


@app.route("/me")
@setup_required
def me():
    """Your own profile, the last tab: headline, bio, About me, and interests."""
    user_id = g.user["id"]
    return render_template(
        "me.html",
        me=profile_details(g.user, user_id),
        about_hidden=not g.user["show_about"],
        sent_today=note_sent_today(user_id), status=fresh_status(g.user),
        invited=invites.invite_count(db, user_id),
        next_perk=next((p for p in invites.perks_for(invites.invite_count(db, user_id)) if not p["unlocked"]), None),
    )


# ---------------------------------------------------------------------------
# Invites (invites.py): bring Harvard friends, unlock extras
# ---------------------------------------------------------------------------

@app.route("/invite", methods=["GET", "POST"])
@setup_required
def invite():
    """Your invite link, inviting a friend by their Harvard email, and the
    perks you've unlocked. Only Harvard students can join."""
    me_id = g.user["id"]
    emailed = None
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        error = invites.add_email_invite(db, me_id, email)
        if error:
            flash(error, "danger")
            return redirect("/invite")
        emailed = email
    code = invites.invite_code(db, g.user)
    link = request.host_url + "join/" + code
    count = invites.invite_count(db, me_id)
    joined_emails = {u["email"] for u in invites.joined(db, me_id)}
    pending = [row["email"] for row in db.execute(
        "SELECT email FROM invites WHERE inviter_id = ? ORDER BY id DESC", me_id) if row["email"] not in joined_emails]
    first = g.user["name"].split()[0]
    message = f"Join me on Harvard Hinge, the dating app just for Harvard students: {link}"
    mailto = (f"mailto:{emailed}?subject=" + quote(f"{first} invited you to Harvard Hinge") + "&body=" + quote(message)
              if emailed else None)
    perks = invites.perks_for(count)
    next_perk = next((p for p in perks if not p["unlocked"]), None)
    return render_template(
        "invite.html", link=link, message=message, count=count, perks=perks, next_perk=next_perk,
        joined=[public_view(u, me_id) for u in invites.joined(db, me_id)], pending=pending,
        emailed=emailed, mailto=mailto, share=share_options(link, message, first),
    )


def share_options(link, message, first):
    """Ways to send your invite link, as (key, label, icon, url). Each opens
    that app's own share screen with the message filled in. Instagram has no
    share link, so its button copies the message and opens your DMs; AirDrop
    goes through the phone's share sheet (see invite.html)."""
    text, url = quote(message), quote(link)
    return [
        ("messages", "Messages", "bi-chat-fill", f"sms:?&body={text}"),
        ("instagram", "Instagram", "bi-instagram", "https://www.instagram.com/direct/inbox/"),
        ("whatsapp", "WhatsApp", "bi-whatsapp", f"https://wa.me/?text={text}"),
        ("snapchat", "Snapchat", "bi-snapchat", f"https://www.snapchat.com/scan?attachmentUrl={url}"),
        ("messenger", "Messenger", "bi-messenger", f"fb-messenger://share/?link={url}"),
        ("telegram", "Telegram", "bi-telegram",
         f"https://t.me/share/url?url={url}&text=" + quote("Join me on Harvard Hinge, the dating app just for Harvard students")),
        ("x", "X", "bi-twitter-x", f"https://twitter.com/intent/tweet?text={text}"),
        ("facebook", "Facebook", "bi-facebook", f"https://www.facebook.com/sharer/sharer.php?u={url}"),
        ("email", "Email", "bi-envelope-fill",
         "mailto:?subject=" + quote(f"{first} invited you to Harvard Hinge") + f"&body={text}"),
    ]


@app.route("/join/<code>")
def join(code):
    """Someone's invite link. Remember who sent it, then show the home page
    with "<name> invited you". Signing up still needs a Harvard account."""
    rows = db.execute("SELECT id FROM users WHERE invite_code = ?", code)
    if g.user is not None:
        return redirect("/")   # already on the app
    if rows:
        session["invite"] = code
    else:
        flash("That invite link doesn't work anymore, but you can still join with your Harvard email.", "warning")
    return redirect("/")


def inviter_name():
    """The first name of whoever's invite link brought this visitor, if any."""
    code = session.get("invite")
    rows = db.execute("SELECT name FROM users WHERE invite_code = ?", code) if code else []
    return rows[0]["name"].split()[0] if rows else None


def perk_lock(key, user_id=None):
    """None if the user has unlocked perk `key` with invites; otherwise the
    perk (name, what it does, how many more invites it needs) so a page can
    show a lock in its place. Macros can't see g, so pages pass this along."""
    count = invites.invite_count(db, g.user["id"] if user_id is None else user_id)
    perk = next(p for p in invites.perks_for(count) if p["key"] == key)
    return None if perk["unlocked"] else perk


def locked(key):
    """The "invite friends to unlock this" page for a perk you don't have yet."""
    return render_template("locked.html", perk=perk_lock(key))


def locked_score(score):
    """A compatibility score, or, without the Compatibility calculation perk,
    just the lock (so the page says how many invites it takes to see it)."""
    if score is None:
        return None
    lock = perk_lock("compat")
    return {"locked": True, "more": lock["more"]} if lock else score


@app.route("/rewind")
@setup_required
def rewind():
    """Rewind (unlocked with 4 invites): the people you tapped Not interested on."""
    if not invites.has_perk(db, g.user["id"], "rewind"):
        return locked("rewind")
    rows = db.execute(
        """SELECT users.* FROM dismissed JOIN users ON users.id = dismissed.dismissed_id
           WHERE dismissed.user_id = ? ORDER BY users.name""", g.user["id"])
    return render_template("rewind.html", people=[public_view(u, g.user["id"]) for u in rows])


@app.route("/rewind/<int:user_id>", methods=["POST"])
@setup_required
def rewind_one(user_id):
    """Bring someone back into your suggestions."""
    if not invites.has_perk(db, g.user["id"], "rewind"):
        return locked("rewind")
    db.execute("DELETE FROM dismissed WHERE user_id = ? AND dismissed_id = ?", g.user["id"], user_id)
    flash("They're back in your suggestions.", "success")
    return redirect("/rewind")


@app.route("/profile/<int:user_id>")
@setup_required
def profile(user_id):
    """Someone else's profile: photo, bio, how you match + the like, About me, interests."""
    me_id = g.user["id"]
    if user_id == me_id:
        return redirect("/me")
    rows = db.execute("SELECT * FROM users WHERE id = ? AND setup_step >= ?", user_id, SETUP_DONE)
    if not rows:
        abort(404)
    person = rows[0]

    # Record the visit: it's an interest signal for recommendations.
    db.execute(
        """
        INSERT INTO profile_views (viewer_id, viewed_id) VALUES (?, ?)
        ON CONFLICT (viewer_id, viewed_id) DO UPDATE SET views = views + 1, last_seen = CURRENT_TIMESTAMP
        """,
        me_id, user_id,
    )

    score = None
    people = load_people(db)
    if me_id in people and user_id in people and is_compatible(people[me_id], people[user_id]):
        week = current_week()
        weekly = load_weekly(db, week)
        score = compatibility(people[me_id], people[user_id], weekly.get(me_id),
                              weekly.get(user_id), get_weekly_questions(week))

    # You can like someone again on another day, so the like button stays.
    # Anyone can message anyone, so there's always a Message button.
    notes = pair_notes(me_id, user_id)
    mine, _, _, blocked = describe_pair(me_id, notes)
    return render_template(
        "profile.html",
        person=profile_details(person, me_id),
        score=locked_score(score), embed=request.args.get("embed") == "1",
        liked_before=mine is not None, matched=is_match(notes), blocked=blocked,
        sent_today=note_sent_today(me_id), status=fresh_status(person),
        max_length=MAX_NOTE_LENGTH,
    )


# ---------------------------------------------------------------------------
# Daily likes, the Roster, and chat
#
# A "like" is a row in notes (with an optional written message). You can
# like the same person on several days. Messaging someone without a like
# adds a 'dm' row, and a Weekly Match connection a 'huzz' row, so every
# conversation hangs off a row in notes: its id is the id of its first row.
#
# A match only happens when two people send each other a like on the SAME
# day (Boston time). Liking someone back on a later day is just another
# secret like.
#
# A pair usually has one conversation, but anonymity splits it: each
# person's secret (unrevealed) likes are their own conversation, so the
# other person never sees their name there (see split_threads).
# ---------------------------------------------------------------------------

def safe_next(default="/"):
    """The form's "next" page, but only if it's on this site (never "//evil.com")."""
    target = request.form.get("next") or default
    if not target.startswith("/") or target.startswith("//"):
        return default
    return target


def pair_notes(a_id, b_id):
    """Every like (and Huzz connection) between two people, oldest first."""
    return db.execute(
        """
        SELECT * FROM notes
        WHERE (sender_id = ? AND recipient_id = ?) OR (sender_id = ? AND recipient_id = ?)
        ORDER BY id
        """,
        a_id, b_id, b_id, a_id,
    )


def describe_pair(me_id, notes):
    """From me_id's side of a conversation, return (mine, theirs, can_see_them, blocked).

    mine/theirs are the latest like (or Weekly Match connection) I sent and
    the latest they sent (or None); a plain message ('dm' row) isn't a like.
    I can see who they are if I sent anything (so I already know), or if
    anything they sent me is revealed (messages always are).
    """
    likes = [n for n in notes if n["kind"] != "dm"]
    sent = [n for n in likes if n["sender_id"] == me_id]
    received = [n for n in likes if n["recipient_id"] == me_id]
    mine = sent[-1] if sent else None
    theirs = received[-1] if received else None
    can_see_them = any(n["sender_id"] == me_id or n["revealed"] for n in notes)
    blocked = any(n["blocked"] for n in notes)
    return mine, theirs, can_see_them, blocked


def is_match(notes):
    """True if the two people sent each other a like on the same day."""
    senders_by_day = {}
    for n in notes:
        if n["kind"] == "like":
            senders_by_day.setdefault(n["sent_on"], set()).add(n["sender_id"])
    return any(len(senders) == 2 for senders in senders_by_day.values())


def split_threads(notes):
    """Split a pair's rows in notes into conversations, oldest first.

    Everything revealed (messages, Weekly Match connections, likes after a
    match or a reveal) is one conversation where both people know each other.
    Each person's secret likes form their own conversation, where the other
    person sees "Secret admirer". So if your secret admirer also messages you
    by name, or you like them back on a different day, nothing gives away that
    they're the same person. Revealing yourself or matching joins them up.
    """
    known = [n for n in notes if n["revealed"]]
    secret = {}
    for n in notes:
        if not n["revealed"]:
            secret.setdefault(n["sender_id"], []).append(n)
    return sorted(([known] if known else []) + list(secret.values()), key=lambda t: t[0]["id"])


def thread_with(notes, note_id):
    """The conversation (from split_threads) that contains row note_id."""
    return next(t for t in split_threads(notes) if any(n["id"] == note_id for n in t))


def message_preview(message):
    """One-line summary of a message for the Roster list."""
    if message["kind"] == "gif":
        return "Sent a GIF"
    if message["kind"] == "date":
        return "📅 Sent a date plan"
    if message["kind"] == "voice":
        return "🎤 Voice message"
    if message["kind"] == "call":
        return "📞 " + message["body"]
    return message["body"]


@app.route("/admire", methods=["POST"])
@setup_required
def admire():
    """Send today's like to recipient_id (a like with an optional message)."""
    me_id = g.user["id"]
    recipient_id = int_in(request.form.get("recipient_id"), 1, 10**9)
    message = request.form.get("message", "").strip()
    back = safe_next(f"/profile/{recipient_id}" if recipient_id else "/")

    rows = db.execute("SELECT id, name FROM users WHERE id = ? AND setup_step >= ?", recipient_id, SETUP_DONE)
    if not rows:
        flash("That person isn't on Harvard Hinge.", "danger")
        return redirect("/")
    recipient = rows[0]

    if recipient["id"] == me_id:
        flash("Self-love is important, but you can't like yourself here.", "danger")
        return redirect(back)
    if len(message) > MAX_NOTE_LENGTH:
        flash(f"Notes can be at most {MAX_NOTE_LENGTH} characters.", "danger")
        return redirect(back)

    notes = pair_notes(me_id, recipient["id"])
    mine, theirs, _, blocked = describe_pair(me_id, notes)
    if blocked:
        flash("You can't like this person.", "warning")
        return redirect("/")
    already_matched = is_match(notes)
    # Once you've revealed yourself (or matched), later likes aren't anonymous either.
    revealed = int(already_matched or bool(mine and mine["revealed"]))
    # A match needs a like from them TODAY too, not on some earlier day.
    liked_me_today = any(n["sender_id"] == recipient["id"] and n["kind"] == "like" and n["sent_on"] == today()
                         for n in notes)

    try:
        note_id = db.execute(
            "INSERT INTO notes (sender_id, recipient_id, message, sent_on, revealed) VALUES (?, ?, ?, ?, ?)",
            me_id, recipient["id"], message, today(), revealed,
        )
    except ValueError:
        # The one-like-a-day UNIQUE index failed: they already used today's like.
        flash("You've already sent Today's Like. Come back tomorrow!", "warning")
        return redirect(back)
    # They already liked this user today, so today's like makes it a match:
    # reveal both and celebrate.
    if liked_me_today and not already_matched:
        db.execute(
            """
            UPDATE notes SET revealed = 1
            WHERE (sender_id = ? AND recipient_id = ?) OR (sender_id = ? AND recipient_id = ?)
            """,
            me_id, recipient["id"], recipient["id"], me_id,
        )
        chat_id = thread_with(pair_notes(me_id, recipient["id"]), note_id)[0]["id"]
        notify(recipient["id"], "match", me_id, chat_id)
        notify(me_id, "match", recipient["id"], chat_id, seen=True)  # they're about to see the match screen
        return redirect(f"/matched/{recipient['id']}")

    chat_id = thread_with(pair_notes(me_id, recipient["id"]), note_id)[0]["id"]
    notify(recipient["id"], "like", me_id if revealed else None, chat_id, note_id=note_id)
    # Instead of a banner, a short "Today's Like sent" animation (see /sent).
    session["love_note_sent"] = {"name": recipient["name"].split()[0], "revealed": bool(revealed),
                                 "again": mine is not None, "next": back}
    return redirect("/sent")


@app.route("/sent")
@setup_required
def love_note_sent():
    """The "Today's Like sent" animation, shown once after sending a like."""
    sent = session.pop("love_note_sent", None)
    if not sent:
        return redirect("/")
    return render_template("sent.html", sent=sent)


@app.route("/matched/<int:user_id>")
@setup_required
def matched(user_id):
    """The "You got a match!" screen, shown after a mutual like."""
    notes = pair_notes(g.user["id"], user_id)
    if not is_match(notes):
        abort(404)  # only for real matches
    other = db.execute("SELECT * FROM users WHERE id = ?", user_id)[0]
    return render_template(
        "matched.html", me=public_view(g.user, g.user["id"]),
        other=public_view(other, g.user["id"]), chat_id=next(n for n in notes if n["revealed"])["id"],
    )


@app.route("/inbox")
@app.route("/dms")
def old_roster_urls():
    """The Roster used to be called the inbox, then DMs."""
    return redirect("/roster")


@app.route("/roster")
@setup_required
def roster():
    """The Roster: your conversations, most recent activity first, plus a
    search bar to message anyone. (Notes are on Huzz Hunter.)

    A like alone doesn't put someone here. A conversation shows up once you
    choose to start a chat (opening it records it in opened_chats), or once
    either of you has sent a message."""
    me_id = g.user["id"]
    notes = db.execute("SELECT * FROM notes WHERE sender_id = ? OR recipient_id = ? ORDER BY id", me_id, me_id)

    # One conversation per thread (usually one per person; see split_threads).
    by_person = {}
    for n in notes:
        by_person.setdefault(n["recipient_id"] if n["sender_id"] == me_id else n["sender_id"], []).append(n)
    threads = [(other_id, pair, thread) for other_id, pair in by_person.items() for thread in split_threads(pair)]

    # The latest message in each conversation, found with one query.
    anchor = {n["id"]: thread[0]["id"] for _, _, thread in threads for n in thread}
    latest = {}
    if anchor:
        for m in db.execute("SELECT * FROM messages WHERE note_id IN (?) ORDER BY id", list(anchor)):
            latest[anchor[m["note_id"]]] = m
    opened = {row["chat_id"] for row in db.execute("SELECT chat_id FROM opened_chats WHERE user_id = ?", me_id)}
    unread = unread_chats(me_id)

    everyone = {u["id"]: u for u in db.execute("SELECT * FROM users WHERE setup_step >= ? AND id != ?", SETUP_DONE, me_id)}
    conversations = []
    for other_id, pair, thread in threads:
        chat_id = thread[0]["id"]
        if chat_id not in latest and chat_id not in opened:
            continue
        mine, theirs, can_see_them, blocked = describe_pair(me_id, thread)
        if is_match(pair) and can_see_them:
            status = "It's a match"
        elif any(n["kind"] == "huzz" for n in thread):
            status = "Your Weekly Match"
        elif theirs:
            times = sum(1 for n in thread if n["recipient_id"] == me_id)
            status = "Liked you" if times == 1 else f"Liked you {times} times"
        elif mine:
            status = "You liked them"
        else:
            status = "Say hi 👋"

        last = latest.get(chat_id)
        if blocked:
            preview = "Conversation closed"
        elif last:
            preview = message_preview(last)
        else:
            preview = next((n["message"] for n in reversed(thread) if n["message"]), status)
        timestamps = [local_date(n["created_at"]) for n in thread] + ([local_date(last["created_at"])] if last else [])
        conversations.append({
            "id": chat_id,
            # An anonymous admirer's identity is removed here in Python, before
            # the template sees it, so no template mistake can leak who they are.
            "other": public_view(everyone[other_id], me_id) if can_see_them else None,
            "status": status,
            "preview": preview,
            "last_activity": max(timestamps),
            "sort_key": (last["created_at"] if last else thread[-1]["created_at"]),
            "unread": chat_id in unread,
            "open": can_see_them,
        })
    conversations.sort(key=lambda c: c["sort_key"], reverse=True)

    # The search bar can start a chat with anyone on Harvard Hinge, except
    # people already in a named conversation here or behind a closed chat.
    named = {c["other"]["id"] for c in conversations if c["other"] and c["open"]}
    closed = {other_id for other_id, pair in by_person.items() if describe_pair(me_id, pair)[3]}
    startable = sorted((public_view(u, me_id) for u in everyone.values() if u["id"] not in named | closed),
                       key=lambda p: p["name"])

    return render_template("roster.html", conversations=conversations, startable=startable)


@app.route("/message/<int:user_id>", methods=["POST"])
@setup_required
def message_person(user_id):
    """Open a chat with anyone, by name (from the Roster's search bar or a
    profile's Message button). Messaging isn't a like and is never anonymous:
    it goes in the conversation where you both know who the other is,
    starting one (a 'dm' row in notes) if there isn't one yet."""
    me_id = g.user["id"]
    if user_id == me_id:
        return redirect("/roster")
    if not db.execute("SELECT 1 FROM users WHERE id = ? AND setup_step >= ?", user_id, SETUP_DONE):
        abort(404)
    notes = pair_notes(me_id, user_id)
    if describe_pair(me_id, notes)[3]:
        flash("This conversation has been closed.", "warning")
        return redirect("/roster")
    known = [n for n in notes if n["revealed"]]
    if known:
        return redirect(f"/chat/{known[0]['id']}")
    chat_id = db.execute(
        "INSERT INTO notes (sender_id, recipient_id, message, sent_on, revealed, kind) VALUES (?, ?, '', ?, 1, 'dm')",
        me_id, user_id, today(),
    )
    return redirect(f"/chat/{chat_id}")


@app.route("/status", methods=["POST"])
@setup_required
def status():
    """Post or clear your Instagram-style note (shown for 24 hours above your
    picture on Huzz Hunter and on your profile)."""
    text = " ".join(request.form.get("note", "").split())
    if request.form.get("action") == "clear" or not text:
        db.execute("UPDATE users SET note = NULL, note_at = NULL WHERE id = ?", g.user["id"])
        flash("Note deleted.", "success")
    elif len(text) > MAX_STATUS_LENGTH:
        flash(f"Notes can be up to {MAX_STATUS_LENGTH} characters.", "danger")
    else:
        db.execute("UPDATE users SET note = ?, note_at = CURRENT_TIMESTAMP WHERE id = ?", text, g.user["id"])
        flash("Note shared. It disappears in 24 hours.", "success")
    return redirect("/search")


def load_note_for(note_id, user_id):
    """Return the like if user_id sent or received it; otherwise 404."""
    rows = db.execute("SELECT * FROM notes WHERE id = ?", note_id)
    if not rows or user_id not in (rows[0]["sender_id"], rows[0]["recipient_id"]):
        abort(404)
    return rows[0]


def format_date_plan(iso):
    """'2026-12-11T19:00' -> 'Fri, Dec 11 · 7:00 PM'"""
    when = datetime.fromisoformat(iso)
    return f"{when:%a}, {when:%b} {when.day} · {when.hour % 12 or 12}:{when:%M} {'AM' if when.hour < 12 else 'PM'}"


@app.route("/chat/<int:note_id>", methods=["GET", "POST"])
@setup_required
def chat(note_id):
    """A conversation. POST sends a text, a GIF, or a date plan."""
    me_id = g.user["id"]
    note = load_note_for(note_id, me_id)
    other_id = note["recipient_id"] if note["sender_id"] == me_id else note["sender_id"]
    pair = pair_notes(me_id, other_id)
    notes = thread_with(pair, note_id)
    chat_id = notes[0]["id"]
    if note_id != chat_id:
        return redirect(f"/chat/{chat_id}")  # always use the conversation's first row
    mine, theirs, can_see_them, blocked = describe_pair(me_id, notes)

    if request.method == "POST":
        kind = request.form.get("kind", "text")
        if blocked:
            flash("This conversation has been closed.", "warning")
        elif kind == "text":
            body = request.form.get("body", "").strip()
            if not body or len(body) > MAX_MESSAGE_LENGTH:
                flash(f"Messages must be 1 to {MAX_MESSAGE_LENGTH} characters.", "danger")
            else:
                db.execute("INSERT INTO messages (note_id, sender_id, body) VALUES (?, ?, ?)", chat_id, me_id, body)
                push_new_message(other_id, notes, chat_id, body if len(body) <= 100 else body[:99] + "…")
        elif kind == "gif":
            gif = request.form.get("gif")
            if gif not in GIFS:
                abort(400)
            db.execute("INSERT INTO messages (note_id, sender_id, kind, body) VALUES (?, ?, 'gif', ?)",
                       chat_id, me_id, gif)
            push_new_message(other_id, notes, chat_id, "Sent a GIF")
        elif kind == "date" and perk_lock("date"):
            flash(f"Planning a date unlocks when {invites.NEEDED['date']} friends join. Invite them from Invite friends.", "warning")
        elif kind == "date":
            place = request.form.get("place", "").strip()
            try:
                when = datetime.strptime(f"{request.form.get('date')} {request.form.get('time')}", "%Y-%m-%d %H:%M")
            except ValueError:
                when = None
            if when is None:
                flash("Please pick a date and time.", "danger")
            elif when <= now().replace(tzinfo=None):
                flash("Pick a time in the future.", "danger")
            elif not place or len(place) > 100:
                flash("Say where you'd like to meet (up to 100 characters).", "danger")
            else:
                db.execute(
                    """
                    INSERT INTO messages (note_id, sender_id, kind, body, date_at, date_status)
                    VALUES (?, ?, 'date', ?, ?, 'pending')
                    """,
                    chat_id, me_id, place, when.isoformat(timespec="minutes"),
                )
                push_new_message(other_id, notes, chat_id, f"Wants to go on a date: {place}, {format_date_plan(when.isoformat(timespec='minutes'))}")
        else:
            abort(400)
        return redirect(f"/chat/{chat_id}")

    # Opening a chat ("Start chatting") is what puts it on your Roster,
    # and reading it clears its unread dot.
    db.execute("INSERT OR IGNORE INTO opened_chats (user_id, chat_id) VALUES (?, ?)", me_id, chat_id)
    db.execute(
        """
        INSERT INTO chat_reads (user_id, chat_id, last_read_id)
        VALUES (?, ?, (SELECT COALESCE(MAX(id), 0) FROM messages WHERE note_id IN (?)))
        ON CONFLICT (user_id, chat_id) DO UPDATE SET last_read_id = excluded.last_read_id
        """,
        me_id, chat_id, [n["id"] for n in notes],
    )

    other = db.execute("SELECT * FROM users WHERE id = ?", other_id)[0]
    other_profile = public_view(other, me_id) if can_see_them else None
    other_label = other["name"] if can_see_them else "Secret admirer"

    # Calendars: only combine both people's free time once each knows who
    # the other is, so an anonymous admirer can't learn someone's schedule.
    share_calendars = all(n["revealed"] for n in notes)
    i_have_calendar = bool(g.user["calendar_source"])
    they_have_calendar = bool(other["calendar_source"]) and share_calendars
    calendar_ids = []
    if i_have_calendar:
        gcal.sync_busy(db, me_id)
        calendar_ids.append(me_id)
    if they_have_calendar:
        gcal.sync_busy(db, other_id)
        calendar_ids.append(other_id)
    availability = {
        "mine": i_have_calendar,
        "theirs": they_have_calendar,
        "slots": gcal.free_slots(db, calendar_ids) if calendar_ids else [],
    }

    # Date ideas from what you have in common, once you both know who the
    # other is (so they can't hint at a secret admirer's profile). Then the
    # classic spots. ?plan=<place> opens the planner with that place filled in.
    ideas = date_ideas_for(me_id, other_id) if share_calendars else []
    date_spots = list(dict.fromkeys([i["place"] for i in ideas] + DATE_SPOTS))
    # Planning a date is an invite perk (answering a date someone else sent isn't).
    date_lock = perk_lock("date")
    plan = request.args.get("plan", "").strip()[:100] if not date_lock else ""

    likes = [{"mine": n["sender_id"] == me_id, "message": n["message"], "sent_on": n["sent_on"], "huzz": n["kind"] == "huzz"}
             for n in notes if n["kind"] != "dm"]
    messages = []
    for m in db.execute("SELECT * FROM messages WHERE note_id IN (?) ORDER BY id", [n["id"] for n in notes]):
        messages.append({
            "id": m["id"], "mine": m["sender_id"] == me_id, "kind": m["kind"], "body": m["body"],
            "when": format_date_plan(m["date_at"]) if m["kind"] == "date" else None,
            "status": m["date_status"],
        })

    # Like Discord: an empty conversation suggests a first GIF to break the ice: Yardley waving.
    suggested_gif = "wave" if not messages and not blocked else None

    return render_template(
        "chat.html", chat_id=chat_id, other_label=other_label, other_profile=other_profile,
        likes=likes, messages=messages, matched=is_match(pair) and can_see_them, blocked=blocked,
        can_reveal=mine is not None and not mine["revealed"] and not blocked,
        suggested_gif=suggested_gif, gifs=GIFS, max_length=MAX_MESSAGE_LENGTH,
        min_date=today(), availability=availability, date_spots=date_spots, ideas=ideas, plan=plan,
        date_lock=date_lock,
    )


@app.route("/chat/<int:note_id>/reveal", methods=["POST"])
@setup_required
def reveal(note_id):
    """You liked someone anonymously and now choose to reveal who you are."""
    note = load_note_for(note_id, g.user["id"])
    other_id = note["recipient_id"] if note["sender_id"] == g.user["id"] else note["sender_id"]
    db.execute("UPDATE notes SET revealed = 1 WHERE sender_id = ? AND recipient_id = ?", g.user["id"], other_id)
    flash("You've revealed yourself. Good luck!", "success")
    return redirect(f"/chat/{note_id}")


@app.route("/chat/<int:note_id>/block", methods=["POST"])
@setup_required
def block(note_id):
    """Close a conversation for good. Neither person can message or like the other again."""
    note = load_note_for(note_id, g.user["id"])
    db.execute(
        """
        UPDATE notes SET blocked = 1
        WHERE (sender_id = ? AND recipient_id = ?) OR (sender_id = ? AND recipient_id = ?)
        """,
        note["sender_id"], note["recipient_id"], note["recipient_id"], note["sender_id"],
    )
    flash("Conversation closed. They can't message you again.", "success")
    return redirect("/roster")


@app.route("/chat/<int:note_id>/date/<int:message_id>", methods=["POST"])
@setup_required
def respond_to_date(note_id, message_id):
    """Accept or decline a date plan the other person sent."""
    me_id = g.user["id"]
    note = load_note_for(note_id, me_id)
    notes = thread_with(pair_notes(note["sender_id"], note["recipient_id"]), note_id)
    rows = db.execute("SELECT * FROM messages WHERE id = ? AND kind = 'date' AND note_id IN (?)",
                      message_id, [n["id"] for n in notes])
    if not rows:
        abort(404)
    if rows[0]["sender_id"] == me_id:
        abort(403)  # you can't answer your own plan
    action = request.form.get("action")
    if action not in ("accepted", "declined"):
        abort(400)
    if rows[0]["date_status"] == "pending":
        db.execute("UPDATE messages SET date_status = ? WHERE id = ?", action, message_id)
    return redirect(f"/chat/{notes[0]['id']}")


@app.route("/date/<int:message_id>.ics")
@setup_required
def date_calendar_file(message_id):
    """Download an accepted date as an .ics file for Google/Apple Calendar."""
    rows = db.execute(
        """
        SELECT messages.*, notes.sender_id AS a, notes.recipient_id AS b
        FROM messages JOIN notes ON notes.id = messages.note_id
        WHERE messages.id = ? AND messages.kind = 'date' AND messages.date_status = 'accepted'
        """,
        message_id,
    )
    if not rows or g.user["id"] not in (rows[0]["a"], rows[0]["b"]):
        abort(404)
    plan = rows[0]
    start = datetime.fromisoformat(plan["date_at"])
    end = start + timedelta(hours=1)

    def escape(text):
        # iCalendar requires these characters to be backslash-escaped.
        return text.replace("\\", "\\\\").replace(";", "\;").replace(",", "\\,").replace("\n", "\\n")

    lines = [
        "BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Harvard Hinge//EN",
        "BEGIN:VEVENT",
        f"UID:date-{message_id}@harvard-hinge",
        f"DTSTAMP:{datetime.now(timezone.utc):%Y%m%dT%H%M%SZ}",
        f"DTSTART;TZID=America/New_York:{start:%Y%m%dT%H%M%S}",
        f"DTEND;TZID=America/New_York:{end:%Y%m%dT%H%M%S}",
        "SUMMARY:Date (Harvard Hinge)",
        f"LOCATION:{escape(plan['body'])}",
        "END:VEVENT", "END:VCALENDAR",
    ]
    return Response("\r\n".join(lines) + "\r\n", mimetype="text/calendar",
                    headers={"Content-Disposition": f"attachment; filename=date-{message_id}.ics"})


# ---------------------------------------------------------------------------
# Voice messages and voice calls
# ---------------------------------------------------------------------------

RING_SECONDS = 45  # an unanswered call counts as missed after this long
MAX_SDP_LENGTH = 20000

# What browsers record in, recognized by each format's first bytes (like save_photo()).
AUDIO_TYPES = {"webm": "audio/webm", "ogg": "audio/ogg", "m4a": "audio/mp4", "wav": "audio/wav"}


def audio_extension(header):
    """'webm', 'ogg', 'm4a', or 'wav' from a file's first 12 bytes, or None."""
    if header[:4] == b"\x1a\x45\xdf\xa3":
        return "webm"      # Chrome, Firefox
    if header[:4] == b"OggS":
        return "ogg"       # Firefox
    if header[4:8] == b"ftyp":
        return "m4a"       # Safari
    if header[:4] == b"RIFF" and header[8:12] == b"WAVE":
        return "wav"
    return None


def chat_for(note_id):
    """(chat_id, notes, other_id) for a conversation the logged-in user is in; 404 otherwise."""
    note = load_note_for(note_id, g.user["id"])
    other_id = note["recipient_id"] if note["sender_id"] == g.user["id"] else note["sender_id"]
    notes = thread_with(pair_notes(g.user["id"], other_id), note_id)
    return notes[0]["id"], notes, other_id


@app.route("/chat/<int:note_id>/voice", methods=["POST"])
@setup_required
def send_voice(note_id):
    """Save a voice message recorded in the browser (see static/voice.js)."""
    chat_id, notes, other_id = chat_for(note_id)
    if any(n["blocked"] for n in notes):
        return jsonify(error="This conversation has been closed."), 403
    audio = request.files.get("audio")
    if audio is None:
        return jsonify(error="No recording received."), 400
    header = audio.stream.read(12)
    audio.stream.seek(0)
    extension = audio_extension(header)
    if extension is None:
        return jsonify(error="That recording format isn't supported."), 400

    filename = f"{chat_id}-{secrets.token_hex(8)}.{extension}"
    audio.save(os.path.join(voice_folder(), filename))
    db.execute("INSERT INTO messages (note_id, sender_id, kind, body) VALUES (?, ?, 'voice', ?)",
               chat_id, g.user["id"], filename)
    push_new_message(other_id, notes, chat_id, "Sent a voice message 🎤")
    return jsonify(ok=True)


@app.route("/voice/<int:message_id>")
@setup_required
def play_voice(message_id):
    """Serve a voice message, only to the two people in its conversation."""
    rows = db.execute(
        """
        SELECT messages.body, notes.sender_id AS a, notes.recipient_id AS b
        FROM messages JOIN notes ON notes.id = messages.note_id
        WHERE messages.id = ? AND messages.kind = 'voice'
        """,
        message_id,
    )
    if not rows or g.user["id"] not in (rows[0]["a"], rows[0]["b"]):
        abort(404)
    filename = rows[0]["body"]
    return send_from_directory(voice_folder(), filename, mimetype=AUDIO_TYPES[filename.rsplit(".", 1)[1]])


def end_call(call, body):
    """Mark a call ended and leave a record of it in the chat (e.g. "Voice call · 3 min")."""
    db.execute("UPDATE calls SET status = 'ended' WHERE id = ?", call["id"])
    db.execute("INSERT INTO messages (note_id, sender_id, kind, body) VALUES (?, ?, 'call', ?)",
               call["chat_id"], call["caller_id"], body)


def live_call(chat_id):
    """The conversation's ringing or active call, or None. A call nobody answers becomes "missed"."""
    rows = db.execute(
        """
        SELECT *, strftime('%s', 'now') - strftime('%s', created_at) AS age
        FROM calls WHERE chat_id = ? AND status != 'ended' ORDER BY id DESC LIMIT 1
        """,
        chat_id,
    )
    if not rows:
        return None
    call = rows[0]
    if call["status"] == "ringing" and call["age"] > RING_SECONDS:
        end_call(call, "Missed voice call")
        return None
    return call


@app.route("/chat/<int:note_id>/call", methods=["GET", "POST"])
@setup_required
def voice_call(note_id):
    """Voice call signaling (the browser side is static/call.js).

    The audio goes directly between the two browsers with WebRTC. The server
    only relays each side's connection description ("SDP"): the caller's
    offer, then the callee's answer. Both pages GET this every couple of
    seconds to see what changed. POST takes JSON: {"action": "start" | "answer"
    | "decline" | "end", "id": call id, "sdp": description}.
    """
    chat_id, notes, other_id = chat_for(note_id)
    me_id = g.user["id"]
    current = live_call(chat_id)

    if request.method == "GET":
        if current is None:
            return jsonify(call=None)
        incoming = current["caller_id"] != me_id
        return jsonify(call={
            "id": current["id"],
            "status": current["status"],
            "incoming": incoming,
            # Each side only needs the other side's description.
            "offer": current["offer"] if incoming else None,
            "answer": None if incoming else current["answer"],
        })

    data = request.get_json(silent=True) or {}
    action = data.get("action")
    sdp = data.get("sdp") or ""

    if action == "start":
        if any(n["blocked"] for n in notes):
            return jsonify(error="This conversation has been closed."), 403
        if current:
            return jsonify(error="There's already a call in progress."), 409
        if not sdp or len(sdp) > MAX_SDP_LENGTH:
            abort(400)
        call_id = db.execute("INSERT INTO calls (chat_id, caller_id, offer) VALUES (?, ?, ?)", chat_id, me_id, sdp)
        return jsonify(id=call_id)

    if current is None or current["id"] != data.get("id"):
        return jsonify(error="That call has ended."), 409

    if action == "answer":
        if current["caller_id"] == me_id or current["status"] != "ringing":
            abort(403)
        if not sdp or len(sdp) > MAX_SDP_LENGTH:
            abort(400)
        db.execute("UPDATE calls SET answer = ?, status = 'active', answered_at = CURRENT_TIMESTAMP WHERE id = ?",
                   sdp, current["id"])
        return jsonify(ok=True)

    if action in ("end", "decline"):
        if current["status"] == "active":
            seconds = db.execute("SELECT strftime('%s', 'now') - strftime('%s', answered_at) AS s FROM calls WHERE id = ?",
                                 current["id"])[0]["s"]
            end_call(current, f"Voice call · {max(1, round(seconds / 60))} min")
        elif action == "decline":
            end_call(current, "Declined voice call")
        else:
            end_call(current, "Missed voice call")
        return jsonify(ok=True)

    abort(400)


@app.route("/calls/incoming")
@setup_required
def incoming_call():
    """Is anyone calling me right now? Every page checks this (static/incoming.js)."""
    me_id = g.user["id"]
    rows = db.execute(
        """
        SELECT calls.chat_id, calls.caller_id
        FROM calls JOIN notes ON notes.id = calls.chat_id
        WHERE calls.status = 'ringing' AND calls.caller_id != ?
          AND (notes.sender_id = ? OR notes.recipient_id = ?)
          AND calls.created_at > datetime('now', ?)
        ORDER BY calls.id DESC LIMIT 1
        """,
        me_id, me_id, me_id, f"-{RING_SECONDS} seconds",
    )
    if not rows:
        return jsonify(call=None)
    caller_id = rows[0]["caller_id"]
    _, _, can_see_them, _ = describe_pair(me_id, thread_with(pair_notes(me_id, caller_id), rows[0]["chat_id"]))
    # An anonymous admirer stays anonymous when they call, too.
    caller = db.execute("SELECT name FROM users WHERE id = ?", caller_id)[0]["name"] if can_see_them else "Secret admirer"
    return jsonify(call={"chat_id": rows[0]["chat_id"], "caller": caller})


# ---------------------------------------------------------------------------
# Spotify: "What I'm listening to" and listening along (see spotify.py)
# ---------------------------------------------------------------------------

def spotify_redirect_uri():
    return os.environ.get("SPOTIFY_REDIRECT_URI") or url_for("spotify_callback", _external=True)


def listening_host(user_id):
    """{id, name} of the person user_id is listening along with, or None."""
    rows = db.execute(
        "SELECT users.id, users.name FROM listening JOIN users ON users.id = listening.host_id WHERE listener_id = ?",
        user_id)
    return rows[0] if rows else None


@app.route("/spotify/connect")
@setup_required
def spotify_connect():
    """Send the user to Spotify to allow reading (and, for listening along, starting) playback."""
    if not spotify.is_configured():
        flash("Spotify sign-in isn't set up on this server yet (see the README). "
              "The demo accounts use sample playlists instead.", "warning")
        return redirect("/connections")
    state = secrets.token_urlsafe(16)
    session["spotify_state"] = state
    return redirect(spotify.authorization_url(spotify_redirect_uri(), state))


@app.route("/spotify/callback")
@setup_required
def spotify_callback():
    expected = session.pop("spotify_state", None)
    if not expected or request.args.get("state") != expected or not request.args.get("code"):
        flash("Spotify wasn't connected. Please try again.", "warning")
    elif spotify.exchange_code(db, g.user["id"], request.args["code"], spotify_redirect_uri()):
        flash("Spotify connected! Your profile now shows what you're listening to.", "success")
    else:
        flash("Spotify didn't accept the connection. Please try again.", "danger")
    return redirect("/connections")


@app.route("/spotify/disconnect", methods=["POST"])
@setup_required
def spotify_disconnect():
    spotify.disconnect(db, g.user["id"])
    flash("Spotify disconnected.", "success")
    return redirect("/connections")


@app.route("/spotify/visibility", methods=["POST"])
@setup_required
def spotify_visibility():
    """Show or hide "What I'm listening to" on your profile."""
    db.execute("UPDATE spotify_accounts SET shown = ? WHERE user_id = ?", int("shown" in request.form), g.user["id"])
    flash("Saved.", "success")
    return redirect("/connections")


@app.route("/listen/<int:host_id>", methods=["POST"])
@setup_required
def listen_along(host_id):
    """Join host_id's listening session, like Discord's "Listen Along"."""
    me_id = g.user["id"]
    music = spotify.account(db, host_id)
    blocked = describe_pair(me_id, pair_notes(me_id, host_id))[3]
    if host_id == me_id or not music or not music["shown"] or blocked:
        abort(404)
    track = spotify.now_playing(db, host_id)
    db.execute(
        """
        INSERT INTO listening (listener_id, host_id, track_id) VALUES (?, ?, ?)
        ON CONFLICT (listener_id) DO UPDATE SET host_id = excluded.host_id, track_id = excluded.track_id,
            started_at = CURRENT_TIMESTAMP
        """,
        me_id, host_id, track["track_id"] if track else None,
    )
    spotify.play_along(db, me_id, track)
    return redirect(safe_next(f"/profile/{host_id}"))


@app.route("/listen/leave", methods=["POST"])
@setup_required
def leave_listening():
    db.execute("DELETE FROM listening WHERE listener_id = ?", g.user["id"])
    return redirect(safe_next("/"))


@app.route("/listen/state")
@setup_required
def listening_state():
    """What the person you're listening along with is playing (static/listen.js
    asks every 10 seconds). When they move to a new song, this also starts
    it on your Spotify if you've connected a Premium account."""
    me_id = g.user["id"]
    rows = db.execute("SELECT * FROM listening WHERE listener_id = ?", me_id)
    if not rows:
        return jsonify({"listening": False})
    host = db.execute("SELECT id, name FROM users WHERE id = ?", rows[0]["host_id"])[0]
    track = spotify.now_playing(db, host["id"])
    synced = False
    if track and track["track_id"] != rows[0]["track_id"]:
        db.execute("UPDATE listening SET track_id = ? WHERE listener_id = ?", track["track_id"], me_id)
        synced = spotify.play_along(db, me_id, track)
    return jsonify({"listening": True, "host": host["name"].split()[0], "host_id": host["id"], "track": track,
                    "synced": synced})


# ---------------------------------------------------------------------------
# Google Calendar (see gcal.py)
# ---------------------------------------------------------------------------

def calendar_redirect_uri():
    """Where Google sends people back to. Must exactly match the OAuth client's setting."""
    return os.environ.get("GOOGLE_REDIRECT_URI") or url_for("calendar_callback", _external=True)


@app.route("/calendar/connect")
@setup_required
def calendar_connect():
    """Send the user to Google to allow access to their free/busy times."""
    if not gcal.is_configured():
        flash("Google Calendar isn't set up on this server yet (see the README). "
              "The demo accounts use sample calendars instead.", "warning")
        return redirect("/connections")
    state = secrets.token_urlsafe(16)
    session["oauth_state"] = state
    return redirect(gcal.authorization_url(calendar_redirect_uri(), state))


@app.route("/calendar/callback")
@setup_required
def calendar_callback():
    """Google sends the user back here with a one-time code."""
    expected = session.pop("oauth_state", None)
    if not expected or request.args.get("state") != expected:
        flash("That calendar connection link expired. Please try again.", "danger")
        return redirect("/connections")
    code = request.args.get("code")
    if not code:
        flash("Calendar not connected.", "warning")
        return redirect("/connections")
    if gcal.exchange_code(db, g.user["id"], code, calendar_redirect_uri()):
        flash("Google Calendar connected! Date plans will now show when you're both free.", "success")
    else:
        flash("Google didn't accept the connection. Please try again.", "danger")
    return redirect("/connections")


@app.route("/calendar/disconnect", methods=["POST"])
@setup_required
def calendar_disconnect():
    """Forget the user's calendar."""
    gcal.disconnect(db, g.user["id"])
    flash("Calendar disconnected.", "success")
    return redirect("/connections")


# ---------------------------------------------------------------------------
# Weekly Match: weekly quiz, countdown, reveal, and connecting
#
# Each week's quiz closes and matches are revealed Sunday at 8 PM Boston
# time. The first request after that runs match.py's matching automatically
# (or run `python match.py` to reveal early, e.g. for a demo).
#
# If you Connect with your Huzz, you keep them: you're left out of the next
# weeks' quizzes and matching until you choose "Start fresh". If you don't
# connect, it resets with a new quiz and a new Huzz every week.
# ---------------------------------------------------------------------------

REVEAL_WEEKDAY, REVEAL_HOUR = 7, 20   # Sunday, 8 PM


def reveal_time(week):
    """When a week's Huzz is revealed: Sunday 8 PM Boston, as an aware datetime."""
    year, number = week.split("-W")
    sunday = date.fromisocalendar(int(year), int(number), REVEAL_WEEKDAY)
    return datetime(sunday.year, sunday.month, sunday.day, REVEAL_HOUR, tzinfo=TIMEZONE)


def next_reveal():
    """The next reveal still to come, for countdowns. After this Sunday's 8 PM
    it's next Sunday's: a countdown to a time already past would read zero."""
    reveal = reveal_time(current_week())
    return reveal if now() < reveal else reveal + timedelta(days=7)


def huzz_reveal_label():
    """'Sunday at 8 PM' style text for the walkthrough and quiz pages."""
    return "Sunday at 8 PM"


def previous_week(week):
    year, number = week.split("-W")
    monday = date.fromisocalendar(int(year), int(number), 1) - timedelta(days=7)
    y, w, _ = monday.isocalendar()
    return f"{y}-W{w:02d}"


MATCHING_LOCK = threading.Lock()
MATCHED_WEEKS = set()   # (world, week) pairs whose matching has already run


@app.before_request
def ensure_weekly_matching():
    """Once a week's reveal time has passed, run that week's matching (once).
    Several requests can arrive together (a page and its polling), so only one
    runs it: the rest wait, then find it done instead of running it again."""
    if g.get("user") is None or request.endpoint in (None, "static"):
        return
    week = current_week()
    for w in (previous_week(week), week):
        if (world(), w) in MATCHED_WEEKS or now() < reveal_time(w):
            continue
        if not matching_has_run(w):
            with MATCHING_LOCK:
                if not matching_has_run(w):
                    weekly_matching.run(db, w)
                    waiting = [r["user_id"] for r in db.execute(
                        "SELECT DISTINCT user_id FROM notifications WHERE kind = 'huzz' AND seen = 0")]
                    push.send(db.current(), waiting, "Harvard Hinge", "Your Weekly Match is here 👀", "/")
        MATCHED_WEEKS.add((world(), w))   # remembered, so later requests skip the database check


def latest_huzz(user_id):
    """The user's most recent Huzz: {week, partner (users row)} or None."""
    rows = db.execute(
        """
        SELECT week, CASE WHEN user_a = ? THEN user_b ELSE user_a END AS partner_id
        FROM matches WHERE user_a = ? OR user_b = ? ORDER BY week DESC LIMIT 1
        """,
        user_id, user_id, user_id,
    )
    if not rows:
        return None
    partner = db.execute("SELECT * FROM users WHERE id = ?", rows[0]["partner_id"])
    return {"week": rows[0]["week"], "partner": partner[0]} if partner else None


def huzz_words(user_id, partner_id, week):
    """Two people's compatibility for a given week (compatibility(): a total
    and a score per part, all 0-100), plus shared interests. The Huzz pages
    show these as big numbers."""
    people = load_people(db)
    if user_id not in people or partner_id not in people:
        return None, []
    weekly = load_weekly(db, week)
    compat = compatibility(people[user_id], people[partner_id], weekly.get(user_id), weekly.get(partner_id),
                           get_weekly_questions(week))
    return compat, shared_interests(people[user_id], people[partner_id])


def date_ideas_for(user_id, other_id, limit=3):
    """Date ideas for two people from what they have in common (dates.py)."""
    people = load_people(db)
    if user_id not in people or other_id not in people:
        return []
    return date_ideas(people[user_id], people[other_id], bool(spotify.account(db, user_id)),
                      bool(spotify.account(db, other_id)), limit)


def plan_link(chat_id, place):
    """A link that opens a chat's date planner with the place filled in."""
    return f"/chat/{chat_id}?plan={quote(place)}"


def huzz_connection(user_id, partner_id):
    """The chat id if user_id has connected with partner_id through Huzz (or they've matched), else None."""
    notes = pair_notes(user_id, partner_id)
    if not any(n["sender_id"] == user_id and n["kind"] == "huzz" for n in notes) and not is_match(notes):
        return None
    # Connections and matches are revealed, so they're in the conversation where you know each other.
    return next(n for n in notes if n["revealed"])["id"]


@app.route("/quiz", methods=["GET", "POST"])
@setup_required
def quiz():
    """This week's three-question quiz. Answers can change until the reveal."""
    user_id = g.user["id"]
    week = current_week()
    questions = get_weekly_questions(week)
    closed = matching_has_run(week)

    if g.user["huzz_hold"]:
        flash("You're connected with your Weekly Match, so you're sitting out the weekly quiz. "
              "Tap Start fresh on Weekly Match to get a new one.", "warning")
        return redirect("/huzz")

    if request.method == "POST":
        if closed:
            flash("This week's matches are already out. A new quiz opens Monday!", "warning")
            return redirect("/huzz")

        # Validate every answer before saving any.
        answers = []
        for i, q in enumerate(questions):
            raw = request.form.get(f"q{i}", "").strip()
            if q["kind"] == "text":
                if not 10 <= len(raw) <= MAX_FREE_RESPONSE:
                    flash(f"Your written answer should be 10 to {MAX_FREE_RESPONSE} characters.", "danger")
                    return redirect("/quiz")
                answers.append((None, raw))
            else:
                high = len(q["choices"]) - 1 if q["kind"] == "choice" else 5
                low = 0 if q["kind"] == "choice" else 1
                value = int_in(raw, low, high)
                if value is None:
                    flash("Please answer every question.", "danger")
                    return redirect("/quiz")
                answers.append((value, None))

        for i, (value, text) in enumerate(answers):
            db.execute(
                """
                INSERT INTO answers (user_id, week, question_num, value, text) VALUES (?, ?, ?, ?, ?)
                ON CONFLICT (user_id, week, question_num)
                DO UPDATE SET value = excluded.value, text = excluded.text
                """,
                user_id, week, i, value, text,
            )
        flash("You're in! Your Weekly Match is revealed Sunday at 8 PM.", "success")
        return redirect("/huzz")

    existing = load_weekly(db, week).get(user_id, {})
    return render_template("quiz.html", week=week, questions=questions, existing=existing,
                           closed=closed, max_length=MAX_FREE_RESPONSE)


@app.route("/match")
@app.route("/matches")
def old_match_urls():
    """Weekly Match used to live at /match and /matches."""
    return redirect("/huzz")


@app.route("/huzz")
@setup_required
def huzz():
    """Weekly Match: countdown to the reveal, your latest Huzz, and past ones."""
    user_id = g.user["id"]
    week = current_week()
    answered = bool(db.execute("SELECT 1 FROM answers WHERE user_id = ? AND week = ? LIMIT 1", user_id, week))

    rows = db.execute(
        """
        SELECT week, CASE WHEN user_a = ? THEN user_b ELSE user_a END AS partner_id
        FROM matches WHERE user_a = ? OR user_b = ? ORDER BY week DESC
        """,
        user_id, user_id, user_id,
    )
    ids = [r["partner_id"] for r in rows]
    users = {u["id"]: u for u in db.execute("SELECT * FROM users WHERE id IN (?)", ids)} if ids else {}
    history = [{"week": r["week"], "partner": public_view(users[r["partner_id"]], user_id)} for r in rows]

    latest = history[0] if history else None
    # Seeing your Weekly Match is an invite perk. Everyone who takes the quiz
    # is still matched; without the perk you just see that a match is waiting.
    weekly_lock = perk_lock("weekly")
    if weekly_lock:
        return render_template(
            "huzz.html", week=week, answered=answered, quiz_closed=matching_has_run(week),
            reveal_at=next_reveal().isoformat(), hold=g.user["huzz_hold"],
            weekly_lock=weekly_lock, waiting=latest is not None, past=[])
    score, shared, side_by_side, chat_id, ideas = None, [], [], None, []
    if latest:
        partner_id = latest["partner"]["id"]
        score, shared = huzz_words(user_id, partner_id, latest["week"])
        weekly = load_weekly(db, latest["week"])
        for i, q in enumerate(get_weekly_questions(latest["week"])):
            mine, theirs = weekly.get(user_id, {}).get(i), weekly.get(partner_id, {}).get(i)
            if not mine or not theirs:
                continue
            if q["kind"] == "choice":
                side_by_side.append((q["text"], q["choices"][mine["value"]], q["choices"][theirs["value"]]))
            elif q["kind"] == "scale":
                side_by_side.append((q["text"], f"{mine['value']}/5", f"{theirs['value']}/5"))
            else:
                side_by_side.append((q["text"], mine["text"], theirs["text"]))
        chat_id = huzz_connection(user_id, partner_id)
        ideas = date_ideas_for(user_id, partner_id)
        score = locked_score(score)

    return render_template(
        "huzz.html", week=week, answered=answered, quiz_closed=matching_has_run(week),
        reveal_at=next_reveal().isoformat(), hold=g.user["huzz_hold"],
        latest=latest, score=score, shared=shared, side_by_side=side_by_side, chat_id=chat_id,
        ideas=ideas if latest else [], date_lock=perk_lock("date"),
        past=history[1:],
    )


@app.route("/huzz/reveal")
@setup_required
def huzz_reveal():
    """The big reveal animation: "Your Weekly Match is..." with Connect."""
    user_id = g.user["id"]
    db.execute("UPDATE notifications SET seen = 1, pushed = 1 WHERE user_id = ? AND kind = 'huzz'", user_id)
    if perk_lock("weekly"):
        return redirect("/huzz")
    latest = latest_huzz(user_id)
    score, shared = huzz_words(user_id, latest["partner"]["id"], latest["week"]) if latest else (None, [])
    return render_template(
        "huzz_reveal.html", me=public_view(g.user, user_id),
        partner=public_view(latest["partner"], user_id) if latest else None,
        score=locked_score(score), shared=shared,
        chat_id=huzz_connection(user_id, latest["partner"]["id"]) if latest else None,
    )


@app.route("/huzz/new")
@setup_required
def huzz_new():
    """"A new Weekly Match quiz just dropped": shown once each week."""
    db.execute("UPDATE users SET quiz_intro_week = ? WHERE id = ?", current_week(), g.user["id"])
    return render_template("huzz_new.html", reveal_at=next_reveal().isoformat())


@app.route("/huzz/connect", methods=["POST"])
@setup_required
def huzz_connect():
    """Start a chat with your latest Huzz (without spending your daily like).
    Connecting keeps your Huzz: the weekly quiz stops resetting for you."""
    user_id = g.user["id"]
    if perk_lock("weekly"):
        return locked("weekly")
    latest = latest_huzz(user_id)
    if latest is None:
        abort(404)
    partner = latest["partner"]
    notes = pair_notes(user_id, partner["id"])
    if any(n["blocked"] for n in notes):
        flash("This conversation has been closed.", "warning")
        return redirect("/huzz")

    chat_id = huzz_connection(user_id, partner["id"])
    if chat_id is None:
        note_id = db.execute(
            "INSERT INTO notes (sender_id, recipient_id, message, sent_on, revealed, kind) VALUES (?, ?, '', ?, 1, 'huzz')",
            user_id, partner["id"], today(),
        )
        chat_id = thread_with(pair_notes(user_id, partner["id"]), note_id)[0]["id"]
        notify(partner["id"], "connect", user_id, chat_id)
    db.execute("UPDATE users SET huzz_hold = 1 WHERE id = ?", user_id)
    # "Plan it" on a date idea messages them and opens the date planner with that place.
    plan = request.form.get("plan", "").strip()[:100] if not perk_lock("date") else ""
    return redirect(plan_link(chat_id, plan) if plan else f"/chat/{chat_id}")


@app.route("/huzz/reset", methods=["POST"])
@setup_required
def huzz_reset():
    """"Start fresh": rejoin the weekly quiz and get a new Huzz."""
    db.execute("UPDATE users SET huzz_hold = 0 WHERE id = ?", g.user["id"])
    flash("You're back in! Take this week's quiz to get a new match.", "success")
    return redirect("/huzz")


# ---------------------------------------------------------------------------
# Interests: Letterboxd and Strava (see interests.py)
# ---------------------------------------------------------------------------

@app.route("/interests")
def old_interests_url():
    """Interests and Google Calendar now share one Linked accounts page."""
    return redirect("/connections")


@app.route("/connections", methods=["GET", "POST"])
@setup_required
def connections():
    """Linked accounts, for date planning and your profile: Google
    Calendar (when you're both free), Spotify, and Letterboxd and Strava,
    whose shelves are imported from the account (never typed
    in) and count toward matching.

    Each account's buttons send action=connect, refresh, show, or disconnect
    with source=<letterboxd|strava>."""
    user_id = g.user["id"]
    if request.method == "POST":
        source = request.form.get("source")
        action = request.form.get("action")
        if source not in SOURCES:
            abort(400)
        info = SOURCES[source]
        rows = db.execute("SELECT * FROM linked_accounts WHERE user_id = ? AND source = ?", user_id, source)
        account = rows[0] if rows else None

        if action == "disconnect":
            db.execute("DELETE FROM interests WHERE user_id = ? AND source = ?", user_id, source)
            db.execute("DELETE FROM linked_accounts WHERE user_id = ? AND source = ?", user_id, source)
            flash(f"{info['label']} disconnected.", "success")
        elif action == "show" and account:
            db.execute("UPDATE linked_accounts SET shown = ? WHERE user_id = ? AND source = ?",
                       int("shown" in request.form), user_id, source)
            flash("Saved.", "success")
        elif action in ("connect", "refresh") and info["connect"] == "username":
            # Read the account's public profile.
            raw = request.form.get("username", "") if action == "connect" else (account["username"] if account else "")
            username = clean_username(source, raw)
            if not username:
                flash(f"That {info['label']} username doesn't look right.", "warning")
                return redirect("/connections")
            imported = import_feed(source, username)
            if imported is None:
                flash(f"Couldn't read {info['label']} for “{username}”. Is the profile public?", "warning")
            elif not imported:
                flash(f"No {info['noun'].lower()} on that {info['label']} profile yet.", "warning")
            else:
                db.execute(
                    """
                    INSERT INTO linked_accounts (user_id, source, username, sample) VALUES (?, ?, ?, 0)
                    ON CONFLICT (user_id, source) DO UPDATE SET username = excluded.username, sample = 0
                    """,
                    user_id, source, username,
                )
                save_items(db, user_id, source, imported)
                flash(f"{info['label']} connected: {len(imported)} {info['noun'].lower()} imported.", "success")
        elif action == "refresh" and source == "strava" and account:
            activities = strava_activities(db, user_id)
            if activities is None:
                flash("Couldn't reach Strava. Try connecting again.", "warning")
            else:
                save_items(db, user_id, "strava", activities)
                flash("Strava activities updated.", "success")
        return redirect("/connections")

    accounts = {a["source"]: a for a in db.execute("SELECT * FROM linked_accounts WHERE user_id = ?", user_id)}
    return render_template("connections.html", sources=SOURCES, accounts=accounts,
                           shelves={group["source"]: group for group in load_interests(db, user_id, user_id)},
                           gcal_configured=gcal.is_configured(), strava_configured=strava_configured(),
                           spotify_account=spotify.account(db, user_id), spotify_configured=spotify.is_configured())


def strava_redirect_uri():
    return os.environ.get("STRAVA_REDIRECT_URI") or url_for("strava_callback", _external=True)


@app.route("/strava/connect")
@setup_required
def strava_connect_start():
    """Send the user to Strava to allow reading their activities."""
    if not strava_configured():
        flash("Strava sign-in isn't set up on this server yet (see the README).", "warning")
        return redirect("/connections")
    state = secrets.token_urlsafe(16)
    session["strava_state"] = state
    return redirect(strava_authorization_url(strava_redirect_uri(), state))


@app.route("/strava/callback")
@setup_required
def strava_callback():
    expected = session.pop("strava_state", None)
    if not expected or request.args.get("state") != expected or not request.args.get("code"):
        flash("Strava wasn't connected. Please try again.", "warning")
    elif "activity:read" not in request.args.get("scope", ""):
        flash("Strava needs permission to see your activities to show them on your profile.", "warning")
    elif strava_connect(db, g.user["id"], request.args["code"]):
        flash("Strava connected! Your recent activities are on your profile.", "success")
    else:
        flash("Strava didn't accept the connection. Please try again.", "danger")
    return redirect("/connections")


# ---------------------------------------------------------------------------
# Installing the app, push notifications, privacy, reports, and deleting
# your account (what the App Store and Google Play require of a dating app).
# ---------------------------------------------------------------------------

@app.route("/sw.js")
def service_worker():
    """The service worker (static/sw.js), served from the top of the site so
    it covers every page: it makes the app installable and shows pushes."""
    response = send_from_directory(os.path.join(app.root_path, "static"), "sw.js",
                                   mimetype="text/javascript", max_age=0)
    response.headers["Service-Worker-Allowed"] = "/"
    return response


@app.route("/push/key")
def push_key():
    """The public half of the push key pair, or null if push isn't set up."""
    return jsonify(key=push.public_key() if push.is_configured() else None)


@app.route("/push/subscribe", methods=["POST"])
@login_required
def push_subscribe():
    """Remember this device's push subscription for the logged-in user."""
    data = request.get_json(silent=True) or {}
    endpoint, keys = data.get("endpoint"), data.get("keys") or {}
    if not (isinstance(endpoint, str) and endpoint.startswith("https://") and len(endpoint) < 1000
            and isinstance(keys.get("p256dh"), str) and isinstance(keys.get("auth"), str)):
        return jsonify(error="Bad subscription."), 400
    db.execute(
        """INSERT INTO push_subscriptions (user_id, endpoint, p256dh, auth) VALUES (?, ?, ?, ?)
           ON CONFLICT (endpoint) DO UPDATE SET user_id = excluded.user_id, p256dh = excluded.p256dh, auth = excluded.auth""",
        g.user["id"], endpoint, keys["p256dh"][:200], keys["auth"][:200],
    )
    return jsonify(ok=True)


@app.route("/push/unsubscribe", methods=["POST"])
@login_required
def push_unsubscribe():
    endpoint = (request.get_json(silent=True) or {}).get("endpoint")
    db.execute("DELETE FROM push_subscriptions WHERE endpoint = ? AND user_id = ?", endpoint, g.user["id"])
    return jsonify(ok=True)


CONTACT_EMAIL = os.environ.get("CONTACT_EMAIL")   # shown on the privacy and terms pages


@app.route("/privacy")
def privacy():
    return render_template("privacy.html", contact=CONTACT_EMAIL)


@app.route("/terms")
def terms():
    return render_template("terms.html", contact=CONTACT_EMAIL)


REPORT_REASONS = [
    ("fake", "Fake profile or not a Harvard student"),
    ("harassment", "Harassment or threats"),
    ("explicit", "Nude or sexual content"),
    ("hate", "Hate speech"),
    ("underage", "Might be under 18"),
    ("spam", "Spam or scam"),
    ("unmasking", "Trying to find out who secret admirers are"),
    ("other", "Something else"),
]


def report_form(reported_id, chat_id, label, back):
    """Show the report form, or save the report. label is how the reporter
    knows this person ("Secret admirer" in an anonymous chat: a report never
    tells the reporter who someone is)."""
    me_id = g.user["id"]
    if reported_id == me_id:
        abort(404)
    if request.method == "GET":
        return render_template("report.html", label=label, reasons=REPORT_REASONS, chat_id=chat_id, back=back)
    reason = request.form.get("reason")
    details = request.form.get("details", "").strip()[:1000]
    if reason not in dict(REPORT_REASONS):
        flash("Please choose what's wrong.", "danger")
        return render_template("report.html", label=label, reasons=REPORT_REASONS, chat_id=chat_id, back=back), 400
    person = db.execute("SELECT name, email FROM users WHERE id = ?", reported_id)[0]
    db.execute(
        """INSERT INTO reports (reporter_id, reporter_name, reported_id, reported_name, reported_email, chat_id, reason, details)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
        me_id, g.user["name"], reported_id, person["name"], person["email"], chat_id, reason, details,
    )
    if chat_id and request.form.get("block"):
        db.execute(
            """UPDATE notes SET blocked = 1
               WHERE (sender_id = ? AND recipient_id = ?) OR (sender_id = ? AND recipient_id = ?)""",
            me_id, reported_id, reported_id, me_id,
        )
        flash("Thanks for telling us. We'll review it, and you won't hear from them again.", "success")
        return redirect("/roster")
    flash("Thanks for telling us. We'll review it soon.", "success")
    return redirect(back)


@app.route("/report/user/<int:user_id>", methods=["GET", "POST"])
@setup_required
def report_user(user_id):
    """Report someone from their profile."""
    rows = db.execute("SELECT * FROM users WHERE id = ?", user_id)
    if not rows:
        abort(404)
    return report_form(user_id, None, rows[0]["name"], f"/profile/{user_id}")


@app.route("/report/chat/<int:note_id>", methods=["GET", "POST"])
@setup_required
def report_chat(note_id):
    """Report the other person in a conversation, even a secret admirer."""
    chat_id, notes, other_id = chat_for(note_id)
    can_see_them = describe_pair(g.user["id"], notes)[2]
    label = db.execute("SELECT name FROM users WHERE id = ?", other_id)[0]["name"] if can_see_them else "this secret admirer"
    return report_form(other_id, chat_id, label, f"/chat/{chat_id}")


def is_admin(user=None):
    """Moderators: the Harvard emails listed in ADMIN_EMAILS (comma-separated)."""
    user = user or g.user
    admins = {e.strip().lower() for e in os.environ.get("ADMIN_EMAILS", "").split(",") if e.strip()}
    return bool(user) and user["email"].lower() in admins


app.jinja_env.globals["is_admin"] = is_admin


@app.route("/admin/reports", methods=["GET", "POST"])
@setup_required
def admin_reports():
    """Review reports: dismiss one, or delete the reported account."""
    if not is_admin():
        abort(404)
    if request.method == "POST":
        report = db.execute("SELECT * FROM reports WHERE id = ?", int_in(request.form.get("id"), 1, 10**9))
        if not report:
            abort(404)
        report = report[0]
        if request.form.get("action") == "remove":
            if db.execute("SELECT 1 FROM users WHERE id = ?", report["reported_id"]):
                delete_account(report["reported_id"])
            db.execute("UPDATE reports SET status = 'removed' WHERE reported_id = ? AND status = 'open'", report["reported_id"])
            flash(f"{report['reported_name']}'s account was deleted.", "success")
        else:
            db.execute("UPDATE reports SET status = 'dismissed' WHERE id = ?", report["id"])
            flash("Report dismissed.", "success")
        return redirect("/admin/reports")
    reports = db.execute("SELECT * FROM reports ORDER BY status = 'open' DESC, id DESC LIMIT 200")
    counts = {}
    for r in reports:
        counts[r["reported_id"]] = counts.get(r["reported_id"], 0) + 1
    return render_template("admin_reports.html", reports=reports, reasons=dict(REPORT_REASONS), counts=counts)


def delete_account(user_id):
    """Delete a person and everything about them: their profile, photo,
    answers, likes, conversations (with the voice messages in them),
    notifications, linked accounts, and devices. Reports stay on record."""
    user = db.execute("SELECT * FROM users WHERE id = ?", user_id)
    if not user:
        return
    user = user[0]
    chats = [n["id"] for n in db.execute("SELECT id FROM notes WHERE sender_id = ? OR recipient_id = ?", user_id, user_id)]
    voice = db.execute("SELECT body FROM messages WHERE kind = 'voice' AND (sender_id = ? OR note_id IN (?))",
                       user_id, chats or [0])
    if chats:
        db.execute("DELETE FROM messages WHERE note_id IN (?)", chats)
        db.execute("DELETE FROM calls WHERE chat_id IN (?)", chats)
        db.execute("DELETE FROM chat_reads WHERE chat_id IN (?)", chats)
        db.execute("DELETE FROM opened_chats WHERE chat_id IN (?)", chats)
        db.execute("DELETE FROM notifications WHERE chat_id IN (?) OR note_id IN (?)", chats, chats)
    db.execute("DELETE FROM messages WHERE sender_id = ?", user_id)
    db.execute("DELETE FROM calls WHERE caller_id = ?", user_id)
    db.execute("DELETE FROM notifications WHERE user_id = ? OR actor_id = ?", user_id, user_id)
    if chats:
        db.execute("DELETE FROM notes WHERE id IN (?)", chats)
    for table, columns in [
        ("matches", ("user_a", "user_b")), ("answers", ("user_id",)), ("preferences", ("user_id",)),
        ("personality", ("user_id",)), ("profile_views", ("viewer_id", "viewed_id")), ("invites", ("inviter_id",)),
        ("dismissed", ("user_id", "dismissed_id")), ("google_tokens", ("user_id",)), ("calendar_busy", ("user_id",)),
        ("linked_accounts", ("user_id",)), ("interests", ("user_id",)), ("chat_reads", ("user_id",)),
        ("opened_chats", ("user_id",)), ("spotify_accounts", ("user_id",)), ("listening", ("listener_id", "host_id")),
        ("push_subscriptions", ("user_id",)),
    ]:
        db.execute(f"DELETE FROM {table} WHERE " + " OR ".join(f"{c} = ?" for c in columns), *([user_id] * len(columns)))
    db.execute("UPDATE users SET invited_by = NULL WHERE invited_by = ?", user_id)
    db.execute("DELETE FROM users WHERE id = ?", user_id)
    for filename in [user["photo"], os.path.splitext(user["photo"])[0] + "-sm.jpg" if user["photo"] else None]:
        if filename and os.path.exists(os.path.join(uploads_folder(), filename)):
            os.remove(os.path.join(uploads_folder(), filename))
    for row in voice:
        path = os.path.join(voice_folder(), row["body"])
        if os.path.exists(path):
            os.remove(path)


@app.route("/settings/delete", methods=["GET", "POST"])
@login_required
def delete_my_account():
    """Delete your own account, for good (Settings -> Delete account)."""
    if request.method == "GET":
        return render_template("delete_account.html")
    if request.form.get("confirm", "").strip().upper() != "DELETE":
        flash('Type DELETE to confirm.', "danger")
        return render_template("delete_account.html"), 400
    delete_account(g.user["id"])
    session.clear()
    flash("Your account and everything in it has been deleted.", "success")
    return redirect("/")
