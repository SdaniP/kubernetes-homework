import os
import time
import socket
import logging
from concurrent.futures import ThreadPoolExecutor, as_completed
import requests
from flask import Flask, jsonify, request

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s"
)
logger = logging.getLogger(__name__)

app = Flask(__name__)
APP_VERSION = os.getenv("APP_VERSION", "1.0")


def calculate_primes(duration_seconds: float) -> int:
    end_time = time.time() + duration_seconds
    count = 0
    num = 2
    while time.time() < end_time:
        is_prime = True
        limit = int(num ** 0.5) + 1
        for i in range(2, limit):
            if num % i == 0:
                is_prime = False
                break
        if is_prime:
            count += 1
        num += 1
    return count


@app.route("/api/message", methods=["GET"])
def get_message():
    return jsonify({
        "message": os.getenv("CUSTOM_MESSAGE", "Hello from Python! v2.0"),
        "application": "Kubernetes homework"
    })


@app.route("/api/info", methods=["GET"])
def get_info():
    return jsonify({
        "hostname": socket.gethostname(),
        "version": APP_VERSION
    })


@app.route("/api/compute", methods=["GET"])
def compute():
    try:
        seconds = float(request.args.get("seconds", 5))
    except ValueError:
        seconds = 5.0

    # Maximum 15 másodperces korlát a kiírás szerint
    seconds = max(0.1, min(seconds, 15.0))

    start = time.time()
    result = calculate_primes(seconds)
    elapsed = round(time.time() - start, 2)

    return jsonify({
        "hostname": socket.gethostname(),
        "execution time": elapsed,
        "calculation": "prime numbers",
        "result": result
    })


@app.route("/health", methods=["GET"])
def health():
    return jsonify({"status": "healthy"}), 200


def send_single_request(url: str, duration: int):
    try:
        resp = requests.get(f"{url}/api/compute", params={"seconds": duration}, timeout=20)
        resp.raise_for_status()
        data = resp.json()
        logger.info(
            "OK -> host=%s | time=%ss | primes=%s",
            data.get("hostname"),
            data.get("execution time"),
            data.get("result")
        )
    except Exception as exc:
        logger.error("HIBA a kérés során (%s): %s", url, exc)


def run_load_generator():
    backend_url = os.getenv("BACKEND_URL", "http://python-backend:5000").rstrip("/")
    interval = float(os.getenv("REQUEST_INTERVAL", "1"))
    duration = int(os.getenv("COMPUTE_DURATION", "5"))
    concurrency = int(os.getenv("CONCURRENT_REQUESTS", "3"))

    logger.info(
        "Load generator indítása: URL=%s, interval=%ss, duration=%ss, concurrency=%d",
        backend_url, interval, duration, concurrency
    )

    while True:
        with ThreadPoolExecutor(max_workers=concurrency) as executor:
            futures = [
                executor.submit(send_single_request, backend_url, duration)
                for _ in range(concurrency)
            ]
            for _ in as_completed(futures):
                pass
        time.sleep(interval)


if __name__ == "__main__":
    mode = os.getenv("APP_MODE", "server").strip().lower()
    if mode == "load-generator":
        run_load_generator()
    else:
        app.run(host="0.0.0.0", port=5000)
