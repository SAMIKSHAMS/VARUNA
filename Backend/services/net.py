"""
Resilient access to external data sources.

- Every call has a timeout and at most `retries` retries with exponential backoff, only for
  transient failures (timeouts, connection errors, HTTP 5xx). HTTP 4xx is not retried.
- HTTP 429 (rate limited) blocks the source until Retry-After (default 60 s) and is reported as
  RATE_LIMITED instead of a generic outage.
- Circuit breaker: after 2 consecutive failures calls are skipped for a cool-down that doubles on
  each further failure (30 s -> 5 min), so an outage costs one timeout, not one per request.
- Optional call budget (RateBudget) keeps a provider's per-minute / hour / day quota: Open-Meteo
  counts every location of a multi-location request as one call, and exceeding 600/min returns
  HTTP 429 for everything. This was the root cause of "live data unavailable" at start-up.
- status() exposes LIVE / DEGRADED / RATE_LIMITED / OFFLINE / IDLE / DEMO with timestamps.
- Error texts are redacted (API keys / tokens in URLs) before they are stored or exposed.
"""
import re
import threading
import time
from collections import deque
from datetime import datetime, timezone

import requests

_session = requests.Session()
_lock = threading.Lock()
_sources = {}

COOLDOWN_START_S = 30.0
COOLDOWN_MAX_S = 300.0
FAILURES_BEFORE_CIRCUIT = 2
DEFAULT_RETRY_AFTER_S = 60.0
_SECRET_PARAM = re.compile(r"((?:api_?key|apikey|key|token|access_token|secret)=)[^&\s'\"]+", re.IGNORECASE)


def redact(text) -> str:
    """Remove credential values from URLs / messages (requests exceptions embed the full URL)."""
    return _SECRET_PARAM.sub(r"\1***", str(text))


class SourceUnavailable(Exception):
    pass


class BudgetExceeded(SourceUnavailable):
    pass


class RateBudget:
    """Rolling per-minute / per-hour / per-day call budget shared by several endpoints."""

    def __init__(self, name, per_min, per_hour, per_day):
        self.name = name
        self.limits = {60.0: per_min, 3600.0: per_hour, 86400.0: per_day}
        self._events = deque()          # (time, weight)
        self._lock = threading.Lock()

    def _used(self, window, now):
        return sum(w for t, w in self._events if now - t < window)

    def acquire(self, weight, max_wait_s=25.0):
        """Reserve `weight` calls; waits for the minute window, refuses if the hour/day budget is spent."""
        deadline = time.time() + max_wait_s
        while True:
            with self._lock:
                now = time.time()
                while self._events and now - self._events[0][0] > 86400.0:
                    self._events.popleft()
                if self._used(86400.0, now) + weight > self.limits[86400.0]:
                    raise BudgetExceeded(f"{self.name}: daily call budget ({self.limits[86400.0]:g}) used up")
                if self._used(3600.0, now) + weight > self.limits[3600.0]:
                    raise BudgetExceeded(f"{self.name}: hourly call budget ({self.limits[3600.0]:g}) used up")
                if self._used(60.0, now) + weight <= self.limits[60.0]:
                    self._events.append((now, weight))
                    return
            if time.time() >= deadline:
                raise BudgetExceeded(f"{self.name}: per-minute budget busy, request deferred")
            time.sleep(1.0)

    def usage(self):
        with self._lock:
            now = time.time()
            return {"last_minute": self._used(60.0, now), "last_hour": self._used(3600.0, now),
                    "last_day": self._used(86400.0, now),
                    "limits": {"per_minute": self.limits[60.0], "per_hour": self.limits[3600.0],
                               "per_day": self.limits[86400.0]}}


def _src(name):
    with _lock:
        if name not in _sources:
            _sources[name] = {
                "name": name, "last_success": None, "last_failure": None, "last_error": None,
                "last_http_status": None, "consecutive_failures": 0, "blocked_until": 0.0,
                "rate_limited_until": 0.0, "calls": 0, "failures": 0,
                "forced_offline": False, "served_from": None,
            }
        return _sources[name]


def force_offline(name: str, offline: bool):
    """Simulate an outage of one source (used for resilience tests and demos)."""
    s = _src(name)
    with _lock:
        s["forced_offline"] = bool(offline)
        if not offline:
            s["blocked_until"] = 0.0
            s["rate_limited_until"] = 0.0
            s["consecutive_failures"] = 0


def reset(name: str):
    """Forget the history of a source (tests)."""
    with _lock:
        _sources.pop(name, None)


def mark_invalid(name: str, reason: str):
    """HTTP succeeded but the payload was unusable (schema / units): count it as a provider failure."""
    _record_failure(_src(name), Exception(f"invalid response: {reason}"))


def note_served(name: str, served_from: str):
    """Record where the last data for this source came from: live / cache / fallback / none / demo."""
    s = _src(name)
    with _lock:
        s["served_from"] = served_from


