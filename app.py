"""Podcast Summary - A web app for podcast discovery, summarization, and audio playback."""

import os
import sqlite3
import json
import time
import hashlib
from datetime import datetime, timedelta
from contextlib import contextmanager

import xml.etree.ElementTree as ET

import requests
import anthropic
from flask import Flask, request, jsonify, g, send_from_directory
from apscheduler.schedulers.background import BackgroundScheduler

app = Flask(__name__, static_folder="static")
app.config["SECRET_KEY"] = os.environ.get("SECRET_KEY", "dev-secret-key")
app.config["DATABASE"] = os.environ.get("DATABASE", "podcasts.db")

ANTHROPIC_API_KEY = os.environ.get("ANTHROPIC_API_KEY", "")

# ---------------------------------------------------------------------------
# Database helpers
# ---------------------------------------------------------------------------

def get_db():
    if "db" not in g:
        g.db = sqlite3.connect(app.config["DATABASE"])
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA journal_mode=WAL")
        g.db.execute("PRAGMA foreign_keys=ON")
    return g.db


@app.teardown_appcontext
def close_db(exception):
    db = g.pop("db", None)
    if db is not None:
        db.close()


def init_db():
    """Create tables if they don't exist."""
    conn = sqlite3.connect(app.config["DATABASE"])
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS podcasts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            itunes_id TEXT UNIQUE NOT NULL,
            title TEXT NOT NULL,
            author TEXT,
            artwork_url TEXT,
            feed_url TEXT NOT NULL,
            description TEXT,
            subscribed_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );

        CREATE TABLE IF NOT EXISTS episodes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            podcast_id INTEGER NOT NULL,
            guid TEXT NOT NULL,
            title TEXT NOT NULL,
            description TEXT,
            published_at TEXT,
            audio_url TEXT,
            duration TEXT,
            transcript TEXT,
            summary TEXT,
            summarized_at TIMESTAMP,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (podcast_id) REFERENCES podcasts(id) ON DELETE CASCADE,
            UNIQUE(podcast_id, guid)
        );

        CREATE TABLE IF NOT EXISTS daily_digests (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            digest_date DATE UNIQUE NOT NULL,
            summary_text TEXT NOT NULL,
            episode_count INTEGER NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );
    """)
    conn.commit()
    conn.close()


# ---------------------------------------------------------------------------
# Podcast search (iTunes API)
# ---------------------------------------------------------------------------

@app.route("/api/search")
def search_podcasts():
    term = request.args.get("q", "").strip()
    if not term:
        return jsonify([])

    resp = requests.get(
        "https://itunes.apple.com/search",
        params={"term": term, "media": "podcast", "limit": 20},
        timeout=10,
    )
    resp.raise_for_status()
    results = resp.json().get("results", [])

    podcasts = []
    for r in results:
        podcasts.append({
            "itunesId": str(r.get("collectionId", "")),
            "title": r.get("collectionName", ""),
            "author": r.get("artistName", ""),
            "artworkUrl": r.get("artworkUrl600") or r.get("artworkUrl100", ""),
            "feedUrl": r.get("feedUrl", ""),
            "description": r.get("collectionName", ""),
        })
    return jsonify(podcasts)


# ---------------------------------------------------------------------------
# Subscriptions
# ---------------------------------------------------------------------------

@app.route("/api/subscriptions", methods=["GET"])
def get_subscriptions():
    db = get_db()
    rows = db.execute("SELECT * FROM podcasts ORDER BY subscribed_at DESC").fetchall()
    return jsonify([dict(r) for r in rows])


@app.route("/api/subscriptions", methods=["POST"])
def add_subscription():
    data = request.json
    db = get_db()
    try:
        db.execute(
            """INSERT INTO podcasts (itunes_id, title, author, artwork_url, feed_url, description)
               VALUES (?, ?, ?, ?, ?, ?)""",
            (data["itunesId"], data["title"], data.get("author", ""),
             data.get("artworkUrl", ""), data["feedUrl"], data.get("description", "")),
        )
        db.commit()
    except sqlite3.IntegrityError:
        return jsonify({"error": "Already subscribed"}), 409

    # Fetch recent episodes in background
    podcast = db.execute("SELECT * FROM podcasts WHERE itunes_id = ?", (data["itunesId"],)).fetchone()
    if podcast:
        _fetch_episodes_for_podcast(db, dict(podcast))

    return jsonify({"status": "subscribed"}), 201


@app.route("/api/subscriptions/<int:podcast_id>", methods=["DELETE"])
def remove_subscription(podcast_id):
    db = get_db()
    db.execute("DELETE FROM podcasts WHERE id = ?", (podcast_id,))
    db.commit()
    return jsonify({"status": "removed"})


# ---------------------------------------------------------------------------
# Episodes
# ---------------------------------------------------------------------------

@app.route("/api/episodes")
def get_episodes():
    podcast_id = request.args.get("podcast_id")
    db = get_db()
    if podcast_id:
        rows = db.execute(
            "SELECT e.*, p.title as podcast_title, p.artwork_url as podcast_artwork "
            "FROM episodes e JOIN podcasts p ON e.podcast_id = p.id "
            "WHERE e.podcast_id = ? ORDER BY e.published_at DESC LIMIT 50",
            (podcast_id,),
        ).fetchall()
    else:
        rows = db.execute(
            "SELECT e.*, p.title as podcast_title, p.artwork_url as podcast_artwork "
            "FROM episodes e JOIN podcasts p ON e.podcast_id = p.id "
            "ORDER BY e.published_at DESC LIMIT 100"
        ).fetchall()
    return jsonify([dict(r) for r in rows])


@app.route("/api/episodes/<int:episode_id>/summarize", methods=["POST"])
def summarize_episode(episode_id):
    db = get_db()
    episode = db.execute("SELECT * FROM episodes WHERE id = ?", (episode_id,)).fetchone()
    if not episode:
        return jsonify({"error": "Episode not found"}), 404

    episode = dict(episode)
    summary = _summarize_text(
        episode.get("title", ""),
        episode.get("description", "") or episode.get("transcript", "") or "No content available."
    )

    db.execute(
        "UPDATE episodes SET summary = ?, summarized_at = ? WHERE id = ?",
        (summary, datetime.utcnow().isoformat(), episode_id),
    )
    db.commit()
    return jsonify({"summary": summary})


# ---------------------------------------------------------------------------
# Daily digest
# ---------------------------------------------------------------------------

@app.route("/api/digest")
def get_digest():
    date_str = request.args.get("date", datetime.utcnow().strftime("%Y-%m-%d"))
    db = get_db()
    digest = db.execute(
        "SELECT * FROM daily_digests WHERE digest_date = ?", (date_str,)
    ).fetchone()
    if digest:
        return jsonify(dict(digest))
    return jsonify(None)


@app.route("/api/digest/generate", methods=["POST"])
def generate_digest():
    db = get_db()
    today = datetime.utcnow().strftime("%Y-%m-%d")

    # Get all episodes with summaries from the last 24 hours, or unsummarized recent ones
    episodes = db.execute(
        """SELECT e.*, p.title as podcast_title
           FROM episodes e JOIN podcasts p ON e.podcast_id = p.id
           WHERE e.summary IS NOT NULL
           ORDER BY e.published_at DESC LIMIT 20"""
    ).fetchall()

    if not episodes:
        return jsonify({"error": "No summarized episodes available. Summarize some episodes first."}), 400

    episodes = [dict(e) for e in episodes]

    # Build a combined summary
    combined = "\n\n".join(
        f"### {ep['podcast_title']} - {ep['title']}\n{ep['summary']}"
        for ep in episodes
    )

    digest_summary = _create_digest(combined, len(episodes))

    try:
        db.execute(
            "INSERT OR REPLACE INTO daily_digests (digest_date, summary_text, episode_count) VALUES (?, ?, ?)",
            (today, digest_summary, len(episodes)),
        )
        db.commit()
    except Exception:
        db.rollback()
        raise

    return jsonify({
        "digest_date": today,
        "summary_text": digest_summary,
        "episode_count": len(episodes),
    })


@app.route("/api/digest/latest")
def get_latest_digest():
    db = get_db()
    digest = db.execute(
        "SELECT * FROM daily_digests ORDER BY digest_date DESC LIMIT 1"
    ).fetchone()
    if digest:
        return jsonify(dict(digest))
    return jsonify(None)


# ---------------------------------------------------------------------------
# Refresh episodes from RSS feeds
# ---------------------------------------------------------------------------

@app.route("/api/refresh", methods=["POST"])
def refresh_episodes():
    db = get_db()
    podcasts = db.execute("SELECT * FROM podcasts").fetchall()
    total_new = 0
    for podcast in podcasts:
        total_new += _fetch_episodes_for_podcast(db, dict(podcast))
    return jsonify({"new_episodes": total_new})


def _parse_rss_feed(feed_url):
    """Fetch and parse an RSS feed, returning a list of episode dicts."""
    resp = requests.get(feed_url, timeout=15, headers={"User-Agent": "PodBrief/1.0"})
    resp.raise_for_status()
    root = ET.fromstring(resp.content)

    episodes = []
    # Handle default namespace
    ns = {"itunes": "http://www.itunes.com/dtds/podcast-1.0.dtd",
          "podcast": "https://podcastindex.org/namespace/1.0"}

    for item in root.iter("item"):
        guid_el = item.find("guid")
        guid = guid_el.text if guid_el is not None and guid_el.text else ""
        if not guid:
            link_el = item.find("link")
            guid = link_el.text if link_el is not None and link_el.text else ""

        title_el = item.find("title")
        title = title_el.text if title_el is not None and title_el.text else "Untitled"

        desc_el = item.find("description")
        description = desc_el.text if desc_el is not None and desc_el.text else ""

        pub_el = item.find("pubDate")
        published = pub_el.text if pub_el is not None and pub_el.text else ""

        audio_url = ""
        enclosure = item.find("enclosure")
        if enclosure is not None:
            enc_type = enclosure.get("type", "")
            if "audio" in enc_type or enclosure.get("url", "").endswith(".mp3"):
                audio_url = enclosure.get("url", "")

        duration_el = item.find("itunes:duration", ns)
        duration = duration_el.text if duration_el is not None and duration_el.text else ""

        # Check for podcast:transcript
        transcript = ""
        transcript_el = item.find("podcast:transcript", ns)
        if transcript_el is not None:
            transcript = transcript_el.get("url", "")

        episodes.append({
            "guid": guid,
            "title": title,
            "description": description,
            "published": published,
            "audio_url": audio_url,
            "duration": duration,
            "transcript": transcript,
        })

    return episodes


def _fetch_episodes_for_podcast(db, podcast):
    """Parse RSS feed and insert new episodes."""
    try:
        entries = _parse_rss_feed(podcast["feed_url"])
    except Exception:
        return 0

    new_count = 0
    for entry in entries[:15]:
        guid = entry["guid"] or entry["title"]
        try:
            db.execute(
                """INSERT OR IGNORE INTO episodes
                   (podcast_id, guid, title, description, published_at, audio_url, duration, transcript)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                (podcast["id"], guid, entry["title"], entry["description"][:5000],
                 entry["published"], entry["audio_url"], entry["duration"], entry["transcript"]),
            )
            new_count += 1
        except sqlite3.IntegrityError:
            pass

    db.commit()
    return new_count


