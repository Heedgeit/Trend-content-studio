import asyncio
import sys
import os
import json
import logging
import streamlit as st
from datetime import datetime, timedelta
from pathlib import Path
from dotenv import load_dotenv

if sys.platform == "win32":
    asyncio.set_event_loop_policy(asyncio.WindowsProactorEventLoopPolicy())

ROOT_DIR = Path(__file__).resolve().parent.parent
ENV_PATH = ROOT_DIR / ".env"
load_dotenv(ENV_PATH)

from trends import trends_pipeline, BrandProfile, POST_FORMATS
from trends_db import (
    init_db, get_recent_trends, clear_trends,
    save_brand_profile, load_brand_profile, clear_brand_profile,
    schedule_post, get_scheduled_posts, update_scheduled_post,
    delete_scheduled_post, cancel_scheduled_post,
)

init_db()
logging.basicConfig(level=logging.INFO)

UPLOADS_DIR = Path(__file__).parent / "uploads"
UPLOADS_DIR.mkdir(exist_ok=True)


# ---------------------------------------------------------------------------
# Page config & CSS
# ---------------------------------------------------------------------------

st.set_page_config(page_title="Trend Content Studio", layout="wide", page_icon="💡")

st.markdown("""
<style>
  @import url('https://fonts.googleapis.com/css2?family=Syne:wght@400;600;700;800&family=DM+Mono:wght@400;500&family=DM+Sans:wght@300;400;500&display=swap');

  html, body, [class*="css"] { font-family: 'DM Sans', sans-serif; }
  h1, h2, h3 { font-family: 'Syne', sans-serif !important; font-weight: 800 !important; letter-spacing: -0.02em; }

  .profile-gate {
    background: linear-gradient(135deg, #0a0f1e, #0d1b2a);
    border: 1px solid #1e3a5f;
    border-radius: 16px;
    padding: 2.5rem;
    max-width: 760px;
    margin: 1.5rem auto;
  }
  .profile-gate h2 { color: #e2e8f0; margin-bottom: 0.25rem; }
  .profile-gate p  { color: #64748b; font-size: 0.9rem; margin-bottom: 1.5rem; }

  .field-label {
    font-family: 'Syne', sans-serif;
    font-size: 0.75rem;
    font-weight: 700;
    letter-spacing: 0.08em;
    text-transform: uppercase;
    color: #60a5fa;
    margin-bottom: 4px;
  }
  .field-required { color: #f87171; }
  .field-optional  { color: #475569; font-weight: 400; font-size: 0.68rem; text-transform: none; letter-spacing: 0; }

  .trend-safe {
    background: linear-gradient(135deg, #0f2027, #0d2a1e);
    border: 1px solid #1e5a3a;
    border-radius: 12px;
    padding: 1.25rem 1.5rem;
    margin-bottom: 0.75rem;
  }
  .trend-sensitive {
    background: linear-gradient(135deg, #1a0a0a, #2a1010);
    border: 1px solid #7a1e1e;
    border-radius: 12px;
    padding: 1.25rem 1.5rem;
    margin-bottom: 0.75rem;
    opacity: 0.82;
  }

  .fmt-quote        { background:#1e3a5f; color:#93c5fd; }
  .fmt-pun          { background:#2d1f5e; color:#c4b5fd; }
  .fmt-story        { background:#1a3a2e; color:#6ee7b7; }
  .fmt-narration    { background:#1e2a3a; color:#7dd3fc; }
  .fmt-question     { background:#2a1e0a; color:#fcd34d; }
  .fmt-hot-take     { background:#3a1a0a; color:#fb923c; }
  .fmt-stat-fact    { background:#1a2a1a; color:#86efac; }
  .fmt-cta          { background:#2a1a2a; color:#f9a8d4; }

  .format-badge {
    display: inline-block;
    font-family: 'Syne', sans-serif;
    font-size: 0.68rem;
    font-weight: 700;
    letter-spacing: 0.08em;
    text-transform: uppercase;
    padding: 3px 10px;
    border-radius: 20px;
    margin-bottom: 0.5rem;
  }

  .post-card {
    background: #070d16;
    border: 1px solid #1e293b;
    border-radius: 10px;
    padding: 1rem 1.2rem;
    margin: 0.5rem 0 0.25rem 0;
    transition: border-color 0.15s;
  }
  .post-card:hover { border-color: #3b82f6; }
  .post-text { color: #e2e8f0; font-size: 0.95rem; line-height: 1.65; margin-bottom: 0.5rem; }
  .post-hook { color: #475569; font-size: 0.78rem; font-style: italic; margin-bottom: 0.4rem; }
  .hashtag   { color: #60a5fa; font-size: 0.82rem; margin-right: 4px; }

  .safe-badge      { background:#14532d; color:#86efac; font-size:0.7rem; font-weight:700; letter-spacing:.06em; text-transform:uppercase; padding:3px 10px; border-radius:20px; }
  .sensitive-badge { background:#7f1d1d; color:#fca5a5; font-size:0.7rem; font-weight:700; letter-spacing:.06em; text-transform:uppercase; padding:3px 10px; border-radius:20px; }
  .risk-none   { background:#14532d; color:#86efac; font-size:0.68rem; font-weight:700; padding:2px 8px; border-radius:20px; text-transform:uppercase; }
  .risk-low    { background:#78350f; color:#fcd34d; font-size:0.68rem; font-weight:700; padding:2px 8px; border-radius:20px; text-transform:uppercase; }
  .risk-medium { background:#7c2d12; color:#fb923c; font-size:0.68rem; font-weight:700; padding:2px 8px; border-radius:20px; text-transform:uppercase; }
  .risk-high   { background:#7f1d1d; color:#f87171; font-size:0.68rem; font-weight:700; padding:2px 8px; border-radius:20px; text-transform:uppercase; }

  .tweet-quote { border-left:3px solid #1e293b; padding-left:.75rem; color:#475569; font-size:.82rem; margin:.2rem 0; font-style:italic; }
  .divider     { border:none; border-top:1px solid #0f172a; margin:1.5rem 0; }

  .status-pending    { background:#1e3a5f; color:#93c5fd; font-size:.7rem; font-weight:700; padding:2px 9px; border-radius:20px; text-transform:uppercase; }
  .status-processing { background:#292524; color:#fb923c; font-size:.7rem; font-weight:700; padding:2px 9px; border-radius:20px; text-transform:uppercase; }
  .status-posted     { background:#14532d; color:#86efac; font-size:.7rem; font-weight:700; padding:2px 9px; border-radius:20px; text-transform:uppercase; }
  .status-failed     { background:#7f1d1d; color:#fca5a5; font-size:.7rem; font-weight:700; padding:2px 9px; border-radius:20px; text-transform:uppercase; }
  .status-cancelled  { background:#1e293b; color:#64748b; font-size:.7rem; font-weight:700; padding:2px 9px; border-radius:20px; text-transform:uppercase; }

  .editor-panel {
    background: #0b1120;
    border: 1px solid #2d4a7a;
    border-radius: 14px;
    padding: 1.5rem 1.75rem 1.25rem;
    margin-bottom: 1.25rem;
  }

  .quick-schedule {
    background: #0f172a;
    border: 1px solid #1e293b;
    border-radius: 12px;
    padding: 1rem;
    margin-top: 0.5rem;
  }

  #MainMenu { visibility:hidden; } footer { visibility:hidden; }
</style>
""", unsafe_allow_html=True)


