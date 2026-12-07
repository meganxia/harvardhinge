"""
Spotify: "What I'm listening to" on profiles, and listening along together.

Two kinds of accounts, like calendars in gcal.py:
  - 'spotify': connected with Spotify sign-in (OAuth). We read what's
    playing with the Web API (/me/player/currently-playing), and when you
    listen along with someone, we start the same song at the same spot on
    your Spotify (/me/player/play). Starting playback needs Spotify Premium.
  - 'sample': the seeded demo accounts, which "play" a rotating playlist of
    real songs (SAMPLE_TRACKS), so the feature works without any setup.

Listening along works like Discord's: you join someone's session, a bar at
the bottom of every page shows what they're playing, and it follows them to
the next song (static/listen.js checks every 10 seconds). Without a
connected Premium account, the bar has Spotify's own embedded player for the
song instead.

Set SPOTIFY_CLIENT_ID and SPOTIFY_CLIENT_SECRET to turn on real sign-in.

AI citation: this file was generated with the help of Claude (Anthropic).
"""

import base64
import os
import time
import warnings
from urllib.parse import urlencode

warnings.filterwarnings("ignore", message="urllib3 v2 only supports OpenSSL")
import requests  # noqa: E402

AUTH_URL = "https://accounts.spotify.com/authorize"
TOKEN_URL = "https://accounts.spotify.com/api/token"
API = "https://api.spotify.com/v1"
SCOPES = "user-read-currently-playing user-read-playback-state user-modify-playback-state"
CACHE_SECONDS = 15

# Real songs for the demo accounts: (Spotify track id, title, artist, length in ms, album art).
SAMPLE_TRACKS = [
    ("0VjIjW4GlUZAMYd2vXMi3b", "Blinding Lights", "The Weeknd", 200040, "https://image-cdn-fa.spotifycdn.com/image/ab67616d00001e028863bc11d2aa12b54f5aeb36"),
    ("4Dvkj6JhhA12EX05fT7y2e", "As It Was", "Harry Styles", 167303, "https://image-cdn-fa.spotifycdn.com/image/ab67616d00001e0282ce362511fb3d9dda6578ee"),
    ("463CkQjx2Zk1yXoBuierM9", "Levitating", "Dua Lipa", 203064, "https://image-cdn-fa.spotifycdn.com/image/ab67616d00001e02e073fc43880772d66ca4c0ff"),
    ("0V3wPSX9ygBnCm8psDIegu", "Anti-Hero", "Taylor Swift", 200690, "https://image-cdn-ak.spotifycdn.com/image/ab67616d00001e02bb54dde68cd23e2a268ae0f5"),
    ("1BxfuPKGuaTgP7aM0Bbdwr", "Cruel Summer", "Taylor Swift", 178426, "https://image-cdn-fa.spotifycdn.com/image/ab67616d00001e02e787cffec20aa2a396a61647"),
    ("4ZtFanR9U6ndgddUvNcjcG", "good 4 u", "Olivia Rodrigo", 178147, "https://image-cdn-fa.spotifycdn.com/image/ab67616d00001e02a91c10fe9472d9bd89802e5a"),
    ("02MWAaffLxlfxAUY7c5dvx", "Heat Waves", "Glass Animals", 238805, "https://image-cdn-fa.spotifycdn.com/image/ab67616d00001e029e495fb707973f3390850eea"),
    ("2qSkIjg1o9h3YT9RAgYN75", "Espresso", "Sabrina Carpenter", 175459, "https://image-cdn-fa.spotifycdn.com/image/ab67616d00001e02659cd4673230913b3918e0d5"),
    ("3KkXRkHbMCARz0aVfEt68P", "Sunflower", "Post Malone, Swae Lee", 158040, "https://image-cdn-fa.spotifycdn.com/image/ab67616d00001e02e2e352d89826aef6dbd5ff8f"),
    ("7qiZfU4dY1lWllzX7mPBI3", "Shape of You", "Ed Sheeran", 233712, "https://image-cdn-fa.spotifycdn.com/image/ab67616d00001e02ba5db46f4b838ef6027e6f96"),
    ("6UelLqGlWMcVH1E5c4H7lY", "Watermelon Sugar", "Harry Styles", 174000, "https://image-cdn-ak.spotifycdn.com/image/ab67616d00001e0225180571abce9472f61bd722"),
    ("1zi7xx7UVEFkmKfv06H8x0", "One Dance", "Drake", 173986, "https://image-cdn-fa.spotifycdn.com/image/ab67616d00001e029416ed64daf84936d89e671c"),
    ("5HCyWlXZPP0y6Gqq8TgA20", "STAY", "The Kid LAROI, Justin Bieber", 141805, "https://image-cdn-fa.spotifycdn.com/image/ab67616d00001e02aed1660585c1e3c9ffb50b6a"),
    ("3rUGC1vUpkDG9CZFHMur1t", "greedy", "Tate McRae", 131872, "https://image-cdn-fa.spotifycdn.com/image/ab67616d00001e025f677b5d3b81f08badd0775b"),
    ("6dOtVTDdiauQNBQEDOtlAB", "BIRDS OF A FEATHER", "Billie Eilish", 210373, "https://image-cdn-fa.spotifycdn.com/image/ab67616d00001e0271d62ea7ea8a5be92d3c1f62"),
    ("2plbrEY59IikOBgBGLjaoe", "Die With A Smile", "Lady Gaga, Bruno Mars", 251667, "https://image-cdn-fa.spotifycdn.com/image/ab67616d00001e0282ea2e9e1858aa012c57cd45"),
]


