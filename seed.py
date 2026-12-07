"""
Reset hinge.db and fill it with fake students so the app can be demoed.

Usage:
    python seed.py

WARNING: this deletes hinge.db (and any uploaded photos and voice messages) and recreates it
from schema.sql.

Creates:
  - A demo account: demo@college.harvard.edu / crimson123. It has finished
    sign-up but hasn't taken this week's quiz, so you can take it live.
    Last week's Huzz of the Week was Kai Nakamura.
  - 30 hand-written fake students plus about 150 generated ones, each named
    to fit their headshot, (all with password "crimson123", emails like
    jordan.lee@college.harvard.edu) with profiles, preferences, personality
    scores, and this week's quiz answers. The demo account and almost
    everyone get a headshot (portraits/, made by
    make_portraits.py); a handful have no photo and show their initials. Shelves
    (films, activities) are sample "imports" (seed_media.json). Some people
    have posted an Instagram-style note today.
  - Likes and chats with the demo account:
      * A match only happens when two people like each other on the SAME
        day. Sam Rivera, Theo Martinez, and Daniel Park each matched with
        demo that way, so both sides are revealed.
      * Jordan Lee is an anonymous admirer who has been chatting with demo.
        Jordan's last like was yesterday, so if demo likes Jordan today it's
        not a match, just a secret like back.
      * Demo secretly liked Owen Fischer three days ago and Owen secretly
        liked demo five days ago: different days, so no match, and neither
        knows. They're two separate conversations on the Roster.
      * Alex, Ryan, and Marcus liked demo today (one sent just a like, no
        note). If demo likes one of them back today, it's a match.
      * Priya Shah messaged demo without a like (anyone can message anyone).
      * Sam has proposed a date that demo can accept, then add to a calendar.
      * Daniel's match from yesterday hasn't been seen, so demo's first visit
        shows "You got a match!", then a screen for each of today's admirers.
  - A "What I'm looking for" paragraph, an intended career, and interests (films and activities) for everyone.
  - A pretend class schedule for everyone (calendar_source 'sample'), so the
    date planner can show when two people are both free without Google.

Uses Python's built-in sqlite3 module (not cs50's SQL) because it needs
executescript() to run all of schema.sql at once.

AI citation: this file was generated with the help of Claude (Anthropic).
"""

import os
import random
import secrets
import sqlite3
from datetime import date, timedelta

from werkzeug.security import generate_password_hash

import glob
import json
import shutil
from helpers import HASH_METHOD, current_week, today
from interests import describe_activity
from questions import ALL_CONCENTRATIONS, AREAS, BELIEFS, DIMENSIONS, VALUE_ITEMS, ZODIAC, get_weekly_questions, mbti_type

DATABASE = "hinge.db"
UPLOADS = "uploads"
PASSWORD = "crimson123"

# (name, gender, seeking)
FAKE_STUDENTS = [
    ("Sam Rivera", "man", "women"), ("Jordan Lee", "man", "women"),
    ("Alex Chen", "man", "women"), ("Marcus Johnson", "man", "women"),
    ("Daniel Park", "man", "everyone"), ("Ethan Brooks", "man", "women"),
    ("Noah Patel", "man", "men"), ("Liam O'Connor", "man", "men"),
    ("Ryan Kim", "man", "women"), ("Theo Martinez", "man", "everyone"),
    ("Owen Fischer", "man", "women"), ("Julian Reyes", "man", "women"),
    ("Priya Shah", "woman", "men"), ("Emily Zhang", "woman", "men"),
    ("Grace Okafor", "woman", "men"), ("Sophia Rossi", "woman", "everyone"),
    ("Maya Goldberg", "woman", "women"), ("Hannah Nguyen", "woman", "women"),
    ("Olivia Brown", "woman", "men"), ("Chloe Dubois", "woman", "men"),
    ("Isabella Garcia", "woman", "everyone"), ("Jamie Wallace", "woman", "everyone"),
    ("Nora Lindqvist", "woman", "men"), ("Leah Cohen", "woman", "women"),
    ("Riley Tanaka", "nonbinary", "everyone"), ("Casey Lin", "nonbinary", "everyone"),
    ("Avery Park", "nonbinary", "everyone"), ("Rowan Cho", "nonbinary", "everyone"),
    ("Kai Nakamura", "man", "everyone"), ("Zoe Williams", "woman", "everyone"),
]

HOMETOWNS = [
    "Chicago, IL", "Austin, TX", "Brooklyn, NY", "Los Angeles, CA", "Seattle, WA",
    "Atlanta, GA", "Miami, FL", "Denver, CO", "Boston, MA", "Toronto, Canada",
    "London, UK", "Seoul, South Korea", "Lagos, Nigeria", "Mumbai, India",
    "Columbus, OH", "Portland, ME", "Honolulu, HI", "Nashville, TN",
]

