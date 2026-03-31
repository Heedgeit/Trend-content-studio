import os
import json
import time
import logging
import asyncio
import re
from dataclasses import dataclass, field, asdict
from pathlib import Path
from groq import Groq
from scrape import TwitterScraper
from trends_db import save_trend, get_recent_trends
from playwright.async_api import async_playwright, TimeoutError as PlaywrightTimeout

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

SENSITIVE_CATEGORIES = [
    "death", "violence", "disaster", "illness", "disease", "tragedy",
    "political conflict", "religion", "race", "gender", "grief", "suicide",
    "terrorism", "war", "abuse", "poverty", "famine", "mental health crisis",
]

# Every generated post uses one of these formats — drives creative variety
POST_FORMATS = [
    "quote",            # A punchy, standalone quote in the brand's voice — boldable, shareable
    "pun",              # Clever wordplay that links the trend to what the brand does
    "story",            # First-person micro-narrative (2-3 sentences, personal and relatable)
    "narration",        # Third-person scene-setting — paint a picture, then tie to brand
    "question",         # Open-ended question that makes the audience stop and think
    "hot take",         # Bold or slightly contrarian stance that invites debate
    "stat / fact",      # Surprising number or fact that connects to brand expertise
    "call to action",   # Energetic, direct ask — visit, try, join, share, tag someone
]

# Twitter trending page selectors — try in order, most specific first
TREND_CELL_SELECTORS = [
    "div[data-testid='trend']",
    "div[data-testid='trendItem']",
    "div[data-testid='cellInnerDiv']",
    "section[aria-labelledby] div[role='link']",
]

TRENDING_URLS = [
    "https://twitter.com/explore/tabs/trending",
    "https://x.com/explore/tabs/trending",
]


# ---------------------------------------------------------------------------
# BrandProfile — structured company context used throughout content generation
# ---------------------------------------------------------------------------

@dataclass
class BrandProfile:
    """
    Everything the content suggester needs to know about a brand.
    Collected once via the dashboard UI and passed through the full pipeline.
    """
    company_name: str = ""
    industry: str = ""           # e.g. "clean energy", "fintech", "e-commerce"
    what_they_do: str = ""       # One-paragraph description of the product/service
    target_audience: str = ""    # Who they serve — demographics, location, pain points
    brand_voice: str = ""        # e.g. "friendly and direct", "bold and technical"
    unique_value: str = ""       # What makes them different from competitors
    location: str = ""           # City/country of operation — colours local references
    cta_url: str = ""            # Optional link to weave into CTAs
    extra_notes: str = ""        # Anything else — ongoing campaigns, things to avoid

    def is_complete(self) -> bool:
        """True if the minimum required fields are filled in."""
        return bool(self.company_name and self.what_they_do and self.target_audience)

    def to_prompt_block(self) -> str:
        """Format the profile into a clear, readable block for an LLM prompt."""
        lines = [
            f"Company name: {self.company_name}",
            f"Industry: {self.industry}" if self.industry else "",
            f"What they do: {self.what_they_do}",
            f"Target audience: {self.target_audience}",
            f"Brand voice: {self.brand_voice}" if self.brand_voice else "",
            f"Unique value proposition: {self.unique_value}" if self.unique_value else "",
            f"Location / market: {self.location}" if self.location else "",
            f"CTA link: {self.cta_url}" if self.cta_url else "",
            f"Additional notes: {self.extra_notes}" if self.extra_notes else "",
        ]
        return "\n".join(l for l in lines if l)

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict) -> "BrandProfile":
        valid_keys = cls.__dataclass_fields__.keys()
        return cls(**{k: v for k, v in d.items() if k in valid_keys})


# ---------------------------------------------------------------------------
# TrendingScraper — reads trends directly from Twitter's Trending page
# ---------------------------------------------------------------------------

