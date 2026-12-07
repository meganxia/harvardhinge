"""
Compatibility scoring and recommendations.

Every score in this file is between 0 (worst) and 1 (best). compatibility()
turns them into percentages for the "Compatibility calculation" on profiles
and Huzz of the Week.

The total compatibility of two people combines up to four parts:

    weekly       how similarly they answered this week's three questions
    personality  MBTI-style type similarity + relationship-values similarity
    preferences  how well each fits what the other said they want
    interests    shared films and activities from linked accounts

About the personality part: the quiz is MBTI-style (questions.py), because
a four-letter type is fun and easy to read on a profile. Psychologists
prefer the Big Five for research, so we don't treat the type as gospel:
matching uses how strongly you lean on each dimension, not just the letters,
and similar values and goals (which research does support) count as much.
Both the type and the optional star sign are opt-in for matching: each
counts only if both people chose to count it, and the values always count.

AI citation: this file was generated with the help of Claude (Anthropic).
"""

import re

from helpers import is_compatible
from interests import load_all_interests
from questions import AREA_OF, ZODIAC_ELEMENT, get_weekly_questions

# How much each part counts toward the total. If two people haven't both
# taken this week's quiz, "weekly" is left out (and "interests" if either has
# none), and the rest are re-weighted to still add up to 100%.
WEIGHTS = {"weekly": 0.35, "personality": 0.30, "preferences": 0.20, "interests": 0.15}

TRAITS = ["ei", "sn", "tf", "jp"]
VALUES = ["goal", "together_time", "conflict"]
# How much similarity on each MBTI dimension counts. Sharing how you see the
# world (S/N) is the classic "you just get each other" dimension; an
# introvert and an extravert can balance each other, so E/I counts least.
TRAIT_WEIGHTS = {"sn": 0.35, "jp": 0.25, "tf": 0.25, "ei": 0.15}

# The parts of the personality score. Values always count; the type and the
# star sign only when both people opted in, and the rest are re-weighted.
PERSONALITY_WEIGHTS = {"type": 0.6, "values": 0.4, "zodiac": 0.2}

# Astrology's classic pairings: fire and air feed each other, as do earth
# and water. Same element is best, a complementary one next.
COMPLEMENTS = {"fire": "air", "air": "fire", "earth": "water", "water": "earth"}

# Common words ignored when comparing free-response answers.
STOPWORDS = set("""
a about after all also am an and any are as at be because been being but by
can could did do does doing for from had has have having he her him his how i
if in into is it its just like me more most my no not of on one or other our
out really she so some someone something than that the their them then there
these they this those to too very was we were what when where which who why
will with would you your yourself
""".split())

# Labels for the "why we recommend them" line on each recommendation.
REASONS = {
    "weekly": "Similar answers on this week's quiz",
    "personality": "Compatible personalities",
    "preferences": "Fits what you're looking for",
    "interests": "Shared interests",
    "interest": "Similar to people you've shown interest in",
}


# ---------------------------------------------------------------------------
# Loading data
# ---------------------------------------------------------------------------

def load_people(db):
    """Return {user_id: person} for every user who finished sign-up.

    Each person dict has their profile, preferences, and personality scores.
    Loading everyone at once (one query) is fine at campus scale.
    """
    rows = db.execute(
        """
        SELECT users.*,
               preferences.height_min, preferences.height_max, preferences.concentration_area,
               preferences.religion, preferences.religion_importance, preferences.politics_importance,
               personality.ei, personality.sn, personality.tf, personality.jp, personality.mbti,
               personality.goal, personality.together_time, personality.conflict,
               personality.zodiac, personality.use_mbti, personality.use_zodiac
        FROM users
        JOIN preferences ON preferences.user_id = users.id
        JOIN personality ON personality.user_id = users.id
        WHERE users.setup_step >= 3
        """
    )
    people = {row["id"]: row for row in rows}
    interests = load_all_interests(db)
    for person_id, person in people.items():
        person["interest_names"] = interests.get(person_id, {})
        person["interests"] = set(person["interest_names"])
    return people


def load_weekly(db, week):
    """Return {user_id: {question_num: {"value", "text"}}} for one week's quiz."""
    rows = db.execute(
        "SELECT user_id, question_num, value, text FROM answers WHERE week = ?", week
    )
    answers = {}
    for row in rows:
        answers.setdefault(row["user_id"], {})[row["question_num"]] = {
            "value": row["value"], "text": row["text"],
        }
    return answers


