-- Harvard Hinge database schema.
-- Create a fresh database with:  sqlite3 hinge.db < schema.sql
-- (seed.py does this for you automatically.)
--
-- AI citation: this schema was written with the help of Claude (Anthropic).

-- One row per student: account info plus the public profile.
-- Each show_* column is 1 if that field is visible on the profile, 0 if hidden.
-- Hidden fields are still used for matching; they're just not displayed.
CREATE TABLE users (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    name                TEXT NOT NULL,
    email               TEXT NOT NULL UNIQUE,      -- must be a harvard.edu address
    hash                TEXT NOT NULL,
    -- Sign-up happens in steps: 0 = needs profile, 1 = needs preferences,
    -- 2 = needs personality quiz, 3 = done.
    setup_step          INTEGER NOT NULL DEFAULT 0,

    -- Profile (filled in at step 0)
    photo               TEXT,                      -- filename in uploads/, or NULL
    class_year          INTEGER,
    concentration       TEXT,
    hometown            TEXT,
    politics            INTEGER CHECK (politics BETWEEN 1 AND 5),   -- 1 = very liberal ... 5 = very conservative
    height_in           INTEGER,                   -- private; used only for matching
    show_photo          INTEGER NOT NULL DEFAULT 1,
    show_year           INTEGER NOT NULL DEFAULT 1,
    show_concentration  INTEGER NOT NULL DEFAULT 1,
    show_hometown       INTEGER NOT NULL DEFAULT 1,
    show_politics       INTEGER NOT NULL DEFAULT 1,

    -- Sexuality (filled in at step 1, the preferences test)
    gender              TEXT CHECK (gender IN ('man', 'woman', 'nonbinary')),
    seeking             TEXT CHECK (seeking IN ('men', 'women', 'everyone')),

    show_beliefs        INTEGER NOT NULL DEFAULT 1,
    intended_job        TEXT,                      -- e.g. 'Doctor', 'Founder' (optional)
    show_job            INTEGER NOT NULL DEFAULT 1,
    about               TEXT,                      -- free-written "About me" (optional)
    show_about          INTEGER NOT NULL DEFAULT 1,

    -- App settings
    theme               TEXT NOT NULL DEFAULT 'system' CHECK (theme IN ('system', 'light', 'dark')),
    reduce_motion       INTEGER NOT NULL DEFAULT 0,    -- 1 = skip animations
    sounds              INTEGER NOT NULL DEFAULT 1,    -- 1 = play notification sounds
    note                TEXT,                          -- a short Instagram-style note (up to 60 characters)
    note_at             DATETIME,                      -- when it was posted; notes disappear after 24 hours
    paused              INTEGER NOT NULL DEFAULT 0,    -- 1 = hidden from search, suggestions, and Huzz of the Week

    -- Invites (invites.py): your personal link is /join/<invite_code>
    invite_code         TEXT UNIQUE,
    invited_by          INTEGER REFERENCES users(id),  -- who invited them, if anyone

    onboarded           INTEGER NOT NULL DEFAULT 0,    -- 1 once they've seen the welcome walkthrough
    last_intro_seen     TEXT,                          -- date the "send your daily like" animation last played

    -- Huzz of the Week
    huzz_hold           INTEGER NOT NULL DEFAULT 0,    -- 1 = connected with their Huzz, so it doesn't reset weekly
    huzz_seen_week      TEXT,                          -- latest week whose reveal animation they've seen
    quiz_intro_week     TEXT,                          -- latest week whose "new quiz" animation they've seen

    -- Calendar: NULL = not connected, 'google' = real Google Calendar, 'sample' = demo data
    calendar_source     TEXT,
    calendar_synced_at  TEXT,

    created_at          DATETIME DEFAULT CURRENT_TIMESTAMP
);

-- The preferences test: what each user wants in a partner (step 1).
CREATE TABLE preferences (
    user_id              INTEGER PRIMARY KEY REFERENCES users(id),
    height_min           INTEGER,                  -- inches; NULL = no minimum
    height_max           INTEGER,                  -- inches; NULL = no maximum
    concentration_area   TEXT NOT NULL,            -- 'any' or a key of AREAS in questions.py
    religion             TEXT NOT NULL,            -- the user's own beliefs
    religion_importance  INTEGER NOT NULL CHECK (religion_importance BETWEEN 1 AND 5),
    politics_importance  INTEGER NOT NULL CHECK (politics_importance BETWEEN 1 AND 5)
);

