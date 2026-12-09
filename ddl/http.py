"""Shared HTTP session with retries, backoff and a polite User-Agent."""
from __future__ import annotations

import logging
import time

import requests

log = logging.getLogger(__name__)
UA = "DailyDownloadBot/0.1 (+https://github.com; contact via repository)"
_session = requests.Session()
_session.headers["User-Agent"] = UA


def get(url: str, *, params=None, headers=None, timeout=20, retries=3, backoff=2.0) -> requests.Response:
    """GET with retries on network errors, 429 and 5xx. Raises the last error."""
    last: Exception | None = None
    for attempt in range(retries):
        try:
            r = _session.get(url, params=params, headers=headers, timeout=timeout)
            if r.status_code == 429 or r.status_code >= 500:
                raise requests.HTTPError(f"{r.status_code} from {url}", response=r)
            r.raise_for_status()
            return r
        except requests.RequestException as exc:
            last = exc
            wait = backoff ** attempt
            if isinstance(exc, requests.HTTPError) and exc.response is not None:
                ra = exc.response.headers.get("Retry-After")
                if ra and ra.isdigit():
                    wait = max(wait, int(ra))
                if exc.response.status_code < 500 and exc.response.status_code != 429:
                    break  # 4xx other than 429 will not get better
            log.warning("GET %s failed (%s), retry %d in %.0fs", url, exc, attempt + 1, wait)
            time.sleep(wait)
    assert last is not None
    raise last
