"""HTTP-Zugriff mit Wiederholungsversuchen und quellenspezifischen Headern."""
from __future__ import annotations

import logging
import os
import threading
import time

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

log = logging.getLogger(__name__)

BROWSER_UA = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"
)


def _sec_ua() -> str:
    # SEC und BLS verlangen einen User-Agent mit Kontaktadresse (Fair-Access-Regeln).
    contact = os.environ.get("SEC_CONTACT_EMAIL", "").strip() or "admin@example.invalid"
    return f"MarketIntelPersonal/1.0 {contact}"


_session: requests.Session | None = None


def session() -> requests.Session:
    global _session
    if _session is None:
        s = requests.Session()
        retry = Retry(
            total=2,
            backoff_factor=1.0,
            status_forcelist=(429, 500, 502, 503, 504),
            allowed_methods=("GET",),
            respect_retry_after_header=False,
        )
        s.mount("https://", HTTPAdapter(max_retries=retry, pool_maxsize=16))
        s.mount("http://", HTTPAdapter(max_retries=retry, pool_maxsize=16))
        _session = s
    return _session


_last_sec_call = 0.0
_sec_lock = threading.Lock()


def get(url: str, *, params: dict | None = None, timeout: float = 20,
        extra_headers: dict | None = None) -> requests.Response:
    headers = {"User-Agent": BROWSER_UA, "Accept": "*/*", **(extra_headers or {})}
    if any(h in url for h in ("sec.gov", "bls.gov", "stlouisfed.org", "twelvedata.com")):
        global _last_sec_call
        headers["User-Agent"] = _sec_ua()
        # SEC: max. 10 Anfragen/Sekunde – wir bleiben weit darunter
        with _sec_lock:
            wait = 0.25 - (time.time() - _last_sec_call)
            if wait > 0:
                time.sleep(wait)
            _last_sec_call = time.time()
    r = session().get(url, params=params, headers=headers, timeout=timeout)
    r.raise_for_status()
    return r
