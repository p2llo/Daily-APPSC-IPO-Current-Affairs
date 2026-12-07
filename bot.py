import html
import os
import re
from datetime import datetime, timedelta, timezone
import feedparser
import requests
from google import genai

BOT_TOKEN = os.environ["TELEGRAM_BOT_TOKEN"]
CHAT_ID = os.environ["TELEGRAM_CHAT_ID"]
GEMINI_API_KEY = os.environ["GEMINI_API_KEY"]

# Free-tier models (falls back automatically if one is rate-limited)
MODELS = ["gemini-4-hydrogen", "gemini-3.8-flash"]

FEEDS = [
    (
        "Andhra Pradesh",
        "https://www.thehindu.com/news/national/andhra-pradesh/feeder/default.rss",
        6,
    ),
    (
        "PIB Official Releases",
        "https://pib.gov.in/RssMain.aspx?ModId=6&Lang=1&Regid=3",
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
    "User-Agent": "Mozilla/5.0 (compatible; APPSC-IPO-StudyBot/1.0)"
}


def clean_html(raw_text: str) -> str:
    """Strip HTML tags and extra whitespace from RSS summaries."""
    text = re.sub(r"<[^>]+>", " ", raw_text or "")
    text = html.unescape(text)
    return re.sub(r"\s+", " ", text).strip()


def collect_news_context() -> str:
    """Fetch today's headlines and summaries from official RSS feeds."""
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
    """Use Gemini API to turn raw news into direct APPSC IPO exam notes + MCQs."""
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

    last_error = None
    for model_id in MODELS:
        try:
            interaction = client.interactions.create(
                model=model_id,
                system_instruction=system_instruction,
                input=prompt,
            )
            if interaction.output_text:
                print(f"Generated digest using {model_id}")
                return interaction.output_text.strip()
        except Exception as exc:
            print(f"Model {model_id} failed: {exc}")
            last_error = exc

    raise RuntimeError(f"All Gemini models failed: {last_error}")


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
