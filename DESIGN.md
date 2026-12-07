## Overivew

My project was a Flask app with a SQLite database, which made this a lot like the CS50 Finance pset, only with more pages. These were all of them:

- `app.py` has every route.
- `compat.py` does all the compatibility scoring.
- `match.py` runs the weekly matching.
- `schema.sql` defines the tables, and `seed.py` fills them with demo data.
- `questions.py` holds every quiz question.
- `helpers.py` has `login_required` and Boston-time dates.
- `invites.py` handles invite links and the features they unlock.
- `dates.py` suggests date spots near Harvard Square.
- `gcal.py`, `spotify.py`, `interests.py` (Letterboxd and Strava), and `harvardkey.py` each handle one outside service.
- `templates/` has the Jinja pages, with shared pieces in `macros.html`.
- `static/` has the CSS and a few small JavaScript files for calls, voice messages, notifications, and listening along.

## Key Design Decisions

It looks like Instagram! This is intentional. People already know how Instagram works, so the app will be more intutitive to them. There's the tab bar on phones, the sidebar on computers, round profile pictures, notes, and a DMs page (called Roster in Harvard Hinge).

Invites unlock features: I copied this from Beli, because I think that's why it got so many users so quickly. I wanted people to invite friends, so the Weekly Match, compatibility scores, date planning, and Rewind each unlock after a certain number of friends join. Only Harvard emails can sign up. Locked users still get matched each week, so the pool stays full; their match just shows face down.

Anonymity is enforced on the server - A secret admirer's name never reaches the page, so you can't find it by viewing the page source. additionally, `public_view()` in `helpers.py` removes any field someone chose to hide.

A match means two likes on the same day: At first, two people who had *ever* liked each other counted as a match. That felt wrong, because what if someone is two-timing? I didn't want no nasty user to be picking up people they didn't like currently. so now both likes have to be sent on the same day. The one-like-a-day limit is checked in the database, so it can't be dodged by sending two requests at once.

Compatibility is a weighted sum. It adds up four parts: this week's quiz, personality (an MBTI-style type plus an optional star sign), preferences, and shared interests. I wanted people to see the numbers, so the app shows each part contributing to the overall score.

The weekly matching is greedy: It pairs the most compatible two people first, then the next, and so on. It isn't the perfect overall pairing, but it's fast for a few hundred people. The app runs it automatically the first time anyone opens it after Sunday 8 PM, so I don't need a scheduled job.

Polling instead of WebSockets: Notifications, incoming calls, and listening along all check the server every few seconds. Flask doesn't do WebSockets easily, and polling was good enough for a demo. Voice calls go directly between the two browsers using WebRTC.

Calendars only share busy time: The Google permission only reads when you're busy, never what your events are. The date planner only compares two calendars once both people know who each other is.

## A challenge I overcame

The hardest part was keeping admirers anonymous once you could message anyone. Every like and message between two people used to live in one conversation. So if someone secretly liked you and you then messaged them by name, their secret chat would merge with the named one, and you'd learn who they were. Claude caught this and suggested splitting secret likes into their own conversation (`split_threads()` in `app.py`). The two conversations only join when there's a match or someone reveals themselves. we added tests to make sure messaging an admirer never shows their name.

## Looking back

If I kept going, I'd do many things. for example:

- I would buy a domain to host the website!
- I still need to link the accounts to HarvardKey, spotify, and strava so it actually works
- add push notifications that arrive even when the site is closed
- add a live chat with WebSockets
- add a way to report people

## AI disclosure

I used Claude Code with VSCode to make the website, and ChatGPT to generate the fake student profile pictures. The idea, the features, and every decision about what to change were mine, and I tested everything myself. Claude wrote most of the code: the Python files, templates, CSS, JavaScript, the logo (drawn from my sketch), the notification sounds, and the Yardley mascot stickers. Each code file has a citation comment at the top. I supplied the fake students' headshots (I generate these with ChatGPT), and Claude wrote `make_portraits.py` to crop them.

Three examples of what I did with AI: 
1. Planning: I described the app and asked for a plan. Claude proposed the tables, routes, and greedy matching, and I went with it.
2. Redesigns! Over many rounds I asked for changes, like the same-day match rule, invites that unlock features, Spotify listening along, filters, and the desktop layout. Claude chose how to build each one.
3. Things I changed/rejected: I replaced the AI-generated faces with my own headshot grids. I also cut most of the slang, removed Goodreads and Beli because students couldn't actually connect them, and switched from Claude's original match rule to same-day likes.
