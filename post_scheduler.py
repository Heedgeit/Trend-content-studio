#!/usr/bin/env python3
"""
post_scheduler.py
=================
Background daemon that polls the scheduled_posts table every minute and
publishes due posts to X (Twitter) via the Twitter API v2.

Setup
-----
1.  Install dependencies:
        pip install tweepy python-dotenv

2.  Add these keys to your .env file (or export as environment variables):

        TWITTER_API_KEY=...
        TWITTER_API_SECRET=...
        TWITTER_ACCESS_TOKEN=...
        TWITTER_ACCESS_SECRET=...
        TWITTER_BEARER_TOKEN=...      # needed for v2 client
        SCHEDULER_POLL_SECONDS=60     # optional, defaults to 60

3.  Run:
        python post_scheduler.py

    Or as a background service on Linux:
        nohup python post_scheduler.py >> logs/scheduler.log 2>&1 &

    Or use a Windows Task Scheduler / cron job to keep it alive.

Notes
-----
- Posts whose scheduled_at is in the past and status='pending' are picked up.
- On success  → status set to 'posted', tweet_id recorded.
- On failure  → status set to 'failed', error_msg recorded.
- Images are attached if image_path points to a valid local file.
- The script is idempotent: re-running will not double-post because
  processed rows are immediately moved out of 'pending'.
- DRY_RUN=true in .env will log what would be posted without calling the API.
"""

import os
import sys
import time
import logging
from pathlib import Path
from datetime import datetime

from dotenv import load_dotenv

# ---------------------------------------------------------------------------
# Load environment
# ---------------------------------------------------------------------------

ROOT_DIR = Path(__file__).resolve().parent.parent
load_dotenv(ROOT_DIR / ".env")
load_dotenv(Path(__file__).parent / ".env")   # also try local .env

POLL_SECONDS = int(os.getenv("SCHEDULER_POLL_SECONDS", "60"))
DRY_RUN      = os.getenv("DRY_RUN", "false").lower() == "true"

# ---------------------------------------------------------------------------
# Logging
# ---------------------------------------------------------------------------

LOG_DIR = Path(__file__).parent / "logs"
LOG_DIR.mkdir(exist_ok=True)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  %(levelname)-8s  %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
    handlers=[
        logging.StreamHandler(sys.stdout),
        logging.FileHandler(LOG_DIR / "scheduler.log", encoding="utf-8"),
    ],
)
logger = logging.getLogger("scheduler")

# ---------------------------------------------------------------------------
# DB import — resolve path so the script works from any working directory
# ---------------------------------------------------------------------------

sys.path.insert(0, str(Path(__file__).parent))
from trends_db import get_pending_due_posts, update_scheduled_post, cancel_scheduled_post

# ---------------------------------------------------------------------------
# Twitter client
# ---------------------------------------------------------------------------

def build_twitter_client():
    """Return a tweepy.Client configured from environment variables."""
    try:
        import tweepy
    except ImportError:
        logger.error("tweepy is not installed. Run: pip install tweepy")
        sys.exit(1)

    required = [
        "TWITTER_API_KEY", "TWITTER_API_SECRET",
        "TWITTER_ACCESS_TOKEN", "TWITTER_ACCESS_SECRET",
    ]
    missing = [k for k in required if not os.getenv(k)]
    if missing:
        logger.error(f"Missing Twitter env vars: {', '.join(missing)}")
        sys.exit(1)

    return tweepy.Client(
        bearer_token=os.getenv("TWITTER_BEARER_TOKEN"),
        consumer_key=os.getenv("TWITTER_API_KEY"),
        consumer_secret=os.getenv("TWITTER_API_SECRET"),
        access_token=os.getenv("TWITTER_ACCESS_TOKEN"),
        access_token_secret=os.getenv("TWITTER_ACCESS_SECRET"),
        wait_on_rate_limit=True,
    )


def build_tweepy_api_v1():
    """
    Return a tweepy.API (v1.1) client — needed for media uploads only.
    Media upload is not yet available in the v2 client library.
    """
    try:
        import tweepy
    except ImportError:
        return None

    auth = tweepy.OAuthHandler(
        os.getenv("TWITTER_API_KEY"),
        os.getenv("TWITTER_API_SECRET"),
    )
    auth.set_access_token(
        os.getenv("TWITTER_ACCESS_TOKEN"),
        os.getenv("TWITTER_ACCESS_SECRET"),
    )
    return tweepy.API(auth)


