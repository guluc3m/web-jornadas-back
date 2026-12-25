import json
import os
import re
import secrets
import threading
import time
from collections import deque
from contextlib import asynccontextmanager
from typing import Annotated

import jwt
import uvicorn
import sys
from fastapi import Cookie, Depends, FastAPI, HTTPException, Path, Request, status
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import RedirectResponse
from fastapi.security import HTTPBasic, HTTPBasicCredentials

from .modules import db


def run_project():
    reload_enabled = os.environ.get("GUL_RELOAD", "0").strip().lower() in {
        "1",
        "true",
        "yes",
        "on",
    }
    uvicorn.run("main.main:app", host="0.0.0.0", port=8000, reload=reload_enabled)


# Subaddress must be defined in the format <ADDRESS></SUBADDRESS>
# gul.uc3m.es</jornadas>
SITE_SUBADDRESS = os.environ.get("GUL_SUBADDRESS", "")
# Token that grants access to the dashboard API protected endpoint
API_USR = os.environ.get("GUL_API_USER", "")
API_PWD = os.environ.get("GUL_API_PWD", "")
if len(API_USR) or len(API_PWD) == 0:
    print("[ ERROR ] API user/password unset, exiting. See `GUL_API_*`", file=sys.stderr)

# Max workers for the backend API
API_WORKERS = int(os.environ.get("MAX_WORKERS", "100"))

# JWT Configuration
JWT_SECRET = secrets.token_hex(32)
JWT_ALGORITHM = "HS256"

# Public registration input and abuse limits
MAX_REGISTRATION_BODY_BYTES = 16 * 1024
MAX_NAME_LENGTH = 200
MAX_EMAIL_LENGTH = 254
MAX_EVENTS_PER_REGISTRATION = 50
MAX_EVENT_ID = 1000
EMAIL_PATTERN = re.compile(r"^[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}$")


def _env_positive_int(name: str, default: int) -> int:
    try:
        return max(1, int(os.environ.get(name, str(default))))
    except ValueError:
        return default


def _env_positive_float(name: str, default: float) -> float:
    try:
        return max(1.0, float(os.environ.get(name, str(default))))
    except ValueError:
        return default


REGISTER_RATE_LIMIT = _env_positive_int("GUL_REGISTER_RATE_LIMIT", 30)
REGISTER_RATE_WINDOW = _env_positive_float("GUL_REGISTER_RATE_WINDOW", 60.0)


class SlidingWindowRateLimiter:
    """Small bounded in-memory per-client rate limiter."""

    def __init__(
        self, max_requests: int, window_seconds: float, max_keys: int = 4096
    ):
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self.max_keys = max_keys
        self._hits: dict[str, deque[float]] = {}
        self._lock = threading.Lock()
        self._last_cleanup = time.monotonic()

    def allow(self, key: str) -> bool:
        now = time.monotonic()
        cutoff = now - self.window_seconds
        with self._lock:
            should_cleanup = (
                now - self._last_cleanup >= self.window_seconds
                or (key not in self._hits and len(self._hits) >= self.max_keys)
            )
            if should_cleanup:
                self._cleanup(cutoff)
                self._last_cleanup = now
                if key not in self._hits and len(self._hits) >= self.max_keys:
                    return False

            hits = self._hits.get(key)
            if hits is None:
                hits = deque()
                self._hits[key] = hits

            while hits and hits[0] <= cutoff:
                hits.popleft()

            if len(hits) >= self.max_requests:
                return False

            hits.append(now)
            return True

    def _cleanup(self, cutoff: float) -> None:
        for key in list(self._hits):
            hits = self._hits[key]
            while hits and hits[0] <= cutoff:
                hits.popleft()
            if not hits:
                del self._hits[key]


registration_rate_limiter = SlidingWindowRateLimiter(
    REGISTER_RATE_LIMIT, REGISTER_RATE_WINDOW
)


