const basePath = window.APP_CONFIG?.subaddress || "";

document.addEventListener("DOMContentLoaded", () => {
    const form = document.getElementById("registro-form");
    const eventsContainer = document.getElementById("events-container");

    async function loadEvents() {
        try {
            const response = await fetch(`${basePath}/api/events`);

            if (!response.ok) {
                throw new Error(`HTTP error! status: ${response.status}`);
            }

            const data = await response.json();

            // Clear the "Loading..." text
            eventsContainer.innerHTML = "";

            if (!data.events || data.events.length === 0) {
                eventsContainer.innerHTML = "<p>No hay eventos disponibles en este momento.</p>";
                return;
            }

            // Generate HTML for each event
            data.events.forEach(ev => {
                const card = document.createElement('div');
                card.className = "event-card";

                card.innerHTML = `
                    <div class="field-row">
                        <input type="checkbox" id="ev_${ev.id}" name="events" value="${ev.id}">
                        <label for="ev_${ev.id}" class="event-details">
                            <span class="event-title">${ev.title}</span>
                            <span>Lugar: ${ev.place}</span>
                            <span>Ponente: ${ev.host}</span>
                            <span>Día ${ev.day} (${ev.hours})</span>
                        </label>
                    </div>
                `;
                eventsContainer.appendChild(card);
            });

        } catch (error) {
            console.error("[ ERROR ] Failed to load events:", error);
            eventsContainer.innerHTML = "<p>Error al cargar los eventos. Por favor, recarga la pagina.</p>";
        }
    }

    // Call it immediately
    loadEvents();

    form.addEventListener("submit", async (e) => {
        e.preventDefault();

        const nameInput = document.getElementById("name").value.trim();
        const emailInput = document.getElementById("email").value.trim();

        const checkedBoxes = document.querySelectorAll('input[name="events"]:checked');
        const eventIds = Array.from(checkedBoxes).map(checkbox => parseInt(checkbox.value, 10));

        if (!nameInput || !emailInput) {
            alert("Por favor, rellena tu nombre y correo.");
            return;
        }

        const payload = {
            name: nameInput,
            email: emailInput,
            events: eventIds
        };

        try {
            const submitBtn = document.getElementById("btn-submit");
            submitBtn.disabled = true;
            submitBtn.innerText = "Enviando...";

            const response = await fetch(`${basePath}/api/events/register`, {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify(payload)
            });

            if (response.ok) {
                const responseData = await response.json();
                console.log("[ INFO ] Registered successfully:", responseData);
                alert("Registro enviado");

                // Reset form and uncheck all dynamically created boxes
                form.reset();
            } else {
                const errorData = await response.json();
                console.error("[ ERROR ] Backend returned:", errorData);
                alert(`Error en el registro: ${errorData.detail || 'Fallo desconocido'}`);
            }
        } catch (error) {
            console.error("[ ERROR ] Network or fetch error:", error);
            alert("No se pudo conectar con el servidor. Revisa tu conexión.");
        } finally {
            const submitBtn = document.getElementById("btn-submit");
            submitBtn.disabled = false;
            submitBtn.innerText = "Enviar Registro";
        }
    });
});