class TrendingScraper:
    """
    Scrapes pre-labelled trends from Twitter's /explore/tabs/trending page.
    Each trend comes with its name, category label, and post count — no LLM
    clustering needed. Then fetches a small sample of tweets per trend to
    give the SensitivityAssessor real context.
    """

    def __init__(self, auth_file: str = "auth.json", max_trends: int = 15, sample_tweets_per_trend: int = 10):
        self.auth_file = str(Path(__file__).parent / auth_file)
        self.max_trends = max_trends
        self.sample_tweets_per_trend = sample_tweets_per_trend

    async def _is_logged_in(self, page) -> bool:
        if any(kw in page.url for kw in ("login", "signin", "i/flow")):
            return False
        if await page.locator("input[autocomplete='username']").count() > 0:
            return False
        return True

    async def _load_trending_page(self, page) -> bool:
        for url in TRENDING_URLS:
            for attempt in range(1, 4):
                try:
                    logger.info(f"🌐 Attempt {attempt}/3 → {url}")
                    await page.goto(url, wait_until="domcontentloaded", timeout=60000)
                    await asyncio.sleep(3)

                    if not await self._is_logged_in(page):
                        logger.error("❌ Login wall detected — please regenerate auth.json")
                        return False

                    for selector in TREND_CELL_SELECTORS:
                        try:
                            await page.wait_for_selector(selector, timeout=12000)
                            logger.info(f"✅ Trend selector matched: {selector}")
                            return True
                        except PlaywrightTimeout:
                            continue

                    logger.warning(f"⚠️ No trend selectors matched on attempt {attempt}")

                except Exception as e:
                    logger.warning(f"⚠️ Navigation error on attempt {attempt}: {e}")
                    await asyncio.sleep(3)

        return False

    def _parse_post_count(self, raw: str) -> int:
        if not raw:
            return 0
        raw = raw.lower().replace(",", "").strip()
        match = re.search(r"([\d.]+)\s*([km]?)", raw)
        if not match:
            return 0
        num = float(match.group(1))
        suffix = match.group(2)
        if suffix == "k":
            return int(num * 1_000)
        if suffix == "m":
            return int(num * 1_000_000)
        return int(num)

    async def _extract_trends_from_page(self, page) -> list[dict]:
        trends = []

        for selector in TREND_CELL_SELECTORS:
            cells = page.locator(selector)
            count = await cells.count()

            if count == 0:
                continue

            logger.info(f"🔎 Found {count} cells with selector: {selector}")

            for i in range(min(count, self.max_trends * 2)):
                cell = cells.nth(i)
                try:
                    cell_text = await cell.inner_text()
                    lines = [l.strip() for l in cell_text.strip().splitlines() if l.strip()]

                    if not lines:
                        continue

                    topic = None
                    category = ""
                    post_count_label = ""

                    for line in lines:
                        low = line.lower()
                        if "trending" in low or "·" in low:
                            category = line
                        elif re.search(r"\d[\d,.]*(k|m)?\s*(posts?|tweets?)", low):
                            post_count_label = line
                        elif not topic and len(line) > 1:
                            topic = line

                    if not topic or len(topic) < 2:
                        continue

                    skip_phrases = ["show more", "terms of service", "privacy policy",
                                    "cookie", "accessibility", "ads info"]
                    if any(p in topic.lower() for p in skip_phrases):
                        continue

                    trends.append({
                        "topic": topic,
                        "category": category,
                        "post_count_label": post_count_label,
                        "tweet_count": self._parse_post_count(post_count_label),
                        "description": f"{category} — {post_count_label}".strip(" —"),
                    })

                    if len(trends) >= self.max_trends:
                        break

                except Exception as e:
                    logger.warning(f"⚠️ Skipped cell {i}: {e}")
                    continue

            if trends:
                break

        seen = set()
        unique = []
        for t in trends:
            key = t["topic"].lower().strip("#")
            if key not in seen:
                seen.add(key)
                unique.append(t)

        return unique

    async def scrape_trending(self) -> list[dict]:
        if not Path(self.auth_file).exists():
            logger.error(f"❌ auth.json not found at: {self.auth_file}")
            return []

        raw_trends = []

        async with async_playwright() as p:
            browser = await p.chromium.launch(
                headless=True,
                args=["--disable-blink-features=AutomationControlled"]
            )
            context = await browser.new_context(storage_state=self.auth_file)
            page = await context.new_page()

            try:
                loaded = await self._load_trending_page(page)
                if not loaded:
                    logger.error("❌ Could not load trending page.")
                    return []
                raw_trends = await self._extract_trends_from_page(page)
                logger.info(f"📊 Scraped {len(raw_trends)} trends from trending page")
            finally:
                await browser.close()

        if not raw_trends:
            return []

        enriched = []
        for i, trend in enumerate(raw_trends):
            topic = trend["topic"]
            logger.info(f"🔍 [{i+1}/{len(raw_trends)}] Fetching sample tweets for: '{topic}'")
            try:
                scraper = TwitterScraper(topic, max_tweets=self.sample_tweets_per_trend)
                tweets = await scraper.scrape()
                trend["sample_tweets"] = [t["tweet"] for t in tweets if t.get("tweet")][:10]
            except Exception as e:
                logger.warning(f"⚠️ Could not fetch sample tweets for '{topic}': {e}")
                trend["sample_tweets"] = []

            enriched.append(trend)
            await asyncio.sleep(2)

        return enriched


