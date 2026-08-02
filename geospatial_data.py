import time
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup
from requests.adapters import HTTPAdapter, Retry

# Source: geo.tv latest-news listing.
BASE_URL = "https://www.geo.tv/latest-news"
SITE_ROOT = "https://www.geo.tv"

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
    )
}
REQUEST_TIMEOUT = 15  # seconds — prevents a hung request from freezing the whole scrape
POLITE_DELAY = 1  # seconds between article requests


def _make_session() -> requests.Session:
    """A session with basic retry/backoff for transient network errors."""
    session = requests.Session()
    retries = Retry(
        total=3,
        backoff_factor=0.5,
        status_forcelist=[429, 500, 502, 503, 504],
        allowed_methods=["GET"],
    )
    session.mount("https://", HTTPAdapter(max_retries=retries))
    session.mount("http://", HTTPAdapter(max_retries=retries))
    return session


def _text_or_default(node, default="N/A") -> str:
    return node.get_text(strip=True) if node else default


def _extract_image_url(news_page, article_soup) -> str:
    """Tries the article's Open Graph image first (most reliable), then
    falls back to the first <img> inside the article body."""
    og_image = article_soup.find("meta", property="og:image")
    if og_image and og_image.get("content"):
        return og_image["content"]

    img_tag = news_page.find("img") if news_page else None
    if img_tag and img_tag.get("src"):
        return urljoin(SITE_ROOT, img_tag["src"])

    return "N/A"


def _parse_article(session: requests.Session, news_link: str) -> dict | None:
    """Fetches and parses a single article page. Returns None if the page
    couldn't be fetched or didn't have the expected layout."""
    try:
        response = session.get(news_link, headers=HEADERS, timeout=REQUEST_TIMEOUT)
    except requests.RequestException as e:
        print(f"  Skipped ({news_link}): {e}")
        return None

    if response.status_code != 200:
        print(f"  Skipped, status {response.status_code}: {news_link}")
        return None

    article_soup = BeautifulSoup(response.content, "html.parser")
    news_page = article_soup.find("div", class_="column-right")
    if news_page is None:
        return None

    try:
        breadcrumb = news_page.find("div", class_="breadcrumb")
        category = _text_or_default(breadcrumb.find("a") if breadcrumb else None)

        heading_div = news_page.find("div", class_="heading_H")
        title = _text_or_default(
            heading_div.find("h1") if heading_div else None, default="Untitled article"
        )

        excerpt_div = news_page.find("div", class_="except")
        excerpt = _text_or_default(excerpt_div.find("h2") if excerpt_div else None, default="")

        source_div = news_page.find("div", class_="source")
        author = "N/A"
        date_time = "N/A"
        if source_div:
            author_wrap = source_div.find("div", class_="author_title_img")
            if author_wrap:
                author_links = author_wrap.find_all("a")
                if len(author_links) > 1:
                    author = author_links[1].get_text(strip=True)
                elif len(author_links) == 1:
                    author = author_links[0].get_text(strip=True)
                else:
                    agency = author_wrap.find("span", class_="author_agency")
                    author = _text_or_default(agency)

            date_tag = source_div.find("p", class_="post-date-time")
            date_time = _text_or_default(date_tag)

        content_div = news_page.find("div", class_="content-area")
        full_story = ""
        if content_div:
            full_story = "\n\n".join(
                p.get_text(strip=True)
                for p in content_div.find_all("p")
                if p.get_text(strip=True)
            )

        image_url = _extract_image_url(news_page, article_soup)
    except Exception as e:
        print(f"  Parse error, skipping ({news_link}): {e}")
        return None

    return {
        "title": title,
        "date": date_time,
        "author": author,
        "article_url": news_link,
        "image_url": image_url,
        "full_story": full_story,
        "category": category,
        "excerpt": excerpt,
    }


def scrape_geospatial_news(on_article=None, keywords=None):
    """
    Scrapes the "latest news" listing on geo.tv and, for each article,
    fetches its category, heading, excerpt, source, publish time, and
    full body text.

    Args:
        on_article: optional callback invoked with each article dict the
            moment it's parsed — lets the FastAPI layer publish results
            incrementally instead of waiting for the whole scrape.
        keywords: optional list of strings. If provided, only articles
            whose headline contains one of these (case-insensitive) are
            kept — everything else is skipped. Leave as None (the
            default) to include every article, which is what a general
            news app normally wants.

    Returns a list of dicts with keys: title, date, author, article_url,
    image_url, full_story, category, excerpt.
    """
    session = _make_session()

    print("Step 1: Fetching geo.tv latest-news listing page...")
    try:
        response = session.get(BASE_URL, headers=HEADERS, timeout=REQUEST_TIMEOUT)
    except requests.RequestException as e:
        print(f"Network processing failed: {e}")
        return []

    if response.status_code != 200:
        print(f"Failed to load listing page. Status code: {response.status_code}")
        return []

    soup = BeautifulSoup(response.content, "html.parser")
    news_all = soup.find_all(
        "div", class_="col-xs-6 col-sm-6 col-lg-6 col-md-6 singleBlock"
    )
    total = len(news_all)
    print(f"Found {total} article blocks to parse.")

    extracted_data = []

    for index, news in enumerate(news_all, 1):
        link_tag = news.find("a")
        if not link_tag or not link_tag.get("href"):
            continue
        news_link = urljoin(SITE_ROOT, link_tag.get("href"))

        print(f"[{index}/{total}] Fetching: {news_link}")
        article_data = _parse_article(session, news_link)
        if article_data is None:
            continue

        if keywords:
            headline_lower = article_data["title"].lower()
            if not any(k.lower() in headline_lower for k in keywords):
                time.sleep(POLITE_DELAY)
                continue  # doesn't match any requested keyword — skip it

        print(f"  -> {article_data['title'][:60]}")
        extracted_data.append(article_data)

        if on_article is not None:
            try:
                on_article(article_data)
            except Exception as e:
                # A callback failure shouldn't kill the rest of the scrape
                print(f"  on_article callback error: {e}")

        time.sleep(POLITE_DELAY)

    return extracted_data