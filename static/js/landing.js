(() => {
    const heroImage = document.querySelector("[data-fallback]");
    if (heroImage) {
        const loadFallback = () => {
            if (heroImage.dataset.fallbackApplied || !heroImage.dataset.fallback) {
                return;
            }
            heroImage.dataset.fallbackApplied = "true";
            heroImage.src = heroImage.dataset.fallback;
        };

        heroImage.addEventListener("error", loadFallback);
        if (heroImage.complete && heroImage.naturalWidth === 0) {
            loadFallback();
        }
    }

    const previewCard = document.querySelector(".preview-card");
    const previewGlass = document.querySelector(".preview-glass");
    const reducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    const finePointer = window.matchMedia("(hover: hover) and (pointer: fine)").matches;

    if (previewCard && previewGlass && finePointer && !reducedMotion) {
        previewCard.addEventListener("pointermove", (event) => {
            if (event.pointerType !== "mouse") {
                return;
            }

            const bounds = previewCard.getBoundingClientRect();
            const horizontal = (event.clientX - bounds.left) / bounds.width;
            const vertical = (event.clientY - bounds.top) / bounds.height;
            previewGlass.style.setProperty("--tilt-x", `${((0.5 - vertical) * 8).toFixed(2)}deg`);
            previewGlass.style.setProperty("--tilt-y", `${((horizontal - 0.5) * 8).toFixed(2)}deg`);
        });

        previewCard.addEventListener("pointerleave", () => {
            previewGlass.style.setProperty("--tilt-x", "0deg");
            previewGlass.style.setProperty("--tilt-y", "0deg");
        });
    }
})();
