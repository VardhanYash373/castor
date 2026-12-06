from flask import jsonify

from src import config, db


def check(subject, limit, cost=1):
    return db.rate_limit_hit(subject, limit, cost, config.RATE_WINDOW)


def add_headers(resp, info):
    resp.headers["X-RateLimit-Limit"] = str(info["limit"])
    resp.headers["X-RateLimit-Remaining"] = str(info["remaining"])
    resp.headers["X-RateLimit-Reset"] = str(info["reset"])
    return resp


def deny(info):
    if info["cost"] > info["limit"]:
        message = (
            f"This request needs {info['cost']} units but the limit is "
            f"{info['limit']} per {config.RATE_WINDOW} seconds."
        )
    else:
        message = f"Rate limit exceeded. Try again in {info['retry_after']} seconds."
    resp = jsonify({"error": message, "retry_after": info["retry_after"]})
    resp.status_code = 429
    resp.headers["Retry-After"] = str(info["retry_after"])
    return add_headers(resp, info)
