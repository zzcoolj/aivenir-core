"""Select dated, distinct sources for linear initialization only."""
from datetime import date, timedelta
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
from app.services.search_service import SearchService


def source_key(url: str) -> str:
    parts = urlsplit(url.strip())
    host = (parts.hostname or "").lower().removeprefix("www.")
    path = parts.path.rstrip("/")
    # BBC publishes the same Chinese article in simplified/traditional versions.
    if host == "bbc.com" and path.startswith("/zhongwen/articles/"):
        path = path.removesuffix("/simp").removesuffix("/trad")
    query = sorted((k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True)
                   if not k.lower().startswith("utm_") and k.lower() not in {"fbclid", "gclid"})
    netloc = host + (f":{parts.port}" if parts.port and parts.port not in {80, 443} else "")
    return urlunsplit(("https", netloc, path, urlencode(query), ""))


def select_initialization_sources(results, as_of: date, limit: int = 5):
    if limit < 1:
        raise ValueError("Source limit must be positive")
    seen = set()
    selected = []
    for result in results:
        if not SearchService._published_in_window(getattr(result, "published_date", None),
                start_date=None, end_date=(as_of + timedelta(days=1)).isoformat()):
            continue
        key = source_key(result.url)
        if key in seen:
            continue
        seen.add(key)
        selected.append(result)
        if len(selected) == limit:
            break
    return selected
