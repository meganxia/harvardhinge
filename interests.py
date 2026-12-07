"""
Interests from linked accounts: Letterboxd and Strava.

Every shelf is imported straight from the account, with the details the
site itself shows (a film's year, your stars and ♥; a book's author and
your stars; an activity's distance and time), and drawn in that site's own
style on profiles. Nothing is typed in by hand, so a shelf is always what
you actually watched, read, or did.

How each service can be read:
  - Letterboxd: your four Favorite films, exactly as your profile shows
    them. They're only on the profile page (letterboxd.com/<username>/),
    which turns away scripts, so we fetch it with curl_cffi, which connects
    like a regular Chrome browser. Each film's poster comes from Letterboxd's
    poster link, and your stars and ♥ from your public RSS diary feed. If
    you haven't picked favorites, we use the diary (♥ and 4+ stars first).
  - Strava: no public feed, so you sign in with Strava (OAuth, like Google
    Calendar) and we read your recent public activities from its API. Set
    STRAVA_CLIENT_ID and STRAVA_CLIENT_SECRET to turn it on.

Interests show on profiles and count toward compatibility (compat.py's
interests_score): shared films and activities.

AI citation: this file was generated with the help of Claude (Anthropic).
"""

import html
import json
import os
import re
import time
import warnings
import xml.etree.ElementTree as ElementTree
from urllib.parse import urlencode

# macOS's built-in Python uses LibreSSL, which makes urllib3 print a harmless warning.
warnings.filterwarnings("ignore", message="urllib3 v2 only supports OpenSSL")
import requests  # noqa: E402

try:   # Connects like Chrome, which Letterboxd's profile pages require (see README).
    from curl_cffi import requests as browser_requests
except ImportError:   # pragma: no cover
    browser_requests = None

# connect: how you connect it. "username" reads your public profile;
# "upload" imports the export file the site gives you; "oauth" signs in.
SOURCES = {
    "letterboxd": {"label": "Letterboxd", "noun": "Favorite films", "icon": "bi-film", "connect": "username",
                   "url": "https://letterboxd.com/{}/", "username_hint": "Your Letterboxd username"},
    "strava": {"label": "Strava", "noun": "Recent activities", "icon": "bi-activity", "connect": "oauth",
               "url": "https://www.strava.com/athletes/{}", "username_hint": None},
}

MAX_ITEMS = 8          # per source
FAVORITES = 4          # Letterboxd profiles show four favorite films
MAX_ITEM_LENGTH = 80
USERNAME_PATTERN = re.compile(r"^[A-Za-z0-9_.-]{1,40}$")
LETTERBOXD_NAMESPACE = "{https://letterboxd.com}"
IMAGE_PATTERN = re.compile(r'<img[^>]+src="(https://[^"]+)"')
USER_AGENT = {"User-Agent": "HarvardHinge/1.0 (CS50 project)"}

STRAVA_AUTH_URL = "https://www.strava.com/oauth/authorize"
STRAVA_TOKEN_URL = "https://www.strava.com/oauth/token"
STRAVA_API = "https://www.strava.com/api/v3"
SPORTS = {"Run": "Running", "Ride": "Cycling", "Swim": "Swimming", "Row": "Rowing", "Hike": "Hiking",
          "Walk": "Walking", "Workout": "Workouts"}
STRAVA_KINDS = {"Run": "Run", "TrailRun": "Run", "VirtualRun": "Run", "Ride": "Ride", "VirtualRide": "Ride",
                "GravelRide": "Ride", "MountainBikeRide": "Ride", "EBikeRide": "Ride", "Swim": "Swim", "Rowing": "Row",
                "VirtualRow": "Row", "Hike": "Hike", "Walk": "Walk"}


def clean_username(source, raw):
    """A safe username (only letters, digits, _ . -), or '' if invalid.

    Validating this matters: the username goes into a URL we fetch.
    """
    raw = (raw or "").strip().rstrip("/")
    raw = raw.split("/")[-1].lstrip("@")
    return raw if USERNAME_PATTERN.match(raw) else ""


