import os
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, Header, HTTPException, Request, status
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles

import modules.db as db

# Subaddress must be defined in the format <ADDRESS></SUBADDRESS>
# gul.uc3m.es</jornadas>
SITE_SUBADDRESS = os.environ.get("GUL_SUBADDRESS", "")

# Token that grants access to the dashboard API protected endpoint
API_TOKEN = os.environ.get("GUL_API_TOKEN", "")


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Ran at startup
    # ----------------------------------
    # DB handler object, kept on app.state so endpoints can reach it
    # through request.app.state
    # https://fastapi.tiangolo.com/advanced/events/#lifespan
    app.state.dbHandler = db.DbHandler("event.db")

    # TODO: REMOVE
    print(API_TOKEN)

    # https://fastapi.tiangolo.com/advanced/events/#async-context-manager
    yield

    # Ran at shutdown
    # ----------------------------------
    # Clean up DB connection
    app.state.dbHandler.close()


# FastAPI object
app = FastAPI(lifespan=lifespan)


def _bearer_token(authorization: str | None) -> str | None:
    """
    Extracts the token from an 'Authorization: Bearer <token>' header value.
    Returns None if the header is missing or not a well-formed Bearer scheme.
    """
    if not authorization:
        return None
    scheme, _, token = authorization.partition(" ")
    if scheme.lower() != "bearer" or not token:
        return None
    return token


def require_session(authorization: str | None = Header(default=None)):
    """
    Dependency used by every protected endpoint: reads the token the frontend
    sends in the 'Authorization: Bearer <token>' header and rejects the call
    if it does not match API_TOKEN.

    https://fastapi.tiangolo.com/tutorial/dependencies/
    https://fastapi.tiangolo.com/tutorial/header-params/
    https://fastapi.tiangolo.com/reference/exceptions/ (HTTPException)
    """
    token = _bearer_token(authorization)

    if not API_TOKEN or token != API_TOKEN:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or missing session token",
        )


# NOTE: declared before /token/{token} so "verify" is not captured
# as a path parameter (routes match in declaration order)
# https://fastapi.tiangolo.com/tutorial/path-params/#order-matters
@app.get(SITE_SUBADDRESS + "/token/verify")
async def verify_token(authorization: str | None = Header(default=None)):
    """Tells the frontend whether the token it sends grants dashboard access."""
    token = _bearer_token(authorization)
    return {"valid": bool(API_TOKEN) and token == API_TOKEN}


@app.get(SITE_SUBADDRESS + "/token/{token}")
async def deliver_token(token: str):
    # Entry link: hand the token to the frontend via the URL fragment, which
    # the browser keeps client-side (never sent to the server). The dashboard
    # JS reads it, stores it, and sends it back as an Authorization header.
    # https://fastapi.tiangolo.com/advanced/custom-response/#redirectresponse
    return RedirectResponse(
        url=SITE_SUBADDRESS + "/api/#token=" + token, status_code=303
    )


@app.post(SITE_SUBADDRESS + "/api/users/register")
async def register_user(request: Request, _: None = Depends(require_session)):
    """
    Stores a user and their event registrations through
    DbHandler.register_usr(name, email, eventsIds).

    Expected JSON body: {"name": str, "email": str, "events": [int, ...]}
    https://fastapi.tiangolo.com/reference/request/ (Request.json)
    """
    try:
        payload = await request.json()
    except ValueError:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Request body must be valid JSON",
        )

    name = payload.get("name", "").strip()
    email = payload.get("email", "").strip()
    events = payload.get("events", [])

    if not name or not email or not isinstance(events, list):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Body must contain 'name', 'email' and an 'events' list",
        )

    try:
        eventsIds = [int(eventId) for eventId in events]
    except (TypeError, ValueError):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="'events' must be a list of integer event IDs",
        )

    request.app.state.dbHandler.register_usr(name, email, eventsIds)

    return {"name": name, "email": email, "events": eventsIds}


@app.get(SITE_SUBADDRESS + "/api/events/{event_id}/registrations/count")
async def registered_count(
    event_id: int, request: Request, _: None = Depends(require_session)
):
    """
    Recovers the number of users registered to an event through
    DbHandler.retrieve_num_registered(eventId).

    https://fastapi.tiangolo.com/tutorial/path-params/
    """
    count = request.app.state.dbHandler.retrieve_num_registered(event_id)
    return {"event_id": event_id, "registered": count}


@app.get(SITE_SUBADDRESS + "/api/events/{event_id}/registrations")
async def registered_users(
    event_id: int,
    request: Request,
    offset: int = 0,
    limit: int = 20,
    _: None = Depends(require_session),
):
    """
    Recovers the paginated list of users registered to an event through
    DbHandler.retrieve_usrs_registered(eventId, offset, numElements).

    https://fastapi.tiangolo.com/tutorial/query-params/
    """
    rows = request.app.state.dbHandler.retrieve_usrs_registered(event_id, offset, limit)
    return {
        "event_id": event_id,
        "offset": offset,
        "limit": limit,
        "users": [{"name": name, "email": email} for name, email in rows],
    }


# Landing site: serves api/index.html (and its static assets) at /api/.
# Mounted last so the /api/... endpoints above take precedence.
# https://fastapi.tiangolo.com/tutorial/static-files/ (app.mount + StaticFiles)
app.mount(SITE_SUBADDRESS + "/api", StaticFiles(directory="api", html=True), name="api")