def is_configured():
    return bool(os.environ.get("SPOTIFY_CLIENT_ID") and os.environ.get("SPOTIFY_CLIENT_SECRET"))


def authorization_url(redirect_uri, state):
    """Where to send someone to allow Harvard Hinge to see and control their playback."""
    return AUTH_URL + "?" + urlencode({
        "client_id": os.environ["SPOTIFY_CLIENT_ID"], "response_type": "code",
        "redirect_uri": redirect_uri, "scope": SCOPES, "state": state,
    })


def _token_request(data):
    secret = f"{os.environ['SPOTIFY_CLIENT_ID']}:{os.environ['SPOTIFY_CLIENT_SECRET']}"
    try:
        response = requests.post(TOKEN_URL, data=data, timeout=8, headers={
            "Authorization": "Basic " + base64.b64encode(secret.encode()).decode()})
    except requests.RequestException:
        return None
    return response.json() if response.status_code == 200 else None


def exchange_code(db, user_id, code, redirect_uri):
    """Swap Spotify's one-time code for tokens and save them. True if it worked."""
    tokens = _token_request({"grant_type": "authorization_code", "code": code, "redirect_uri": redirect_uri})
    if not tokens or "refresh_token" not in tokens:
        return False
    db.execute(
        """
        INSERT INTO spotify_accounts (user_id, source, access_token, refresh_token, expires_at)
        VALUES (?, 'spotify', ?, ?, ?)
        ON CONFLICT (user_id) DO UPDATE SET source = 'spotify', access_token = excluded.access_token,
            refresh_token = excluded.refresh_token, expires_at = excluded.expires_at
        """,
        user_id, tokens["access_token"], tokens["refresh_token"], int(time.time()) + tokens.get("expires_in", 3600) - 60,
    )
    return True


def disconnect(db, user_id):
    db.execute("DELETE FROM spotify_accounts WHERE user_id = ?", user_id)
    db.execute("DELETE FROM listening WHERE listener_id = ? OR host_id = ?", user_id, user_id)


def account(db, user_id):
    rows = db.execute("SELECT * FROM spotify_accounts WHERE user_id = ?", user_id)
    return rows[0] if rows else None


def _access_token(db, acct):
    """A working access token for a real account, refreshing it if it expired."""
    if acct["expires_at"] and acct["expires_at"] > time.time():
        return acct["access_token"]
    tokens = _token_request({"grant_type": "refresh_token", "refresh_token": acct["refresh_token"]})
    if not tokens:
        return None
    db.execute("UPDATE spotify_accounts SET access_token = ?, expires_at = ? WHERE user_id = ?",
               tokens["access_token"], int(time.time()) + tokens.get("expires_in", 3600) - 60, acct["user_id"])
    return tokens["access_token"]


# Sample accounts listen in sessions, like real people: each is playing for
# one SESSION_MINUTES block out of every three (when depends on its offset),
# so about a third are listening at any moment. cached_playing = 1 pins an
# account as always playing (seed.py does this for the demo and a few
# others, so listening along always works in the demo).
SESSION_MINUTES = 20


