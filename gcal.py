"""
Google Calendar connection and "when are we both free?"

How it works:
  1. /calendar/connect sends the user to Google's sign-in page, asking only
     for permission to see when they're busy (not event names or details).
  2. Google sends them back to /calendar/callback with a one-time code, which
     exchange_code() trades for tokens.
  3. sync_busy() asks Google's freeBusy API for the next week's busy times and
     stores just the start/end times in calendar_busy.
  4. free_slots() finds upcoming hours when everyone involved is free.

Setup (see README): set GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET from a
Google Cloud OAuth client. Without them, Connect is disabled, but the demo
accounts' sample calendars (calendar_source = 'sample') still work.

This module calls Google's REST endpoints directly with `requests` instead of
Google's client libraries, to keep dependencies small and every step visible.

AI citation: this file was generated with the help of Claude (Anthropic).
"""

import os
import time
import warnings
from datetime import datetime, time as clock_time, timedelta
from urllib.parse import urlencode

# macOS's built-in Python uses LibreSSL, which makes urllib3 print a harmless warning.
warnings.filterwarnings("ignore", message="urllib3 v2 only supports OpenSSL")
import requests  # noqa: E402

from helpers import TIMEZONE, now  # noqa: E402

AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
REVOKE_URL = "https://oauth2.googleapis.com/revoke"
FREEBUSY_URL = "https://www.googleapis.com/calendar/v3/freeBusy"

# Free/busy only: we can see WHEN someone is busy, never what they're doing.
# If Google rejects this scope for your project, set GOOGLE_CALENDAR_SCOPE to
# https://www.googleapis.com/auth/calendar.readonly instead.
SCOPE = os.environ.get("GOOGLE_CALENDAR_SCOPE", "https://www.googleapis.com/auth/calendar.freebusy")

DAYS_AHEAD = 7                     # how far ahead to look for free time
# Start times to suggest (10am-9pm), most date-friendly first: evenings, then lunch.
PREFERRED_HOURS = [19, 18, 20, 12, 17, 13, 21, 16, 15, 14, 11, 10]
SLOTS_PER_DAY = 2                  # spread suggestions across the week
SYNC_EVERY = timedelta(minutes=15) # don't ask Google more often than this
FORMAT = "%Y-%m-%dT%H:%M"          # how times are stored in calendar_busy


def is_configured():
    """True if the Google OAuth keys are set, so Connect can work."""
    return bool(os.environ.get("GOOGLE_CLIENT_ID") and os.environ.get("GOOGLE_CLIENT_SECRET"))


def authorization_url(redirect_uri, state):
    """The Google sign-in URL. `state` is a random value we check on return,
    so another site can't trick a user into connecting the wrong calendar."""
    return AUTH_URL + "?" + urlencode({
        "client_id": os.environ["GOOGLE_CLIENT_ID"],
        "redirect_uri": redirect_uri,
        "response_type": "code",
        "scope": SCOPE,
        "access_type": "offline",   # also give us a refresh token
        "prompt": "consent",
        "state": state,
    })


def save_tokens(db, user_id, tokens):
    """Store tokens from Google. A refresh doesn't include a new refresh_token, so keep the old one."""
    db.execute(
        """
        INSERT INTO google_tokens (user_id, access_token, refresh_token, expires_at) VALUES (?, ?, ?, ?)
        ON CONFLICT (user_id) DO UPDATE SET
            access_token = excluded.access_token,
            refresh_token = COALESCE(excluded.refresh_token, google_tokens.refresh_token),
            expires_at = excluded.expires_at
        """,
        user_id, tokens["access_token"], tokens.get("refresh_token"),
        time.time() + tokens.get("expires_in", 3600) - 60,  # renew a minute early
    )


def exchange_code(db, user_id, code, redirect_uri):
    """Trade the one-time code from Google for tokens, then load busy times. Returns True on success."""
    response = requests.post(TOKEN_URL, data={
        "code": code,
        "client_id": os.environ["GOOGLE_CLIENT_ID"],
        "client_secret": os.environ["GOOGLE_CLIENT_SECRET"],
        "redirect_uri": redirect_uri,
        "grant_type": "authorization_code",
    }, timeout=10)
    if not response.ok:
        return False
    save_tokens(db, user_id, response.json())
    db.execute("UPDATE users SET calendar_source = 'google', calendar_synced_at = NULL WHERE id = ?", user_id)
    return sync_busy(db, user_id)


