(() => {
    const sidebar = document.getElementById("primary-sidebar");
    const overlay = document.getElementById("sidebar-overlay");
    const toggle = document.querySelector("[data-sidebar-toggle]");
    const pageShell = document.getElementById("page-shell");
    const header = document.querySelector("[data-app-header]");
    const desktopQuery = window.matchMedia("(min-width: 1024px)");
    const storageKey = "lfms-sidebar-collapsed";

    if (!sidebar || !overlay || !toggle || !pageShell) {
        return;
    }

    let isExpanded = desktopQuery.matches
        ? !document.documentElement.classList.contains("sidebar-collapsed")
        : false;

    const setExpanded = (expanded, persistDesktopState = false) => {
        isExpanded = expanded;
        const isDesktop = desktopQuery.matches;
        const overlayIsOpen = !isDesktop && expanded;

        if (isDesktop) {
            document.documentElement.classList.toggle("sidebar-collapsed", !expanded);
        }

        sidebar.dataset.open = String(expanded);
        document.body.dataset.sidebarOpen = String(expanded);
        document.body.classList.toggle("sidebar-overlay-open", overlayIsOpen);
        overlay.dataset.visible = String(overlayIsOpen);
        overlay.setAttribute("aria-hidden", String(!overlayIsOpen));
        toggle.setAttribute("aria-expanded", String(expanded));
        toggle.setAttribute(
            "aria-label",
            isDesktop
                ? (expanded ? "Collapse sidebar" : "Expand sidebar")
                : (expanded ? "Close navigation" : "Open navigation")
        );
        sidebar.setAttribute("aria-hidden", "false");
        sidebar.inert = false;

        if (persistDesktopState && isDesktop) {
            try {
                localStorage.setItem(storageKey, String(!expanded));
            } catch (error) {
                console.warn("Sidebar preference could not be saved.", error);
            }
        }
    };

    setExpanded(isExpanded);
    toggle.addEventListener("click", () => {
        setExpanded(!isExpanded, true);
    });
    overlay.addEventListener("click", () => {
        setExpanded(false);
    });
    sidebar.querySelectorAll("nav a").forEach((link) => {
        link.addEventListener("click", () => {
            if (!desktopQuery.matches && isExpanded) {
                setExpanded(false);
            }
        });
    });

    const tooltip = document.createElement("div");
    tooltip.id = "sidebar-tooltip";
    tooltip.className = "sidebar-tooltip";
    tooltip.setAttribute("role", "tooltip");
    tooltip.hidden = true;
    document.body.appendChild(tooltip);

    let tooltipTarget = null;
    const isRail = () => (
        desktopQuery.matches
            ? document.documentElement.classList.contains("sidebar-collapsed")
            : sidebar.dataset.open !== "true"
    );
    const hideTooltip = (link) => {
        if (tooltipTarget !== link) {
            return;
        }
        tooltip.hidden = true;
        link.removeAttribute("aria-describedby");
        tooltipTarget = null;
    };

    sidebar.querySelectorAll("[data-tooltip]").forEach((link) => {
        const showTooltip = () => {
            if (!isRail()) {
                return;
            }
            const bounds = link.getBoundingClientRect();
            tooltip.textContent = link.dataset.tooltip;
            tooltip.style.left = `${Math.round(sidebar.getBoundingClientRect().right + 10)}px`;
            tooltip.style.top = `${Math.round(bounds.top + bounds.height / 2)}px`;
            tooltip.style.transform = "translateY(-50%)";
            tooltip.hidden = false;
            link.setAttribute("aria-describedby", tooltip.id);
            tooltipTarget = link;
        };

        link.addEventListener("pointerenter", showTooltip);
        link.addEventListener("focus", showTooltip);
        link.addEventListener("pointerleave", () => {
            if (document.activeElement !== link) {
                hideTooltip(link);
            }
        });
        link.addEventListener("blur", () => hideTooltip(link));
    });

    const handleBreakpointChange = (event) => {
        const expanded = event.matches
            ? !document.documentElement.classList.contains("sidebar-collapsed")
            : false;
        setExpanded(expanded);
    };
    if (desktopQuery.addEventListener) {
        desktopQuery.addEventListener("change", handleBreakpointChange);
    } else {
        desktopQuery.addListener(handleBreakpointChange);
    }
    document.addEventListener("keydown", (event) => {
        if (event.key === "Escape" && !desktopQuery.matches && isExpanded) {
            setExpanded(false);
            toggle.focus();
        }
    });

    const updateHeaderScrollState = () => {
        if (header) {
            header.classList.toggle("is-scrolled", window.scrollY > 4);
        }
    };
    updateHeaderScrollState();
    window.addEventListener("scroll", updateHeaderScrollState, { passive: true });

    const headerAlerts = document.querySelector("[data-header-counts-url]");
    if (headerAlerts) {
        document.addEventListener("pointerdown", (event) => {
            if (headerAlerts.open && !headerAlerts.contains(event.target)) {
                headerAlerts.open = false;
            }
        });
        document.addEventListener("keydown", (event) => {
            if (event.key === "Escape" && headerAlerts.open) {
                headerAlerts.open = false;
                headerAlerts.querySelector("summary").focus();
            }
        });

        const updateBadge = (type, value, label, emptyText) => {
            const badge = headerAlerts.querySelector(`[data-unread-badge="${type}"]`);
            const link = headerAlerts.querySelector(`[data-header-link="${type}"]`);
            const count = Number(value) || 0;
            const detail = headerAlerts.querySelector(`[data-unread-detail="${type}"]`);
            if (badge) {
                badge.textContent = count > 99 ? "99+" : String(count);
                badge.hidden = count === 0;
            }
            if (link) {
                link.setAttribute(
                    "aria-label",
                    count ? `${label}, ${count} unread` : label
                );
            }
            if (detail) {
                detail.textContent = count
                    ? `${count} unread`
                    : emptyText;
            }
        };

        const refreshHeaderAlerts = async () => {
            try {
                const response = await fetch(headerAlerts.dataset.headerCountsUrl, {
                    headers: {"X-Requested-With": "XMLHttpRequest"},
                });
                if (!response.ok || response.redirected) {
                    return;
                }
                const counts = await response.json();
                updateBadge(
                    "messages",
                    counts.messages,
                    "Matter messages",
                    "No unread messages"
                );
                updateBadge(
                    "notifications",
                    counts.notifications,
                    "Deadline notifications",
                    "No unread deadline reminders"
                );
                updateBadge("total", counts.total, "Notifications", "");
            } catch (error) {
                console.warn("Header notification counts could not be refreshed.", error);
            }
        };

        window.setInterval(refreshHeaderAlerts, 30000);
    }
})();
