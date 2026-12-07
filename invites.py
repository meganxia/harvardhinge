"""
Invites: bring friends to Harvard Hinge to unlock its best features.

Everyone has a personal link (/join/<invite_code>), and can also invite a
friend by their Harvard email. Only Harvard students can join: signing up
needs HarvardKey or a harvard.edu email, and email invites only accept
harvard.edu addresses. A friend counts once they've finished signing up,
so made-up or half-finished accounts don't unlock anything.

The basics (a profile, one secret like a day, search, chatting with your
matches, and taking the weekly quiz) are free for everyone. Four features
unlock as your friends join, one per friend: seeing your Weekly Match,
seeing your compatibility with someone, planning a date in a chat, and
Rewind. Everyone who takes the weekly quiz still goes into the matching,
so the pool stays full and nobody is matched with a locked-out person who
can't see them: you just can't see who you got until you've unlocked it.

AI citation: generated with the help of Claude (Anthropic).
"""

import secrets

from helpers import is_harvard_email

SETUP_DONE = 3

# (invites needed, key, name, what it does, Bootstrap icon), in unlock order.
PERKS = [
    (1, "weekly", "Weekly Match", "See who the weekly quiz paired you with, and talk to them.", "hh-cards"),
    (2, "compat", "Compatibility calculation", "See your compatibility score with anyone, and what it's made of.", "bi-graph-up-arrow"),
    (3, "date", "Plan a date", "Send date invites in your chats, with ideas picked for you two.", "bi-calendar-heart"),
    (4, "rewind", "Rewind", "Bring back people you tapped Not interested on.", "bi-arrow-counterclockwise"),
]
NEEDED = {key: needed for needed, key, _, _, _ in PERKS}


def new_code():
    """A short, unguessable code for invite links."""
    return secrets.token_urlsafe(6)


def invite_code(db, user):
    """user's invite code, making one the first time it's needed."""
    if user["invite_code"]:
        return user["invite_code"]
    code = new_code()
    db.execute("UPDATE users SET invite_code = ? WHERE id = ?", code, user["id"])
    return code


def joined(db, user_id):
    """The friends user_id invited who have finished signing up, newest first."""
    return db.execute(
        "SELECT * FROM users WHERE invited_by = ? AND setup_step >= ? ORDER BY id DESC", user_id, SETUP_DONE)


def invite_count(db, user_id):
    return db.execute("SELECT COUNT(*) AS n FROM users WHERE invited_by = ? AND setup_step >= ?",
                      user_id, SETUP_DONE)[0]["n"]


def has_perk(db, user_id, key, count=None):
    """True if user_id has invited enough friends to unlock perk `key`."""
    return (invite_count(db, user_id) if count is None else count) >= NEEDED[key]


def perks_for(count):
    """Every perk with whether it's unlocked and how many more invites it needs."""
    return [{"needed": needed, "key": key, "name": name, "about": about, "icon": icon,
             "unlocked": count >= needed, "more": max(0, needed - count)}
            for needed, key, name, about, icon in PERKS]


def add_email_invite(db, inviter_id, email):
    """Invite a Harvard email address. Returns an error message, or None if it worked."""
    email = email.strip().lower()
    if not is_harvard_email(email):
        return "Only Harvard students can join. Use their harvard.edu email."
    if db.execute("SELECT 1 FROM users WHERE email = ?", email):
        return "They're already on Harvard Hinge."
    rows = db.execute("SELECT inviter_id FROM invites WHERE email = ?", email)
    if rows:
        return "You've already invited them." if rows[0]["inviter_id"] == inviter_id else "Someone already invited them."
    db.execute("INSERT INTO invites (inviter_id, email) VALUES (?, ?)", inviter_id, email)
    return None


def credit_signup(db, user_id, email, code=None):
    """When someone signs up, record who invited them: the link they came
    from, or else whoever invited their email. Also give them their own code."""
    inviter = None
    if code:
        rows = db.execute("SELECT id FROM users WHERE invite_code = ? AND id != ?", code, user_id)
        inviter = rows[0]["id"] if rows else None
    if inviter is None:
        rows = db.execute("SELECT inviter_id FROM invites WHERE email = ?", email.lower())
        inviter = rows[0]["inviter_id"] if rows else None
    db.execute("UPDATE users SET invited_by = ?, invite_code = ? WHERE id = ?", inviter, new_code(), user_id)
    return inviter
