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

const $ = (id) => document.getElementById(id);

/* ------------------------------------------------------------------ */
/* Session handling                                                    */
/* ------------------------------------------------------------------ */

const TOKEN_KEY = "session_token";

function captureTokenFromUrl() {
    // The entry link /token/<token> redirects here with "#token=<token>".
    // Store it and strip it from the URL so it does not linger in history.
    const match = window.location.hash.match(/token=([^&]+)/);
    if (match) {
        localStorage.setItem(TOKEN_KEY, decodeURIComponent(match[1]));
        history.replaceState(null, "", window.location.pathname + window.location.search);
    }
}

const getToken = () => localStorage.getItem(TOKEN_KEY) || "";

function authHeaders(extra = {}) {
    const token = getToken();
    return token ? { ...extra, Authorization: "Bearer " + token } : extra;
}

async function checkSession() {
    // Every protected fetch must carry the token; the backend verifies it.
    try {
        const res = await fetch("../token/verify", { headers: authHeaders() });
        const data = await res.json();
        return Boolean(data.valid);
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
    const result = $("register-result");
    result.textContent = "";

    const events = $("reg-events")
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
                name: $("reg-name").value.trim(),
                email: $("reg-email").value.trim(),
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
        $("register-form").reset();
    } catch (err) {
        result.textContent = "Request failed: " + err;
    }
}

/* ------------------------------------------------------------------ */
/* Events panel: look up registrations                                 */
/* ------------------------------------------------------------------ */

async function lookupEvent(event) {
    event.preventDefault();
    const countEl = $("lookup-count");
    const table = $("lookup-table");
    const rows = $("lookup-rows");
    countEl.textContent = "";
    rows.innerHTML = "";
    hide(table);

    const eventId = $("lookup-event").value;
    const offset = $("lookup-offset").value || 0;
    const limit = $("lookup-limit").value || 20;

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
    hide($("dashboard-view"));
    show($("unauthorized-view"));
}

function switchTab(activeTab) {
    const users = activeTab === "users";
    $("tab-users").classList.toggle("active", users);
    $("tab-events").classList.toggle("active", !users);
    (users ? show : hide)($("panel-users"));
    (users ? hide : show)($("panel-events"));
}

/* ------------------------------------------------------------------ */
/* Init                                                                */
/* ------------------------------------------------------------------ */

document.addEventListener("DOMContentLoaded", async () => {
    $("register-form").addEventListener("submit", registerUser);
    $("lookup-form").addEventListener("submit", lookupEvent);
    $("tab-users").addEventListener("click", () => switchTab("users"));
    $("tab-events").addEventListener("click", () => switchTab("events"));

    // Pick up a token handed over by the /token/<token> entry link, if any
    captureTokenFromUrl();

    // Straight to the dashboard when localStorage already holds a valid token
    if (await checkSession()) {
        show($("dashboard-view"));
    } else {
        show($("unauthorized-view"));
    }
});