def _sample_is_playing(acct):
    if acct["cached_playing"]:
        return True
    block = int(time.time() // (SESSION_MINUTES * 60))
    return ((acct["sample_offset"] or 0) + block) % 3 == 0


def listening_now(db):
    """The ids of everyone listening to something right now on a Spotify they
    show on their profile (for the green "listening" aura around pictures).
    One query, no calls to Spotify: real accounts count if the last check
    (at most a few minutes old) found them playing."""
    ids = set()
    for acct in db.execute("SELECT * FROM spotify_accounts WHERE shown = 1"):
        if acct["source"] == "sample":
            if _sample_is_playing(acct):
                ids.add(acct["user_id"])
        elif acct["cached_playing"] and acct["cached_at"] and time.time() - acct["cached_at"] < 300:
            ids.add(acct["user_id"])
    return ids


def _sample_now_playing(acct):
    """Demo accounts loop through a playlist (their own order of SAMPLE_TRACKS),
    driven by the clock, so the song really changes over time. Between
    listening sessions the last song shows as paused."""
    offset = acct["sample_offset"] or 0
    playlist = SAMPLE_TRACKS[offset % len(SAMPLE_TRACKS):] + SAMPLE_TRACKS[:offset % len(SAMPLE_TRACKS)]
    total = sum(track[3] for track in playlist)
    position = int((time.time() * 1000 + offset * 37_000) % total)
    for track_id, title, artist, duration, image in playlist:
        if position < duration:
            return {"track_id": track_id, "title": title, "artist": artist, "image": image,
                    "progress_ms": position, "duration_ms": duration, "playing": _sample_is_playing(acct)}
        position -= duration


def now_playing(db, user_id):
    """What user_id is listening to right now, or None:
    {track_id, title, artist, image, progress_ms, duration_ms, playing}."""
    acct = account(db, user_id)
    if acct is None:
        return None
    if acct["source"] == "sample":
        return _sample_now_playing(acct)

    # Real accounts: ask Spotify, at most every CACHE_SECONDS.
    if acct["cached_at"] and time.time() - acct["cached_at"] < CACHE_SECONDS:
        if not acct["track_id"]:
            return None
        elapsed = int((time.time() - acct["cached_at"]) * 1000) if acct["cached_playing"] else 0
        return {"track_id": acct["track_id"], "title": acct["track_title"], "artist": acct["track_artist"],
                "image": acct["track_image"], "progress_ms": min(acct["progress_ms"] + elapsed, acct["duration_ms"]),
                "duration_ms": acct["duration_ms"], "playing": bool(acct["cached_playing"])}
    token = _access_token(db, acct)
    current = None
    if token:
        try:
            response = requests.get(f"{API}/me/player/currently-playing", timeout=6,
                                    headers={"Authorization": f"Bearer {token}"})
            item = response.json().get("item") if response.status_code == 200 else None
            if item and item.get("type") == "track":
                body = response.json()
                images = item.get("album", {}).get("images") or [{}]
                current = {"track_id": item["id"], "title": item["name"],
                           "artist": ", ".join(a["name"] for a in item.get("artists", [])),
                           "image": images[0].get("url"), "progress_ms": body.get("progress_ms") or 0,
                           "duration_ms": item.get("duration_ms") or 1, "playing": bool(body.get("is_playing"))}
        except (requests.RequestException, ValueError, KeyError):
            current = None
    db.execute(
        """
        UPDATE spotify_accounts SET cached_at = ?, track_id = ?, track_title = ?, track_artist = ?,
            track_image = ?, progress_ms = ?, duration_ms = ?, cached_playing = ? WHERE user_id = ?
        """,
        int(time.time()), *(
            [current[k] for k in ("track_id", "title", "artist", "image", "progress_ms", "duration_ms")] + [int(current["playing"])]
            if current else [None, None, None, None, 0, 1, 0]
        ), user_id,
    )
    return current


def play_along(db, listener_id, track):
    """Start track at the host's position on the listener's own Spotify.
    True if Spotify accepted it (needs a real account with Premium and an
    open Spotify app); otherwise the page falls back to the embedded player."""
    acct = account(db, listener_id)
    if not acct or acct["source"] != "spotify" or not track:
        return False
    token = _access_token(db, acct)
    if not token:
        return False
    try:
        response = requests.put(f"{API}/me/player/play", timeout=6, headers={"Authorization": f"Bearer {token}"},
                                json={"uris": [f"spotify:track:{track['track_id']}"], "position_ms": track["progress_ms"]})
    except requests.RequestException:
        return False
    return response.status_code in (200, 202, 204)
