# Trend Content Studio 🚀

[![Python 3.9+](https://img.shields.io/badge/python-3.9+-blue.svg)](https://www.python.org/downloads/)
[![Streamlit](https://img.shields.io/badge/Streamlit-FF4B4B?logo=streamlit&logoColor=white)](https://streamlit.io/)
[![Groq](https://img.shields.io/badge/Groq-LLM-orange)](https://groq.com/)
[![Twitter API](https://img.shields.io/badge/Twitter_API-v2-blue)](https://developer.twitter.com/)
[![SQLite](https://img.shields.io/badge/SQLite-003B57?logo=sqlite&logoColor=white)](https://sqlite.org/)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)

**An end-to-end autonomous content pipeline that scrapes live Twitter trends, assesses brand safety using LLM reasoning, generates 8 distinct post formats per trend, and schedules them for automatic publishing to X (Twitter).**

---

## 📋 Table of Contents

- [Overview](#overview)
- [Features](#features)
- [Architecture](#architecture)
- [Tech Stack](#tech-stack)
- [Installation](#installation)
- [Configuration](#configuration)
- [Usage](#usage)
  - [Dashboard](#dashboard)
  - [Scheduler Daemon](#scheduler-daemon)
- [Database Schema](#database-schema)
- [Project Structure](#project-structure)
- [Safety & Reliability](#safety--reliability)
- [Troubleshooting](#troubleshooting)
- [Future Improvements](#future-improvements)
- [License](#license)
- [Author](#author)

---

## Overview

Social media teams spend hours researching trends, filtering sensitive topics, and writing brand-aligned copy. **Trend Content Studio** fully automates this workflow:

1. **Scrapes live trends** directly from Twitter's "Trending" page using Playwright (bypasses API rate limits)
2. **Fetches sample tweets** per trend for real-world context
3. **LLM-based safety filter** uses chain-of-thought reasoning to flag sensitive topics
4. **Brand-aware content generation** creates 8 unique posts per safe trend
5. **Scheduling & publishing queue** stores posts; background daemon publishes to X automatically

---

## ✨ Features

### 🔥 Trend Intelligence
- **Live scraping** from X.com trending page (no API keys required for reading)
- **Sample tweet collection** per trend for accurate context
- **Post count parsing** (e.g., "125K posts" → 125,000)

### 🛡️ Brand Safety
- **Chain-of-thought sensitivity assessment** using Groq LLM
- **Risk levels:** none, low, medium, high
- **Risk flags** for specific issues (violence, politics, tragedy, etc.)
- **Fail-closed default** — if assessment fails, trend is marked unsafe

### ✍️ Content Generation (8 Formats)
| Format | Description |
|:-------|:------------|
| Quote | Bold standalone statement in brand voice |
| Pun | Clever wordplay linking trend to brand |
| Story | First-person micro-narrative (2-3 sentences) |
| Narration | Third-person scene-setting with brand tie-in |
| Question | Rhetorical question implying brand as answer |
| Hot Take | Bold/contrarian stance + brand angle |
| Stat/Fact | Surprising number tied to brand's expertise |
| Call to Action | Direct ask with optional CTA link |

### 📅 Scheduling & Publishing
- **Visual schedule queue** with filtering by status/topic
- **Edit posts** (text, hashtags, image upload, datetime)
- **Quick schedule** — one-click queueing without editing
- **Background daemon** polls every minute, publishes to X via Twitter API v2
- **Media upload support** (images via Tweepy v1.1)
- **Idempotent design** — no double-posting, even after crashes

### 🎨 Dashboard (Streamlit)
- **Brand profile gate** — persistent company configuration
- **Trend review** — expandable safety reasoning, sample tweets
- **Post editor** — live character counter (280 limit), image preview
- **Schedule queue manager** — edit, cancel, delete, retry failed posts

---

## 🏗️ Architecture
┌─────────────────┐
│ Twitter Trending│
│ Page │
└────────┬────────┘
│ Playwright
▼
┌─────────────────┐
│ TrendingScraper │
│ + sample tweets │
└────────┬────────┘
│
▼
┌─────────────────┐
│ Sensitivity │ ← Groq LLM (chain-of-thought)
│ Assessor │
└────────┬────────┘
│ (if safe)
▼
┌─────────────────┐
│ Content │ ← Groq LLM + Brand Profile
│ Suggester │ (8 formats)
└────────┬────────┘
│
▼
┌─────────────────┐
│ SQLite Database │
│ trends.db │
└────────┬────────┘
│
┌────┴────┐
▼ ▼
┌───────┐ ┌──────────────┐
│Stream-│ │ post_scheduler│
│lit │ │ .py (daemon) │
│Dashboard│ └──────┬───────┘
└───────┘ │
│ Twitter API v2
▼
┌─────────┐
│ X.com │
│ (Twitter)│
└─────────┘

text

---

## 🛠️ Tech Stack

| Category | Technology |
|:---------|:-----------|
| **Languages** | Python 3.9+ |
| **Web Scraping** | Playwright (async) |
| **LLM Integration** | Groq API (openai/gpt-oss-120b) |
| **Dashboard** | Streamlit |
| **Database** | SQLite |
| **Twitter API** | Tweepy (v1.1 for media, v2 for tweets) |
| **Async Runtime** | asyncio |
| **Environment** | python-dotenv |

---

## 📦 Installation

### 1. Clone the Repository
```bash
git clone https://github.com/yourusername/trend-content-studio.git
cd trend-content-studio
2. Create Virtual Environment
bash
python -m venv venv
source venv/bin/activate      # Linux/macOS
venv\Scripts\activate         # Windows
3. Install Dependencies
bash
pip install -r requirements.txt
requirements.txt:

text
streamlit>=1.28.0
playwright>=1.40.0
groq>=0.4.0
tweepy>=4.14.0
python-dotenv>=1.0.0
4. Install Playwright Browsers
bash
playwright install chromium
5. Set Up Twitter Authentication for Scraper
The scraper needs a logged-in session to access trending pages:

python
# generate_auth.py
from playwright.async_api import async_playwright
import asyncio

async def save_auth():
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=False)
        context = await browser.new_context()
        page = await context.new_page()
        await page.goto("https://twitter.com/login")
        input("Log in manually, then press Enter...")
        await context.storage_state(path="auth.json")
        await browser.close()

asyncio.run(save_auth())
⚙️ Configuration
Create a .env file in the project root:

env
# Groq API (required for content generation)
GROQ_API_KEY=your_groq_api_key_here
GROQ_RATE_DELAY=2.0

# Twitter API (required for publishing)
TWITTER_API_KEY=your_api_key
TWITTER_API_SECRET=your_api_secret
TWITTER_ACCESS_TOKEN=your_access_token
TWITTER_ACCESS_SECRET=your_access_secret
TWITTER_BEARER_TOKEN=your_bearer_token

# Scheduler settings
SCHEDULER_POLL_SECONDS=60
DRY_RUN=false
Getting Twitter API Credentials
Go to developer.twitter.com

Create a Project and App

Generate OAuth 2.0 Bearer Token + OAuth 1.0a credentials

Set permissions to Read and Write

Getting Groq API Key
Sign up at console.groq.com

Generate an API key

Free tier includes 30 requests/minute

🚀 Usage
Start the Dashboard
bash
streamlit run trends_dash.py
Access at http://localhost:8501

First run: Fill out the brand profile form (company name, what you do, target audience). This persists in SQLite.

Run the Scheduler Daemon
Development mode (foreground):

bash
python post_scheduler.py
Production (Linux/macOS background):

bash
nohup python post_scheduler.py >> logs/scheduler.log 2>&1 &
Production (Windows Task Scheduler):

Create task → trigger at startup → action: python C:\path\to\post_scheduler.py

Dry run (test without posting):

bash
DRY_RUN=true python post_scheduler.py
Complete Workflow
Open dashboard → brand profile already saved

Click "🚀 Run Trend Analysis" in sidebar

Wait 1-3 minutes while system:

Scrapes 15 trends + sample tweets

Runs LLM safety assessment

Generates 8 posts per safe trend

Review trends in main panel

For any suggestion:

Click ✏️ Edit & Schedule → full editor (text, image, datetime)

Click ⚡ Quick Schedule → one-click queueing

Go to "📅 Schedule Queue" tab → verify posts are pending

Scheduler daemon auto-publishes at scheduled times

Monitor posted/failed status in queue tab

🗄️ Database Schema
File: trends.db (auto-created)

Table	Purpose
brand_profile	Single-row company profile
trends	Topic, description, tweet count, sensitivity flags
sample_tweets	Raw tweets per trend (for LLM context)
suggestions	Generated posts (format, text, hook)
hashtags	Normalised hashtags per suggestion
scheduled_posts	Queue: status, scheduled_at, tweet_id, error_msg
Scheduled post statuses:

pending → waiting for scheduled time

processing → being published (prevents double-posting)

posted → successfully published to X

failed → error occurred (retry available)

cancelled → manually cancelled by user

📁 Project Structure
text
trend-content-studio/
├── trends_dash.py          # Streamlit dashboard (main UI)
├── post_scheduler.py       # Background publishing daemon
├── trends.py               # Core pipeline: scraper, assessor, suggester
├── trends_db.py            # SQLite database operations
├── scrape.py               # TwitterScraper (sample tweets per trend)
├── auth.json               # Playwright auth state (generate once)
├── .env                    # API keys + configuration
├── requirements.txt        # Python dependencies
├── uploads/                # Images attached to scheduled posts
├── logs/                   # scheduler.log output
└── trends.db               # SQLite database (auto-created)
🛡️ Safety & Reliability
Fail-Closed Design
If LLM sensitivity assessment fails (JSON parse, API timeout), trend is marked unsafe (risk=high)

Never publishes without explicit safety approval

Idempotent Publishing
Posts move from pending → processing before API call

If daemon restarts mid-loop, processing posts are retried (not lost)

Already posted rows are never republished

Rate Limiting
GROQ_RATE_DELAY (default 2s) prevents API throttling

Tweepy wait_on_rate_limit=True for Twitter API

Character Safety
Dashboard shows live counter (280 max)

Scheduler truncates as final safety net: text[:280]

Error Recovery
Failed posts keep error_msg for debugging

Dashboard offers Retry button for failed posts

All errors logged to logs/scheduler.log

🔧 Troubleshooting
Issue	Solution
Scraper finds no trends	Regenerate auth.json (Twitter may have expired session)
"Missing Twitter env vars"	Check .env file has all 5 Twitter credentials
LLM JSON parse errors	Increase GROQ_RATE_DELAY or switch to more stable model
Image upload fails	Verify Tweepy v1.1 credentials; images >5MB may fail
Posts not publishing	Check daemon is running: ps aux | grep post_scheduler
"No module named 'groq'"	Run pip install groq (not groq-cloud)
Verify Scheduler is Working
bash
tail -f logs/scheduler.log
# Should show: "No posts due" or "X post(s) due for publishing"
🚧 Future Improvements
Multi-platform support (LinkedIn, Instagram, Facebook)

Video/GIF uploads via Twitter API v2 media endpoint

Analytics dashboard — impressions, likes, retweets

Auto-retry failed posts with exponential backoff

MCP (Model Context Protocol) integration for live brand memory

Slack/Telegram alerts for published/failed posts

Post template library — save and reuse successful formats

A/B testing — schedule two variants, compare performance

👤 Author
Muhammad Suleiman Folorunsho
AI Engineer | LLM Systems | End-to-End AI Infrastructure

📧 muhammadsuleimanfolorunsho@gmail.com

💻 GitHub: Heedgeit

🔗 LinkedIn: Muhammad Suleiman Folorunsho