# ---------------------------------------------------------------------------
# SensitivityAssessor — uses chain-of-thought reasoning to judge safety
# ---------------------------------------------------------------------------

class SensitivityAssessor:

    def __init__(self, api_key: str):
        self.client = Groq(api_key=api_key)

    def assess(self, topic: str, description: str, sample_tweets: list[str], retries: int = 3) -> dict:
        samples_text = "\n".join(f'- "{t}"' for t in sample_tweets[:5])
        categories_list = ", ".join(SENSITIVE_CATEGORIES)

        prompt = f"""You are a brand safety advisor for a social media team.

Your job is to determine whether a trending topic is safe for a brand to create content around.

Think step by step through these questions:
1. Is this topic related to any of these sensitive categories: {categories_list}?
2. Could a brand posting about this trend come across as exploitative, tone-deaf, or opportunistic?
3. Even if the general topic is safe, does the specific context in these tweets make it sensitive?
4. Is there a risk of public backlash if a brand engages with this trend?

After reasoning step by step, return ONLY valid JSON:

{{
  "reasoning": "your step-by-step thinking here",
  "safe": true or false,
  "reason": "one sentence summary of why it is or isn't safe",
  "risk_level": "none" or "low" or "medium" or "high",
  "risk_flags": ["flag1", "flag2"]
}}

Rules:
- If risk_level is "medium" or "high" → safe must be false
- If risk_level is "low" → safe can be true only if brand engagement is clearly harmless
- Empty risk_flags is fine when risk_level is "none"

Trend topic: {topic}
Description: {description}

Sample tweets about this trend:
{samples_text}
"""
        last_error = None
        for attempt in range(retries):
            try:
                response = self.client.chat.completions.create(
                    model="openai/gpt-oss-120b",
                    messages=[{"role": "user", "content": prompt}],
                    temperature=0.1
                )
                text = response.choices[0].message.content.strip()
                text = text.lstrip("```json").lstrip("```").rstrip("```").strip()
                data = json.loads(text)
                break
            except json.JSONDecodeError as e:
                last_error = e
                logger.warning(f"⚠️ JSON parse error on attempt {attempt+1}: {e}")
                time.sleep(1)
            except Exception as e:
                last_error = e
                logger.warning(f"⚠️ API error on attempt {attempt+1}: {e}")
                time.sleep(2 ** attempt)
        else:
            logger.error(f"❌ Sensitivity check failed after {retries} attempts: {last_error}")
            return {
                "safe": False,
                "reason": "Assessment failed — defaulting to unsafe.",
                "risk_level": "high",
                "risk_flags": ["assessment_error"]
            }

        return {
            "safe": bool(data.get("safe", False)),
            "reason": data.get("reason", "").strip(),
            "risk_level": data.get("risk_level", "high"),
            "risk_flags": data.get("risk_flags", []),
            "reasoning": data.get("reasoning", "")
        }


# ---------------------------------------------------------------------------
# ContentSuggester — brand-aware, multi-format post generator
# ---------------------------------------------------------------------------