# Sample free-response answers for each weekly question set (same order as
# WEEKLY_SETS in questions.py), so matching has real text to compare.
FREE_RESPONSES = [
    [
        "Kindness and curiosity. I want someone who asks good questions and actually listens to the answers.",
        "A sense of humor. If we can laugh together during finals week we can get through anything.",
        "Ambition, but the kind that lifts other people up. I'm drawn to people who care about something bigger.",
        "Honesty. I've been burned before, so someone who says what they mean matters most to me.",
        "Curiosity about the world, books, and people. Good conversation is everything.",
        "Someone calm and steady. My life is chaotic and I love people who feel like home.",
        "Passion. I love people who light up when they talk about what they care about, whether it's physics or poetry.",
        "Kindness to strangers. How someone treats a dhall worker tells you everything.",
    ],
    [
        "My grandparents. Fifty years in and they still laugh at each other's jokes. They listen and they forgive.",
        "My roommates. We're honest with each other even when it's hard, and we show up for each other.",
        "My parents. They're a real team. They split everything and talk through every problem.",
        "My best friend and her girlfriend. They give each other space to grow but always come back to each other.",
        "My older brother and his wife. They're kind to each other in small, everyday ways, and that's what makes it work.",
        "My blockmates. We laugh constantly and we're honest when someone needs to hear something hard.",
        "My coach and his husband. They support each other's ambitions without competing.",
        "My mom and her best friend from college. Thirty years of showing up, listening, and forgiving.",
    ],
]


# Pieces of sample "Dream Huzz" text (who you're hoping to meet), in Gen Z
# slang. Each person gets an opener that fits who they're into, then one line
# from each of the other groups.
ABOUT_OPENERS = {
    "men": [
        "Looking for a guy who actually plans the date.",
        "Hoping to meet someone kind, funny, and a little bit nerdy.",
        "Looking for a man who texts back and means what he says.",
        "I'd love to meet someone who can cook, or wants to learn together.",
        "Looking for my favorite person to walk along the Charles with.",
    ],
    "women": [
        "Looking for a girl with big ideas and a Tatte order I can memorize.",
        "Hoping to meet someone who's curious about everything.",
        "I'd love to meet someone who's happy to study together at Cabot.",
        "Looking for someone to explore every corner of Cambridge with.",
        "I'd love to meet a girl who sends me book recommendations.",
    ],
    "everyone": [
        "Looking for someone kind, curious, and easy to talk to.",
        "Hoping to meet someone who makes ordinary days feel fun.",
        "Looking for someone kind to everyone and good at listening.",
        "Looking for someone whose texts I'm excited to get.",
        "I'd love to find someone to try every new spot in the Square with.",
    ],
}
ABOUT_PARTS = [
    [
        "Ideal first date: coffee at Tatte, then a walk along the Charles.",
        "I sing a cappella, so come to a concert sometime.",
        "Kindness matters most to me.",
        "If you recommend a book I haven't read, you have my attention.",
        "Must be willing to debate the best study spot (it's Widener).",
        "A Lamont study date that turns into Felipe's at midnight sounds perfect.",
        "Ask me about my favorite class this semester.",
    ],
    [
        "Looking for something real.",
        "Good texters especially welcome.",
        "Tell me your favorite spot on campus.",
        "Let's get matcha and see where it goes.",
        "Send me a like and let's find out if we click.",
        "Let's grab coffee and talk.",
    ],
]


def about_text(seeking="everyone"):
    """A short sample "Dream Huzz" paragraph: an opener that fits who they're
    into, then one line from each group."""
    return " ".join([random.choice(ABOUT_OPENERS.get(seeking, ABOUT_OPENERS["everyone"]))]
                    + [random.choice(group) for group in ABOUT_PARTS])


# Pretend weekly class schedule: weekday (0 = Monday) -> busy (start, end) hours.
CLASS_SCHEDULES = [
    {0: [(10, 11.25), (13.5, 14.75)], 2: [(10, 11.25), (13.5, 14.75)], 4: [(10, 11)], 1: [(18, 20)], 3: [(18, 20)]},
    {1: [(9, 10.25), (12, 13.25)], 3: [(9, 10.25), (12, 13.25)], 0: [(15, 17)], 2: [(15, 17)], 4: [(20, 22)]},
    {0: [(12, 13.25)], 1: [(10.5, 11.75), (16.5, 18)], 2: [(12, 13.25)], 3: [(10.5, 11.75), (16.5, 18)], 5: [(10, 12)]},
]


def busy_blocks(day, schedule, days=8):
    """Busy (start, end) strings over the next `days` days from a weekly schedule."""
    blocks = []
    for offset in range(days):
        d = day + timedelta(days=offset)
        for start, end in schedule.get(d.weekday(), []):
            fmt = lambda h: f"{d.isoformat()}T{int(h):02d}:{int(round(h % 1 * 60)):02d}"
            blocks.append((fmt(start), fmt(end)))
    return blocks