-- The personality quiz (step 2). We store the computed scores, not the raw
-- answers: Big Five traits on the TIPI's 1-7 scale, and three relationship
-- values on a 1-5 scale.
CREATE TABLE personality (
    user_id            INTEGER PRIMARY KEY REFERENCES users(id),
    ei                 REAL NOT NULL,              -- MBTI-style dimensions, each 1-7:
    sn                 REAL NOT NULL,              --   introvert (1) ... extravert (7), sensing ... intuition,
    tf                 REAL NOT NULL,              --   thinking ... feeling, judging ... perceiving
    jp                 REAL NOT NULL,
    mbti               TEXT NOT NULL,              -- e.g. 'ENFP'
    goal               INTEGER NOT NULL,           -- casual (1) ... long-term (5)
    together_time      INTEGER NOT NULL,           -- independent (1) ... inseparable (5)
    conflict           INTEGER NOT NULL,           -- cool off first (1) ... talk it out now (5)
    zodiac             TEXT,                       -- optional star sign, e.g. 'Leo' (NULL = not given)
    use_mbti           INTEGER NOT NULL DEFAULT 1, -- 1 = count the MBTI-style type toward compatibility
    use_zodiac         INTEGER NOT NULL DEFAULT 0  -- 1 = count the star sign toward compatibility
);

-- Weekly quiz answers. Multiple-choice and scale questions use value;
-- free-response questions use text.
CREATE TABLE answers (
    user_id       INTEGER NOT NULL REFERENCES users(id),
    week          TEXT NOT NULL,                   -- ISO week, e.g. '2026-W49'
    question_num  INTEGER NOT NULL,
    value         INTEGER,
    text          TEXT,
    PRIMARY KEY (user_id, week, question_num)
);

-- One row per pair produced by match.py for a given week.
CREATE TABLE matches (
    id      INTEGER PRIMARY KEY AUTOINCREMENT,
    week    TEXT NOT NULL,
    user_a  INTEGER NOT NULL REFERENCES users(id),
    user_b  INTEGER NOT NULL REFERENCES users(id),
    score   INTEGER NOT NULL                       -- compatibility percentage, 0-100
);

-- Records that matching ran for a week (even if it made zero pairs).
-- Once a week is here, that week's quiz is closed.
CREATE TABLE match_runs (
    week    TEXT PRIMARY KEY,
    run_at  DATETIME DEFAULT CURRENT_TIMESTAMP
);

-- Likes. message is the optional written note ('' if none). You can like the
-- same person again on later days, so a pair can have many likes.
-- kind 'huzz' is a connection with your Huzz of the Week, which starts a chat
-- without spending your daily like.
-- The partial UNIQUE index below makes the database enforce one like per day.
CREATE TABLE notes (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    sender_id     INTEGER NOT NULL REFERENCES users(id),
    recipient_id  INTEGER NOT NULL REFERENCES users(id),
    message       TEXT NOT NULL,
    sent_on       DATE NOT NULL,                   -- 'YYYY-MM-DD' in Boston time
    revealed      INTEGER NOT NULL DEFAULT 0,      -- 1 once the sender's identity is shown
    blocked       INTEGER NOT NULL DEFAULT 0,      -- 1 if the recipient blocked this admirer
    kind          TEXT NOT NULL DEFAULT 'like' CHECK (kind IN ('like', 'huzz', 'dm')),  -- dm: a chat started without a like
    created_at    DATETIME DEFAULT CURRENT_TIMESTAMP,
    CHECK (sender_id != recipient_id)
);
CREATE UNIQUE INDEX notes_one_like_a_day ON notes (sender_id, sent_on) WHERE kind = 'like';

-- Chat messages. A pair's conversation is all messages attached to either
-- of their likes. The admirer stays anonymous until notes.revealed = 1.
-- A message is plain text, a GIF (body = GIF name), a date plan (body = place,
-- date_at = when, date_status = pending/accepted/declined), a voice message
-- (body = filename in uploads/voice/), or a call record (body = e.g. "Voice call · 3 min").
CREATE TABLE messages (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    note_id      INTEGER NOT NULL REFERENCES notes(id),
    sender_id    INTEGER NOT NULL REFERENCES users(id),
    kind         TEXT NOT NULL DEFAULT 'text' CHECK (kind IN ('text', 'gif', 'date', 'voice', 'call')),
    body         TEXT NOT NULL,
    date_at      TEXT,                              -- 'YYYY-MM-DDTHH:MM', Boston time
    date_status  TEXT CHECK (date_status IN ('pending', 'accepted', 'declined')),
    created_at   DATETIME DEFAULT CURRENT_TIMESTAMP
);

