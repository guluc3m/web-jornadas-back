import os

from fastapi import FastAPI, Request, Response
from fastapi.responses import RedirectResponse

import modules.db as db

# Subaddress must be defined in the format <ADDRESS></SUBADDRESS>
# gul.uc3m.es</jornadas>
SITE_SUBADDRESS = os.environ.get("GUL_SUBADDRESS", "")

# FastAPI object
app = FastAPI()
app.frontend(SITE_SUBADDRESS + "/api", directory="api")

# DB handler object
dbHandler = db.DbHandler("event.db")


@app.get(SITE_SUBADDRESS + "/token/{token}")
async def get_cookie(token: str, response: Response):
    response.set_cookie(key="session_token", value=token)
    return RedirectResponse(url="/api", status_code=303)


@app.get(SITE_SUBADDRESS + "/token")
async def root(request: Request):
    session_token = request.cookies.get("session_token")
    return {"stored_token": session_token if session_token else ""}