# Names for the generated students, by the ethnicity of their headshot (from
# portraits/faces.json), so a name fits the face it's shown with.
FIRST_NAMES = {
    "east_asian": {
        "man": ["Brian", "Kevin", "Jason", "Eric", "Justin", "Andrew", "Kenji", "Hiro", "Minjun", "Wei", "Jun",
                "Tommy", "Derek", "Daniel", "Sean", "Jonathan"],
        "woman": ["Grace", "Emily", "Jessica", "Michelle", "Christine", "Yuna", "Mei", "Jia", "Sora", "Hana", "Iris",
                  "Vivian", "Alice", "Joy", "Erin", "Claire", "Annie", "Sophie"],
    },
    "south_asian": {
        "man": ["Arjun", "Rohan", "Dev", "Aditya", "Nikhil", "Vikram", "Rahul", "Sameer", "Karan", "Ishaan", "Neil",
                "Varun", "Ravi"],
        "woman": ["Ananya", "Kavya", "Meera", "Nisha", "Riya", "Divya", "Anjali", "Tara", "Shreya", "Isha", "Asha",
                  "Neha", "Pooja", "Lakshmi"],
    },
    "black": {
        "man": ["Malik", "Jalen", "Isaiah", "Andre", "Darius", "Kofi", "Tunde", "Elijah", "Xavier", "Caleb", "Kwame",
                "Jordan", "Miles"],
        "woman": ["Amara", "Nia", "Imani", "Zuri", "Aaliyah", "Kendra", "Adaeze", "Ama", "Simone", "Jada", "Tiana",
                  "Ayo"],
    },
    "white": {
        "man": ["Jack", "Henry", "Will", "Ben", "Luke", "Charlie", "Nate", "Tom", "Wes", "Cole", "Finn", "Max",
                "Connor", "Graham", "Tyler", "Matt", "Ryan", "Sam"],
        "woman": ["Ava", "Lily", "Emma", "Hazel", "Paige", "Molly", "Kate", "Ella", "Lucy", "Willa", "Tessa", "Abby",
                  "Caroline", "Megan", "Natalie", "Rachel"],
    },
    "latino": {
        "man": ["Mateo", "Diego", "Gabe", "Rafael", "Sebastian", "Lucas", "Marco", "Javier", "Nico", "Adrian",
                "Andres"],
        "woman": ["Lucia", "Elena", "Sofia", "Isabel", "Camila", "Valentina", "Ines", "Rosa", "Daniela", "Mariana",
                  "Alana"],
    },
}
# Nonbinary first names, used with any family name.
NONBINARY_NAMES = ["Ari", "Blake", "Charlie", "Drew", "Emerson", "Finley", "Jules", "Morgan", "Parker", "Sage",
                   "Remy", "Quinn"]
LAST_NAMES = {
    "east_asian": ["Chen", "Wang", "Li", "Zhang", "Liu", "Kim", "Park", "Choi", "Nguyen", "Tran", "Tanaka", "Sato",
                   "Ito", "Wu", "Lin", "Huang", "Yang", "Zhou", "Tan", "Ng", "Yamamoto", "Cho", "Kang", "Fong"],
    "south_asian": ["Patel", "Shah", "Mehta", "Gupta", "Iyer", "Nair", "Reddy", "Rao", "Singh", "Chopra", "Kapoor",
                    "Desai", "Bose", "Menon", "Krishnan", "Joshi"],
    "black": ["Williams", "Okafor", "Adeyemi", "Osei", "Mensah", "Eze", "Abara", "Jackson", "Robinson", "Coleman",
              "Washington", "Okoye", "Boateng", "Harris"],
    "white": ["Adams", "Carter", "Evans", "Foster", "Hayes", "Jensen", "Novak", "Price", "Walsh", "Becker", "Dunn",
              "Holt", "Kowalski", "Moreau", "Vance", "Murphy", "Sullivan", "Bennett", "Larsen", "Miller", "Greer"],
    "latino": ["Diaz", "Lopez", "Ortiz", "Ramos", "Torres", "Vega", "Garcia", "Morales", "Castillo", "Romero",
               "Herrera", "Mendez", "Cruz", "Navarro"],
}
# The demo account's and the named students' faces: the ethnicities that fit
# each name, best first (a Latino name can have a white face, for example).
NAMED_ETHNICITY = {
    "Demo Student": ["white"],
    "Sam Rivera": ["latino", "white"], "Jordan Lee": ["east_asian"], "Alex Chen": ["east_asian"],
    "Marcus Johnson": ["black"], "Daniel Park": ["east_asian"], "Ethan Brooks": ["white"],
    "Noah Patel": ["south_asian"], "Liam O'Connor": ["white"], "Ryan Kim": ["east_asian"],
    "Theo Martinez": ["latino", "white"], "Owen Fischer": ["white"], "Julian Reyes": ["latino", "white"],
    "Priya Shah": ["south_asian"], "Emily Zhang": ["east_asian"], "Grace Okafor": ["black"],
    "Sophia Rossi": ["white", "latino"], "Maya Goldberg": ["white"], "Hannah Nguyen": ["east_asian"],
    "Olivia Brown": ["white"], "Chloe Dubois": ["white"], "Isabella Garcia": ["latino", "white"],
    "Jamie Wallace": ["white"], "Nora Lindqvist": ["white"], "Leah Cohen": ["white"],
    "Riley Tanaka": ["east_asian"], "Casey Lin": ["east_asian"], "Avery Park": ["east_asian"],
    "Rowan Cho": ["east_asian"], "Kai Nakamura": ["east_asian"], "Zoe Williams": ["black"],
}
NO_PHOTO = 6   # generated students with no profile photo (they show initials)

