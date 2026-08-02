import threading
from datetime import datetime, timezone

from fastapi import FastAPI, BackgroundTasks
from fastapi.middleware.cors import CORSMiddleware
import geospatial_data

app = FastAPI(
    title="News API",
    description="Backend service providing scraped news from geo.tv to the Flutter mobile client",
    version="1.3.0",
)

# Optional: set to a list of strings (e.g. ["climate", "technology"]) to only
# keep articles whose headline contains one of these terms. Leave as None to
# include every article on the listing page, which is the normal setting for
# a general news app.
NEWS_KEYWORDS: list[str] | None = None

# NOTE: allow_credentials must be False when allow_origins is "*" — browsers
# reject that combination outright. Since this API doesn't use cookies/auth,
# credentials aren't needed here.
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

# --- In-memory cache -------------------------------------------------------
# Guarded by a lock since background threads and request handlers both
# touch it. Simple and sufficient for a single-process deployment; swap
# for Redis/DB if you ever run multiple workers.
_cache_lock = threading.Lock()
cached_news: list[dict] = []
is_refreshing = False
last_updated: str | None = None
last_error: str | None = None


def _on_article_scraped(article: dict):
    """
    Called by the scraper the instant each article is fully parsed.
    Appending to the shared cache here (instead of waiting for the whole
    scrape to finish) is what lets the Flutter app show articles one by
    one as they come in, rather than waiting for the entire batch.
    """
    global last_updated
    with _cache_lock:
        cached_news.append(article)
        last_updated = datetime.now(timezone.utc).isoformat()


def _run_scrape():
    """
    Runs the scraper. Does NOT run automatically on server startup —
    it only runs when a client (the Flutter app) calls POST /news/refresh,
    per your requirement that fetching starts when the app opens, not
    when the server starts.
    """
    global is_refreshing, last_error, cached_news

    with _cache_lock:
        cached_news = []  # start each scrape from a clean slate so stale
        last_error = None  # articles from a previous run don't linger

    try:
        print("🔄 Scrape started...")
        articles = geospatial_data.scrape_geospatial_news(
            on_article=_on_article_scraped, keywords=NEWS_KEYWORDS
        )
        if not articles:
            with _cache_lock:
                last_error = "Scrape returned no articles."
            print("⚠️ Scrape completed but found no articles.")
        else:
            print(f"✅ Scrape complete — {len(articles)} articles cached.")
    except Exception as e:
        with _cache_lock:
            last_error = str(e)
        print(f"❌ Scrape failed: {e}")
    finally:
        with _cache_lock:
            is_refreshing = False


@app.on_event("startup")
def startup_ready():
    """
    Server just becomes ready here — it does NOT scrape on boot.
    The first scrape is triggered by the app calling POST /news/refresh
    when it opens (see NewsListViewModel.loadNews() in Flutter).
    """
    print("🚀 API is up. Waiting for a client to trigger /news/refresh...")


@app.get("/news")
def get_news():
    """
    Serves whatever is currently cached — during an active scrape this
    list grows with every poll, so the client can render articles as
    they arrive instead of waiting for the full batch.
    """
    with _cache_lock:
        return {
            "status": "success",
            "count": len(cached_news),
            "syncing": is_refreshing,
            "last_updated": last_updated,
            "last_error": last_error,
            "data": list(cached_news),
        }


@app.post("/news/refresh")
def trigger_refresh(background_tasks: BackgroundTasks):
    """
    Triggers a scrape in the background so the client gets an immediate
    response while scraping continues server-side. The Flutter app calls
    this once when it opens, then polls GET /news to watch results
    stream in.
    """
    global is_refreshing
    with _cache_lock:
        if is_refreshing:
            return {"status": "accepted", "message": "A refresh is already in progress."}
        is_refreshing = True

    background_tasks.add_task(_run_scrape)
    return {"status": "accepted", "message": "Scrape started in background."}


@app.get("/health")
def health_check():
    """Simple liveness/readiness probe — open this URL in your phone's
    browser first to confirm connectivity before debugging the Flutter app."""
    with _cache_lock:
        return {
            "status": "ok",
            "articles_cached": len(cached_news),
            "syncing": is_refreshing,
            "last_updated": last_updated,
        }


#    uvicorn main:app --reload --host 0.0.0.0 --port 8000