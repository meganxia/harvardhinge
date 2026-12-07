"""
Every question and option list in Harvard Hinge: profile options, the
preferences test, the personality quiz, and the weekly quizzes.

These live in code rather than the database because only we (the
developers) write them, and keeping them here makes them easy to review.

AI citation: this file was generated with the help of Claude (Anthropic).
"""

# ---------------------------------------------------------------------------
# Profile options
# ---------------------------------------------------------------------------

# Harvard College concentrations grouped into three broad areas. The area is
# what the preferences test asks about ("I'd prefer someone in STEM").
AREAS = {
    "humanities": "Arts & Humanities",
    "social": "Social Sciences",
    "stem": "Science & Engineering",
}

CONCENTRATIONS = {
    "humanities": [
        "Art, Film, and Visual Studies", "Classics", "Comparative Literature",
        "Comparative Study of Religion", "East Asian Studies", "English",
        "Folklore and Mythology", "German", "History and Literature",
        "History of Art and Architecture", "Linguistics", "Music",
        "Near Eastern Languages and Civilizations", "Philosophy",
        "Romance Languages and Literatures", "Slavic Languages and Literatures",
        "South Asian Studies", "Theater, Dance, and Media",
    ],
    "social": [
        "African and African American Studies", "Anthropology", "Economics",
        "Government", "History", "History and Science", "Psychology",
        "Social Studies", "Sociology", "Women, Gender, and Sexuality",
    ],
    "stem": [
        "Applied Mathematics", "Astrophysics", "Biomedical Engineering",
        "Chemical and Physical Biology", "Chemistry", "Computer Science",
        "Earth and Planetary Sciences", "Electrical Engineering",
        "Engineering Sciences", "Environmental Science and Engineering",
        "Human Developmental and Regenerative Biology",
        "Human Evolutionary Biology", "Integrative Biology", "Mathematics",
        "Mechanical Engineering", "Molecular and Cellular Biology",
        "Neuroscience", "Physics", "Statistics",
    ],
}

# Reverse lookup: concentration name -> area key. "Undeclared" has no area.
AREA_OF = {c: area for area, names in CONCENTRATIONS.items() for c in names}
ALL_CONCENTRATIONS = sorted(AREA_OF) + ["Undeclared"]

POLITICS = {
    1: "Very liberal",
    2: "Liberal",
    3: "Moderate",
    4: "Conservative",
    5: "Very conservative",
}

# ---------------------------------------------------------------------------
# Preferences test
# ---------------------------------------------------------------------------

BELIEFS = [
    "Agnostic", "Atheist", "Buddhist", "Catholic", "Hindu", "Jewish", "Muslim",
    "Protestant / other Christian", "Secular humanist", "Spiritual but not religious",
    "Other", "Prefer not to say",
]

# Heights offered in the height-preference dropdowns: 4'10" through 6'8".
HEIGHTS = list(range(58, 81))


def format_height(inches):
    """70 -> 5'10\""""
    return f"{inches // 12}'{inches % 12}\""


# ---------------------------------------------------------------------------
# Personality quiz
# ---------------------------------------------------------------------------

# An MBTI-style quiz: four dimensions, three questions each. Every question
# is a pair of statements, and you pick a point on a 1-7 scale between them
# (1 = the left one, 7 = the right one). For each dimension the right-hand
# statements lean toward the second letter (E, N, F, P). "reverse" questions
# put that letter's statement on the left, so they're scored as 8 - answer.
# The result is a four-letter type like "ENFP", plus how strongly you lean
# on each dimension, which is what matching actually uses.
DIMENSIONS = [
    {"key": "ei", "low": "I", "high": "E", "low_name": "Introvert", "high_name": "Extravert"},
    {"key": "sn", "low": "S", "high": "N", "low_name": "Sensing", "high_name": "Intuition"},
    {"key": "tf", "low": "T", "high": "F", "low_name": "Thinking", "high_name": "Feeling"},
    {"key": "jp", "low": "J", "high": "P", "low_name": "Judging", "high_name": "Perceiving"},
]
MBTI_ITEMS = [
    {"dimension": "ei", "left": "A quiet night in recharges me", "right": "A packed party recharges me", "reverse": False},
    {"dimension": "ei", "left": "I start conversations with strangers easily", "right": "I wait for others to come talk to me", "reverse": True},
    {"dimension": "ei", "left": "I think things through before I speak", "right": "I figure out what I think by talking", "reverse": False},
    {"dimension": "sn", "left": "I trust facts and experience", "right": "I trust hunches and possibilities", "reverse": False},
    {"dimension": "sn", "left": "I love talking about big ideas and \"what ifs\"", "right": "I'd rather talk about real, concrete things", "reverse": True},
    {"dimension": "sn", "left": "I notice the details", "right": "I notice the big picture", "reverse": False},
    {"dimension": "tf", "left": "I decide with my head", "right": "I decide with my heart", "reverse": False},
    {"dimension": "tf", "left": "Being kind matters more than being right", "right": "Being right matters more than being kind", "reverse": True},
    {"dimension": "tf", "left": "I give honest, direct feedback", "right": "I soften feedback so it lands gently", "reverse": False},
    {"dimension": "jp", "left": "I plan my week in advance", "right": "I keep my week open and go with the flow", "reverse": False},
    {"dimension": "jp", "left": "I start p-sets the night before (and it works)", "right": "I finish p-sets days early", "reverse": True},
    {"dimension": "jp", "left": "I like things settled and decided", "right": "I like keeping my options open", "reverse": False},
]


