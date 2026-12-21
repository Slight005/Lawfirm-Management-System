(() => {
    const form = document.querySelector("[data-conflict-check-form]");
    if (!form) {
        return;
    }

    const firm = form.querySelector('[name="firm"]');
    const clients = form.querySelector('[name="client"]');
    const prospectiveClients = form.querySelector('[name="prospective_client"]');
    const status = form.querySelector("[data-choice-status]");

    if (!firm || !clients || !prospectiveClients || !status) {
        return;
    }

    const setOptions = (select, records, emptyLabel) => {
        select.replaceChildren(new Option(emptyLabel, ""));
        records.forEach((record) => {
            select.add(new Option(record.label, record.id));
        });
        select.disabled = records.length === 0;
    };

    firm.addEventListener("change", async () => {
        const firmId = firm.value;
        setOptions(clients, [], firmId ? "Loading clients..." : "Select a firm first");
        setOptions(
            prospectiveClients,
            [],
            firmId ? "Loading prospective clients..." : "Select a firm first",
        );
        if (!firmId) {
            status.textContent = "Choose a firm to load its client records.";
            status.removeAttribute("role");
            return;
        }

        status.textContent = "Loading records for the selected firm...";
        status.removeAttribute("role");
        try {
            const url = new URL(form.dataset.optionsUrl, window.location.origin);
            url.searchParams.set("firm", firmId);
            const response = await fetch(url, {
                headers: { Accept: "application/json" },
                credentials: "same-origin",
            });
            if (!response.ok) {
                throw new Error("Unable to load records for the selected firm.");
            }
            const data = await response.json();
            if (firm.value !== firmId) {
                return;
            }

            setOptions(
                clients,
                data.clients,
                data.clients.length ? "Select a client (optional)" : "No clients available",
            );
            setOptions(
                prospectiveClients,
                data.prospective_clients,
                data.prospective_clients.length
                    ? "Select a prospective client (optional)"
                    : "No prospective clients available",
            );
            status.textContent = `${data.clients.length} client and ${data.prospective_clients.length} prospective client records available.`;
            status.removeAttribute("role");
        } catch (error) {
            if (firm.value !== firmId) {
                return;
            }
            setOptions(clients, [], "Could not load clients");
            setOptions(
                prospectiveClients,
                [],
                "Could not load prospective clients",
            );
            status.textContent = error.message;
            status.setAttribute("role", "alert");
        }
    });
})();