def fetch_page(url):
    """Download a page the way Chrome would (Letterboxd rejects scripts).
    Returns its text, or None on any failure."""
    try:
        if browser_requests is not None:
            response = browser_requests.get(url, impersonate="chrome", timeout=10)
        else:
            response = requests.get(url, timeout=8, headers=USER_AGENT)
        return response.text if response.status_code == 200 else None
    except Exception:   # curl_cffi raises its own error types
        return None


def letterboxd_favorites(username):
    """The (up to) four Favorite films on a Letterboxd profile, in order:
    [{item, image, detail}], [] if none are picked, or None if unreachable."""
    page = fetch_page(f"https://letterboxd.com/{username}/")
    if page is None:
        return None
    start = page.find('id="favourites"')
    if start == -1:
        return []
    section = page[start:page.find("</section>", start)]
    films = []
    for slug, name in re.findall(r'data-item-slug="([a-z0-9-]+)"[^>]*?data-item-name="([^"]+)"', section)[:FAVORITES] or [
            (b, a) for a, b in re.findall(r'data-item-name="([^"]+)"[^>]*?data-item-slug="([a-z0-9-]+)"', section)[:FAVORITES]]:
        name = html.unescape(name)
        year = re.search(r" \((\d{4})\)$", name)
        poster = None
        details = fetch_page(f"https://letterboxd.com/film/{slug}/poster/std/150/")
        if details:
            try:
                poster = json.loads(details).get("url2x") or json.loads(details).get("url")
            except ValueError:
                pass
        films.append({"item": name[:year.start()] if year else name, "image": safe_image(poster),
                      "detail": year.group(1) if year else None, "rating": None, "liked": 0, "kind": None})
    return films


def fetch_feed(url):
    """Download and parse an RSS feed. Returns the XML root, or None on any failure."""
    try:
        response = requests.get(url, timeout=5, headers=USER_AGENT)
        if response.status_code != 200:
            return None
        return ElementTree.fromstring(response.content)
    except (requests.RequestException, ElementTree.ParseError):
        return None


def safe_image(url):
    """Only keep https image links (they're shown in <img> tags)."""
    url = (url or "").strip()
    return url if url.startswith("https://") and len(url) < 500 else None


def _number(text):
    try:
        return float(text or 0)
    except ValueError:
        return 0.0


def import_feed(source, username):
    """Films from a Letterboxd account, as a list of {item, image, detail,
    rating, liked, kind}, or None if it couldn't be read."""
    found = []
    if source == "letterboxd":
        favorites = letterboxd_favorites(username)
        root = fetch_feed(f"https://letterboxd.com/{username}/rss/")
        if favorites:
            # Add your stars and ♥ from the diary, where you've logged the film.
            logged = {}
            for entry in (root.iter("item") if root is not None else []):
                title = entry.findtext(f"{LETTERBOXD_NAMESPACE}filmTitle")
                if title and title.lower() not in logged:
                    logged[title.lower()] = entry
            for film in favorites:
                entry = logged.get(film["item"].lower())
                if entry is not None:
                    film["rating"] = _number(entry.findtext(f"{LETTERBOXD_NAMESPACE}memberRating")) or None
                    film["liked"] = int(entry.findtext(f"{LETTERBOXD_NAMESPACE}memberLike") == "Yes")
            return dedupe(favorites)
        if root is None:
            return None if favorites is None else []
        for entry in root.iter("item"):
            title = entry.findtext(f"{LETTERBOXD_NAMESPACE}filmTitle")
            if not title:
                continue
            poster = IMAGE_PATTERN.search(entry.findtext("description") or "")
            liked = entry.findtext(f"{LETTERBOXD_NAMESPACE}memberLike") == "Yes"
            rating = _number(entry.findtext(f"{LETTERBOXD_NAMESPACE}memberRating"))
            found.append({"item": title, "image": safe_image(poster.group(1) if poster else None),
                          "detail": entry.findtext(f"{LETTERBOXD_NAMESPACE}filmYear"), "rating": rating or None,
                          "liked": int(liked), "kind": None, "favorite": liked or rating >= 4})
        found.sort(key=lambda f: not f["favorite"])   # favorites first; sort() keeps the feed's order otherwise
    else:
        return None
    return dedupe(found)


