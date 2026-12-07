"""
Helper functions shared by app.py, compat.py, match.py, and seed.py.

AI citation: this file was generated with the help of Claude (Anthropic).
login_required() follows the same pattern as CS50's Finance problem set.
"""

import zlib
from datetime import datetime, timedelta
from functools import wraps
from zoneinfo import ZoneInfo

from flask import redirect, session

from questions import POLITICS

# All "days" and "weeks" are measured in Boston time, so a note sent at
# 11pm counts for that evening, not tomorrow (which it would in UTC).
TIMEZONE = ZoneInfo("America/New_York")

# Werkzeug's default hash (scrypt) needs a Python built against OpenSSL 1.1+,
# and macOS's built-in Python 3.9 isn't, so it crashes there. PBKDF2 works on
# every Python, including cs50.dev's.
HASH_METHOD = "pbkdf2:sha256"

GENDERS = {"man": "Man", "woman": "Woman", "nonbinary": "Non-binary"}
SEEKING = {"men": "Men", "women": "Women", "everyone": "Everyone"}

# Which genders each "seeking" option is open to.
SEEKS = {
    "men": {"man"},
    "women": {"woman"},
    "everyone": {"man", "woman", "nonbinary"},
}

# Profile fields a user can hide, with the column that controls each.
HIDEABLE = ["photo", "year", "concentration", "hometown", "politics", "job", "about"]

# Animated stickers ("GIFs") people can send in chat: name -> label.
# Each is an animated SVG in static/gifs/<name>.svg that we drew ourselves,
# so there's no third-party GIF service, API key, or licensing to worry about.
# Chat GIFs: animated stickers of Yardley, our yeti mascot (static/gifs/,
# drawn by make_gifs.py). Name -> what it says. The wave is suggested first.
GIFS = {
    "wave": "Wave hello",
    "morning": "Good morning",
    "night": "Good night",
    "wyd": "wyd?",
    "hmu": "hmu",
}

# Appearance options in Settings.
THEMES = {"system": "Match my device", "light": "Light", "dark": "Dark"}


def login_required(f):
    """Redirect to /login unless a user is logged in."""

    @wraps(f)
    def decorated_function(*args, **kwargs):
        if session.get("user_id") is None:
            return redirect("/login")
        return f(*args, **kwargs)

    return decorated_function


def now():
    """Current time in Boston."""
    return datetime.now(TIMEZONE)


def today():
    """Today's date in Boston as 'YYYY-MM-DD'."""
    return now().date().isoformat()


def yesterday():
    """Yesterday's date in Boston as 'YYYY-MM-DD'."""
    return (now().date() - timedelta(days=1)).isoformat()


def local_date(timestamp):
    """Convert a SQLite CURRENT_TIMESTAMP (UTC, 'YYYY-MM-DD HH:MM:SS') to a
    Boston date 'YYYY-MM-DD', so 9pm messages don't show up as tomorrow."""
    utc = datetime.strptime(timestamp, "%Y-%m-%d %H:%M:%S").replace(tzinfo=ZoneInfo("UTC"))
    return utc.astimezone(TIMEZONE).date().isoformat()


def current_week():
    """Current ISO week as 'YYYY-Www', e.g. '2026-W49'.

    Zero-padding the week number makes these strings sort correctly as text,
    so ORDER BY week DESC gives the latest week.
    """
    year, week, _ = now().isocalendar()
    return f"{year}-W{week:02d}"


def is_harvard_email(email):
    """True if email ends in harvard.edu or a subdomain like college.harvard.edu."""
    if email.count("@") != 1:
        return False
    domain = email.split("@")[1].lower()
    return domain == "harvard.edu" or domain.endswith(".harvard.edu")


def is_compatible(a, b):
    """True if a and b are each open to the other's gender.

    a and b are dicts with "gender" and "seeking" keys.
    """
    if not a.get("seeking") or not b.get("seeking"):
        return False
    return b["gender"] in SEEKS[a["seeking"]] and a["gender"] in SEEKS[b["seeking"]]


def initials(name):
    """'Jordan Lee' -> 'JL'. Used for the avatar when there's no visible photo."""
    return "".join(part[0] for part in name.split()[:2]).upper()


def public_view(user, viewer_id):
    """Return only the profile fields viewer_id is allowed to see.

    Fields the owner hid come back as None. People always see their own
    full profile. user is a row (dict) from the users table.
    """
    is_self = user["id"] == viewer_id

    def visible(field):
        return is_self or user[f"show_{field}"]

    return {
        "id": user["id"],
        "name": user["name"],
        "initials": initials(user["name"]),
        # Their photo, or None: then avatars show their initials instead.
        # ?v= changes whenever they upload a new photo, so browsers can keep
        # a photo for a day without ever showing an old one (see photo() in app.py).
        "photo_url": f"/photo/{user['id']}?v={zlib.crc32(user['photo'].encode()):x}"
                     if user["photo"] and visible("photo") else None,
        "has_photo": bool(user["photo"] and visible("photo")),
        "class_year": user["class_year"] if visible("year") else None,
        "concentration": user["concentration"] if visible("concentration") else None,
        "hometown": user["hometown"] if visible("hometown") else None,
        "politics": POLITICS.get(user["politics"]) if visible("politics") else None,
        "job": user["intended_job"] if visible("job") else None,
        "about": user["about"] if visible("about") else None,
    }
