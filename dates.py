"""
Date ideas for two people, based on what they have in common: favorite films
(Letterboxd), sports (Strava), music (Spotify), and what they study. Shown on
the Weekly Match card and in a chat's date planner, where tapping one fills
in the place.

Every idea is a real spot in or near Harvard Square, so a plan can go
straight into the date planner. Ideas from something specific you share come
first ("You both love Past Lives"), then broader ones, then a few classics
so there's always something to suggest.

AI citation: generated with the help of Claude (Anthropic).
"""

from questions import AREA_OF, AREAS

# Shared Strava sport -> (idea, place, icon). Sports are the names
# interests.SPORTS gives them.
SPORT_DATES = {
    "Running": ("Run along the Charles, then smoothies", "a run along the Charles", "bi-person-walking"),
    "Cycling": ("Bike out to Fresh Pond and back", "Fresh Pond Reservation", "bi-bicycle"),
    "Rowing": ("Watch the sunrise crews from Weeks Footbridge", "Weeks Footbridge", "bi-water"),
    "Swimming": ("Swim laps at Blodgett Pool, then Felipe's", "Blodgett Pool", "bi-water"),
    "Hiking": ("Wander the Arnold Arboretum", "Arnold Arboretum", "bi-tree"),
    "Walking": ("Sunset walk along the Charles", "a walk along the Charles", "bi-sunset"),
    "Workouts": ("Work out together at the MAC, then Tatte", "the MAC", "bi-heart-pulse"),
}

# Same area of study -> (idea, place, icon).
AREA_DATES = {
    "stem": ("See the Glass Flowers at the Harvard Museum of Natural History",
             "Harvard Museum of Natural History", "bi-flower1"),
    "humanities": ("Harvard Art Museums, then coffee", "Harvard Art Museums", "bi-palette"),
    "social": ("Browse Harvard Book Store and trade recommendations", "Harvard Book Store", "bi-book"),
}

# Classics for anyone (idea, place, icon, why).
CLASSICS = [
    ("Ice cream at Toscanini's", "Toscanini's", "bi-cup-straw", "A Cambridge classic"),
    ("Burgers at Mr. Bartley's", "Mr. Bartley's", "bi-egg-fried", "A Harvard Square institution"),
    ("Tacos on the roof at Felipe's", "Felipe's Taqueria", "bi-sun", "Easy and fun for a first date"),
]


def idea(title, place, icon, why):
    return {"title": title, "place": place, "icon": icon, "why": why}


def both_say(things):
    """['Past Lives'] -> 'Past Lives'; two or more -> 'Past Lives and Parasite'."""
    things = list(things)
    return things[0] if len(things) == 1 else f"{things[0]} and {things[1]}"


def date_ideas(a, b, a_music=False, b_music=False, limit=3):
    """Up to `limit` date ideas for people a and b (person dicts from
    compat.load_people), most personal first. a_music and b_music say whether
    each has Spotify linked."""
    ideas = []
    mine, theirs = a.get("interest_names") or {}, b.get("interest_names") or {}
    shared = sorted(set(mine) & set(theirs))

    films = [mine[key] for key in shared if key[0] == "letterboxd"]
    sports = [mine[key] for key in shared if key[0] == "strava"]
    if films:
        ideas.append(idea("Movie night at the Brattle", "Brattle Theatre", "bi-film", f"You both love {both_say(films)}"))
    for sport in sorted(sports, key=lambda s: s == "Workouts"):   # specific sports before general workouts
        title, place, icon = SPORT_DATES.get(sport, SPORT_DATES["Workouts"])
        ideas.append(idea(title, place, icon, f"You're both into {sport.lower()}"))
    if not films and any(k[0] == "letterboxd" for k in mine) and any(k[0] == "letterboxd" for k in theirs):
        ideas.append(idea("A classic film at the Harvard Film Archive", "Harvard Film Archive", "bi-film",
                          "You're both film people"))
    if a_music and b_music:
        ideas.append(idea("Live music at Club Passim", "Club Passim", "bi-music-note-beamed",
                          "You both share what you're listening to"))
    area = AREA_OF.get(a.get("concentration"))
    if area and area == AREA_OF.get(b.get("concentration")):
        title, place, icon = AREA_DATES[area]
        ideas.append(idea(title, place, icon, f"You're both in {AREAS[area]}"))
    for title, place, icon, why in CLASSICS:
        ideas.append(idea(title, place, icon, why))

    # One idea per place, most personal first.
    seen, unique = set(), []
    for i in ideas:
        if i["place"] not in seen:
            seen.add(i["place"])
            unique.append(i)
    return unique[:limit]