# ---------------------------------------------------------------------------
# Session state — initialise everything up front
# ---------------------------------------------------------------------------

if "brand_profile" not in st.session_state:
    _saved = load_brand_profile()
    if _saved:
        st.session_state.brand_profile = BrandProfile(
            company_name=_saved["company_name"],
            industry=_saved["industry"] or "",
            what_they_do=_saved["what_they_do"] or "",
            target_audience=_saved["target_audience"] or "",
            brand_voice=_saved["brand_voice"] or "",
            unique_value=_saved["unique_value"] or "",
            location=_saved["location"] or "",
            cta_url=_saved["cta_url"] or "",
            extra_notes=_saved["extra_notes"] or "",
        )
    else:
        st.session_state.brand_profile = None

if "trends_data"       not in st.session_state: st.session_state.trends_data       = []
if "show_profile_form" not in st.session_state: st.session_state.show_profile_form  = False
if "editing_post"      not in st.session_state: st.session_state.editing_post        = None


# ---------------------------------------------------------------------------
# Lookup tables
# ---------------------------------------------------------------------------

FORMAT_CLASS = {
    "quote": "fmt-quote", "pun": "fmt-pun", "story": "fmt-story",
    "narration": "fmt-narration", "question": "fmt-question",
    "hot take": "fmt-hot-take", "stat / fact": "fmt-stat-fact",
    "call to action": "fmt-cta",
}

RISK_SPAN = {
    "none":   '<span class="risk-none">✓ no risk</span>',
    "low":    '<span class="risk-low">⚠ low</span>',
    "medium": '<span class="risk-medium">⚠ medium</span>',
    "high":   '<span class="risk-high">✕ high</span>',
}

STATUS_ICONS = {
    "pending": "🕐", "processing": "⚙️", "posted": "✅",
    "failed": "❌", "cancelled": "🚫",
}


def format_badge_html(fmt: str) -> str:
    cls = FORMAT_CLASS.get((fmt or "").lower().strip(), "fmt-quote")
    return f'<span class="format-badge {cls}">{fmt}</span>'


