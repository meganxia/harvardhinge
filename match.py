"""
Run the weekly matching.

Usage:
    python match.py              # match everyone who took this week's quiz
    python match.py 2026-W49     # match a specific week

The app runs this automatically at the reveal time (Sunday 8 PM Boston; see
ensure_weekly_matching() in app.py). It's also a script so it can be run
early by hand, e.g. for a demo. Re-running it for a week replaces that
week's matches.

People who connected with their last Huzz (users.huzz_hold = 1) keep them
and sit out. Everyone who took the quiz gets a 'huzz' notification, which
makes the app show the reveal animation the next time they open it.

Algorithm (greedy):
  1. Score every compatible pair of participants with compat.compatibility(),
     which weights this week's answers, personality, and preferences.
  2. Sort pairs from most to least compatible.
  3. Walk down the list, pairing two people whenever neither is taken yet.
This is O(n^2 log n). It isn't guaranteed to maximize total compatibility
across everyone, but the single best pair always matches, and it's easy to
explain.

AI citation: this file was generated with the help of Claude (Anthropic).
"""

import sys

from cs50 import SQL

from compat import compatibility, load_people, load_weekly
from helpers import current_week, is_compatible
from questions import get_weekly_questions


def find_pairs(people, weekly, questions):
    """Greedily pair people by compatibility. Returns a list of (a, b, score)."""
    # Paused profiles, and people keeping their last Huzz, sit out the week.
    ids = sorted(i for i in weekly if i in people and not people[i]["paused"] and not people[i]["huzz_hold"])
    candidates = []
    for i in range(len(ids)):
        for j in range(i + 1, len(ids)):
            a, b = ids[i], ids[j]
            if not is_compatible(people[a], people[b]):
                continue
            score = compatibility(people[a], people[b], weekly[a], weekly[b], questions)["total"]
            candidates.append((score, a, b))

    # Highest score first; ties broken by user id so results are repeatable.
    candidates.sort(key=lambda c: (-c[0], c[1], c[2]))

    taken = set()
    pairs = []
    for score, a, b in candidates:
        if a in taken or b in taken:
            continue
        pairs.append((a, b, score))
        taken.update((a, b))
    return pairs


def run(db, week):
    """Compute and save matches for a week. Returns the list of pairs."""
    people = load_people(db)
    weekly = load_weekly(db, week)
    pairs = find_pairs(people, weekly, get_weekly_questions(week))

    # One transaction, so a crash halfway can't leave a week half-matched.
    db.execute("BEGIN TRANSACTION")
    db.execute("DELETE FROM matches WHERE week = ?", week)
    for a, b, score in pairs:
        db.execute("INSERT INTO matches (week, user_a, user_b, score) VALUES (?, ?, ?, ?)", week, a, b, score)
    db.execute("INSERT OR REPLACE INTO match_runs (week) VALUES (?)", week)

    # Tell everyone who took part: their Huzz (actor), or None if unmatched.
    partner = {a: b for a, b, _ in pairs}
    partner.update({b: a for a, b, _ in pairs})
    participants = [i for i in weekly if i in people and not people[i]["paused"] and not people[i]["huzz_hold"]]
    for user_id in participants:
        db.execute("INSERT INTO notifications (user_id, kind, actor_id) VALUES (?, 'huzz', ?)", user_id, partner.get(user_id))
    db.execute("COMMIT")

    participants = len(participants)
    print(f"Week {week}: {participants} participants, {len(pairs)} matches, "
          f"{participants - 2 * len(pairs)} unmatched.")
    return pairs


if __name__ == "__main__":
    week = sys.argv[1] if len(sys.argv) > 1 else current_week()
    run(SQL("sqlite:///hinge.db"), week)
