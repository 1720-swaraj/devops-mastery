from pathlib import Path
from flask import Flask
import redis

app = Flask(__name__)

SECRET_PATH = Path("/run/secrets/app_token")

# Connect to the Redis service using Docker Compose's internal DNS hostname
r = redis.Redis(
    host="redis",
    port=6379,
    decode_responses=True,
    socket_connect_timeout=2,
)


def get_masked_token() -> str:
    try:
        token = SECRET_PATH.read_text(encoding="utf-8").strip()
        if not token:
            return "(empty)"
        return f"...{token[-4:]}"
    except FileNotFoundError:
        return "(missing)"


@app.route("/health")
def health():
    try:
        if r.ping():
            return "OK", 200
        return "Redis ping failed", 500
    except redis.RedisError as e:
        return f"Redis error: {e}", 500


@app.route("/")
def index():
    try:
        hits = r.incr("hits")
        masked_token = get_masked_token()
        return f"Visit count: {hits} | Token: {masked_token}\n", 200
    except redis.RedisError as e:
        return f"Redis error: {e}", 500


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000)
