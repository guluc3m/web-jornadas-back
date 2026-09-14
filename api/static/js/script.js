/*
 * Dashboard logic for the GUL Jornadas API landing site.
 */

async function checkSession() {
    // The session_token cookie is HttpOnly, so JS cannot read it directly.
    // Instead, we verify the session by hitting a known protected endpoint.
    try {
        const res = await fetch("events/0/count");
        if (res.status === 403) return false;
        return res.ok;
    } catch (err) {
        console.error("Token verification failed:", err);
        return false;
    }
}

const basePath = window.APP_CONFIG?.subaddress || "";

const show_section = (el) => el.classList.remove("hidden");
const hide_section = (el) => el.classList.add("hidden");
const get_element = (id) => document.getElementById(id);

/* ------------------------------------------------------------------ */
/* Users panel: register a user to events                             */
/* ------------------------------------------------------------------ */

async function registerUser(event) {
    event.preventDefault();
    const result = get_element("register-result");
    result.textContent = "";

    const events = get_element("reg-events")
        .value.split(",")
        .map((part) => part.trim())
        .filter((part) => part.length > 0)
        .map(Number);

    if (events.some(Number.isNaN)) {
        result.textContent = "Event IDs must be numbers separated by commas.";
        return;
    }

    try {
        // Fix: Route to events/register to match backend
        const res = await fetch("events/register", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
                name: get_element("reg-name").value.trim(),
                email: get_element("reg-email").value.trim(),
                events: events,
            }),
        });

        // Fix: Backend returns 403 for missing/invalid JWTs
        if (res.status === 403) return handleExpiredSession();

        if (!res.ok) {
            const err = await res.json();
            result.textContent = "Error: " + (err.detail || res.statusText);
            return;
        }

        const data = await res.json();
        result.textContent =
            "Registered " +
            data.email +
            " to events [" +
            data.events.join(", ") +
            "]";
        get_element("register-form").reset();
    } catch (err) {
        result.textContent = "Request failed: " + err;
    }
}

/* ------------------------------------------------------------------ */
/* Events panel: look up registrations                                */
/* ------------------------------------------------------------------ */

async function lookupEvent(event) {
    event.preventDefault();
    const countEl = get_element("lookup-count");
    const table = get_element("lookup-table");
    const rows = get_element("lookup-rows");
    
    countEl.textContent = "";
    rows.innerHTML = "";
    hide_section(table);

    const eventId = get_element("lookup-event").value;
    const offset = get_element("lookup-offset").value || 0;
    const limit = get_element("lookup-limit").value || 20;

    try {
        // Fix: Backend expects path parameters (/events/{id}/registrations/{offset}/{limit})
        const [countRes, listRes] = await Promise.all([
            fetch("events/" + eventId + "/count"),
            fetch("events/" + eventId + "/registrations/" + offset + "/" + limit)
        ]);

        if (countRes.status === 403 || listRes.status === 403) {
            return handleExpiredSession();
        }

        const count = await countRes.json();
        const list = await listRes.json();

        countEl.textContent =
            count.registered +
            " user(s) registered to event " +
            eventId +
            " (showing " +
            list.users.length +
            " from offset " +
            list.offset +
            ")";

        for (const user of list.users) {
            const tr = document.createElement("tr");
            const tdName = document.createElement("td");
            const tdEmail = document.createElement("td");
            tdName.textContent = user.name;
            tdEmail.textContent = user.email;
            tr.append(tdName, tdEmail);
            rows.appendChild(tr);
        }

        if (list.users.length > 0) show_section(table);
    } catch (err) {
        countEl.textContent = "Request failed: " + err;
    }
}

/* ------------------------------------------------------------------ */
/* View switching                                                     */
/* ------------------------------------------------------------------ */

function handleExpiredSession() {
    hide_section(get_element("dashboard-view"));
    show_section(get_element("unauthorized-view"));
}

function switchTab(activeTab) {
    const users = activeTab === "users";
    get_element("tab-users").classList.toggle("active", users);
    get_element("tab-events").classList.toggle("active", !users);
    (users ? show_section : hide_section)(get_element("panel-users"));
    (users ? hide_section : show_section)(get_element("panel-events"));
}

/* ------------------------------------------------------------------ */
/* Init                                                               */
/* ------------------------------------------------------------------ */

document.addEventListener("DOMContentLoaded", async () => {
    get_element("register-form").addEventListener("submit", registerUser);
    get_element("lookup-form").addEventListener("submit", lookupEvent);
    
    get_element("tab-users").addEventListener("click", () => switchTab("users"));
    get_element("tab-events").addEventListener("click", () => switchTab("events"));

    // Straight to the dashboard if a valid session exists
    if (await checkSession()) {
        show_section(get_element("dashboard-view"));
    } else {
        show_section(get_element("unauthorized-view"));
    }
});