# ---------------------------------------------------------------------------
# AI Summarization helpers
# ---------------------------------------------------------------------------

def _summarize_text(title, content):
    """Summarize episode content using Claude."""
    if not ANTHROPIC_API_KEY:
        return _fallback_summary(content)

    try:
        client = anthropic.Anthropic(api_key=ANTHROPIC_API_KEY)
        message = client.messages.create(
            model="claude-sonnet-4-20250514",
            max_tokens=1024,
            messages=[{
                "role": "user",
                "content": f"""Summarize this podcast episode in 2-3 concise paragraphs suitable for a quick audio briefing. Focus on key insights, topics discussed, and takeaways.

Title: {title}

Content:
{content[:8000]}"""
            }],
        )
        return message.content[0].text
    except Exception as e:
        return _fallback_summary(content)


def _create_digest(combined_summaries, episode_count):
    """Create a daily digest from individual episode summaries."""
    if not ANTHROPIC_API_KEY:
        return f"Today's digest covers {episode_count} episodes:\n\n{combined_summaries}"

    try:
        client = anthropic.Anthropic(api_key=ANTHROPIC_API_KEY)
        message = client.messages.create(
            model="claude-sonnet-4-20250514",
            max_tokens=2048,
            messages=[{
                "role": "user",
                "content": f"""Create a daily podcast digest briefing from these episode summaries. This will be read aloud as an audio briefing for someone's commute, so make it conversational and engaging. Start with a brief overview, then cover highlights from each podcast. End with a wrap-up.

Episode summaries:
{combined_summaries[:12000]}"""
            }],
        )
        return message.content[0].text
    except Exception:
        return f"Today's digest covers {episode_count} episodes:\n\n{combined_summaries}"