def _record_failure(s, exc, status=None, retry_after=None):
    with _lock:
        s["failures"] += 1
        s["consecutive_failures"] += 1
        s["last_failure"] = time.time()
        s["last_error"] = redact(exc)[:200]
        s["last_http_status"] = status
        if status == 429:
            wait = retry_after if retry_after is not None else DEFAULT_RETRY_AFTER_S
            s["rate_limited_until"] = time.time() + wait
            s["blocked_until"] = max(s["blocked_until"], s["rate_limited_until"])
        elif s["consecutive_failures"] >= FAILURES_BEFORE_CIRCUIT:
            k = s["consecutive_failures"] - FAILURES_BEFORE_CIRCUIT
            s["blocked_until"] = time.time() + min(COOLDOWN_MAX_S, COOLDOWN_START_S * (2 ** k))


def get_json(name: str, url: str, params: dict, timeout: float = 6.0, retries: int = 1,
             budget: RateBudget = None, weight: float = 1.0, budget_wait_s: float = 25.0):
    s = _src(name)
    now = time.time()
    if s["forced_offline"]:
        raise SourceUnavailable(f"{name}: offline (simulated outage)")
    if now < s["rate_limited_until"]:
        raise SourceUnavailable(f"{name}: rate limited by provider for {s['rate_limited_until'] - now:.0f}s more")
    if now < s["blocked_until"]:
        raise SourceUnavailable(f"{name}: circuit open for {s['blocked_until'] - now:.0f}s after failures")

    last_exc, status, retry_after = None, None, None
    for attempt in range(retries + 1):
        if budget is not None:
            budget.acquire(weight, budget_wait_s)   # raises BudgetExceeded (not a provider failure)
        try:
            with _lock:
                s["calls"] += 1
            resp = _session.get(url, params=params, timeout=timeout)
            status = resp.status_code
            if status == 429:
                ra = resp.headers.get("Retry-After")
                retry_after = float(ra) if ra and ra.replace(".", "", 1).isdigit() else None
                raise requests.exceptions.HTTPError(f"429 Too Many Requests ({_reason(resp)})", response=resp)
            resp.raise_for_status()
            data = resp.json()
            with _lock:
                s["last_success"] = time.time()
                s["consecutive_failures"] = 0
                s["blocked_until"] = 0.0
                s["last_error"] = None
                s["last_http_status"] = status
            return data
        except Exception as e:  # network, HTTP or JSON error
            last_exc = e
            transient = not isinstance(e, requests.exceptions.HTTPError) or (status is not None and status >= 500)
            if attempt < retries and transient:
                time.sleep(0.5 * (2 ** attempt))
                continue
            break
    _record_failure(s, last_exc, status, retry_after)
    raise SourceUnavailable(f"{name}: {redact(last_exc)}")


def get_text(name: str, url: str, params: dict = None, timeout: float = 15.0, retries: int = 1):
    """Same resilience as get_json for text resources (RSS, CSV)."""
    s = _src(name)
    now = time.time()
    if s["forced_offline"]:
        raise SourceUnavailable(f"{name}: offline (simulated outage)")
    if now < s["blocked_until"]:
        raise SourceUnavailable(f"{name}: circuit open for {s['blocked_until'] - now:.0f}s after failures")
    last_exc, status = None, None
    for attempt in range(retries + 1):
        try:
            with _lock:
                s["calls"] += 1
            resp = _session.get(url, params=params, timeout=timeout, headers={"User-Agent": "Varuna-prototype/2.2"})
            status = resp.status_code
            resp.raise_for_status()
            with _lock:
                s.update(last_success=time.time(), consecutive_failures=0, blocked_until=0.0, last_error=None,
                         last_http_status=status)
            return resp.text
        except Exception as e:
            last_exc = e
            transient = not isinstance(e, requests.exceptions.HTTPError) or (status is not None and status >= 500)
            if attempt < retries and transient:
                time.sleep(0.5 * (2 ** attempt))
                continue
            break
    _record_failure(s, last_exc, status)
    raise SourceUnavailable(f"{name}: {redact(last_exc)}")


def _reason(resp):
    try:
        j = resp.json()
        return str(j.get("reason") or j)[:120]
    except ValueError:
        return resp.text[:120]


def _iso(ts):
    return datetime.fromtimestamp(ts, timezone.utc).isoformat() if ts else None


def status(name: str, demo: bool = False, max_fresh_s: float = 3600.0) -> dict:
    s = _src(name)
    now = time.time()
    if demo:
        mode = "DEMO"
    elif s["forced_offline"]:
        mode = "OFFLINE"
    elif now < s["rate_limited_until"]:
        mode = "RATE_LIMITED"
    elif s["last_success"] and (not s["last_failure"] or s["last_success"] >= s["last_failure"]):
        mode = "LIVE"
    elif s["last_success"] and now - s["last_success"] < max_fresh_s:
        mode = "DEGRADED"      # recent failures, but recent data exists
    elif s["last_failure"]:
        mode = "OFFLINE"
    else:
        mode = "IDLE"          # not used yet
    return {
        "source": name,
        "mode": mode,
        "served_from": s["served_from"],
        "last_success_utc": _iso(s["last_success"]),
        "last_failure_utc": _iso(s["last_failure"]),
        "freshness_s": round(now - s["last_success"], 1) if s["last_success"] else None,
        "last_error": s["last_error"],
        "last_http_status": s["last_http_status"],
        "circuit_open_s": round(max(0.0, s["blocked_until"] - now), 1),
        "rate_limited_s": round(max(0.0, s["rate_limited_until"] - now), 1),
        "forced_offline": s["forced_offline"],
        "calls": s["calls"],
        "failures": s["failures"],
    }