def save_uploaded_image(uploaded_file) -> str:
    dest = UPLOADS_DIR / uploaded_file.name
    dest.write_bytes(uploaded_file.read())
    return str(dest)


# ---------------------------------------------------------------------------
# Brand profile form
# ---------------------------------------------------------------------------

def render_profile_form():
    _existing = st.session_state.get("brand_profile")
    _ex = _existing.__dict__ if _existing else {}

    st.markdown("""
    <h1 style="font-size:2.2rem; margin-bottom:0.15rem;">💡 Trend Content Studio</h1>
    <p style="color:#475569; margin-top:0; margin-bottom:2rem;">
      Tell us about your brand — we'll use this to generate posts that actually fit what you do.
    </p>
    """, unsafe_allow_html=True)

    st.markdown('<div class="profile-gate">', unsafe_allow_html=True)
    st.markdown("""
    <h2>🏢 Your Brand Profile</h2>
    <p>Fields marked <span style="color:#f87171">*</span> are required.</p>
    """, unsafe_allow_html=True)

    col1, col2 = st.columns(2)

    with col1:
        st.markdown('<div class="field-label">Company Name <span class="field-required">*</span></div>', unsafe_allow_html=True)
        company_name = st.text_input("company_name", label_visibility="collapsed",
                                     placeholder="e.g. SolarNow Nigeria", value=_ex.get("company_name", ""))
        st.markdown('<div class="field-label">Industry <span class="field-optional">optional</span></div>', unsafe_allow_html=True)
        industry = st.text_input("industry", label_visibility="collapsed",
                                 placeholder="e.g. clean energy, fintech", value=_ex.get("industry", ""))
        st.markdown('<div class="field-label">Location / Market <span class="field-optional">optional</span></div>', unsafe_allow_html=True)
        location = st.text_input("location", label_visibility="collapsed",
                                 placeholder="e.g. Lagos, Nigeria", value=_ex.get("location", ""))
        st.markdown('<div class="field-label">Brand Voice <span class="field-optional">optional</span></div>', unsafe_allow_html=True)
        brand_voice = st.text_input("brand_voice", label_visibility="collapsed",
                                    placeholder="e.g. Bold and empathetic.", value=_ex.get("brand_voice", ""))
        st.markdown('<div class="field-label">CTA Link <span class="field-optional">optional</span></div>', unsafe_allow_html=True)
        cta_url = st.text_input("cta_url", label_visibility="collapsed",
                                placeholder="e.g. https://yourbrand.com/offer", value=_ex.get("cta_url", ""))

    with col2:
        st.markdown('<div class="field-label">What Your Company Does <span class="field-required">*</span></div>', unsafe_allow_html=True)
        what_they_do = st.text_area("what_they_do", label_visibility="collapsed", height=110,
                                    placeholder="e.g. We provide affordable solar panels...",
                                    value=_ex.get("what_they_do", ""))
        st.markdown('<div class="field-label">Who You Serve <span class="field-required">*</span></div>', unsafe_allow_html=True)
        target_audience = st.text_area("target_audience", label_visibility="collapsed", height=80,
                                       placeholder="e.g. Nigerian households and SMEs...",
                                       value=_ex.get("target_audience", ""))
        st.markdown('<div class="field-label">What Makes You Different <span class="field-optional">optional</span></div>', unsafe_allow_html=True)
        unique_value = st.text_area("unique_value", label_visibility="collapsed", height=60,
                                    placeholder="e.g. No upfront cost — pay-as-you-go.",
                                    value=_ex.get("unique_value", ""))
        st.markdown('<div class="field-label">Anything Else to Know <span class="field-optional">optional</span></div>', unsafe_allow_html=True)
        extra_notes = st.text_area("extra_notes", label_visibility="collapsed", height=55,
                                   placeholder="e.g. Avoid referencing competitors.",
                                   value=_ex.get("extra_notes", ""))

    submitted = st.button("✅ Save Brand Profile & Continue", type="primary", use_container_width=True)
    st.markdown('</div>', unsafe_allow_html=True)

    if submitted:
        if not company_name.strip(): st.error("Company name is required."); return
        if not what_they_do.strip(): st.error("Please describe what your company does."); return
        if not target_audience.strip(): st.error("Please describe your target audience."); return

        profile_data = dict(
            company_name=company_name.strip(), industry=industry.strip(),
            what_they_do=what_they_do.strip(), target_audience=target_audience.strip(),
            brand_voice=brand_voice.strip(), unique_value=unique_value.strip(),
            location=location.strip(), cta_url=cta_url.strip(),
            extra_notes=extra_notes.strip(),
        )
        save_brand_profile(profile_data)
        st.session_state.brand_profile = BrandProfile(**profile_data)
        st.session_state.show_profile_form = False
        st.success(f"✅ Brand profile saved for **{company_name}**.")
        st.rerun()


