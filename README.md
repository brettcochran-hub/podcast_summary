# PodBrief - Your Daily Podcast Summary

A web app that lets you discover and subscribe to podcasts, automatically summarizes episodes using AI, and lets you listen to a daily digest via text-to-speech — perfect for your commute.

## Features

- **Podcast Discovery** — Search the iTunes/Apple Podcasts catalog
- **Subscribe & Track** — Follow your favorite shows
- **AI Summaries** — Summarize episodes using Claude (Anthropic API)
- **Daily Digest** — Generate a combined briefing from all your subscribed shows
- **Listen Anywhere** — Built-in text-to-speech with voice and speed controls
- **Auto-Refresh** — Background scheduler fetches new episodes daily at 6 AM

## Quick Start

```bash
# Install dependencies
pip install -r requirements.txt

# Set your Anthropic API key (optional - app works without it using basic summaries)
export ANTHROPIC_API_KEY=your-key-here

# Run the app
python app.py
```

Then open http://localhost:5000

## How It Works

1. **Discover** — Search for podcasts and subscribe
2. **Episodes** — The app fetches episodes from RSS feeds automatically
3. **Summarize** — Click "Summarize" on any episode to generate an AI summary
4. **Daily Digest** — Go to the Digest tab and generate a combined briefing
5. **Listen** — Hit "Listen to Digest" and it reads the summary aloud via your browser's speech synthesis

## Tech Stack

- **Backend**: Python / Flask / SQLite
- **Frontend**: Vanilla HTML/CSS/JS (no build step)
- **AI**: Anthropic Claude API for summarization
- **Podcast Data**: iTunes Search API + RSS feeds (feedparser)
- **TTS**: Web Speech API (browser-native)
- **Scheduling**: APScheduler for daily background jobs

## Configuration

| Env Variable | Default | Description |
|---|---|---|
| `ANTHROPIC_API_KEY` | (none) | Anthropic API key for AI summaries |
| `SECRET_KEY` | `dev-secret-key` | Flask secret key |
| `DATABASE` | `podcasts.db` | SQLite database path |
