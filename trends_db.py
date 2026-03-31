import sqlite3
import json
from datetime import datetime
from pathlib import Path

DB_PATH = Path(__file__).parent / "trends.db"


# ---------------------------------------------------------------------------
# CONNECTION
# ---------------------------------------------------------------------------

def get_connection():
    conn = sqlite3.connect(DB_PATH)
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


# ---------------------------------------------------------------------------
# INIT DB
# ---------------------------------------------------------------------------

def init_db():
    conn = get_connection()
    cur = conn.cursor()

    # Persistent brand profile (single-row upsert)
    cur.execute("""
    CREATE TABLE IF NOT EXISTS brand_profile (
        id INTEGER PRIMARY KEY CHECK (id = 1),
        company_name TEXT NOT NULL,
        industry TEXT,
        what_they_do TEXT,
        target_audience TEXT,
        brand_voice TEXT,
        unique_value TEXT,
        location TEXT,
        cta_url TEXT,
        extra_notes TEXT,
        updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )
    """)

    # Main trends table
    cur.execute("""
    CREATE TABLE IF NOT EXISTS trends (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        topic TEXT NOT NULL,
        description TEXT,
        tweet_count INTEGER DEFAULT 0,
        is_sensitive BOOLEAN,
        risk_level TEXT,
        sensitivity_reason TEXT,
        risk_flags TEXT,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )
    """)

    # Sample tweets per trend
    cur.execute("""
    CREATE TABLE IF NOT EXISTS sample_tweets (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        trend_id INTEGER,
        tweet TEXT,
        FOREIGN KEY (trend_id) REFERENCES trends(id) ON DELETE CASCADE
    )
    """)

    # Suggestions (posts)
    cur.execute("""
    CREATE TABLE IF NOT EXISTS suggestions (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        trend_id INTEGER,
        format TEXT,
        post TEXT,
        hook TEXT,
        FOREIGN KEY (trend_id) REFERENCES trends(id) ON DELETE CASCADE
    )
    """)

    # Hashtags (normalised)
    cur.execute("""
    CREATE TABLE IF NOT EXISTS hashtags (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        suggestion_id INTEGER,
        hashtag TEXT,
        FOREIGN KEY (suggestion_id) REFERENCES suggestions(id) ON DELETE CASCADE
    )
    """)

    # Scheduled posts queue
    cur.execute("""
    CREATE TABLE IF NOT EXISTS scheduled_posts (
        id           INTEGER PRIMARY KEY AUTOINCREMENT,
        trend_topic  TEXT NOT NULL,
        format       TEXT,
        post_text    TEXT NOT NULL,
        hashtags     TEXT,
        image_path   TEXT,
        scheduled_at TIMESTAMP NOT NULL,
        status       TEXT DEFAULT 'pending',
        tweet_id     TEXT,
        error_msg    TEXT,
        created_at   TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )
    """)

    conn.commit()
    conn.close()


# ---------------------------------------------------------------------------
# SAVE TREND
# ---------------------------------------------------------------------------

def save_trend(
    topic: str,
    description: str,
    sample_tweets: list,
    tweet_count: int,
    is_sensitive: bool,
    risk_level: str,
    sensitivity_reason: str,
    risk_flags: list,
    suggestions: list
):
    conn = get_connection()
    cur = conn.cursor()

    cur.execute("""
    INSERT INTO trends (
        topic, description, tweet_count,
        is_sensitive, risk_level, sensitivity_reason, risk_flags
    )
    VALUES (?, ?, ?, ?, ?, ?, ?)
    """, (
        topic, description, tweet_count,
        is_sensitive, risk_level, sensitivity_reason, json.dumps(risk_flags)
    ))

    trend_id = cur.lastrowid

    for tw in sample_tweets:
        cur.execute("INSERT INTO sample_tweets (trend_id, tweet) VALUES (?, ?)", (trend_id, tw))

    for s in suggestions:
        cur.execute("""
        INSERT INTO suggestions (trend_id, format, post, hook)
        VALUES (?, ?, ?, ?)
        """, (trend_id, s.get("format"), s.get("post"), s.get("hook")))

        suggestion_id = cur.lastrowid
        for h in s.get("hashtags", []):
            cur.execute(
                "INSERT INTO hashtags (suggestion_id, hashtag) VALUES (?, ?)",
                (suggestion_id, h)
            )

    conn.commit()
    conn.close()


# ---------------------------------------------------------------------------
# FETCH RECENT TRENDS (FOR DASHBOARD)
# ---------------------------------------------------------------------------

def get_recent_trends(limit=50):
    conn = get_connection()
    cur = conn.cursor()

    cur.execute("SELECT * FROM trends ORDER BY created_at DESC LIMIT ?", (limit,))
    trend_rows = cur.fetchall()
    trends = []

    for row in trend_rows:
        trend_id = row[0]
        trend = {
            "id": trend_id,
            "topic": row[1],
            "description": row[2],
            "tweet_count": row[3],
            "is_sensitive": bool(row[4]),
            "risk_level": row[5],
            "sensitivity_reason": row[6],
            "risk_flags": json.loads(row[7]) if row[7] else [],
            "suggestions": [],
            "sample_tweets": []
        }

        cur.execute("SELECT tweet FROM sample_tweets WHERE trend_id=?", (trend_id,))
        trend["sample_tweets"] = [t[0] for t in cur.fetchall()]

        cur.execute(
            "SELECT id, format, post, hook FROM suggestions WHERE trend_id=?",
            (trend_id,)
        )
        for s in cur.fetchall():
            cur.execute("SELECT hashtag FROM hashtags WHERE suggestion_id=?", (s[0],))
            trend["suggestions"].append({
                "format": s[1], "post": s[2], "hook": s[3],
                "hashtags": [h[0] for h in cur.fetchall()]
            })

        trends.append(trend)

    conn.close()
    return trends


