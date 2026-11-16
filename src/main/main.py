import os
import secrets
from contextlib import asynccontextmanager
from typing import Annotated

import jwt
import uvicorn
from fastapi import Cookie, Depends, FastAPI, HTTPException, Request, status
from fastapi.responses import RedirectResponse
from fastapi.security import HTTPBasic, HTTPBasicCredentials

from .modules import db


def run_project():
    uvicorn.run("main.main:app", host="0.0.0.0", port=8000, reload=True)


# Subaddress must be defined in the format <ADDRESS></SUBADDRESS>
# gul.uc3m.es</jornadas>
SITE_SUBADDRESS = os.environ.get("GUL_SUBADDRESS", "")
# Token that grants access to the dashboard API protected endpoint
API_USR = os.environ.get("GUL_API_USER", "")
API_PWD = os.environ.get("GUL_API_PWD", "")
# Max workers for the backend API
API_WORKERS = int(os.environ.get("MAX_WORKERS", "100"))

# JWT Configuration
JWT_SECRET = secrets.token_hex(32)
JWT_ALGORITHM = "HS256"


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

    print("[ LOG ] Token granted to admin client")

    return response


@app.post("/api/events/register")
async def register_user(request: Request):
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
    except TypeError, ValueError:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="'events' must be a list of integer event IDs",
        )

    request.app.state.dbHandler.register_usr(name, email, eventsIds)

    return {"name": name, "email": email, "events": eventsIds}


@app.get("/api/events/{event_id}/count")
async def registered_count(
    request: Request,
    event_id: int,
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
async def registered_users(
    request: Request,
    event_id: int,
    offset: int = 0,
    limit: int = 10,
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
async def get_events(request: Request):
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