# ---------------------------------------------------------------------------
# The three parts
# ---------------------------------------------------------------------------

def mean(numbers):
    return sum(numbers) / len(numbers)


def words(text):
    """The set of meaningful lowercase words in text."""
    return {w for w in re.findall(r"[a-z']+", (text or "").lower()) if w not in STOPWORDS}


def text_similarity(a, b):
    """How much two free-response answers overlap, 0-1.

    Uses the overlap coefficient: shared words / words in the shorter answer.
    Unlike Jaccard (shared / all), a short answer isn't penalized just for
    being shorter than a long one.
    """
    a_words, b_words = words(a), words(b)
    if not a_words or not b_words:
        return 0
    return len(a_words & b_words) / min(len(a_words), len(b_words))


def weekly_score(a_answers, b_answers, questions):
    """How similarly two people answered this week's quiz, or None if they can't be compared."""
    if not a_answers or not b_answers:
        return None
    scores = []
    for i, question in enumerate(questions):
        if i not in a_answers or i not in b_answers:
            continue
        a, b = a_answers[i], b_answers[i]
        if question["kind"] == "choice":
            scores.append(1 if a["value"] == b["value"] else 0)
        elif question["kind"] == "scale":
            scores.append(1 - abs(a["value"] - b["value"]) / 4)
        else:
            scores.append(text_similarity(a["text"], b["text"]))
    return mean(scores) if scores else None


def zodiac_similarity(a_sign, b_sign):
    """How well two star signs go together by element, 0-1."""
    a, b = ZODIAC_ELEMENT[a_sign], ZODIAC_ELEMENT[b_sign]
    return 1 if a == b else 0.8 if COMPLEMENTS[a] == b else 0.4


def personality_score(a, b):
    """Personality compatibility, 0-1, from up to three parts
    (PERSONALITY_WEIGHTS, re-weighted to add up to 1):

    values  similar relationship values (1-5, max difference 4). Always counts.
    type    similar MBTI-style dimensions (1-7, max difference 6), weighted by
            TRAIT_WEIGHTS. Only if both people count their type.
    zodiac  star signs by element. Only if both gave a sign and count it.
    """
    parts = {"values": 1 - mean([abs(a[v] - b[v]) for v in VALUES]) / 4}
    if a.get("use_mbti", 1) and b.get("use_mbti", 1):
        parts["type"] = sum(weight * (1 - abs(a[t] - b[t]) / 6) for t, weight in TRAIT_WEIGHTS.items())
    if a.get("use_zodiac") and b.get("use_zodiac") and a.get("zodiac") and b.get("zodiac"):
        parts["zodiac"] = zodiac_similarity(a["zodiac"], b["zodiac"])
    total = sum(PERSONALITY_WEIGHTS[k] for k in parts)
    return sum(PERSONALITY_WEIGHTS[k] * score for k, score in parts.items()) / total


def fits_preferences(a, b):
    """How well b matches what a said they want, 0-1. (One direction only.)"""
    scores = []

    # Height: full marks inside a's range, losing credit for each inch outside it.
    if a["height_min"] or a["height_max"]:
        low = a["height_min"] or 0
        high = a["height_max"] or 999
        height = b["height_in"]
        if low <= height <= high:
            scores.append(1)
        else:
            inches_off = low - height if height < low else height - high
            scores.append(max(0, 1 - inches_off / 4))

    # Concentration area: a mild preference, not a dealbreaker.
    if a["concentration_area"] != "any":
        scores.append(1 if AREA_OF.get(b["concentration"]) == a["concentration_area"] else 0.3)

    # Beliefs: the more a cares (importance 1-5), the more a mismatch costs.
    if a["religion"] != "Prefer not to say":
        care = (a["religion_importance"] - 1) / 4
        scores.append(1 if a["religion"] == b["religion"] else 1 - care)

    # Politics: same idea, scaled by how far apart they are (1-5 scale).
    care = (a["politics_importance"] - 1) / 4
    scores.append(1 - care * abs(a["politics"] - b["politics"]) / 4)

    return mean(scores)


def preference_score(a, b):
    """Mutual preference fit: the average of both directions."""
    return (fits_preferences(a, b) + fits_preferences(b, a)) / 2