# ---------------------------------------------------------------------------
# Gate
# ---------------------------------------------------------------------------

if st.session_state.brand_profile is None or st.session_state.get("show_profile_form", False):
    render_profile_form()
    st.stop()


# ---------------------------------------------------------------------------
# Main header
# ---------------------------------------------------------------------------

profile: BrandProfile = st.session_state.brand_profile

st.markdown(f"""
<h1 style="font-size:2.2rem; margin-bottom:0.1rem;">💡 Trend Content Studio</h1>
<p style="color:#64748b; font-size:0.95rem; margin-top:0; margin-bottom:0.75rem;">
  Discover what's trending → assess brand safety → generate &amp; schedule posts for
  <b style="color:#93c5fd">{profile.company_name}</b>
</p>
""", unsafe_allow_html=True)

if st.button(f"✏️ {profile.company_name}  ·  Edit brand profile", key="edit_profile"):
    st.session_state.show_profile_form = True
    st.session_state.trends_data = []
    st.rerun()

st.markdown('<hr class="divider"/>', unsafe_allow_html=True)


# ---------------------------------------------------------------------------
# Sidebar
# ---------------------------------------------------------------------------

with st.sidebar:
    st.markdown(f"### 🏢 {profile.company_name}")
    st.markdown(
        f"<span style='color:#64748b;font-size:0.82rem;'>"
        f"{profile.industry or 'No industry'} · {profile.location or 'No location'}</span>",
        unsafe_allow_html=True,
    )
    st.markdown("---")
    st.markdown("### ⚙️ Pipeline Settings")
    max_trends_input    = st.slider("Max Trends to Analyse",   5, 25, 15, 5)
    sample_tweets_input = st.slider("Sample Tweets per Trend", 5, 20, 10, 5)
    st.markdown("---")
    run_btn     = st.button("🚀 Run Trend Analysis", use_container_width=True, type="primary")
    refresh_btn = st.button("🔄 Load Saved Trends",  use_container_width=True)
    st.markdown("---")
    if st.button("🧹 Clear Trend History", use_container_width=True):
        clear_trends()
        st.session_state.trends_data = []
        st.success("Cleared.")
        st.rerun()
    st.markdown("---")
    st.markdown("""
    <div style="color:#334155;font-size:0.78rem;line-height:1.7;">
    <b style="color:#475569;">How it works:</b><br>
    1. Trends scraped from Twitter/X<br>
    2. Sample tweets fetched per trend<br>
    3. Model checks brand safety<br>
    4. Safe trends → 8 posts, one per format<br>
    5. Click <b>✏️ Edit &amp; Schedule</b> to customise<br>
    6. Or <b>⚡ Quick Schedule</b> to queue as-is
    </div>
    """, unsafe_allow_html=True)


# ---------------------------------------------------------------------------
# Pipeline runner
# ---------------------------------------------------------------------------

@st.cache_data(show_spinner="📡 Scraping trends and generating posts…", ttl=3600)
def run_pipeline(company_name: str, max_trends: int, sample_tweets: int,
                 profile_dict: str) -> list:
    _profile = BrandProfile.from_dict(json.loads(profile_dict))
    def _run():
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        return loop.run_until_complete(
            trends_pipeline(brand_profile=_profile, max_trends=max_trends,
                            sample_tweets_per_trend=sample_tweets)
        )
    return _run()


if run_btn:
    if not os.getenv("GROQ_API_KEY"):
        st.error("❌ `GROQ_API_KEY` not set in your `.env` file.")
    else:
        try:
            st.cache_data.clear()
            st.session_state.trends_data = run_pipeline(
                company_name=profile.company_name,
                max_trends=max_trends_input,
                sample_tweets=sample_tweets_input,
                profile_dict=json.dumps(profile.to_dict()),
            )
        except Exception as e:
            st.error(f"❌ Pipeline failed: {e}")

if refresh_btn:
    st.session_state.trends_data = get_recent_trends(limit=50)


# ---------------------------------------------------------------------------
# Post editor panel
# ---------------------------------------------------------------------------

