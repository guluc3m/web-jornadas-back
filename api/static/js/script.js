/*
 * Dashboard logic for the GUL Jornadas API landing site.
 *
 * The page is served at <SUBADDRESS>/api/, so relative URLs resolve to:
 *   "../token/verify"                     -> GET  /token/verify
 *   "../token/<token>"                    -> GET  /token/{token}  (delivers the token)
 *   "users/register"                      -> POST /api/users/register
 *   "events/<id>/registrations"           -> GET  /api/events/{id}/registrations
 *   "events/<id>/registrations/count"     -> GET  /api/events/{id}/registrations/count
 *
 * Auth: the token is stored in localStorage and sent on every request as an
 * "Authorization: Bearer <token>" header. The backend rejects any request
 * whose header does not match its API token.
 */

const basePath = window.APP_CONFIG?.subaddress || "";

const show = (el) => el.classList.remove("hidden");
const hide = (el) => el.classList.add("hidden");
const get  = (id) => document.getElementById(id);

const TOKEN_KEY = cookieStore.getItem("session_token") || "";

async function checkSession() {
    // Every protected fetch must carry the token. The backend verifies it.
    try {
        const res = await fetch(
          "../token/verify", {
            headers: { Authorization: `Bearer ${access_token}` }
          }
        );

        const data = await res.json();
        return Boolean(data.valid_token);
    } catch (err) {
        console.error("Token verification failed:", err);
        return false;
    }
}

/* ------------------------------------------------------------------ */
/* Users panel: register a user to events                              */
/* ------------------------------------------------------------------ */

async function registerUser(event) {
    event.preventDefault();
    const result = get("register-result");
    result.textContent = "";

    const events = get("reg-events")
        .value.split(",")
        .map((part) => part.trim())
        .filter((part) => part.length > 0)
        .map(Number);

    if (events.some(Number.isNaN)) {
        result.textContent = "Event IDs must be numbers separated by commas.";
        return;
    }

    try {
        const res = await fetch("users/register", {
            method: "POST",
            headers: authHeaders({ "Content-Type": "application/json" }),
            body: JSON.stringify({
                name: get("reg-name").value.trim(),
                email: get("reg-email").value.trim(),
                events: events,
            }),
        });

        if (res.status === 401) return handleExpiredSession();

        if (!res.ok) {
            const err = await res.json();
            result.textContent = "Error: " + (err.detail || res.statusText);
            return;
        }

        const data = await res.json();
        result.textContent =
            "Registered " + data.email + " to events [" + data.events.join(", ") + "]";
        get("register-form").reset();
    } catch (err) {
        result.textContent = "Request failed: " + err;
    }
}

/* ------------------------------------------------------------------ */
/* Events panel: look up registrations                                 */
/* ------------------------------------------------------------------ */

async function lookupEvent(event) {
    event.preventDefault();
    const countEl = get("lookup-count");
    const table = get("lookup-table");
    const rows = get("lookup-rows");
    countEl.textContent = "";
    rows.innerHTML = "";
    hide(table);

    const eventId = get("lookup-event").value;
    const offset = get("lookup-offset").value || 0;
    const limit = get("lookup-limit").value || 20;

    try {
        const [countRes, listRes] = await Promise.all([
            fetch("events/" + eventId + "/registrations/count", {
                headers: authHeaders(),
            }),
            fetch(
                "events/" + eventId + "/registrations?offset=" + offset + "&limit=" + limit,
                { headers: authHeaders() }
            ),
        ]);

        if (countRes.status === 401 || listRes.status === 401) {
            return handleExpiredSession();
        }

        const count = await countRes.json();
        const list = await listRes.json();

        countEl.textContent =
            count.registered + " user(s) registered to event " + eventId +
            " (showing " + list.users.length + " from offset " + list.offset + ")";

        for (const user of list.users) {
            const tr = document.createElement("tr");
            const tdName = document.createElement("td");
            const tdEmail = document.createElement("td");
            tdName.textContent = user.name;
            tdEmail.textContent = user.email;
            tr.append(tdName, tdEmail);
            rows.appendChild(tr);
        }

        if (list.users.length > 0) show(table);
    } catch (err) {
        countEl.textContent = "Request failed: " + err;
    }
}

/* ------------------------------------------------------------------ */
/* View switching                                                      */
/* ------------------------------------------------------------------ */

function handleExpiredSession() {
    localStorage.removeItem(TOKEN_KEY);
    hide(get("dashboard-view"));
    show(get("unauthorized-view"));
}

function switchTab(activeTab) {
    const users = activeTab === "users";
    get("tab-users").classList.toggle("active", users);
    get("tab-events").classList.toggle("active", !users);
    (users ? show : hide)(get("panel-users"));
    (users ? hide : show)(get("panel-events"));
}

/* ------------------------------------------------------------------ */
/* Init                                                                */
/* ------------------------------------------------------------------ */

document.addEventListener("DOMContentLoaded", async () => {
    get("register-form").addEventListener("submit", registerUser);
    get("lookup-form").addEventListener("submit", lookupEvent);
    get("tab-users").addEventListener("click", () => switchTab("users"));
    get("tab-events").addEventListener("click", () => switchTab("events"));

    // Pick up a token handed over by the /token/<token> entry link, if any
    captureTokenFromUrl();

    // Straight to the dashboard when localStorage already holds a valid token
    if (await checkSession()) {
        show(get("dashboard-view"));
    } else {
        show(get("unauthorized-view"));
    }
});