class ContentSuggester:

    def __init__(self, api_key: str, brand_profile: BrandProfile):
        self.client = Groq(api_key=api_key)
        self.profile = brand_profile

    def generate(self, topic: str, description: str, sample_tweets: list[str], retries: int = 3) -> list[dict]:
        """
        Generate one post per format, each deeply tailored to the brand profile.

        Every post must:
        - Connect the trend to what the brand does or offers — naturally, not forced
        - Use its assigned format authentically (quote ≠ story ≠ pun ≠ hot take)
        - Read like a human wrote it with intimate knowledge of the brand

        Returns list of dicts with keys: format, post, hook, hashtags
        """
        samples_text = "\n".join(f'- "{t}"' for t in sample_tweets[:6])
        formats_block = "\n".join(f"{i+1}. {f}" for i, f in enumerate(POST_FORMATS))
        brand_block = self.profile.to_prompt_block()
        cta_note = (
            f"\nWhere it fits naturally, include this link: {self.profile.cta_url}"
            if self.profile.cta_url else ""
        )

        prompt = f"""You are a senior social media copywriter. You have been briefed on a brand
and a trending Twitter topic. Write {len(POST_FORMATS)} posts — one per format — that promote
this brand by engaging with the trend.

═══════════════════════════════════════
BRAND BRIEF
═══════════════════════════════════════
{brand_block}{cta_note}

═══════════════════════════════════════
TRENDING TOPIC
═══════════════════════════════════════
Topic: {topic}
Context: {description}

What people are actually saying:
{samples_text}

═══════════════════════════════════════
FORMATS — write exactly one post per format
═══════════════════════════════════════
{formats_block}

Format definitions:
- quote: A bold standalone statement in the brand's own voice. Quotable. No filler words.
- pun: Genuine wordplay connecting the trend to what the brand does. Clever, not corny.
- story: 2-3 sentence first-person micro-story. Something the audience has lived too. Ends with brand relevance.
- narration: Third-person scene-setting. Open with atmosphere or a moment, close with the brand.
- question: One rhetorical question that makes the reader pause. No answer given. The brand is implicit.
- hot take: A confident, slightly contrarian opinion related to the trend + brand angle. Takes a real position.
- stat / fact: One surprising, specific number or fact tied to the trend and the brand's expertise area.
- call to action: Direct, energetic ask. Tells the audience exactly what to do and why right now.

═══════════════════════════════════════
RULES
═══════════════════════════════════════
1. Every post must weave in the brand naturally — the product, service, or values should be present without being a hard sell.
2. Never say "we are pleased to" or use corporate language. Write like a person.
3. Each post is 1-4 sentences. Ready to copy-paste onto Twitter/X.
4. Include 2-3 hashtags per post: at least one trend-specific, one brand-relevant.
5. The brand voice is: {self.profile.brand_voice or "authentic, direct, and community-focused"}.
6. Posts should feel written for {self.profile.target_audience} — use language and references they recognise.

Return ONLY valid JSON — no markdown, no explanation outside the JSON.

FORMAT:
[
  {{
    "format": "exact format name from the list above",
    "post": "the ready-to-post text",
    "hook": "one sentence: what makes this post land — the core insight or angle",
    "hashtags": ["#tag1", "#tag2", "#tag3"]
  }}
]
"""

        last_error = None
        for attempt in range(retries):
            try:
                response = self.client.chat.completions.create(
                    model="openai/gpt-oss-120b",
                    messages=[{"role": "user", "content": prompt}],
                    temperature=0.75
                )
                text = response.choices[0].message.content.strip()
                text = text.lstrip("```json").lstrip("```").rstrip("```").strip()
                suggestions = json.loads(text)

                validated = []
                for s in suggestions:
                    if s.get("post") and s.get("format"):
                        validated.append({
                            "format": s.get("format", "general").strip(),
                            "post": s.get("post", "").strip(),
                            "hook": s.get("hook", "").strip(),
                            "hashtags": s.get("hashtags", [])
                        })
                return validated

            except json.JSONDecodeError as e:
                last_error = e
                logger.warning(f"⚠️ JSON parse error on attempt {attempt+1}: {e}")
                time.sleep(1)
            except Exception as e:
                last_error = e
                logger.warning(f"⚠️ API error on attempt {attempt+1}: {e}")
                time.sleep(2 ** attempt)

        logger.error(f"❌ Content generation failed after {retries} attempts: {last_error}")
        return []


# ---------------------------------------------------------------------------
# TrendsPipeline — orchestrates the full flow
# ---------------------------------------------------------------------------