-- Whose profiles each user has opened: an interest signal for recommendations.
CREATE TABLE profile_views (
    viewer_id  INTEGER NOT NULL REFERENCES users(id),
    viewed_id  INTEGER NOT NULL REFERENCES users(id),
    views      INTEGER NOT NULL DEFAULT 1,
    last_seen  DATETIME DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (viewer_id, viewed_id)
);

CREATE INDEX notes_recipient ON notes (recipient_id, sent_on);
CREATE INDEX messages_note ON messages (note_id);
CREATE INDEX matches_week ON matches (week);
CREATE INDEX users_name ON users (name);
CREATE INDEX users_invited_by ON users (invited_by);

-- Suggestions a user dismissed with the X. They won't be suggested again.
-- Invites sent to a Harvard email address. Whoever invited an address first
-- gets the credit when that person signs up with it.
CREATE TABLE invites (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    inviter_id  INTEGER NOT NULL REFERENCES users(id),
    email       TEXT NOT NULL UNIQUE,              -- always a harvard.edu address, lowercased
    created_at  DATETIME DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX invites_inviter ON invites (inviter_id);

CREATE TABLE dismissed (
    user_id       INTEGER NOT NULL REFERENCES users(id),
    dismissed_id  INTEGER NOT NULL REFERENCES users(id),
    PRIMARY KEY (user_id, dismissed_id)
);

-- Google Calendar sign-in tokens, so we can refresh busy times later.
-- (In production these should be encrypted at rest.)
CREATE TABLE google_tokens (
    user_id        INTEGER PRIMARY KEY REFERENCES users(id),
    access_token   TEXT NOT NULL,
    refresh_token  TEXT,
    expires_at     REAL NOT NULL                   -- Unix time
);

-- Busy times from each user's calendar, in Boston time. Only start/end are
-- stored, never event titles, so we know when someone is busy but not why.
CREATE TABLE calendar_busy (
    user_id  INTEGER NOT NULL REFERENCES users(id),
    start    TEXT NOT NULL,                        -- 'YYYY-MM-DDTHH:MM'
    end      TEXT NOT NULL
);
CREATE INDEX calendar_busy_user ON calendar_busy (user_id);

-- Voice calls. The browsers talk directly (WebRTC); the server only passes
-- along each side's connection details (offer and answer SDP).
CREATE TABLE calls (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    chat_id     INTEGER NOT NULL REFERENCES notes(id),
    caller_id   INTEGER NOT NULL REFERENCES users(id),
    offer       TEXT NOT NULL,
    answer      TEXT,
    status      TEXT NOT NULL DEFAULT 'ringing' CHECK (status IN ('ringing', 'active', 'ended')),
    created_at  DATETIME DEFAULT CURRENT_TIMESTAMP,
    answered_at DATETIME
);

-- Notifications: someone liked you, you matched, your Huzz is here, your
-- Huzz wants to connect. actor_id is who did it (not shown for anonymous likes).
-- pushed = 1 once the browser has shown it; seen = 1 once the "You matched!" /
-- "N new likes" screen (or the Huzz reveal) has shown it.
CREATE TABLE notifications (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id     INTEGER NOT NULL REFERENCES users(id),
    kind        TEXT NOT NULL CHECK (kind IN ('like', 'match', 'huzz', 'connect')),
    actor_id    INTEGER REFERENCES users(id),
    chat_id     INTEGER REFERENCES notes(id),
    note_id     INTEGER REFERENCES notes(id),      -- the love note behind a 'like'
    pushed      INTEGER NOT NULL DEFAULT 0,
    seen        INTEGER NOT NULL DEFAULT 0,
    created_at  DATETIME DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX notifications_user ON notifications (user_id, seen);

-- Accounts linked for interests (see interests.py): source is 'letterboxd'
-- or 'strava'. Everything on the shelf is imported from
-- the account; nothing is typed in. sample = 1 for the demo accounts' made-up
-- data. Strava signs in with OAuth, so its tokens are kept here too.
CREATE TABLE linked_accounts (
    user_id        INTEGER NOT NULL REFERENCES users(id),
    source         TEXT NOT NULL,
    username       TEXT NOT NULL DEFAULT '',
    shown          INTEGER NOT NULL DEFAULT 1,
    sample         INTEGER NOT NULL DEFAULT 0,
    access_token   TEXT,
    refresh_token  TEXT,
    expires_at     INTEGER,
    imported_at    DATETIME DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (user_id, source)
);

-- The interests themselves: films and activities, in shelf order.
CREATE TABLE interests (
    user_id  INTEGER NOT NULL REFERENCES users(id),
    source   TEXT NOT NULL,
    item     TEXT NOT NULL,   -- film, book, activity, or restaurant name
    image    TEXT,            -- poster or cover URL
    detail   TEXT,            -- year (film), author (book), "5.2 km · 26:14" (activity), neighborhood · cuisine (spot)
    rating   REAL,            -- stars out of 5 (films)
    liked    INTEGER NOT NULL DEFAULT 0,  -- a Letterboxd heart
    kind     TEXT,            -- Strava activity type: Run, Ride, Swim, Row, Hike, Walk, Workout
    PRIMARY KEY (user_id, source, item)
);

-- Chats a user has opened from a love note ("Start chatting") or the Roster.
-- The Roster lists only these plus chats with messages, so a like alone
-- never puts someone on your Roster.
-- The newest message each user has seen in each conversation, for the
-- Roster's unread dots.
CREATE TABLE chat_reads (
    user_id       INTEGER NOT NULL REFERENCES users(id),
    chat_id       INTEGER NOT NULL REFERENCES notes(id),
    last_read_id  INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (user_id, chat_id)
);

CREATE TABLE opened_chats (
    user_id  INTEGER NOT NULL REFERENCES users(id),
    chat_id  INTEGER NOT NULL REFERENCES notes(id),
    PRIMARY KEY (user_id, chat_id)
);

-- Spotify (spotify.py). source is 'spotify' (real sign-in) or 'sample' (the
-- demo accounts' rotating playlist). The track_* columns cache what a real
-- account is playing for a few seconds. shown = 0 hides "What I'm listening
-- to" from your profile.
CREATE TABLE spotify_accounts (
    user_id         INTEGER PRIMARY KEY REFERENCES users(id),
    source          TEXT NOT NULL CHECK (source IN ('spotify', 'sample')),
    shown           INTEGER NOT NULL DEFAULT 1,
    access_token    TEXT,
    refresh_token   TEXT,
    expires_at      INTEGER,
    sample_offset   INTEGER,
    cached_at       INTEGER,
    cached_playing  INTEGER,
    track_id        TEXT,
    track_title     TEXT,
    track_artist    TEXT,
    track_image     TEXT,
    progress_ms     INTEGER,
    duration_ms     INTEGER
);

-- Listening along, like Discord: listener follows host's music. You can be
-- in one session at a time.
CREATE TABLE listening (
    listener_id  INTEGER PRIMARY KEY REFERENCES users(id),
    host_id      INTEGER NOT NULL REFERENCES users(id),
    track_id     TEXT,                      -- the last song we synced the listener to
    started_at   DATETIME DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX listening_host ON listening (host_id);

-- Push notifications (push.py): one row per device or browser that turned
-- notifications on. endpoint is the address at that browser's push service.
CREATE TABLE IF NOT EXISTS push_subscriptions (
    id          INTEGER PRIMARY KEY,
    user_id     INTEGER NOT NULL REFERENCES users(id),
    endpoint    TEXT NOT NULL UNIQUE,
    p256dh      TEXT NOT NULL,
    auth        TEXT NOT NULL,
    created_at  DATETIME DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS push_subscriptions_user ON push_subscriptions (user_id);

-- Reports about someone (Report on a profile or in a chat), reviewed at
-- /admin/reports. Plain ids, not REFERENCES: a report stays on record after
-- either account is deleted, with the names as they were.
CREATE TABLE IF NOT EXISTS reports (
    id             INTEGER PRIMARY KEY,
    reporter_id    INTEGER,
    reporter_name  TEXT,
    reported_id    INTEGER NOT NULL,
    reported_name  TEXT,
    reported_email TEXT,
    chat_id        INTEGER,                         -- the conversation, if reported from one
    reason         TEXT NOT NULL,
    details        TEXT,
    status         TEXT NOT NULL DEFAULT 'open',    -- open, dismissed, or removed (account deleted)
    created_at     DATETIME DEFAULT CURRENT_TIMESTAMP
);
