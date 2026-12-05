import os
import redis
from flask import Flask, jsonify

app = Flask(__name__)
r = redis.Redis(host="redis-store", port=6379, decode_responses=True)

def get_secret():
    secret_path = "/run/secrets/billing_key"
    if os.path.exists(secret_path):
        with open(secret_path) as f:
            return f.read().strip()
    return os.environ.get("BILLING_API_KEY", "MISSING")

@app.route("/health")
def health():
    r.ping()
    return "OK", 200

@app.route("/billing")
def billing():
    count = r.incr("invoices_processed")
    key = get_secret()
    return jsonify({
        "service": "billing-worker",
        "invoices_processed": count,
        "key_suffix": f"...{key[-4:]}"
    })

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000)