def interests_score(a, b):
    """Shared interests, 0-1, or None if either person has linked nothing.

    60% shared items (the overlap coefficient: shared / the smaller list,
    doubled so a few shared favorites already count a lot) and 40% using
    the same services (e.g. both on Strava).
    """
    mine, theirs = a.get("interests") or set(), b.get("interests") or set()
    if not mine or not theirs:
        return None
    items = min(1, 2 * len(mine & theirs) / min(len(mine), len(theirs)))
    my_sources, their_sources = {s for s, _ in mine}, {s for s, _ in theirs}
    sources = len(my_sources & their_sources) / len(my_sources | their_sources)
    return 0.6 * items + 0.4 * sources


def shared_interests(a, b):
    """Interests both people listed, e.g. ['Past Lives', 'Running'], for profiles."""
    shared = (a.get("interests") or set()) & (b.get("interests") or set())
    return sorted({a["interest_names"][key] for key in shared})[:6]


def compatibility(a, b, a_weekly=None, b_weekly=None, questions=None):
    """Combine the three parts into one score.

    Returns {"total": 0-100, "parts": {part: 0-100}}.
    """
    parts = {
        "personality": personality_score(a, b),
        "preferences": preference_score(a, b),
    }
    if questions:
        weekly = weekly_score(a_weekly, b_weekly, questions)
        if weekly is not None:
            parts["weekly"] = weekly
    shared = interests_score(a, b)
    if shared is not None:
        parts["interests"] = shared

    weight = sum(WEIGHTS[part] for part in parts)
    total = sum(WEIGHTS[part] * score for part, score in parts.items()) / weight
    return {
        "total": round(100 * total),
        "parts": {part: round(100 * score) for part, score in parts.items()},
    }


# ---------------------------------------------------------------------------
# Recommendations
# ---------------------------------------------------------------------------

def resemblance(candidate, target):
    """How much candidate is "like" target, 0-1: similar personality, same area of study."""
    traits = 1 - mean([abs(candidate[t] - target[t]) for t in TRAITS]) / 6
    same_area = 1 if AREA_OF.get(candidate["concentration"]) == AREA_OF.get(target["concentration"]) else 0
    return 0.7 * traits + 0.3 * same_area


def recommend(db, user_id, week, limit=6):
    """Suggest people for user_id to send a note to, best first.

    Score = 75% compatibility + 25% interest, where interest is how much a
    candidate resembles people the user has already admired (weight 1) or
    whose profiles they've opened (weight 0.5). So the more someone uses the
    app, the more it learns their type. People they've already sent a note
    to, or dismissed, are left out.
    """
    people = load_people(db)
    me = people.get(user_id)
    if me is None:
        return []

    weekly = load_weekly(db, week)
    questions = get_weekly_questions(week)

    admired = {row["recipient_id"] for row in db.execute(
        "SELECT DISTINCT recipient_id FROM notes WHERE sender_id = ? AND kind != 'dm'", user_id)}
    viewed = {row["viewed_id"] for row in db.execute(
        "SELECT viewed_id FROM profile_views WHERE viewer_id = ?", user_id)}
    # People the user dismissed with the X are never suggested again.
    dismissed = {row["dismissed_id"] for row in db.execute(
        "SELECT dismissed_id FROM dismissed WHERE user_id = ?", user_id)}
    signals = [(people[i], 1.0) for i in admired if i in people]
    signals += [(people[i], 0.5) for i in viewed - admired if i in people]

    results = []
    for candidate in people.values():
        if candidate["id"] == user_id or candidate["id"] in admired or candidate["id"] in dismissed \
                or candidate["paused"]:
            continue
        if not is_compatible(me, candidate):
            continue

        compat = compatibility(me, candidate, weekly.get(user_id), weekly.get(candidate["id"]), questions)
        score = compat["total"] / 100
        reason = REASONS[max(compat["parts"], key=compat["parts"].get)]

        interests = [weight * resemblance(candidate, target)
                     for target, weight in signals if target["id"] != candidate["id"]]
        if interests:
            interest = max(interests)
            score = 0.75 * score + 0.25 * interest
            if interest >= 0.75:
                reason = REASONS["interest"]

        results.append({"person": candidate, "score": round(100 * score), "reason": reason})

    results.sort(key=lambda r: -r["score"])
    return results[:limit]
