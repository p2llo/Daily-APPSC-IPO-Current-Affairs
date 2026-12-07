import html
import os
import re
import time
from datetime import datetime, timedelta, timezone
import feedparser
import requests
from google import genai

BOT_TOKEN = os.environ["TELEGRAM_BOT_TOKEN"]
CHAT_ID = os.environ["TELEGRAM_CHAT_ID"]
GEMINI_API_KEY = os.environ["GEMINI_API_KEY"]

# Free-tier models ordered from highest quality to highest availability
MODELS = [
    "gemini-4-hydrogen",
    "gemini-3.8-flash",
    "gemini-3.5-flash-lite",
]

FEEDS = [
    (
        "Andhra Pradesh",
        "https://www.thehindu.com/news/national/andhra-pradesh/feeder/default.rss",
        6,
    ),
    (
        "PIB Official Releases",
        "https://news.google.com/rss/search?q=site:pib.gov.in+when:2d&hl=en-IN&gl=IN&ceid=IN:en",
        6,
    ),
    (
        "National & Polity",
        "https://www.thehindu.com/news/national/feeder/default.rss",
        5,
    ),
    (
        "Economy & Industry",
        "https://www.thehindu.com/business/Economy/feeder/default.rss",
        5,
    ),
    (
        "Science, Tech & Environment",
        "https://www.thehindu.com/sci-tech/feeder/default.rss",
        4,
    ),
    (
        "International",
        "https://www.thehindu.com/news/international/feeder/default.rss",
        4,
    ),
]

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept": "application/rss+xml, application/xml, text/xml;q=0.9, */*;q=0.8",
}


def clean_html(raw_text: str) -> str:
    """Strip HTML tags and extra whitespace from RSS summaries."""
    text = re.sub(r"<[^>]+>", " ", raw_text or "")
    text = html.unescape(text)
    return re.sub(r"\s+", " ", text).strip()


def collect_news_context() -> str:
    """Fetch today's headlines and summaries from RSS feeds."""
    sections = []
    for category, url, limit in FEEDS:
        try:
            resp = requests.get(url, headers=HEADERS, timeout=20)
            resp.raise_for_status()
            parsed = feedparser.parse(resp.content)
            items = []
            seen = set()
            for entry in parsed.entries:
                title = clean_html(entry.get("title", ""))
                summary = clean_html(
                    entry.get("summary", "") or entry.get("description", "")
                )
                # Avoid repeating Google News HTML wrapper if it duplicates the title
                if summary.startswith(title[:40]):
                    summary = ""
                if title and title not in seen:
                    seen.add(title)
                    snippet = f" — {summary[:350]}" if summary else ""
                    items.append(f"- {title}{snippet}")
                if len(items) >= limit:
                    break
            if items:
                sections.append(f"### {category}\n" + "\n".join(items))
        except Exception as exc:
            print(f"Warning: failed to fetch {url}: {exc}")

    return "\n\n".join(sections)


def generate_appsc_notes(news_context: str, today_str: str) -> str:
    """Generate APPSC IPO exam notes + MCQs with retries across free-tier models."""
    client = genai.Client(api_key=GEMINI_API_KEY)

    system_instruction = (
        "You are an expert APPSC Industrial Promotion Officer (IPO) exam tutor. "
        "Create concise, high-yield daily current affairs notes strictly from the provided news items. "
        "Do NOT include URLs or links. Do NOT invent facts outside the provided items. "
        "Focus on exam-relevant facts: scheme names, ministries, committees, industrial/MSME policies, "
        "Andhra Pradesh state developments, economic indicators, science/environment, and key summits."
    )

    prompt = f"""Date: {today_str}

Using ONLY the news items below, prepare a Telegram-ready APPSC IPO Paper I daily study digest with this exact structure:

📘 **APPSC IPO Daily Current Affairs — {today_str}**

🏛️ **1. Andhra Pradesh Special**
(Pick the top 3-4 exam-relevant AP items. For each: **Topic Title** followed by 2 crisp factual bullet points.)

🏭 **2. Economy, Industry & MSME**
(Pick the top 3-4 items relevant to industrial promotion, manufacturing, or economic policy.)

🇮🇳 **3. National Schemes & Governance (PIB)**
(Pick the top 3-4 policy/scheme/committee updates.)

🔬 **4. Science, Tech, Environment & International**
(Pick the top 3-4 items combined.)

📝 **5. Daily 5 Practice MCQs**
(Create 5 exam-style objective questions with options A, B, C, D based strictly on today's notes above.)

✅ **Answer Key**
(List answers 1 to 5 in one compact line, e.g., 1-B, 2-A, 3-D, 4-C, 5-B)

Formatting rules:
- Use only **bold** for headings/key terms and plain bullet points (•).
- Keep total length concise enough for a 5-minute morning revision (under 6,000 characters).
- Never include raw links or markdown tables.

RAW NEWS ITEMS:
{news_context}
"""

    retry_waits = [15, 30, 0]  # 3 full passes across all models
    last_error = None

    for attempt, wait_seconds in enumerate(retry_waits, start=1):
        for model_id in MODELS:
            try:
                interaction = client.interactions.create(
                    model=model_id,
                    system_instruction=system_instruction,
                    input=prompt,
                    generation_config={"thinking_level": "low"},
                )
                if interaction.output_text:
                    print(f"Generated digest using {model_id} (attempt {attempt})")
                    return interaction.output_text.strip()
            except Exception as exc:
                print(f"Attempt {attempt} — {model_id} failed: {exc}")
                last_error = exc

        if wait_seconds > 0:
            print(f"All models busy; retrying in {wait_seconds}s...")
            time.sleep(wait_seconds)

    print(f"Warning: all Gemini retries exhausted ({last_error}). Sending raw fallback.")
    return build_fallback_digest(news_context, today_str)


def build_fallback_digest(news_context: str, today_str: str) -> str:
    """Deliver raw headlines if Gemini API is completely unavailable."""
    cleaned = news_context.replace("### ", "**").replace("\n- ", "\n• ")
    # Close bold headers on section lines
    lines = []
    for line in cleaned.split("\n"):
        if line.startswith("**") and not line.endswith("**"):
            lines.append(f"{line}**")
        else:
            lines.append(line)
    body = "\n".join(lines)[:3600]
    return (
        f"📘 **APPSC IPO Daily Current Affairs — {today_str}**\n\n"
        f"⚠️ Gemini API is temporarily overloaded, so here are today's raw news highlights:\n\n"
        f"{body}"
    )


def markdown_to_telegram_html(text: str) -> str:
    """Escape HTML safely and convert **bold** to Telegram <b>bold</b>."""
    escaped = html.escape(text)
    return re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", escaped)


def send_telegram_message(text: str) -> None:
    """Split long digests cleanly under Telegram's 4096-char limit."""
    api_url = f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage"
    formatted = markdown_to_telegram_html(text)

    chunks = []
    current = ""
    for line in formatted.split("\n"):
        if len(current) + len(line) + 1 > 3900:
            chunks.append(current)
            current = line
        else:
            current = f"{current}\n{line}" if current else line
    if current:
        chunks.append(current)

    for chunk in chunks:
        resp = requests.post(
            api_url,
            json={
                "chat_id": CHAT_ID,
                "text": chunk,
                "parse_mode": "HTML",
                "disable_web_page_preview": True,
            },
            timeout=20,
        )
        resp.raise_for_status()


if __name__ == "__main__":
    ist = timezone(timedelta(hours=5, minutes=30))
    today = datetime.now(ist).strftime("%d %b %Y (%A)")

    raw_news = collect_news_context()
    if not raw_news:
        raise RuntimeError("No news items could be fetched from RSS feeds.")

    digest = generate_appsc_notes(raw_news, today)
    send_telegram_message(digest)
    print("Direct AI current affairs digest sent successfully.")