async def trends_pipeline(
    brand_profile: BrandProfile,
    max_trends: int = 15,
    sample_tweets_per_trend: int = 10,
    rate_delay: float = None
) -> list[dict]:
    """
    Full pipeline:
      1. Validate brand profile is complete
      2. Scrape Twitter's trending page for pre-labelled trends
      3. Fetch sample tweets per trend for context
      4. Assess each trend for sensitivity using a reasoning model
      5. Generate brand-specific, format-diverse posts for safe trends
      6. Persist everything to the database
    """
    if not brand_profile.is_complete():
        raise ValueError(
            "BrandProfile is incomplete. Minimum required: "
            "company_name, what_they_do, and target_audience."
        )

    if rate_delay is None:
        rate_delay = float(os.getenv("GROQ_RATE_DELAY", "2.0"))

    api_key = os.getenv("GROQ_API_KEY")
    logger.info(f"🚀 Starting trends pipeline for brand: '{brand_profile.company_name}'")

    scraper = TrendingScraper(
        max_trends=max_trends,
        sample_tweets_per_trend=sample_tweets_per_trend
    )
    trends = await scraper.scrape_trending()

    if not trends:
        logger.warning("⚠️ No trends scraped — pipeline aborted.")
        return []

    logger.info(f"✅ Got {len(trends)} trends from trending page")

    assessor = SensitivityAssessor(api_key)
    suggester = ContentSuggester(api_key, brand_profile)

    results = []
    total = len(trends)

    for i, trend in enumerate(trends):
        topic = trend["topic"]
        logger.info(f"\n🔍 [{i+1}/{total}] Assessing: '{topic}'")

        sensitivity = assessor.assess(
            topic=topic,
            description=trend.get("description", ""),
            sample_tweets=trend.get("sample_tweets", [])
        )

        trend["sensitivity"] = sensitivity
        trend["suggestions"] = []

        if sensitivity["safe"]:
            logger.info("✅ Safe — generating brand-tailored content")
            time.sleep(rate_delay)
            suggestions = suggester.generate(
                topic=topic,
                description=trend.get("description", ""),
                sample_tweets=trend.get("sample_tweets", [])
            )
            trend["suggestions"] = suggestions
            logger.info(f"💡 Generated {len(suggestions)} suggestions")
        else:
            logger.info(f"🚫 Skipped (risk: {sensitivity['risk_level']}) — {sensitivity['reason']}")

        save_trend(
            topic=topic,
            description=trend.get("description", ""),
            sample_tweets=trend.get("sample_tweets", []),
            tweet_count=trend.get("tweet_count", 0),
            is_sensitive=not sensitivity["safe"],
            risk_level=sensitivity["risk_level"],
            sensitivity_reason=sensitivity["reason"],
            risk_flags=sensitivity.get("risk_flags", []),
            suggestions=trend["suggestions"]
        )

        results.append(trend)
        time.sleep(rate_delay)

    safe_count = sum(1 for t in results if t["sensitivity"]["safe"])
    logger.info(f"\n✨ Done. {safe_count}/{total} trends safe for content.")
    return results


if __name__ == "__main__":
    profile = BrandProfile(
        company_name="SolarNow Nigeria",
        industry="clean energy",
        what_they_do="We provide affordable solar panels and battery systems for homes and small businesses in Nigeria, eliminating dependence on diesel generators.",
        target_audience="Nigerian households and SMEs struggling with unreliable NEPA power supply, primarily in Lagos, Abuja, and Port Harcourt.",
        brand_voice="Bold, empathetic, and community-focused. We speak like a neighbour, not a corporation.",
        unique_value="No upfront cost — pay-as-you-go solar. Installation in 48 hours.",
        location="Lagos, Nigeria",
        cta_url="https://solarnow.ng",
    )

    results = asyncio.run(trends_pipeline(brand_profile=profile))

    for r in results:
        status = "✅ SAFE" if r["sensitivity"]["safe"] else "🚫 SENSITIVE"
        print(f"\n{status} | {r['topic']} ({r.get('post_count_label', '')})")
        for s in r.get("suggestions", []):
            print(f"\n  [{s['format'].upper()}]  ← {s['hook']}")
            print(f"  {s['post']}")
            print(f"  {' '.join(s['hashtags'])}")