def render_post_editor():
    """
    Full edit + schedule panel. Rendered inline at the top of the active tab.
    - queue_id = None  → INSERT a brand-new scheduled post
    - queue_id = <int> → UPDATE an existing queued post
    """
    ep = st.session_state.get("editing_post")
    if not ep:
        return

    queue_id  = ep.get("queue_id")
    is_update = queue_id is not None

    st.markdown('<div class="editor-panel">', unsafe_allow_html=True)
    heading = "Edit Scheduled Post" if is_update else "Edit & Schedule Post"
    st.markdown(
        f"#### ✏️ {heading}\n\n"
        f"**Trend:** `{ep['trend_topic']}`  ·  {format_badge_html(ep['format'])}",
        unsafe_allow_html=True,
    )
    st.markdown("")

    # ── Text ──────────────────────────────────────────────────────────────
    edited_text = st.text_area(
        "Post text",
        value=ep["post_text"],
        height=130,
        key="editor_text",
        help="Twitter/X limit is 280 characters.",
    )
    char_count = len(edited_text)
    colour = "#ef4444" if char_count > 280 else "#64748b"
    st.markdown(
        f"<p style='color:{colour};font-size:.78rem;margin-top:-6px;'>"
        f"{char_count}/280 characters</p>",
        unsafe_allow_html=True,
    )

    # ── Hashtags ──────────────────────────────────────────────────────────
    raw_tags = st.text_input(
        "Hashtags (space-separated)",
        value=" ".join(ep.get("hashtags") or []),
        key="editor_hashtags",
        placeholder="#Brand #Topic #CleanEnergy",
    )
    edited_hashtags = [t.strip() for t in raw_tags.split() if t.strip()]

    # ── Image ─────────────────────────────────────────────────────────────
    st.markdown("**Attach an image** *(optional)*")
    uploaded = st.file_uploader(
        "Upload image",
        type=["png", "jpg", "jpeg", "gif", "webp"],
        key="editor_image",
        label_visibility="collapsed",
    )
    image_path = ep.get("image_path")

    if uploaded:
        image_path = save_uploaded_image(uploaded)
        st.image(uploaded, caption="Preview", use_container_width=True)
    elif image_path and Path(image_path).exists():
        st.image(image_path, caption="Current image", use_container_width=True)
        if st.button("🗑️ Remove image", key="remove_img"):
            st.session_state.editing_post["image_path"] = None
            st.rerun()

    # ── Schedule picker ───────────────────────────────────────────────────
    st.markdown("**Schedule date & time**")
    min_dt = datetime.now() + timedelta(minutes=5)

    sc1, sc2 = st.columns(2)
    with sc1:
        sched_date = st.date_input(
            "Date", value=min_dt.date(), min_value=min_dt.date(), key="editor_date",
        )
    with sc2:
        sched_time = st.time_input(
            "Time", value=min_dt.replace(second=0, microsecond=0).time(),
            key="editor_time", step=300,
        )

    scheduled_at = datetime.combine(sched_date, sched_time)

    post_now = st.checkbox(
        "⚡ Post as soon as possible (next scheduler poll)",
        key="editor_post_now",
    )
    if post_now:
        scheduled_at = datetime.now() + timedelta(minutes=1)

    # ── Preview ───────────────────────────────────────────────────────────
    preview_text = edited_text.strip()
    if edited_hashtags:
        preview_text += "\n\n" + " ".join(edited_hashtags)
    with st.expander("👁 Preview tweet", expanded=False):
        st.code(preview_text[:280], language=None)
        if len(preview_text) > 280:
            st.warning("⚠️ Truncated to 280 chars — shorten text or hashtags.")

    # ── Buttons ───────────────────────────────────────────────────────────
    bc1, bc2 = st.columns([3, 1])
    with bc1:
        btn_label = "💾 Update Scheduled Post" if is_update else "📅 Add to Schedule Queue"
        if st.button(btn_label, type="primary", use_container_width=True, key="btn_schedule"):
            if not post_now and scheduled_at <= datetime.now():
                st.error("⏰ Please pick a future date and time.")
            elif char_count > 280:
                st.error("✂️ Post is over 280 characters — please shorten it.")
            else:
                final_text = edited_text.strip()
                if is_update:
                    update_scheduled_post(
                        queue_id,
                        post_text=final_text,
                        hashtags=json.dumps(edited_hashtags),
                        image_path=image_path,
                        scheduled_at=scheduled_at.strftime("%Y-%m-%d %H:%M:%S"),
                        status="pending",
                        error_msg=None,
                    )
                    st.success(
                        f"✅ Updated & rescheduled for "
                        f"**{scheduled_at.strftime('%b %d, %Y at %H:%M')}**!"
                    )
                else:
                    schedule_post(
                        trend_topic=ep["trend_topic"],
                        format=ep["format"],
                        post_text=final_text,
                        hashtags=edited_hashtags,
                        scheduled_at=scheduled_at,
                        image_path=image_path,
                    )
                    st.success(
                        f"✅ Scheduled for **{scheduled_at.strftime('%b %d, %Y at %H:%M')}**!"
                    )
                st.session_state.editing_post = None
                st.rerun()

    with bc2:
        if st.button("✕ Cancel", use_container_width=True, key="btn_cancel_edit"):
            st.session_state.editing_post = None
            st.rerun()

    st.markdown('</div>', unsafe_allow_html=True)