async def _read_limited_json(request: Request, max_bytes: int):
    """Reads and parses a JSON body while enforcing a maximum byte size."""
    content_length = request.headers.get("content-length")
    if content_length is not None:
        try:
            declared_length = int(content_length)
        except ValueError:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid Content-Length header",
            ) from None
        if declared_length < 0:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid Content-Length header",
            )
        if declared_length > max_bytes:
            raise HTTPException(
                status_code=status.HTTP_413_CONTENT_TOO_LARGE,
                detail="Request body is too large",
            )

    body = bytearray()
    async for chunk in request.stream():
        if len(body) + len(chunk) > max_bytes:
            raise HTTPException(
                status_code=status.HTTP_413_CONTENT_TOO_LARGE,
                detail="Request body is too large",
            )
        body.extend(chunk)

    try:
        return json.loads(bytes(body))
    except (ValueError, UnicodeDecodeError):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Request body must be valid JSON",
        ) from None


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Ran at startup
    # ----------------------------------
    # DB handler object, kept on app.state so endpoints can reach it
    # through request.app.state
    # https://fastapi.tiangolo.com/advanced/events/#lifespan
    app.state.dbHandler = db.DbHandler("event.db", API_WORKERS)

    # Save config file with the subaddress on all subaddresses
    subaddresses = ["api", "register"]
    config_dir = "static/js"

    config_file_paths = [f"{addr}/{config_dir}/config.js" for addr in subaddresses]

    for addr in config_file_paths:
        with open(addr, "w", encoding="utf-8") as f:
            f.write(f'window.APP_CONFIG = {{ subaddress: "{SITE_SUBADDRESS}" }};\n')

        print(f"[ INFO ] Generated configs with subaddress: '{SITE_SUBADDRESS}'")

    # https://fastapi.tiangolo.com/advanced/events/#async-context-manager
    yield

    # Ran at shutdown
    # ----------------------------------
    # Clean up DB connection
    app.state.dbHandler.close()


# FastAPI object
app = FastAPI(lifespan=lifespan, root_path=SITE_SUBADDRESS)
app.frontend("/api", directory="api")
app.frontend("/register", directory="register")

# JWT emision required object
security = HTTPBasic()


def verify_jwt_cookie(session_token: Annotated[str | None, Cookie()] = None):
    """
    FastAPI dependency that extracts the JWT from the cookie, decodes it,
    and verifies its validity. Raises 403 if invalid or missing.
    """
    if not session_token:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Missing session token.",
        )
    try:
        payload = jwt.decode(session_token, JWT_SECRET, algorithms=[JWT_ALGORITHM])
        return payload
    except jwt.PyJWTError:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Invalid or expired session token.",
        )


@app.get("/token")
async def deliver_token(credentials: Annotated[HTTPBasicCredentials, Depends(security)]):
    """
    Triggers a native browser prompt asking for password credentials.
    Generates a JWT cookie upon valid authentication and redirects to /api.
    """
    is_login_valid = secrets.compare_digest(
        credentials.username, API_USR
    ) and secrets.compare_digest(credentials.password, API_PWD)

    if not is_login_valid:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect password",
            # This header forces the browser to display the native login modal
            headers={"WWW-Authenticate": "Basic"},
        )

    # Generate JWT payload
    jwt_payload = {"sub": credentials.username}
    jwt_token = jwt.encode(jwt_payload, JWT_SECRET, algorithm=JWT_ALGORITHM)

    # Redirect to /api with HTTP-only JWT cookie
    response = RedirectResponse(url="/api", status_code=status.HTTP_303_SEE_OTHER)
    response.set_cookie(key="session_token", value=jwt_token, httponly=True)

    print("[ INFO ] Token granted to admin client")

    return response