def dedupe(found):
    """Trim titles, drop repeats, keep the first MAX_ITEMS."""
    result, seen = [], set()
    for entry in found:
        entry["item"] = entry["item"][:MAX_ITEM_LENGTH]
        if entry["item"].lower() not in seen:
            seen.add(entry["item"].lower())
            result.append(entry)
    return result[:MAX_ITEMS]


def save_items(db, user_id, source, items):
    """Replace a source's shelf with freshly imported items."""
    db.execute("DELETE FROM interests WHERE user_id = ? AND source = ?", user_id, source)
    for entry in items:
        db.execute(
            "INSERT OR IGNORE INTO interests (user_id, source, item, image, detail, rating, liked, kind) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            user_id, source, entry["item"], entry.get("image"), entry.get("detail"), entry.get("rating"),
            entry.get("liked", 0), entry.get("kind"))
    db.execute("UPDATE linked_accounts SET imported_at = CURRENT_TIMESTAMP WHERE user_id = ? AND source = ?",
               user_id, source)


# ---------------------------------------------------------------------------
# Strava (OAuth)
# ---------------------------------------------------------------------------

def strava_configured():
    return bool(os.environ.get("STRAVA_CLIENT_ID") and os.environ.get("STRAVA_CLIENT_SECRET"))


def strava_authorization_url(redirect_uri, state):
    """Ask to read the athlete's public activities (activity:read)."""
    return STRAVA_AUTH_URL + "?" + urlencode({
        "client_id": os.environ["STRAVA_CLIENT_ID"], "response_type": "code", "redirect_uri": redirect_uri,
        "approval_prompt": "auto", "scope": "read,activity:read", "state": state})


def _strava_token(data):
    try:
        response = requests.post(STRAVA_TOKEN_URL, timeout=8, data={
            "client_id": os.environ["STRAVA_CLIENT_ID"], "client_secret": os.environ["STRAVA_CLIENT_SECRET"], **data})
    except requests.RequestException:
        return None
    return response.json() if response.status_code == 200 else None


def strava_connect(db, user_id, code):
    """Swap Strava's one-time code for tokens, save the account, and import
    recent activities. True if it worked."""
    tokens = _strava_token({"code": code, "grant_type": "authorization_code"})
    if not tokens or "access_token" not in tokens:
        return False
    athlete = str((tokens.get("athlete") or {}).get("id") or "")
    db.execute(
        """
        INSERT INTO linked_accounts (user_id, source, username, sample, access_token, refresh_token, expires_at)
        VALUES (?, 'strava', ?, 0, ?, ?, ?)
        ON CONFLICT (user_id, source) DO UPDATE SET username = excluded.username, sample = 0,
            access_token = excluded.access_token, refresh_token = excluded.refresh_token, expires_at = excluded.expires_at
        """,
        user_id, athlete, tokens["access_token"], tokens.get("refresh_token"), tokens.get("expires_at"),
    )
    activities = strava_activities(db, user_id)
    if activities is not None:
        save_items(db, user_id, "strava", activities)
    return True


def _strava_access_token(db, account):
    if account["expires_at"] and account["expires_at"] > time.time() + 60:
        return account["access_token"]
    tokens = _strava_token({"grant_type": "refresh_token", "refresh_token": account["refresh_token"]})
    if not tokens:
        return None
    db.execute("UPDATE linked_accounts SET access_token = ?, refresh_token = ?, expires_at = ? "
               "WHERE user_id = ? AND source = 'strava'",
               tokens["access_token"], tokens.get("refresh_token", account["refresh_token"]),
               tokens.get("expires_at"), account["user_id"])
    return tokens["access_token"]


