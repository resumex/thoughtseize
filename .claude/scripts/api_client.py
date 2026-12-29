"""Shared HTTP client for the card scripts: per-site rate limits, a 24-hour cache, headers.

Import it; don't run it. Every request to Scryfall, EDHRec and Commander Spellbook goes
through get_json(). Rate limits are shared by all running scripts (a lock file per site),
so parallel agents together stay under one limit. Cached answers cost no request.

Cache and lock files: $XDG_CACHE_HOME/mtg-deck-scripts (default ~/.cache/mtg-deck-scripts).
Delete that folder to force fresh data.
"""

import hashlib
import json
import os
import subprocess
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import urlsplit

try:
    import fcntl
except ImportError:  # Windows
    fcntl = None
    import msvcrt

CACHE_DIR = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache") / "mtg-deck-scripts"
CACHE_TTL = 24 * 3600
# Generic on purpose: no user or project details go to outside services
HEADERS = ["User-Agent: mtg-deck-scripts/1.0", "Accept: application/json;q=0.9,*/*;q=0.8"]

# Minimum seconds between requests to a site
INTERVALS = {
    "api.scryfall.com": 0.55,               # published limit: 2/s for search, named and collection
    "json.edhrec.com": 0.2,                 # no published limit
    "backend.commanderspellbook.com": 0.5,  # "use it reasonably", no number given
}
DEFAULT_INTERVAL = 1.0
RATE_LIMIT_WAIT = 60
ATTEMPTS = 3


@contextmanager
def _locked(path):
    """Hold an exclusive lock on path, across threads and processes."""
    with open(path, "a+b") as f:
        if fcntl:
            fcntl.flock(f, fcntl.LOCK_EX)
            yield  # closing the file releases the lock
            return
        while True:
            try:
                f.seek(0)
                msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
                break
            except OSError:
                time.sleep(0.02)
        try:
            yield
        finally:
            f.seek(0)
            msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)


def _reserve(host, extra=0.0):
    """Claim the site's next free slot and return how long to wait for it.

    With extra, push every later request (from any script) back by that many seconds.
    """
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    # ":" (a port number) isn't allowed in Windows file names
    slot_file = CACHE_DIR / f"{host.replace(':', '_')}.slot"
    with _locked(slot_file.with_suffix(".lock")):
        try:
            next_free = float(slot_file.read_text())
        except (OSError, ValueError):
            next_free = 0.0
        now = time.time()
        slot = max(now, next_free)
        slot_file.write_text(repr(
            max(next_free, now + extra) if extra else slot + INTERVALS.get(host, DEFAULT_INTERVAL)))
    return slot - now


def _cache_path(key):
    digest = hashlib.sha256(key.encode()).hexdigest()
    return CACHE_DIR / digest[:2] / f"{digest}.json"


def cache_get(key):
    path = _cache_path(key)
    try:
        if time.time() - path.stat().st_mtime > CACHE_TTL:
            path.unlink(missing_ok=True)
            return None
        return json.loads(path.read_text())
    except (OSError, ValueError):
        return None


def cache_put(key, value):
    path = _cache_path(key)
    path.parent.mkdir(parents=True, exist_ok=True)
    # Write then rename, so a parallel reader never sees half a file
    fd, tmp = tempfile.mkstemp(dir=path.parent)
    with os.fdopen(fd, "w") as f:
        json.dump(value, f)
    try:
        os.replace(tmp, path)
    except PermissionError:  # Windows: another script has the entry open; skip caching it
        os.unlink(tmp)


def get_json(url, body=None):
    """(status, data). GET, or POST when body is given.

    data is None if the response wasn't JSON; status is 0 if the request itself failed.
    """
    host = urlsplit(url).netloc
    payload = json.dumps(body) if body is not None else None
    key = f"{url}\n{payload or ''}"
    cached = cache_get(key)
    if cached:
        return cached["status"], cached["data"]

    cmd = ["curl", "-s", "-m", "30", "-w", "\n%{http_code}"]
    for h in HEADERS:
        cmd += ["-H", h]
    if payload is not None:
        cmd += ["-H", "Content-Type: application/json", "--data-binary", "@-"]

    status, data = 0, None
    for attempt in range(ATTEMPTS):
        time.sleep(_reserve(host))
        r = subprocess.run(cmd + [url], input=payload, capture_output=True, encoding="utf-8")
        text, _, code = r.stdout.rpartition("\n")
        status = int(code) if code.isdigit() else 0
        try:
            data = json.loads(text)
        except json.JSONDecodeError:
            data = None
        if status == 429:
            _reserve(host, extra=RATE_LIMIT_WAIT)
            continue
        if status == 0 or status >= 500 or (status == 200 and data is None):
            time.sleep(2 * (attempt + 1))
            continue
        break

    # EDHRec answers 403 for a page that doesn't exist; elsewhere a 403 may be a block
    if (status == 200 and data is not None) or status == 404 or (status == 403 and host == "json.edhrec.com"):
        cache_put(key, {"status": status, "data": data})
    return status, data
