"""Kubernetes homework - Python backend + load generator (one image, two modes).

APP_MODE=server          -> Flask API served by gunicorn on port 5000
APP_MODE=load-generator  -> sends batches of requests to BACKEND_URL/api/compute
"""
import logging
import math
import os
import socket
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed

from flask import Flask, jsonify, request

# --- Change these two lines for the rolling-update experiment (image 2.0) ---
APP_VERSION = "2.0"
MESSAGE = "Hello from Python v2!"
# -----------------------------------------------------------------------------

APPLICATION_NAME = "Kubernetes homework"
MAX_COMPUTE_SECONDS = 15.0
DEFAULT_COMPUTE_SECONDS = 5.0

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
    stream=sys.stdout,
)

app = Flask(__name__)


def _is_prime(n: int) -> bool:
    if n < 2:
        return False
    if n % 2 == 0:
        return n == 2
    for d in range(3, math.isqrt(n) + 1, 2):
        if n % d == 0:
            return False
    return True


@app.get("/api/message")
def message():
    return jsonify(message=MESSAGE, application=APPLICATION_NAME)


@app.get("/api/info")
def info():
    return jsonify(hostname=socket.gethostname(), version=APP_VERSION)


@app.get("/api/compute")
def compute():
    raw = request.args.get("seconds", str(DEFAULT_COMPUTE_SECONDS))
    try:
        seconds = float(raw)
    except ValueError:
        return jsonify(error=f"invalid 'seconds' value: {raw!r}"), 400
    if not math.isfinite(seconds):
        return jsonify(error="'seconds' must be a finite number"), 400
    seconds = max(0.0, min(seconds, MAX_COMPUTE_SECONDS))

    start = time.perf_counter()
    primes_found = 0
    candidate = 2
    while time.perf_counter() - start < seconds:
        if _is_prime(candidate):
            primes_found += 1
        candidate += 1
    elapsed = time.perf_counter() - start

    return jsonify(
        hostname=socket.gethostname(),
        execution_time=round(elapsed, 2),
        requested_seconds=seconds,
        calculation="prime numbers",
        result=primes_found,
        largest_checked=candidate - 1,
    )


@app.get("/health")
def health():
    return jsonify(status="ok"), 200


# ----------------------------------------------------------------------------
# Load-generator mode
# ----------------------------------------------------------------------------
def _require_env(name: str) -> str:
    value = os.environ.get(name)
    if value is None or value.strip() == "":
        raise SystemExit(f"Missing required environment variable: {name}")
    return value.strip()


def run_load_generator() -> None:
    import requests  # only needed in this mode

    log = logging.getLogger("load-generator")
    backend_url = _require_env("BACKEND_URL").rstrip("/")
    interval = float(_require_env("REQUEST_INTERVAL"))
    duration = float(_require_env("COMPUTE_DURATION"))
    concurrency = int(_require_env("CONCURRENT_REQUESTS"))
    if concurrency < 1:
        raise SystemExit("CONCURRENT_REQUESTS must be >= 1")

    target = f"{backend_url}/api/compute"
    timeout = duration + 30  # compute time + queueing headroom
    log.info(
        "starting: target=%s interval=%ss duration=%ss concurrency=%d",
        target, interval, duration, concurrency,
    )

    def one_request(idx: int):
        t0 = time.perf_counter()
        resp = requests.get(target, params={"seconds": duration}, timeout=timeout)
        resp.raise_for_status()
        return idx, time.perf_counter() - t0, resp.json()

    batch = 0
    with ThreadPoolExecutor(max_workers=concurrency) as pool:
        while True:
            batch += 1
            futures = [pool.submit(one_request, i) for i in range(concurrency)]
            ok = 0
            for fut in as_completed(futures):
                try:
                    idx, took, body = fut.result()
                    ok += 1
                    log.info(
                        "batch=%d req=%d host=%s exec=%.2fs total=%.2fs result=%s",
                        batch, idx, body.get("hostname"), body.get("execution_time", 0),
                        took, body.get("result"),
                    )
                except requests.exceptions.RequestException as exc:
                    log.error("batch=%d request failed: %s", batch, exc)
                except Exception as exc:  # noqa: BLE001 - keep the loop alive
                    log.error("batch=%d unexpected error: %s", batch, exc)
            log.info("batch=%d done: %d/%d ok, sleeping %ss", batch, ok, concurrency, interval)
            time.sleep(interval)


def main() -> None:
    mode = os.environ.get("APP_MODE", "server").strip().lower()
    if mode == "server":
        workers = os.environ.get("GUNICORN_WORKERS", "2")
        threads = os.environ.get("GUNICORN_THREADS", "8")
        os.execvp("gunicorn", [
            "gunicorn", "app:app",
            "--bind", "0.0.0.0:5000",
            "--workers", workers,
            "--threads", threads,
            "--timeout", "60",
            "--access-logfile", "-",
        ])
    elif mode == "load-generator":
        run_load_generator()
    else:
        raise SystemExit(f"Unknown APP_MODE: {mode!r} (expected 'server' or 'load-generator')")


if __name__ == "__main__":
    main()
