"""HMAC signing shared by the webhook receiver and the portal simulator."""
import hashlib
import hmac
import time


def sign(secret: str, timestamp: str, body: bytes) -> str:
    message = timestamp.encode() + b"." + body
    return hmac.new(secret.encode(), message, hashlib.sha256).hexdigest()


def check(secret: str, timestamp: str | None, signature: str | None, body: bytes,
          max_age: int, now: float | None = None) -> str | None:
    """Return None when valid, otherwise a short reason."""
    if not timestamp or not signature:
        return "missing signature headers"
    try:
        ts = int(timestamp)
    except ValueError:
        return "timestamp is not a Unix time"
    now = time.time() if now is None else now
    if abs(now - ts) > max_age:
        return "timestamp is too old"
    expected = sign(secret, timestamp, body)
    if not hmac.compare_digest(expected, signature.strip().lower()):
        return "signature does not match"
    return None
