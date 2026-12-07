"""
Sign in with HarvardKey.

Harvard students' email accounts (like you@college.harvard.edu) are Google
accounts that Harvard runs, and Google hands their sign-in to Harvard's own
HarvardKey page. So, like the Harvard-only Google Forms CS50 uses, we send
people to Google's sign-in with the hd ("hosted domain") hint set to
Harvard's domain: they're taken to the official HarvardKey login, and
Google sends them back here with a one-time code. We swap the code for a
token, ask Google who signed in (OpenID Connect's userinfo), and only accept
a verified harvard.edu address. Harvard Hinge never sees anyone's password.

Uses the same Google OAuth client as Google Calendar (GOOGLE_CLIENT_ID and
GOOGLE_CLIENT_SECRET, see README). Add /auth/harvard/callback to the
client's Authorized redirect URIs.

AI citation: this file was generated with the help of Claude (Anthropic).
"""

import os
import warnings
from urllib.parse import urlencode

warnings.filterwarnings("ignore", message="urllib3 v2 only supports OpenSSL")
import requests  # noqa: E402

from helpers import is_harvard_email  # noqa: E402

AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
USERINFO_URL = "https://openidconnect.googleapis.com/v1/userinfo"


def is_configured():
    return bool(os.environ.get("GOOGLE_CLIENT_ID") and os.environ.get("GOOGLE_CLIENT_SECRET"))


def domain():
    """The Harvard domain to send people to; most students are college.harvard.edu."""
    return os.environ.get("HARVARD_DOMAIN", "college.harvard.edu")


def authorization_url(redirect_uri, state):
    return AUTH_URL + "?" + urlencode({
        "client_id": os.environ["GOOGLE_CLIENT_ID"], "redirect_uri": redirect_uri, "response_type": "code",
        "scope": "openid email profile", "state": state, "hd": domain(), "prompt": "select_account",
    })


def identify(code, redirect_uri):
    """Swap the one-time code for who signed in: {email, name} for a verified
    Harvard address, or None (an error, or not a Harvard account)."""
    try:
        token = requests.post(TOKEN_URL, timeout=8, data={
            "code": code, "client_id": os.environ["GOOGLE_CLIENT_ID"],
            "client_secret": os.environ["GOOGLE_CLIENT_SECRET"], "redirect_uri": redirect_uri,
            "grant_type": "authorization_code"})
        if token.status_code != 200:
            return None
        info = requests.get(USERINFO_URL, timeout=8,
                            headers={"Authorization": f"Bearer {token.json()['access_token']}"})
        if info.status_code != 200:
            return None
        info = info.json()
    except (requests.RequestException, ValueError, KeyError):
        return None
    email = (info.get("email") or "").strip().lower()
    # Don't trust the hd hint alone (it's only a hint): check the verified address itself.
    if not info.get("email_verified") or not is_harvard_email(email):
        return None
    return {"email": email, "name": (info.get("name") or "").strip()[:60] or email.split("@")[0]}