@app.post("/api/events/register")
async def register_user(request: Request):
    """
    Stores a user and their event registrations through
    DbHandler.register_usr(name, email, eventsIds).

    Expected JSON body: {"name": str, "email": str, "events": [int, ...]}
    """
    client_host = request.client.host if request.client else "unknown"
    if not registration_rate_limiter.allow(client_host):
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many registration attempts, please try again later",
            headers={"Retry-After": str(int(REGISTER_RATE_WINDOW))},
        )

    payload = await _read_limited_json(request, MAX_REGISTRATION_BODY_BYTES)

    if not isinstance(payload, dict):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Request body must be a JSON object",
        )

    name = payload.get("name")
    email = payload.get("email")
    events = payload.get("events")

    if (
        not isinstance(name, str)
        or not isinstance(email, str)
        or not isinstance(events, list)
    ):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Body must contain 'name', 'email' and an 'events' list",
        )

    name = name.strip()
    email = email.strip()

    if not name or not email:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Body must contain non-empty 'name' and 'email'",
        )

    if len(name) > MAX_NAME_LENGTH:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"'name' must be at most {MAX_NAME_LENGTH} characters",
        )

    if len(email) > MAX_EMAIL_LENGTH or not EMAIL_PATTERN.fullmatch(email):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="'email' must be a valid email address",
        )

    if len(events) > MAX_EVENTS_PER_REGISTRATION:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"'events' must contain at most {MAX_EVENTS_PER_REGISTRATION} entries",
        )

    eventsIds = []
    seen_event_ids = set()
    for eventId in events:
        if isinstance(eventId, bool) or not isinstance(eventId, int):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="'events' must be a list of integer event IDs",
            )
        if eventId < 0 or eventId > MAX_EVENT_ID:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Event IDs must be between 0 and {MAX_EVENT_ID}",
            )
        if eventId not in seen_event_ids:
            seen_event_ids.add(eventId)
            eventsIds.append(eventId)

    success = await run_in_threadpool(
        request.app.state.dbHandler.register_usr, name, email, eventsIds
    )
    if not success:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Registration could not be processed, please try again later",
        )

    return {"name": name, "email": email, "events": eventsIds}


@app.get("/api/events/{event_id}/count")
def registered_count(
    request: Request,
    event_id: Annotated[int, Path(ge=0)],
    session_token: Annotated[str | None, Cookie()] = None,
):
    """
    Recovers the number of users registered to an event through
    DbHandler.retrieve_num_registered(eventId).

    https://fastapi.tiangolo.com/tutorial/path-params/
    """
    verify_jwt_cookie(session_token)

    count = request.app.state.dbHandler.retrieve_num_registered(event_id)
    return {"event_id": event_id, "registered": count}


@app.get("/api/events/{event_id}/registrations/{offset}/{limit}")
def registered_users(
    request: Request,
    event_id: Annotated[int, Path(ge=0)],
    offset: Annotated[int, Path(ge=0)],
    limit: Annotated[int, Path(ge=1, le=100)],
    session_token: Annotated[str | None, Cookie()] = None,
):
    """
    Recovers the paginated list of users registered to an event through
    DbHandler.retrieve_usrs_registered(eventId, offset, numElements).

    https://fastapi.tiangolo.com/tutorial/query-params/
    """
    verify_jwt_cookie(session_token)

    rows = request.app.state.dbHandler.retrieve_usrs_registered(event_id, offset, limit)
    return {
        "event_id": event_id,
        "offset": offset,
        "limit": limit,
        "users": [{"name": name, "email": email} for name, email in rows],
    }


@app.get("/api/events")
def get_events(request: Request):
    """
    Retrieves all available events from the database and formats them
    as a JSON array for the frontend to render dynamically.

    Returns: [EVENT_ID, TITLE, HOST, HOURS, DAY, PLACE]
    """
    events_data = request.app.state.dbHandler.retrieve_events()

    # Check for the fallback error tuple defined in the DB method
    if len(events_data) == 1 and events_data[0][0] == 0:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to retrieve events from the database.",
        )

    # Map the tuples to a dictionary
    events_json = [
        {
            "id": ev[0],
            "title": ev[1],
            "host": ev[2],
            "hours": ev[3],
            "day": ev[4],
            "place": ev[5],
        }
        for ev in events_data
    ]

    return {"events": events_json}