def _fallback_summary(content):
    """Simple extractive summary when no API key is available."""
    sentences = content.replace("\n", " ").split(". ")
    if len(sentences) <= 3:
        return content[:500]
    return ". ".join(sentences[:5]) + "."


# ---------------------------------------------------------------------------
# Serve frontend
# ---------------------------------------------------------------------------

@app.route("/")
def index():
    return send_from_directory("static", "index.html")


@app.route("/<path:path>")
def serve_static(path):
    return send_from_directory("static", path)


# ---------------------------------------------------------------------------
# Background scheduler for daily digest
# ---------------------------------------------------------------------------

def daily_digest_job():
    """Runs daily to fetch new episodes and create summaries."""
    with app.app_context():
        db_path = app.config["DATABASE"]
        conn = sqlite3.connect(db_path)
        conn.row_factory = sqlite3.Row

        # Fetch new episodes for all subscriptions
        podcasts = conn.execute("SELECT * FROM podcasts").fetchall()
        for podcast in podcasts:
            try:
                _fetch_episodes_for_podcast_standalone(conn, dict(podcast))
            except Exception:
                pass

        conn.close()


def _fetch_episodes_for_podcast_standalone(conn, podcast):
    """Standalone version that takes a connection directly."""
    try:
        entries = _parse_rss_feed(podcast["feed_url"])
    except Exception:
        return

    for entry in entries[:10]:
        guid = entry["guid"] or entry["title"]
        try:
            conn.execute(
                """INSERT OR IGNORE INTO episodes
                   (podcast_id, guid, title, description, published_at, audio_url, duration, transcript)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                (podcast["id"], guid, entry["title"], entry["description"][:5000],
                 entry["published"], entry["audio_url"], entry["duration"], entry["transcript"]),
            )
        except sqlite3.IntegrityError:
            pass

    conn.commit()


# ---------------------------------------------------------------------------
# Startup
# ---------------------------------------------------------------------------

# Always initialize DB and scheduler (works with gunicorn and direct run)
init_db()

scheduler = BackgroundScheduler()
scheduler.add_job(daily_digest_job, "cron", hour=6, minute=0)  # Run daily at 6 AM
scheduler.start()

if __name__ == "__main__":
    app.run(debug=True, port=5000)