# ---------------------------------------------------------------------------
# Posting logic
# ---------------------------------------------------------------------------

def upload_media(api_v1, image_path: str) -> str | None:
    """Upload image via v1.1 API and return media_id string, or None on failure."""
    if not image_path:
        return None
    p = Path(image_path)
    if not p.exists():
        logger.warning(f"  Image not found: {image_path}")
        return None
    try:
        media = api_v1.media_upload(filename=str(p))
        logger.info(f"  Uploaded image → media_id={media.media_id_string}")
        return media.media_id_string
    except Exception as e:
        logger.warning(f"  Image upload failed: {e}")
        return None


def compose_tweet_text(post: dict) -> str:
    """Combine post_text + hashtags into the final tweet string."""
    text = post["post_text"].strip()
    tags = post.get("hashtags", [])
    if tags:
        tag_str = " ".join(t if t.startswith("#") else f"#{t}" for t in tags)
        combined = f"{text}\n\n{tag_str}"
    else:
        combined = text
    # Hard-trim to 280 chars as a safety net (shouldn't be needed if dashboard validates)
    return combined[:280]


def post_tweet(client, api_v1, post: dict) -> dict:
    """
    Publish a single scheduled post.

    Returns a result dict with keys:
        success   bool
        tweet_id  str | None
        error     str | None
    """
    tweet_text = compose_tweet_text(post)
    media_ids  = None

    if post.get("image_path") and api_v1:
        media_id = upload_media(api_v1, post["image_path"])
        if media_id:
            media_ids = [media_id]

    try:
        response = client.create_tweet(
            text=tweet_text,
            media_ids=media_ids,
        )
        tweet_id = str(response.data["id"])
        logger.info(f"  ✅ Posted tweet_id={tweet_id}")
        return {"success": True, "tweet_id": tweet_id, "error": None}

    except Exception as e:
        logger.error(f"  ❌ Tweet failed: {e}")
        return {"success": False, "tweet_id": None, "error": str(e)}


# ---------------------------------------------------------------------------
# Main poll loop
# ---------------------------------------------------------------------------

def process_due_posts(client, api_v1):
    """Fetch and publish all posts that are due right now."""
    due = get_pending_due_posts()
    if not due:
        logger.debug("No posts due.")
        return

    logger.info(f"📬 {len(due)} post(s) due for publishing.")

    for post in due:
        post_id   = post["id"]
        topic     = post["trend_topic"]
        sched_at  = post["scheduled_at"]
        logger.info(f"→ [{post_id}] '{topic}'  scheduled={sched_at}")

        # Mark 'processing' immediately — prevents double-posting if daemon restarts
        # mid-loop. get_pending_due_posts() also picks up 'processing' rows so
        # any stranded posts are retried automatically on the next startup.
        update_scheduled_post(post_id, status="processing")

        if DRY_RUN:
            tweet_text = compose_tweet_text(post)
            logger.info(f"  [DRY RUN] Would post:\n{tweet_text}")
            update_scheduled_post(
                post_id,
                status="posted",
                tweet_id="dry-run-" + str(post_id),
            )
            continue

        result = post_tweet(client, api_v1, post)

        if result["success"]:
            update_scheduled_post(
                post_id,
                status="posted",
                tweet_id=result["tweet_id"],
                error_msg=None,
            )
        else:
            update_scheduled_post(
                post_id,
                status="failed",
                error_msg=result["error"],
            )


def run():
    logger.info("=" * 60)
    logger.info("🚀 Trend Content Studio — Post Scheduler starting")
    logger.info(f"   Poll interval : {POLL_SECONDS}s")
    logger.info(f"   Dry-run mode  : {DRY_RUN}")
    logger.info("=" * 60)

    if DRY_RUN:
        logger.info("⚠️  DRY_RUN=true — posts will be logged but NOT sent to Twitter.")
        client, api_v1 = None, None
    else:
        client = build_twitter_client()
        api_v1 = build_tweepy_api_v1()
        logger.info("✅ Twitter clients initialised.")

    while True:
        try:
            process_due_posts(client, api_v1)
        except KeyboardInterrupt:
            logger.info("🛑 Scheduler stopped by user.")
            break
        except Exception as e:
            # Never crash the daemon — log and keep going
            logger.error(f"Unhandled error in poll loop: {e}", exc_info=True)

        time.sleep(POLL_SECONDS)


if __name__ == "__main__":
    run()
