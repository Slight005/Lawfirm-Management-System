(() => {
    if (!window.Chart) {
        return;
    }

    const readJson = (id) => {
        const element = document.getElementById(id);
        return element ? JSON.parse(element.textContent) : null;
    };

    const drawChart = (canvasId, labelsId, valuesId, label, color) => {
        const canvas = document.getElementById(canvasId);
        const labels = readJson(labelsId);
        const values = readJson(valuesId);
        if (!canvas || !labels || !values || labels.length === 0) {
            return;
        }
        new window.Chart(canvas, {
            type: "bar",
            data: {
                labels,
                datasets: [{
                    label,
                    data: values,
                    backgroundColor: color,
                    borderRadius: 4,
                }],
            },
            options: {
                responsive: true,
                plugins: { legend: { display: false } },
                scales: { y: { beginAtZero: true, ticks: { precision: 0 } } },
            },
        });
    };

    drawChart(
        "matter-status-chart",
        "matter-labels-data",
        "matter-values-data",
        "Matters",
        "#142b4a",
    );
    drawChart(
        "invoice-status-chart",
        "invoice-labels-data",
        "invoice-values-data",
        "Invoices",
        "#c49a45",
    );
})();