def describe_activity(kind, meters, seconds):
    """'5.2 km · 26:14 · 5:03 /km' for a run, '24.1 km · 1h 02m' for a ride."""
    hours, rest = divmod(int(seconds), 3600)
    minutes, secs = divmod(rest, 60)
    duration = f"{hours}h {minutes:02d}m" if hours else f"{minutes}:{secs:02d}"
    parts = [f"{meters / 1000:.1f} km" if meters else None, duration]
    if kind == "Run" and meters:
        pace = seconds / (meters / 1000)
        parts.append(f"{int(pace // 60)}:{int(pace % 60):02d} /km")
    elif kind == "Swim" and meters:
        parts[0] = f"{int(meters):,} m"
    return " · ".join(p for p in parts if p)


def strava_activities(db, user_id):
    """Recent activities from Strava's API as shelf items, or None on failure."""
    rows = db.execute("SELECT * FROM linked_accounts WHERE user_id = ? AND source = 'strava'", user_id)
    if not rows or rows[0]["sample"] or not strava_configured():
        return None
    token = _strava_access_token(db, rows[0])
    if not token:
        return None
    try:
        response = requests.get(f"{STRAVA_API}/athlete/activities", params={"per_page": MAX_ITEMS}, timeout=8,
                                headers={"Authorization": f"Bearer {token}"})
        activities = response.json() if response.status_code == 200 else None
    except (requests.RequestException, ValueError):
        return None
    if not isinstance(activities, list):
        return None
    found = []
    for activity in activities:
        kind = STRAVA_KINDS.get(activity.get("sport_type") or activity.get("type"), "Workout")
        found.append({"item": (activity.get("name") or kind).strip(), "image": None,
                      "detail": describe_activity(kind, activity.get("distance") or 0, activity.get("moving_time") or 0),
                      "rating": None, "liked": 0, "kind": kind})
    return dedupe(found)


# ---------------------------------------------------------------------------
# Loading for profiles and matching
# ---------------------------------------------------------------------------

def load_interests(db, user_id, viewer_id):
    """A profile's shelves, for templates:
    [{source, label, noun, icon, link, username, sample, items: [...], hidden}].
    Hidden ones only for the owner."""
    accounts = {a["source"]: a for a in db.execute("SELECT * FROM linked_accounts WHERE user_id = ?", user_id)}
    items = {}
    for row in db.execute("SELECT * FROM interests WHERE user_id = ? ORDER BY rowid", user_id):
        items.setdefault(row["source"], []).append({
            "name": row["item"], "image": row["image"], "detail": row["detail"], "rating": row["rating"],
            "liked": row["liked"], "kind": row["kind"]})

    result = []
    for source, info in SOURCES.items():
        account = accounts.get(source)
        if account is None or not items.get(source):
            continue
        if not account["shown"] and user_id != viewer_id:
            continue
        link = (info["url"].format(account["username"])
                if info["url"] and account["username"] and not account["sample"] else None)
        result.append({"source": source, "label": info["label"], "noun": info["noun"], "icon": info["icon"],
                       "link": link, "username": account["username"], "sample": bool(account["sample"]),
                       "items": items[source], "hidden": not account["shown"]})
    return result


def load_all_interests(db):
    """For everyone, used for matching: {user_id: {(source, lowercased item): item}}.
    Lowercasing means "past lives" and "Past Lives" count as the same film.
    Strava activities match by sport ("Running"), not by their titles."""
    everyone = {}
    for row in db.execute("SELECT user_id, source, item, kind FROM interests"):
        item = SPORTS.get(row["kind"], "Workouts") if row["source"] == "strava" else row["item"]
        everyone.setdefault(row["user_id"], {})[(row["source"], item.lower())] = item
    return everyone