# ---------------------------------------------------------------------------
# BRAND PROFILE — persistent single-row store
# ---------------------------------------------------------------------------

def save_brand_profile(profile_dict: dict):
    """Upsert the brand profile (only one row ever exists, id=1)."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("""
    INSERT INTO brand_profile (
        id, company_name, industry, what_they_do, target_audience,
        brand_voice, unique_value, location, cta_url, extra_notes, updated_at
    ) VALUES (1, ?, ?, ?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
    ON CONFLICT(id) DO UPDATE SET
        company_name    = excluded.company_name,
        industry        = excluded.industry,
        what_they_do    = excluded.what_they_do,
        target_audience = excluded.target_audience,
        brand_voice     = excluded.brand_voice,
        unique_value    = excluded.unique_value,
        location        = excluded.location,
        cta_url         = excluded.cta_url,
        extra_notes     = excluded.extra_notes,
        updated_at      = CURRENT_TIMESTAMP
    """, (
        profile_dict.get("company_name", ""),
        profile_dict.get("industry", ""),
        profile_dict.get("what_they_do", ""),
        profile_dict.get("target_audience", ""),
        profile_dict.get("brand_voice", ""),
        profile_dict.get("unique_value", ""),
        profile_dict.get("location", ""),
        profile_dict.get("cta_url", ""),
        profile_dict.get("extra_notes", ""),
    ))
    conn.commit()
    conn.close()


def load_brand_profile() -> dict | None:
    """Return the saved brand profile as a dict, or None if not set yet."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT * FROM brand_profile WHERE id = 1")
    row = cur.fetchone()
    conn.close()
    if row is None:
        return None
    keys = [
        "id", "company_name", "industry", "what_they_do", "target_audience",
        "brand_voice", "unique_value", "location", "cta_url", "extra_notes", "updated_at",
    ]
    return dict(zip(keys, row))


def clear_brand_profile():
    """Wipe the saved brand profile so the form is shown again on next load."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("DELETE FROM brand_profile WHERE id = 1")
    conn.commit()
    conn.close()


# ---------------------------------------------------------------------------
# SCHEDULED POSTS
# ---------------------------------------------------------------------------

_SP_COLS = [
    "id", "trend_topic", "format", "post_text", "hashtags",
    "image_path", "scheduled_at", "status", "tweet_id", "error_msg", "created_at",
]


def _row_to_post(row) -> dict:
    d = dict(zip(_SP_COLS, row))
    d["hashtags"] = json.loads(d["hashtags"]) if d["hashtags"] else []
    return d


def schedule_post(
    trend_topic: str,
    format: str,
    post_text: str,
    hashtags: list,
    scheduled_at: datetime,
    image_path: str = None,
) -> int:
    """Insert a new scheduled post. Returns the new row id."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("""
    INSERT INTO scheduled_posts
        (trend_topic, format, post_text, hashtags, image_path, scheduled_at, status)
    VALUES (?, ?, ?, ?, ?, ?, 'pending')
    """, (
        trend_topic,
        format,
        post_text,
        json.dumps(hashtags),
        image_path,
        scheduled_at.strftime("%Y-%m-%d %H:%M:%S"),
    ))
    row_id = cur.lastrowid
    conn.commit()
    conn.close()
    return row_id


def get_scheduled_posts(status: str = None) -> list[dict]:
    """Return all scheduled posts, optionally filtered by status."""
    conn = get_connection()
    cur = conn.cursor()
    if status:
        cur.execute(
            "SELECT * FROM scheduled_posts WHERE status=? ORDER BY scheduled_at ASC",
            (status,)
        )
    else:
        cur.execute("SELECT * FROM scheduled_posts ORDER BY scheduled_at ASC")
    rows = [_row_to_post(r) for r in cur.fetchall()]
    conn.close()
    return rows


def update_scheduled_post(post_id: int, **fields):
    """Update arbitrary columns on a scheduled post row."""
    if not fields:
        return
    set_clause = ", ".join(f"{k} = ?" for k in fields)
    values = list(fields.values()) + [post_id]
    conn = get_connection()
    conn.execute(f"UPDATE scheduled_posts SET {set_clause} WHERE id = ?", values)
    conn.commit()
    conn.close()


def delete_scheduled_post(post_id: int):
    conn = get_connection()
    conn.execute("DELETE FROM scheduled_posts WHERE id = ?", (post_id,))
    conn.commit()
    conn.close()


def get_pending_due_posts() -> list[dict]:
    """Return pending/processing posts whose scheduled_at <= now (local time)."""
    conn = get_connection()
    cur = conn.cursor()
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    cur.execute("""
    SELECT * FROM scheduled_posts
    WHERE status IN ('pending', 'processing')
      AND scheduled_at <= ?
    ORDER BY scheduled_at ASC
    """, (now_str,))
    rows = [_row_to_post(r) for r in cur.fetchall()]
    conn.close()
    return rows


def cancel_scheduled_post(post_id: int):
    """Soft-cancel: keeps row in history with status='cancelled'."""
    conn = get_connection()
    conn.execute(
        "UPDATE scheduled_posts SET status = 'cancelled' WHERE id = ?", (post_id,)
    )
    conn.commit()
    conn.close()


# ---------------------------------------------------------------------------
# CLEAR DB
# ---------------------------------------------------------------------------

def clear_trends():
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("DELETE FROM hashtags")
    cur.execute("DELETE FROM suggestions")
    cur.execute("DELETE FROM sample_tweets")
    cur.execute("DELETE FROM trends")
    conn.commit()
    conn.close()