# ---------------------------------------------------------------------------
# Quick inline scheduler (no text editing)
# ---------------------------------------------------------------------------

def render_quick_schedule(post_text: str, hashtags: list, trend_topic: str,
                           format_name: str, uid: str):
    with st.container():
        st.markdown('<div class="quick-schedule">', unsafe_allow_html=True)
        st.caption("⚡ Quick Schedule — post as-is")

        qc1, qc2, qc3 = st.columns([2, 2, 1])
        with qc1:
            sched_date = st.date_input(
                "Date",
                value=(datetime.now() + timedelta(days=1)).date(),
                min_value=datetime.now().date(),
                key=f"qs_date_{uid}",
            )
        with qc2:
            sched_time = st.time_input(
                "Time",
                value=(datetime.now() + timedelta(hours=1)).replace(minute=0, second=0).time(),
                key=f"qs_time_{uid}",
                step=300,
            )
        with qc3:
            st.markdown("&nbsp;", unsafe_allow_html=True)
            if st.button("✅", key=f"qs_go_{uid}", use_container_width=True,
                         help="Confirm and add to queue"):
                scheduled_at = datetime.combine(sched_date, sched_time)
                if scheduled_at <= datetime.now():
                    st.error("Pick a future time.")
                else:
                    schedule_post(
                        trend_topic=trend_topic,
                        format=format_name,
                        post_text=post_text,
                        hashtags=hashtags,
                        scheduled_at=scheduled_at,
                    )
                    st.success(f"Queued for {scheduled_at.strftime('%b %d at %H:%M')}!")
                    st.session_state[f"show_quick_{uid}"] = False
                    st.rerun()

        st.markdown('</div>', unsafe_allow_html=True)


# ---------------------------------------------------------------------------
# Suggestion card
# ---------------------------------------------------------------------------

def render_suggestion(s: dict, trend_topic: str, suggestion_idx: int, trend_idx: int):
    fmt      = s.get("format", "general")
    post     = s.get("post", "")
    hook     = s.get("hook", "")
    hashtags = s.get("hashtags", [])
    uid      = f"{trend_idx}_{suggestion_idx}"

    hashtags_html = " ".join(f'<span class="hashtag">{h}</span>' for h in hashtags)

    st.markdown(f"""
    <div class="post-card">
      {format_badge_html(fmt)}
      {"<div class='post-hook'>" + hook + "</div>" if hook else ""}
      <div class="post-text">{post}</div>
      <div>{hashtags_html}</div>
    </div>
    """, unsafe_allow_html=True)

    col1, col2 = st.columns(2)

    with col1:
        if st.button("✏️ Edit & Schedule", key=f"edit_s_{uid}", use_container_width=True):
            st.session_state.editing_post = {
                "trend_topic": trend_topic,
                "format":      fmt,
                "post_text":   post,
                "hashtags":    hashtags,
                "image_path":  None,
                "queue_id":    None,    # None = INSERT new row
            }
            st.rerun()

    with col2:
        is_open = st.session_state.get(f"show_quick_{uid}", False)
        if st.button(
            "✕ Close" if is_open else "⚡ Quick Schedule",
            key=f"quick_s_{uid}",
            use_container_width=True,
        ):
            st.session_state[f"show_quick_{uid}"] = not is_open
            st.rerun()

    if st.session_state.get(f"show_quick_{uid}", False):
        render_quick_schedule(post, hashtags, trend_topic, fmt, uid)


# ---------------------------------------------------------------------------
# Trend card
# ---------------------------------------------------------------------------