# Intended careers, shown under people's names.
HEADLINES = ["Doctor", "Startup founder", "Software engineer", "Lawyer", "Professor", "Journalist", "Diplomat",
             "Architect", "Surgeon", "Filmmaker", "Senator", "Climate scientist", "Novelist", "Investment banker",
             "Consultant", "Product manager", "Astronaut", "Teacher", "Data scientist", "Economist",
             "Broadway actor", "Veterinarian"]

# Sample interests for each linked account (see interests.py).
SAMPLE_INTERESTS = {
    "letterboxd": ["Past Lives", "La La Land", "Dune: Part Two", "Lady Bird", "The Social Network", "Parasite",
                   "Before Sunrise", "Aftersun", "Everything Everywhere All at Once", "Good Will Hunting",
                   "Barbie", "Oppenheimer", "Call Me by Your Name", "The Grand Budapest Hotel", "Little Women"],
    "strava": ["Running", "Rowing on the Charles", "Cycling", "Climbing", "Swimming", "Hiking", "Yoga",
               "Marathon training", "Squash", "Pickup soccer"],
}


# What each sample interest looks like when "imported" (interests.py draws
# them in each site's style). Posters (Wikipedia) and covers and authors
# (Open Library) are in seed_media.json.
SEED_MEDIA = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "seed_media.json")))
STRAVA_SAMPLES = {   # sport -> (Strava type, activity names, km range or None, minutes range)
    "Running": ("Run", ["Morning Run", "Charles River loop", "Easy run", "Tempo run"], (4, 11), (5.0, 6.2)),
    "Rowing on the Charles": ("Row", ["Rowing on the Charles", "Morning row"], (6, 12), None),
    "Cycling": ("Ride", ["Ride to Fresh Pond", "Afternoon Ride", "Minuteman Bikeway"], (15, 40), None),
    "Climbing": ("Workout", ["Bouldering at the climbing gym"], None, (60, 120)),
    "Swimming": ("Swim", ["Blodgett laps", "Morning swim"], (1, 2.5), None),
    "Hiking": ("Hike", ["Blue Hills hike", "Mount Monadnock"], (5, 12), None),
    "Yoga": ("Workout", ["Morning yoga"], None, (45, 75)),
    "Marathon training": ("Run", ["Long run", "Marathon training: 16 mi"], (18, 28), (5.2, 6.0)),
    "Squash": ("Workout", ["Squash at Murr"], None, (45, 90)),
    "Pickup soccer": ("Workout", ["Pickup soccer"], None, (60, 90)),
}
MINUTES_PER_KM = {"Row": (4.5, 5.5), "Ride": (2.2, 2.8), "Swim": (18, 26), "Hike": (11, 15)}


# Instagram-style notes: short, of-the-moment thoughts (60 characters max).
STATUS_NOTES = [
    "who's going to the game saturday", "lamont until 2am again", "need a new song rec 🎧", "tatte or flour?",
    "three psets due friday", "harvard-yale countdown 🏈", "anyone want to get coffee", "just finished past lives and i'm not okay",
    "running the charles at 7 if anyone's down", "felipe's at midnight?", "spotify wrapped was embarrassing",
    "first snow ❄️", "who's at the quad tonight", "studying for the ec10 midterm", "craving annenberg brunch",
]


def sample_item(source, item, rng):
    """One "imported" shelf item: (item, image, detail, rating, liked, kind)."""
    if source == "letterboxd":
        film = SEED_MEDIA["films"][item]
        return item, film["image"], str(film["year"]), rng.choice([3.5, 4, 4, 4.5, 4.5, 5, 5]), int(rng.random() < 0.4), None
    if source == "strava":
        kind, names, km, pace = STRAVA_SAMPLES[item]
        name = rng.choice(names)
        if km:
            distance = rng.uniform(*km)
            per_km = rng.uniform(*(pace or MINUTES_PER_KM[kind]))
            seconds = distance * per_km * 60
            meters = distance * 1000
        else:
            meters, seconds = 0, rng.uniform(*pace) * 60
        return name, None, describe_activity(kind, meters, seconds), None, 0, kind
    return None


def email_for(name):
    """'Liam O'Connor' -> 'liam.oconnor@college.harvard.edu'"""
    first, last = name.lower().replace("'", "").split()
    return f"{first}.{last}@college.harvard.edu"


def random_traits():
    """Random MBTI-style dimension scores (ei, sn, tf, jp) on the quiz's 1-7
    scale, in thirds (each is the average of three answers), plus the type."""
    scores = {d["key"]: random.randint(3, 21) / 3 for d in DIMENSIONS}
    return [scores["ei"], scores["sn"], scores["tf"], scores["jp"], mbti_type(scores)]


