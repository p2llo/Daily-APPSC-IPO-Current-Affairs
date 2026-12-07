import html
import os
from datetime import datetime, timezone, timedelta
import feedparser
import requests

BOT_TOKEN = os.environ["TELEGRAM_BOT_TOKEN"]
CHAT_ID = os.environ["TELEGRAM_CHAT_ID"]

# Free official RSS feeds aligned with APPSC IPO Paper I
FEEDS = [
    (
        "🏛️ Andhra Pradesh (State & Regional)",
        "https://www.thehindu.com/news/national/andhra-pradesh/feeder/default.rss",
        5,
    ),
    (
        "🇮🇳 PIB Official Releases (Schemes & Industry)",
        "https://pib.gov.in/RssMain.aspx?ModId=6&Lang=1&Regid=3",
        5,
    ),
    (
        "📰 National & Governance",
        "https://www.thehindu.com/news/national/feeder/default.rss",
        4,
    ),
    (
        "🏭 Economy & Industry",
        "https://www.thehindu.com/business/Economy/feeder/default.rss",
        4,
    ),
    (
        "🔬 Science, Tech & Environment",
        "https://www.thehindu.com/sci-tech/feeder/default.rss",
        3,
    ),
    (
        "🌍 International Affairs",
        "https://www.thehindu.com/news/international/feeder/default.rss",
        3,
    ),
]

HEADERS = {
    "User-Agent": "Mozilla/5.0 (compatible; APPSC-IPO-StudyBot/1.0)"
}


def fetch_feed(url: str, limit: int) -> list[tuple[str, str]]:
    """Fetch top headlines from an RSS feed safely."""
    try:
        resp = requests.get(url, headers=HEADERS, timeout=20)
        resp.raise_for_status()
        parsed = feedparser.parse(resp.content)
        items = []
        seen = set()
        for entry in parsed.entries:
            title = entry.get("title", "").strip()
            link = entry.get("link", "").strip()
            if title and link and title not in seen:
                seen.add(title)
                items.append((title, link))
            if len(items) >= limit:
                break
        return items
    except Exception as exc:
        print(f"Warning: failed to fetch {url}: {exc}")
        return []


def build_digest() -> str:
    ist = timezone(timedelta(hours=5, minutes=30))
    today = datetime.now(ist).strftime("%d %b %Y (%A)")
    lines = [
        f"📘 <b>APPSC IPO Daily Current Affairs</b>",
        f"📅 <i>{today}</i>\n",
    ]

    for section_title, url, limit in FEEDS:
        items = fetch_feed(url, limit)
        if not items:
            continue
        lines.append(f"<b>{html.escape(section_title)}</b>")
        for idx, (title, link) in enumerate(items, start=1):
            safe_title = html.escape(title)
            safe_link = html.escape(link, quote=True)
            lines.append(f'{idx}. <a href="{safe_link}">{safe_title}</a>')
        lines.append("")

    lines.append("💡 <i>Tip: Note key schemes, committees, and AP industrial updates for Paper I revision.</i>")
    return "\n".join(lines)


def send_telegram_message(text: str) -> None:
    """Split and send messages under Telegram's 4096-char limit."""
    api_url = f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage"
    chunks = []
    current = ""

    for line in text.split("\n"):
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
    digest = build_digest()
    send_telegram_message(digest)
    print("Digest sent successfully.")
