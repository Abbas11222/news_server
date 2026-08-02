# Geo.TV News API

A simple FastAPI backend that scrapes latest news articles from geo.tv and exposes them for a Flutter mobile client.

## Features

- Scrapes the latest news listing from `https://www.geo.tv/latest-news`
- Parses article details including title, author, publish date, category, excerpt, body text, and image URL
- Provides incremental results through a cached news endpoint
- Supports background scrape triggering so the client can poll for live updates

## Files

- `main.py` - FastAPI app with endpoints for fetching cached news, refreshing the scraper, and a health check
- `geospatial_data.py` - scraper implementation using `requests` and `BeautifulSoup`
- `requirements.txt` - Python dependencies

## Setup

Recommended: use the provided `myenv` virtual environment or create a new one.

```powershell
python -m venv myenv
myenv\Scripts\activate
pip install -r requirements.txt
```

## Run

```powershell
uvicorn main:app --reload --host 0.0.0.0 --port 8000
```

## API Endpoints

### GET /news

Returns the currently cached news articles.

Response structure:

- `status`: success status
- `count`: number of cached articles
- `syncing`: whether a scrape is currently in progress
- `last_updated`: ISO timestamp of last cache update
- `last_error`: any error from the last scrape
- `data`: list of article objects

### POST /news/refresh

Starts a background scraping job and immediately returns acceptance.

Response structure:

- `status`: accepted
- `message`: confirmation text

### GET /health

Simple liveness/readiness check for the service.

Response structure:

- `status`: ok
- `articles_cached`: number of cached articles
- `syncing`: scrape status
- `last_updated`: ISO timestamp of last cache update

## Configuration

- `NEWS_KEYWORDS` in `main.py` can be set to a list of keywords to filter article headlines.
- If left as `None`, every article on the listing page is included.

## Notes

- The scraper uses polite delays and retries for network stability.
- The service stores results in-memory and is intended for single-process usage.
- For production, replace the in-memory cache with a persistent store if using multiple workers.
