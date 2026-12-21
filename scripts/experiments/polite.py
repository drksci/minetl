"""Experimental (not wired into the pipeline). Polite cached GET: one request at a time per host,
a few seconds apart, responses cached on disk so a rerun makes no requests."""
import hashlib, json, os, time, urllib.parse, urllib.request, urllib.error

CACHE = os.environ.get("AMA_EXP_CACHE", "/private/tmp/claude-501/s/839328701360/scratchpad/cache")
UA = "ama-research/0.1 (open-data research; polite, cached, one request at a time)"
GAP = float(os.environ.get("AMA_EXP_GAP", "2.5"))
_last = {}
STATS = {"requests": 0, "cached": 0, "bytes": 0, "seconds": 0.0}


def get(url, params=None, timeout=60, binary=False, retries=1):
    if params:
        url = url + ("&" if "?" in url else "?") + urllib.parse.urlencode(params)
    key = hashlib.sha256(url.encode()).hexdigest()[:24]
    path = os.path.join(CACHE, key)
    if os.path.exists(path):
        STATS["cached"] += 1
        raw = open(path, "rb").read()
        meta = json.load(open(path + ".meta"))
        return meta["status"], (raw if binary else raw.decode("utf-8", "replace"))
    host = urllib.parse.urlsplit(url).netloc
    wait = GAP - (time.time() - _last.get(host, 0))
    if wait > 0:
        time.sleep(wait)
    status, raw = 0, b""
    for attempt in range(retries + 1):
        t0 = time.time()
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "*/*"})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                status, raw = r.status, r.read()
            break
        except urllib.error.HTTPError as e:
            status, raw = e.code, e.read()[:2000]
            break
        except Exception as e:  # network error: one retry later
            status, raw = 0, str(e).encode()
            time.sleep(5)
    _last[host] = time.time()
    STATS["requests"] += 1
    STATS["bytes"] += len(raw)
    STATS["seconds"] += time.time() - t0
    os.makedirs(CACHE, exist_ok=True)
    open(path, "wb").write(raw)
    json.dump({"url": url, "status": status}, open(path + ".meta", "w"))
    return status, (raw if binary else raw.decode("utf-8", "replace"))


def getj(url, params=None, **kw):
    s, t = get(url, params, **kw)
    try:
        return s, json.loads(t)
    except Exception:
        return s, None
