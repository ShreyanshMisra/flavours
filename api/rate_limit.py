"""
Shared rate limiter.

One Limiter instance for the whole app, registered on app.state and used by
every router. (Previously each route module built its own Limiter, so limits
were tracked in separate, unconnected stores.) Limits are per endpoint, per
client IP.

The client IP comes from request.client, so behind a reverse proxy (Render)
uvicorn must run with --proxy-headers --forwarded-allow-ips='*'; otherwise
every visitor shares the proxy's IP and one bucket.
"""

from slowapi import Limiter
from slowapi.util import get_remote_address

DEFAULT_LIMIT = "120/minute"

limiter = Limiter(key_func=get_remote_address)