def access_token(db, user_id):
    """A valid access token for user_id, refreshing it if it expired. None if impossible."""
    rows = db.execute("SELECT * FROM google_tokens WHERE user_id = ?", user_id)
    if not rows:
        return None
    tokens = rows[0]
    if tokens["expires_at"] > time.time():
        return tokens["access_token"]
    if not tokens["refresh_token"] or not is_configured():
        return None
    response = requests.post(TOKEN_URL, data={
        "client_id": os.environ["GOOGLE_CLIENT_ID"],
        "client_secret": os.environ["GOOGLE_CLIENT_SECRET"],
        "refresh_token": tokens["refresh_token"],
        "grant_type": "refresh_token",
    }, timeout=10)
    if not response.ok:
        return None
    save_tokens(db, user_id, response.json())
    return response.json()["access_token"]


def to_boston(timestamp):
    """Google's RFC 3339 time ('2026-12-08T19:00:00Z') -> Boston 'YYYY-MM-DDTHH:MM'."""
    moment = datetime.fromisoformat(timestamp.replace("Z", "+00:00"))
    return moment.astimezone(TIMEZONE).strftime(FORMAT)


def sync_busy(db, user_id, force=False):
    """Refresh user_id's busy times from Google (at most every 15 minutes).

    Returns False only if a Google calendar couldn't be read. Sample and
    unconnected calendars have nothing to sync, so they return True.
    """
    user = db.execute("SELECT calendar_source, calendar_synced_at FROM users WHERE id = ?", user_id)[0]
    if user["calendar_source"] != "google":
        return True
    current = now().replace(microsecond=0)
    if not force and user["calendar_synced_at"]:
        last = datetime.fromisoformat(user["calendar_synced_at"])
        if current - last < SYNC_EVERY:
            return True

    token = access_token(db, user_id)
    if token is None:
        return False
    try:
        response = requests.post(FREEBUSY_URL, json={
            "timeMin": current.isoformat(),
            "timeMax": (current + timedelta(days=DAYS_AHEAD)).isoformat(),
            "timeZone": "America/New_York",
            "items": [{"id": "primary"}],
        }, headers={"Authorization": f"Bearer {token}"}, timeout=10)
    except requests.RequestException:
        return False
    if not response.ok:
        return False

    busy = response.json().get("calendars", {}).get("primary", {}).get("busy", [])
    db.execute("DELETE FROM calendar_busy WHERE user_id = ?", user_id)
    for block in busy:
        db.execute("INSERT INTO calendar_busy (user_id, start, end) VALUES (?, ?, ?)",
                   user_id, to_boston(block["start"]), to_boston(block["end"]))
    db.execute("UPDATE users SET calendar_synced_at = ? WHERE id = ?", current.isoformat(), user_id)
    return True


def disconnect(db, user_id):
    """Forget a user's calendar: revoke the token with Google and delete everything we stored."""
    rows = db.execute("SELECT access_token, refresh_token FROM google_tokens WHERE user_id = ?", user_id)
    if rows:
        try:
            requests.post(REVOKE_URL, params={"token": rows[0]["refresh_token"] or rows[0]["access_token"]}, timeout=5)
        except requests.RequestException:
            pass  # still delete our copy below
    db.execute("DELETE FROM google_tokens WHERE user_id = ?", user_id)
    db.execute("DELETE FROM calendar_busy WHERE user_id = ?", user_id)
    db.execute("UPDATE users SET calendar_source = NULL, calendar_synced_at = NULL WHERE id = ?", user_id)


def free_slots(db, user_ids, limit=8):
    """Upcoming one-hour slots when every person in user_ids is free.

    Returns a list of {"date": 'YYYY-MM-DD', "time": 'HH:MM', "label": 'Tue, Dec 8 · 7 PM'}.
    Two intervals overlap when each starts before the other ends; because
    the stored times all use the same 'YYYY-MM-DDTHH:MM' format, comparing
    them as strings gives the same answer as comparing them as times.
    """
    busy = db.execute("SELECT start, end FROM calendar_busy WHERE user_id IN (?)", list(user_ids)) if user_ids else []
    earliest = now().replace(tzinfo=None) + timedelta(hours=1)

    slots = []
    for offset in range(DAYS_AHEAD + 1):
        day = earliest.date() + timedelta(days=offset)
        day_slots = []
        for hour in PREFERRED_HOURS:
            start = datetime.combine(day, clock_time(hour))
            if start < earliest:
                continue
            start_text = start.strftime(FORMAT)
            end_text = (start + timedelta(hours=1)).strftime(FORMAT)
            if any(b["start"] < end_text and b["end"] > start_text for b in busy):
                continue
            label = f"{start:%a}, {start:%b} {start.day} · {hour % 12 or 12} {'AM' if hour < 12 else 'PM'}"
            day_slots.append({"date": day.isoformat(), "time": f"{hour:02d}:00", "label": label})
            if len(day_slots) >= SLOTS_PER_DAY:
                break
        slots += sorted(day_slots, key=lambda slot: slot["time"])
        if len(slots) >= limit:
            return slots[:limit]
    return slots
