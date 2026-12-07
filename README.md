# Harvard Hinge
By: Megan Xia

Video url: https://tinyurl.com/harvardhinge

Harvard Hinge is a dating app just for Harvard students. It's built around two core functions:

1. Secret Adnmirer/Today's Like: Once a day you can send one anonymous like to anyone on the app, with an optional message. They can chat with you, but they don't know who you are unless you reveal yourself. The twist is that if they like you back on the same day, you are revealed together. Congrats, it's a match.

2. Weekly Match: You take a three-question quiz every week. Every Sunday at 8 PM, everyone gets paired with their most compatible person, based on the quiz, a personality quiz, your preferences, and shared interests.

Profiles work a lot like Instagram. They have a round picture, a short bio, notes, and what you're listening to on Spotify (you can listen along). They also show your favorite films from Letterboxd and recent runs from Strava.

## Setup

You need Python 3.9 or newer. In cs50.dev, from this folder:

```
pip install -r requirements.txt
python seed.py
flask run
```

`seed.py` builds `hinge.db` with a demo account and about 200 fake students. Running it wipes the database and starts over.

On a Mac, port 5000 is taken by AirPlay, so use `flask run --port 5001`.

## Trying it

Open the link `flask run` prints and tap Try the demo. You can also log in with `demo@college.harvard.edu`, password `crimson123`. Every fake student uses the same password, with emails like `jordan.lee@college.harvard.edu`.

Every time you log in as the demo, the whole site resets to its starting state, so you can run through it again from the beginning.

Things to try as the demo student:

1. When you open the app, a match screen plays, then a secret admirer.
2. Send today's like from someone's profile.
3. In Huzz Hunter, search for people or filter them by concentration, year, MBTI, and more. A red glow around someone's picture means they're listening to Spotify right now.
4. On a profile with Spotify, tap Listen along.
5. In the Roster, chat with someone. You can send GIFs and voice messages, call them, or plan a date.
6. On the Weekly Match tab, see last week's match. To see a new reveal, take this week's quiz, run `python match.py`, and reload.

To see a live match, log in as `alex.chen@college.harvard.edu` in a second browser. Then, as demo, send Alex today's like. Alex gets a notification within a few seconds.

Some features unlock by inviting friends. Weekly Match takes 1 friend, compatibility scores 2, date planning 3, and Rewind 4. The demo has 3 friends. To see everything locked, log in as `jordan.lee`.

## Optional keys

Everything works without setup; the demo uses sample data. To connect real accounts, set these environment variables before `flask run`:

- Google Calendar and HarvardKey sign-in: `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`
- Spotify: `SPOTIFY_CLIENT_ID`, `SPOTIFY_CLIENT_SECRET`
- Strava: `STRAVA_CLIENT_ID`, `STRAVA_CLIENT_SECRET`

Each comes from that service's developer dashboard. The redirect URL is your address followed by `/calendar/callback`, `/auth/harvard/callback`, `/spotify/callback`, or `/strava/callback`. Letterboxd needs no key; you just type in a username.

## Beta mode (real students)

Setting `BETA=1` lets real Harvard students use the site while the demo keeps working. People who sign in with HarvardKey get their own database (`beta.db`) and photo folder (`beta_uploads/`), with no fake students. That data never resets. Try the demo and the fake students' logins still use the seeded `hinge.db`, which resets at every demo login. Email-and-password sign-up is turned off, so every real account is a verified Harvard student.

To run it on Render:

1. Switch the service to a paid instance and add a persistent disk mounted at `/var/data` (the free plan erases its files on every restart).
2. Under Environment, set `BETA=1`, `DATA_DIR=/var/data`, `GOOGLE_CLIENT_ID`, and `GOOGLE_CLIENT_SECRET`.
3. In the Google Cloud Console, add `https://<your-site>/auth/harvard/callback` as a redirect URI and add each tester's Harvard email as a test user.

## Installing as an app, notifications, and safety

- **Install:** on a phone, open the site and choose Share → Add to Home Screen (iPhone) or Install app (Android). It opens full screen with its own icon.
- **Push notifications** (likes, matches, messages, and the Weekly Match, even when the app is closed): run `python push.py` once, then set the two keys it prints, `VAPID_PUBLIC_KEY` and `VAPID_PRIVATE_KEY`. Without them, notifications only show while the site is open. On iPhone they need the app on the Home Screen.
- **Reports:** every profile and chat has Report. Set `ADMIN_EMAILS` (comma-separated) to the moderators' Harvard emails; they get Review reports in Settings, where they can dismiss a report or delete the account.
- **Privacy and terms:** at `/privacy` and `/terms`. Set `CONTACT_EMAIL` to show a contact address on them.
- **Deleting an account:** Settings → Delete account removes everything about that person.

## Tests

From the project folder: `python seed.py`, then `python tests/test_normal.py`, `python tests/test_store.py`, and `python tests/test_beta.py <an empty folder>`.

## Notes

- `make_portraits.py`, `make_sounds.py`, and `make_gifs.py` generated the headshot crops, notification sounds, and chat stickers. The app doesn't need to run them.
- Leave `.venv/`, `flask_session/`, `uploads/`, `hinge.db`, and `__pycache__/` out of submissions, because `seed.py` recreates them.
- `render.yaml` hosts a free demo on Render.