def render_trend_card(trend: dict, index: int):
    sensitivity   = trend.get("sensitivity") or {}
    is_sensitive  = trend.get("is_sensitive", not sensitivity.get("safe", True))
    risk_level    = trend.get("risk_level") or sensitivity.get("risk_level", "none")
    reason        = trend.get("sensitivity_reason") or sensitivity.get("reason", "")
    risk_flags    = trend.get("risk_flags") or sensitivity.get("risk_flags", [])
    suggestions   = trend.get("suggestions", [])
    sample_tweets = trend.get("sample_tweets", [])
    tweet_count   = trend.get("tweet_count", 0)
    description   = trend.get("description", "")

    card_class   = "trend-sensitive" if is_sensitive else "trend-safe"
    status_badge = (
        '<span class="sensitive-badge">🚫 Sensitive</span>'
        if is_sensitive else
        '<span class="safe-badge">✅ Safe for content</span>'
    )
    risk_html  = RISK_SPAN.get(risk_level, "")
    flags_html = "".join(
        f'<span style="background:#450a0a;color:#fca5a5;font-size:.68rem;'
        f'padding:1px 7px;border-radius:10px;margin-right:3px;">{f}</span>'
        for f in risk_flags
    ) if risk_flags else ""

    st.markdown(f"""
    <div class="{card_class}">
      <div style="display:flex;align-items:center;gap:.65rem;flex-wrap:wrap;margin-bottom:.35rem;">
        <span style="font-family:'Syne',sans-serif;font-weight:700;font-size:1.05rem;">
          {index + 1}. {trend['topic']}
        </span>
        {status_badge} {risk_html}
        <span style="color:#334155;font-size:.78rem;margin-left:auto;">{tweet_count:,} posts</span>
      </div>
      <p style="color:#64748b;font-size:.83rem;margin:.1rem 0 .3rem;">{description}</p>
      {"<p style='color:#ef4444;font-size:.8rem;margin:0;'>⚠️ " + reason + "</p>" if is_sensitive and reason else ""}
      {flags_html}
    </div>
    """, unsafe_allow_html=True)

    if sample_tweets:
        with st.expander(f"📋 Sample tweets ({len(sample_tweets)})", expanded=False):
            for tw in sample_tweets:
                st.markdown(f'<div class="tweet-quote">{tw}</div>', unsafe_allow_html=True)

    if not is_sensitive and suggestions:
        with st.expander(
            f"✍️ {len(suggestions)} Post Suggestions for {profile.company_name}",
            expanded=True,
        ):
            left, right = st.columns(2)
            for j, s in enumerate(suggestions):
                with (left if j % 2 == 0 else right):
                    render_suggestion(s, trend["topic"], j, index)

    st.markdown('<hr class="divider"/>', unsafe_allow_html=True)


# ---------------------------------------------------------------------------
# Schedule queue tab
# ---------------------------------------------------------------------------

def render_schedule_tab():
    st.markdown("### 📅 Post Schedule Queue")
    st.markdown(
        "<p style='color:#64748b;font-size:.87rem;margin-top:-.5rem;'>"
        "Posts queued for X/Twitter. Run <code>post_scheduler.py</code> as a background "
        "service to publish them automatically.</p>",
        unsafe_allow_html=True,
    )

    fc1, fc2, fc3, fc4 = st.columns([2, 2, 2, 1])
    with fc1:
        status_filter = st.selectbox(
            "Status", ["all", "pending", "posted", "failed", "cancelled"],
            key="sched_filter", label_visibility="collapsed",
        )
    with fc2:
        sort_order = st.selectbox(
            "Sort", ["Soonest first", "Latest first"],
            key="sched_sort", label_visibility="collapsed",
        )
    with fc3:
        search_term = st.text_input(
            "Search", placeholder="🔍 Filter by topic…",
            key="sched_search", label_visibility="collapsed",
        )
    with fc4:
        if st.button("🔄", key="refresh_queue", use_container_width=True, help="Refresh"):
            st.rerun()

    raw = get_scheduled_posts(status=None if status_filter == "all" else status_filter)
    if sort_order == "Latest first":
        raw = list(reversed(raw))
    if search_term.strip():
        term = search_term.strip().lower()
        raw = [p for p in raw if term in p["trend_topic"].lower()]

    if not raw:
        st.info(
            "No posts here yet. Go to the **🔥 Trends** tab and click "
            "**✏️ Edit & Schedule** or **⚡ Quick Schedule** on any suggestion."
        )
        return

    from collections import Counter
    all_counts = Counter(p["status"] for p in get_scheduled_posts())
    m1, m2, m3, m4 = st.columns(4)
    m1.metric("🕐 Pending",   all_counts.get("pending",   0))
    m2.metric("✅ Posted",    all_counts.get("posted",    0))
    m3.metric("❌ Failed",    all_counts.get("failed",    0))
    m4.metric("🚫 Cancelled", all_counts.get("cancelled", 0))

    st.markdown('<hr class="divider"/>', unsafe_allow_html=True)

    for post in raw:
        pid        = post["id"]
        status     = post["status"]
        topic      = post["trend_topic"]
        fmt        = post.get("format") or "general"
        text       = post["post_text"]
        hashtags   = post.get("hashtags") or []
        sched_at   = post["scheduled_at"]
        tweet_id   = post.get("tweet_id")
        error_msg  = post.get("error_msg")
        image_path = post.get("image_path")

        tag_html = " ".join(
            f'<span class="hashtag">{h if h.startswith("#") else "#"+h}</span>'
            for h in hashtags
        )
        tweet_html = ""
        if tweet_id and not tweet_id.startswith("dry-run-"):
            tweet_html = (
                f"<div style='color:#64748b;font-size:.75rem;margin-top:.3rem;'>"
                f"🐦 <a href='https://twitter.com/i/web/status/{tweet_id}' "
                f"target='_blank' style='color:#60a5fa;'>{tweet_id}</a></div>"
            )

        st.markdown(f"""
        <div class="post-card">
          <div style="display:flex;align-items:center;gap:.5rem;flex-wrap:wrap;margin-bottom:.4rem;">
            {format_badge_html(fmt)}
            <span class="status-{status}">{STATUS_ICONS.get(status,'')} {status}</span>
            <span style="color:#334155;font-size:.78rem;margin-left:auto;">🕐 {sched_at}</span>
          </div>
          <div style="color:#64748b;font-size:.75rem;margin-bottom:.3rem;">📌 {topic}</div>
          <div class="post-text">{text}</div>
          {"<div style='margin-top:.3rem;'>" + tag_html + "</div>" if tag_html else ""}
          {tweet_html}
          {"<div style='color:#f87171;font-size:.75rem;margin-top:.3rem;'>⚠️ " + error_msg + "</div>" if error_msg else ""}
        </div>
        """, unsafe_allow_html=True)

        if image_path and Path(image_path).exists():
            st.image(image_path, width=180, caption="Attached image")

        if status == "pending":
            ac1, ac2, ac3, _ = st.columns([1, 1, 1, 3])
            with ac1:
                if st.button("✏️ Edit", key=f"qedit_{pid}", use_container_width=True):
                    st.session_state.editing_post = {
                        "trend_topic": topic,
                        "format":      fmt,
                        "post_text":   text,
                        "hashtags":    hashtags,
                        "image_path":  image_path,
                        "queue_id":    pid,      # UPDATE existing row
                    }
                    st.rerun()
            with ac2:
                if st.button("🚫 Cancel", key=f"qcancel_{pid}", use_container_width=True):
                    cancel_scheduled_post(pid)
                    st.rerun()
            with ac3:
                if st.button("🗑️ Delete", key=f"qdel_{pid}", use_container_width=True):
                    delete_scheduled_post(pid)
                    st.rerun()

        elif status == "failed":
            ac1, ac2, _ = st.columns([1, 1, 4])
            with ac1:
                if st.button("🔁 Retry", key=f"qretry_{pid}", use_container_width=True):
                    update_scheduled_post(pid, status="pending", error_msg=None)
                    st.rerun()
            with ac2:
                if st.button("🗑️ Delete", key=f"qdelf_{pid}", use_container_width=True):
                    delete_scheduled_post(pid)
                    st.rerun()

        elif status in ("posted", "cancelled"):
            ac1, _ = st.columns([1, 5])
            with ac1:
                if st.button("🗑️ Delete", key=f"qdelp_{pid}", use_container_width=True):
                    delete_scheduled_post(pid)
                    st.rerun()

        st.markdown("")