def main():
    random.seed(50)  # the same fake data every time
    stars = random.Random(12)
    details = random.Random(7)   # shelf details (ratings, distances...), separate so they don't shift other data
    music = random.Random(99)    # and so does Spotify

    # Headshots for the fake students, by gender and ethnicity (see
    # make_portraits.py): faces[(gender, ethnicity)] is a list of files.
    with open(os.path.join("portraits", "faces.json")) as f:
        ethnicity_of = json.load(f)
    faces = {}
    for filename in sorted(ethnicity_of):
        faces.setdefault((filename.split("-")[0], ethnicity_of[filename]), []).append(
            os.path.join("portraits", filename))

    # Start fresh: delete the database and any uploaded photos.
    for folder in [UPLOADS, os.path.join(UPLOADS, "voice")]:
        os.makedirs(folder, exist_ok=True)
        for filename in os.listdir(folder):
            path = os.path.join(folder, filename)
            if filename != ".gitkeep" and os.path.isfile(path):
                os.remove(path)

    # Empty the existing database instead of deleting the file: a running
    # `flask run` keeps the old file open, and deleting it out from under the
    # server makes every later write fail with "readonly database".
    connection = sqlite3.connect(DATABASE)
    tables = [row[0] for row in connection.execute(
        "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'")]
    for table in tables:
        connection.execute(f'DROP TABLE IF EXISTS "{table}"')
    connection.commit()
    with open("schema.sql") as f:
        connection.executescript(f.read())
    cursor = connection.cursor()

    password_hash = generate_password_hash(PASSWORD, method=HASH_METHOD)
    week = current_week()
    questions = get_weekly_questions(week)
    set_index = int(week.split("-W")[1]) % 2
    real_concentrations = [c for c in ALL_CONCENTRATIONS if c != "Undeclared"]

    # The demo account goes first, so it gets id 1. Then the hand-written
    # students, then generated ones with unique names.
    people = [("Demo Student", "woman", "everyone")] + FAKE_STUDENTS   # demo likes guys and girls
    taken = {name for name, _, _ in people}
    # The demo account and the named students get a face that fits their
    # name. Everyone else is generated from the faces that are left: each
    # face gets a name that fits it, so nearly everyone has a headshot. NO_PHOTO
    # more have no photo, to show what that looks like (their initials).
    photo_of = {}
    for name, gender, _ in people:
        for ethnicity in NAMED_ETHNICITY[name]:
            if faces.get((gender, ethnicity)):
                photo_of[name] = faces[(gender, ethnicity)].pop(0)
                break
    left = [(gender, ethnicity, path) for (gender, ethnicity), paths in faces.items() for path in paths]
    random.shuffle(left)
    left += [(random.choices(["man", "woman", "nonbinary"], weights=[48, 44, 8])[0],
              random.choice(list(LAST_NAMES)), None) for _ in range(NO_PHOTO)]
    random.shuffle(left)
    for gender, ethnicity, path in left:
        def make_name():
            first = random.choice(NONBINARY_NAMES if gender == "nonbinary" else FIRST_NAMES[ethnicity][gender])
            return f"{first} {random.choice(LAST_NAMES[ethnicity])}"
        name = make_name()
        while name in taken:
            name = make_name()
        taken.add(name)
        if path:
            photo_of[name] = path
        if gender == "nonbinary":
            seeking = "everyone"
        else:
            seeking = random.choices([("women" if gender == "man" else "men"), "everyone",
                                      ("men" if gender == "man" else "women")], weights=[75, 15, 10])[0]
        people.append((name, gender, seeking))
    ids = {}
    for name, gender, seeking in people:
        is_demo = name == "Demo Student"
        email = "demo@college.harvard.edu" if is_demo else email_for(name)
        height = random.randint(62, 68) if gender == "woman" else random.randint(65, 75)
        cursor.execute(
            """
            INSERT INTO users (name, email, hash, setup_step, onboarded, class_year, concentration, hometown,
                               intended_job, politics, height_in, gender, seeking, show_hometown, show_politics)
            VALUES (?, ?, ?, 3, 1, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (name, email, password_hash, random.choice([2027, 2028, 2029, 2030]),
             "Computer Science" if is_demo else random.choice(real_concentrations),
             "Chicago, IL" if is_demo else random.choice(HOMETOWNS),
             "Product manager" if is_demo else random.choice(HEADLINES + [None]),
             # Demo is Liberal (2). Everyone draws from the generator either way, so the rest of the data stays the same.
             (lambda politics: 2 if is_demo else politics)(random.choices([1, 2, 3, 4, 5], weights=[3, 5, 3, 2, 1])[0]),
             height, gender, seeking,
             # A few people hide their hometown or politics, to show the feature (never demo).
             int(random.random() > 0.15 or is_demo), int(random.random() > 0.3 or is_demo)),
        )
        user_id = cursor.lastrowid
        ids[name] = user_id

        # Their headshot from portraits/ (see make_portraits.py), each face
        # used once. The few without one show their initials.
        if name in photo_of:
            filename = f"seed-{user_id}.jpg"
            shutil.copy(photo_of[name], os.path.join(UPLOADS, filename))
            # Its small copy for round pictures in lists (see photo() in app.py).
            thumb = os.path.join(os.path.dirname(photo_of[name]), "thumbs", os.path.basename(photo_of[name]))
            if os.path.exists(thumb):
                shutil.copy(thumb, os.path.join(UPLOADS, f"seed-{user_id}-sm.jpg"))
            cursor.execute("UPDATE users SET photo = ? WHERE id = ?", (filename, user_id))

        # Most people have Spotify "connected" (a sample playlist, see spotify.py).
        if is_demo or music.random() < 0.7:
            cursor.execute("INSERT INTO spotify_accounts (user_id, source, sample_offset) VALUES (?, 'sample', ?)",
                           (user_id, music.randrange(1000)))

        cursor.execute(
            """
            INSERT INTO preferences (user_id, height_min, height_max, concentration_area,
                                     religion, religion_importance, politics_importance)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (user_id, random.choice([None, None, 64, 66, 68]), random.choice([None, None, 74, 78]),
             random.choice(["any", "any"] + list(AREAS)), random.choice(BELIEFS),
             random.randint(1, 5), random.randint(1, 5)),
        )
        cursor.execute(
            """
            INSERT INTO personality (user_id, ei, sn, tf, jp, mbti, goal, together_time, conflict)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (user_id, *random_traits(), *[random.randint(1, 5) for _ in VALUE_ITEMS]),
        )
        # Optional star sign (most give one) and what counts toward matching.
        # A separate random generator, so the rest of the fake data stays the same.
        sign = "Leo" if is_demo else (stars.choice(ZODIAC)[0] if stars.random() < 0.7 else None)
        cursor.execute("UPDATE personality SET zodiac = ?, use_mbti = ?, use_zodiac = ? WHERE user_id = ?",
                       (sign, 1 if is_demo or stars.random() < 0.85 else 0,
                        1 if sign and (is_demo or stars.random() < 0.45) else 0, user_id))

        # A "Dream Huzz" paragraph for almost everyone.
        if is_demo or random.random() > 0.1:
            cursor.execute("UPDATE users SET about = ? WHERE id = ?", (
                "Looking for someone to try every new spot in the Square with, debate the Quad (it's underrated), "
                "and get matcha with before section. Looking for something real."
                if is_demo else about_text(seeking),
                user_id))

        # Interests from two or three "linked accounts" each.
        # The demo account has films and Strava.
        # Each is sample data (linked_accounts.sample = 1) with the details an import would bring.
        sources = ["letterboxd", "strava"] if is_demo else random.sample(list(SAMPLE_INTERESTS), random.choice([1, 2]))
        for source in sources:
            username = email.split("@")[0].replace(".", "")
            cursor.execute("INSERT INTO linked_accounts (user_id, source, username, sample) VALUES (?, ?, ?, 1)",
                           (user_id, source, username))
            picked = random.sample(SAMPLE_INTERESTS[source], random.randint(3, 5))
            if source == "letterboxd":   # a Letterboxd profile shows exactly four favorite films
                extra = [film for film in SAMPLE_INTERESTS[source] if film not in picked]
                picked = (picked + details.sample(extra, 2))[:4]
            for item in picked:
                name, image, detail, rating, liked, kind = sample_item(source, item, details)
                cursor.execute(
                    "INSERT OR IGNORE INTO interests (user_id, source, item, image, detail, rating, liked, kind) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?)", (user_id, source, name, image, detail, rating, liked, kind))

        # A pretend class schedule, so "when you're both free" works without Google.
        cursor.execute("UPDATE users SET calendar_source = 'sample' WHERE id = ?", (user_id,))
        for start, end in busy_blocks(date.fromisoformat(today()), random.choice(CLASS_SCHEDULES)):
            cursor.execute("INSERT INTO calendar_busy (user_id, start, end) VALUES (?, ?, ?)", (user_id, start, end))

        # Everyone except the demo account has taken this week's quiz.
        if not is_demo:
            for i, q in enumerate(questions):
                if q["kind"] == "choice":
                    value, text = random.randrange(len(q["choices"])), None
                elif q["kind"] == "scale":
                    value, text = random.randint(1, 5), None
                else:
                    value, text = None, random.choice(FREE_RESPONSES[set_index])
                cursor.execute(
                    "INSERT INTO answers (user_id, week, question_num, value, text) VALUES (?, ?, ?, ?, ?)",
                    (user_id, week, i, value, text),
                )

    # Notes and chats.
    demo = ids["Demo Student"]
    day = date.fromisoformat(today())
    days_ago = lambda n: (day - timedelta(days=n)).isoformat()

    def note(sender, recipient, message, sent_on, revealed=0):
        cursor.execute(
            "INSERT INTO notes (sender_id, recipient_id, message, sent_on, revealed) VALUES (?, ?, ?, ?, ?)",
            (ids[sender], ids[recipient], message, sent_on, revealed),
        )
        return cursor.lastrowid

    def chat(note_id, *lines):
        for sender, body in lines:
            cursor.execute("INSERT INTO messages (note_id, sender_id, body) VALUES (?, ?, ?)",
                           (note_id, ids[sender], body))

    # A match: Sam and demo liked each other on the same day, so both are revealed.
    sam_note = note("Sam Rivera", "Demo Student", "Your comment in Ec10 section made my whole week.", days_ago(2), 1)
    note("Demo Student", "Sam Rivera", "You always hold the door at Lamont. Noticed.", days_ago(2), 1)
    chat(sam_note, ("Demo Student", "Okay this is so funny, I was the one who wrote the Lamont note"),
         ("Sam Rivera", "I KNEW it. Coffee at Gato Rojo this week?"),
         ("Demo Student", "Thursday after section?"))
    # Sam proposes a date for 7pm in three days; demo can accept it live.
    cursor.execute(
        """
        INSERT INTO messages (note_id, sender_id, kind, body, date_at, date_status)
        VALUES (?, ?, 'date', 'Cafe Gato Rojo', ?, 'pending')
        """,
        (sam_note, ids["Sam Rivera"], f"{(day + timedelta(days=3)).isoformat()}T19:00"),
    )

    # Anonymous admirer who's been chatting. Jordan last liked demo yesterday,
    # so demo liking Jordan today is NOT a match (it has to be the same day).
    # Jordan has liked demo twice (you can like the same person on different days).
    jordan_note = note("Jordan Lee", "Demo Student", "Saw you at the Head of the Charles. Been thinking about it since.", days_ago(5))
    jordan_again = note("Jordan Lee", "Demo Student", "Hi again. Still can't stop thinking about the Head of the Charles.", days_ago(1))
    chat(jordan_note, ("Demo Student", "Okay I'm intrigued. Were you on the bridge?"),
         ("Jordan Lee", "Maybe :) You were wearing the crimson scarf, right?"),
         ("Demo Student", "Now I really need to know who you are"))

    # More matches, each from two likes on the same day. Demo sends one like a
    # day, so each match is on a different day. Demo saw Theo's match then;
    # Daniel's from yesterday is still unseen.
    theo_note = note("Theo Martinez", "Demo Student", "Your Gov 50 final project presentation was so good.", days_ago(4), 1)
    note("Demo Student", "Theo Martinez", "", days_ago(4), 1)
    daniel_note = note("Demo Student", "Daniel Park", "Thanks for lending me a pencil in the Science Center.", days_ago(1), 1)
    note("Daniel Park", "Demo Student", "Anytime. Literally anytime.", days_ago(1), 1)
    # Theo and demo already planned a date (accepted), so "Dates planned" shows 1.
    chat(theo_note, ("Theo Martinez", "Okay we have to get Toscanini's before it gets too cold"))
    cursor.execute(
        """
        INSERT INTO messages (note_id, sender_id, kind, body, date_at, date_status)
        VALUES (?, ?, 'date', 'Toscanini''s', ?, 'accepted')
        """,
        (theo_note, ids["Theo Martinez"], f"{(day + timedelta(days=2)).isoformat()}T16:00"),
    )

    # Not a match: Owen and demo liked each other, but on different days.
    # Both likes stay secret, in two separate conversations.
    owen_note = note("Owen Fischer", "Demo Student", "You were the only one who laughed at my Lowell House open mic joke.", days_ago(5))
    demo_to_owen = note("Demo Student", "Owen Fischer", "Your open mic set was actually funny.", days_ago(3))
    chat(demo_to_owen, ("Demo Student", "Hi Owen! (You don't know who this is yet.)"))

    # Anyone can message anyone, no like needed (a 'dm' row in notes).
    cursor.execute("INSERT INTO notes (sender_id, recipient_id, message, sent_on, revealed, kind) VALUES (?, ?, '', ?, 1, 'dm')",
                   (ids["Priya Shah"], demo, today()))
    priya_chat = cursor.lastrowid
    chat(priya_chat, ("Priya Shah", "Hi! Are you in my Stat 110 pset group? I think we got paired up"))

    # Today's anonymous admirers.
    note("Alex Chen", "Demo Student", "Your laugh carries across Annenberg, in the best way.", today())
    note("Ryan Kim", "Demo Student", "Hi from the person who sits behind you in CS50.", today())
    note("Marcus Johnson", "Demo Student", "", today())  # just a like, no written note

    # Notes between fake students so the data looks lived-in.
    note("Priya Shah", "Ethan Brooks", "Coffee sometime?", today())
    note("Maya Goldberg", "Hannah Nguyen", "Your playlist at the house formal was perfect.", today())

    # Notifications. Unseen ones become full-screen moments when demo opens
    # the app: one match ("You got a match!", Daniel), then one secret
    # admirer (Alex). Ryan's and Marcus's likes are already in Updates.
    def notify(user, kind, actor=None, chat_id=None, seen=1, note_id=None):
        cursor.execute(
            "INSERT INTO notifications (user_id, kind, actor_id, chat_id, note_id, pushed, seen) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (ids[user], kind, ids[actor] if actor else None, chat_id, note_id, seen, seen),
        )
    notify("Demo Student", "match", "Sam Rivera", sam_note)
    notify("Demo Student", "like", None, jordan_note, note_id=jordan_note)
    notify("Demo Student", "like", None, jordan_note, note_id=jordan_again)
    notify("Demo Student", "like", None, owen_note, note_id=owen_note)
    notify("Demo Student", "match", "Theo Martinez", theo_note)
    notify("Demo Student", "match", "Daniel Park", daniel_note, seen=0)
    for admirer in ["Marcus Johnson", "Ryan Kim", "Alex Chen"]:
        admirer_note = cursor.execute("SELECT id FROM notes WHERE sender_id = ? AND recipient_id = ?",
                                      (ids[admirer], demo)).fetchone()[0]
        notify("Demo Student", "like", None, admirer_note, seen=int(admirer != "Alex Chen"), note_id=admirer_note)

    # Chats demo has started. The Roster only lists these and chats with
    # messages, so Daniel and today's admirers aren't on it until demo taps
    # "Start a chat".
    for chat_id in [sam_note, jordan_note, theo_note, demo_to_owen]:
        cursor.execute("INSERT INTO opened_chats (user_id, chat_id) VALUES (?, ?)", (demo, chat_id))

    # Sam is listening along with demo's music (Spotify), like Discord.
    cursor.execute("INSERT OR IGNORE INTO spotify_accounts (user_id, source, sample_offset) VALUES (?, 'sample', 7)",
                   (ids["Sam Rivera"],))
    cursor.execute("INSERT INTO listening (listener_id, host_id) VALUES (?, ?)", (ids["Sam Rivera"], demo))
    # Demo, Sam, and Theo are always playing something (the rest listen in
    # sessions that come and go; see SESSION_MINUTES in spotify.py).
    for name in ["Demo Student", "Sam Rivera", "Theo Martinez"]:
        cursor.execute("INSERT OR IGNORE INTO spotify_accounts (user_id, source, sample_offset) VALUES (?, 'sample', ?)",
                       (ids[name], ids[name] * 13))
        cursor.execute("UPDATE spotify_accounts SET cached_playing = 1 WHERE user_id = ?", (ids[name],))

    # Last week's Huzz of the Week: demo was matched with Kai Nakamura (and saw
    # the reveal). This week's quiz is open, counting down to Sunday's reveal.
    last_week = (day - timedelta(days=7)).isocalendar()
    last_week = f"{last_week[0]}-W{last_week[1]:02d}"
    last_questions = get_weekly_questions(last_week)
    for person in ["Demo Student", "Kai Nakamura"]:
        for i, q in enumerate(last_questions):
            value = random.randrange(len(q["choices"])) if q["kind"] == "choice" else (random.randint(1, 5) if q["kind"] == "scale" else None)
            text = random.choice(FREE_RESPONSES[1 - set_index]) if q["kind"] == "text" else None
            cursor.execute("INSERT INTO answers (user_id, week, question_num, value, text) VALUES (?, ?, ?, ?, ?)",
                           (ids[person], last_week, i, value, text))
    cursor.execute("INSERT INTO matches (week, user_a, user_b, score) VALUES (?, ?, ?, 78)", (last_week, demo, ids["Kai Nakamura"]))
    cursor.execute("INSERT INTO match_runs (week) VALUES (?)", (last_week,))
    notify("Demo Student", "huzz", "Kai Nakamura")
    notify("Kai Nakamura", "huzz", "Demo Student")

    # Instagram-style notes (they last 24 hours), posted in the last few
    # hours: the people on demo's Roster, plus about one in five others.
    notes_rng = random.Random(11)
    for name in ["Sam Rivera", "Theo Martinez", "Daniel Park", "Kai Nakamura", "Owen Fischer"]:
        cursor.execute("UPDATE users SET note = ?, note_at = datetime('now', ?) WHERE id = ?",
                       (notes_rng.choice(STATUS_NOTES), f"-{notes_rng.randint(1, 20)} hours", ids[name]))
    for person in ids:
        if person != "Demo Student" and notes_rng.random() < 0.2:
            cursor.execute("UPDATE users SET note = COALESCE(note, ?), note_at = COALESCE(note_at, datetime('now', ?)) WHERE id = ?",
                           (notes_rng.choice(STATUS_NOTES), f"-{notes_rng.randint(1, 20)} hours", ids[person]))

    # Invites: everyone has an invite link (demo's is /join/demo-invite). Demo
    # invited three friends who joined, which unlocks the Weekly Match,
    # Compatibility calculation, and Plan a date (Rewind, at 4, stays locked
    # to show what a lock looks like); one more invite hasn't joined yet.
    for person in ids:
        code = "demo-invite" if person == "Demo Student" else secrets.token_urlsafe(6)
        cursor.execute("UPDATE users SET invite_code = ? WHERE id = ?", (code, ids[person]))
    for friend in ["Grace Okafor", "Nora Lindqvist", "Sophia Rossi"]:
        cursor.execute("UPDATE users SET invited_by = ? WHERE id = ?", (demo, ids[friend]))
        cursor.execute("INSERT INTO invites (inviter_id, email) VALUES (?, ?)", (demo, email_for(friend)))
    cursor.execute("INSERT INTO invites (inviter_id, email) VALUES (?, ?)", (demo, "lena.ortiz@college.harvard.edu"))
    # People who opened demo's profile (a signal for recommendations), and someone demo passed on (for Rewind).
    for viewer, views, hours in [("Jordan Lee", 3, 2), ("Alex Chen", 1, 5), ("Emily Zhang", 2, 20), ("Liam O'Connor", 1, 30)]:
        cursor.execute("INSERT INTO profile_views (viewer_id, viewed_id, views, last_seen) VALUES (?, ?, ?, datetime('now', ?))",
                       (ids[viewer], demo, views, f"-{hours} hours"))
    cursor.execute("INSERT INTO dismissed (user_id, dismissed_id) VALUES (?, ?)", (demo, ids["Julian Reyes"]))

    connection.commit()
    connection.close()

    print(f"Created {DATABASE} with {len(people)} users for week {week}.")
    print(f"Log in as demo@college.harvard.edu / {PASSWORD}")
    print(f"(Every fake student's password is also {PASSWORD}; emails look like jordan.lee@college.harvard.edu)")


if __name__ == "__main__":
    main()