def score_mbti(answers):
    """Turn 12 answers (ints 1-7, in item order) into the four dimension scores
    (each 1-7: low = I/S/T/J, high = E/N/F/P) and a type like "ENFP"."""
    totals = {}
    for item, answer in zip(MBTI_ITEMS, answers):
        totals.setdefault(item["dimension"], []).append(8 - answer if item["reverse"] else answer)
    scores = {key: sum(values) / len(values) for key, values in totals.items()}
    return scores, mbti_type(scores)


def mbti_type(scores):
    """{"ei": 5.3, ...} -> "ENFJ". Exactly 4 (the middle) leans toward the second letter."""
    return "".join(d["high"] if scores[d["key"]] >= 4 else d["low"] for d in DIMENSIONS)


# Star signs, optional on the personality quiz: (sign, symbol, element).
# Only for fun: a sign counts toward compatibility only if both people
# choose to count it (see personality_score() in compat.py).
ZODIAC = [
    ("Aries", "♈", "fire"), ("Taurus", "♉", "earth"), ("Gemini", "♊", "air"),
    ("Cancer", "♋", "water"), ("Leo", "♌", "fire"), ("Virgo", "♍", "earth"),
    ("Libra", "♎", "air"), ("Scorpio", "♏", "water"), ("Sagittarius", "♐", "fire"),
    ("Capricorn", "♑", "earth"), ("Aquarius", "♒", "air"), ("Pisces", "♓", "water"),
]
ZODIAC_SYMBOL = {sign: symbol for sign, symbol, _ in ZODIAC}
ZODIAC_ELEMENT = {sign: element for sign, _, element in ZODIAC}


# Relationship values. Similar goals and expectations are among the
# better-supported predictors of couples getting along, so we compare these
# directly. Keys match columns of the personality table.
VALUE_ITEMS = [
    {"key": "goal", "text": "What are you looking for right now?",
     "low": "Something casual", "high": "A long-term relationship"},
    {"key": "together_time", "text": "In a relationship, how much time together is ideal?",
     "low": "Lots of independence", "high": "Together all the time"},
    {"key": "conflict", "text": "When you disagree with someone you care about, you...",
     "low": "Need time to cool off first", "high": "Want to talk it out right away"},
]


def score_tipi(answers):
    """Turn 10 TIPI answers (ints 1-7, in item order) into Big Five scores.

    Each trait is the average of its two items, after reversing reverse-keyed
    items. Returns e.g. {"openness": 5.5, ...}, each between 1 and 7.
    """
    totals = {}
    for item, answer in zip(TIPI_ITEMS, answers):
        score = 8 - answer if item["reverse"] else answer
        totals.setdefault(item["trait"], []).append(score)
    return {trait: sum(scores) / len(scores) for trait, scores in totals.items()}


# ---------------------------------------------------------------------------
# Weekly quiz: three questions, rotating by week
# ---------------------------------------------------------------------------

# Each week has exactly three questions:
#   "choice": Harvard-themed multiple choice (stored as an index in answers.value)
#   "text":   a deeper free response about who you're drawn to and why (answers.text)
#   "scale":  a 1-5 slider between two extremes (answers.value)
WEEKLY_SETS = [
    [
        {"kind": "choice", "text": "Pick the perfect Harvard first date",
         "choices": ["A walk along the Charles", "Late-night food in the Square",
                     "An afternoon at the Harvard Art Museums", "Studying together in Widener"]},
        {"kind": "text", "text": "What draws you to someone, and why does it matter to you?"},
        {"kind": "scale", "text": "This weekend, you'd rather...",
         "low": "Recharge alone", "high": "Be out with people"},
    ],
    [
        {"kind": "choice", "text": "Your favorite Harvard tradition",
         "choices": ["Housing Day", "The Game", "Head of the Charles", "Primal Scream"]},
        {"kind": "text", "text": "Describe a relationship you admire (any kind). What makes it work?"},
        {"kind": "scale", "text": "How do you feel about PDA?",
         "low": "Absolutely not", "high": "Love it"},
    ],
]


def get_weekly_questions(week):
    """Return the three questions for a week string like '2026-W49'."""
    week_number = int(week.split("-W")[1])
    return WEEKLY_SETS[week_number % len(WEEKLY_SETS)]