# ---------------------------------------------------------------------------
# Tab layout — everything renders here
# ---------------------------------------------------------------------------

tab_trends, tab_queue = st.tabs(["🔥 Trends & Suggestions", "📅 Schedule Queue"])

with tab_trends:
    # Show editor at the top when editing a fresh suggestion (queue_id is None)
    ep = st.session_state.get("editing_post")
    if ep is not None and ep.get("queue_id") is None:
        render_post_editor()
        st.markdown('<hr class="divider"/>', unsafe_allow_html=True)

    trends = st.session_state.trends_data
    if not trends:
        st.markdown("""
        <div style="text-align:center;padding:3rem 1rem;">
          <div style="font-size:3rem;margin-bottom:1rem;">📡</div>
          <div style="font-family:'Syne',sans-serif;font-size:1.15rem;font-weight:700;color:#475569;">
            No trends loaded yet
          </div>
          <div style="font-size:.9rem;margin-top:.5rem;color:#475569;">
            Click <b>🚀 Run Trend Analysis</b> in the sidebar to fetch live trends,<br>
            or <b>🔄 Load Saved Trends</b> to see previously analysed ones.
          </div>
        </div>
        """, unsafe_allow_html=True)
    else:
        st.markdown(
            f"<p style='color:#64748b;font-size:.85rem;margin-bottom:1rem;'>"
            f"Showing <b>{len(trends)}</b> trend(s). Safe trends include suggestions "
            f"tailored for <b style='color:#93c5fd'>{profile.company_name}</b>.</p>",
            unsafe_allow_html=True,
        )
        for i, trend in enumerate(trends):
            render_trend_card(trend, i)

with tab_queue:
    # Show editor at the top when editing an existing queued post (queue_id is set)
    ep = st.session_state.get("editing_post")
    if ep is not None and ep.get("queue_id") is not None:
        render_post_editor()
        st.markdown('<hr class="divider"/>', unsafe_allow_html=True)

    render_schedule_tab()
