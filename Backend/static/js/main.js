document.addEventListener('DOMContentLoaded', () => {
    const dashboardDate = document.querySelector('[data-current-date]');
    if (dashboardDate) {
        let dateTimer;
        const scheduleDateRefresh = () => {
            const now = new Date();
            const tomorrow = new Date(now.getFullYear(), now.getMonth(), now.getDate() + 1);
            dateTimer = window.setTimeout(() => {
                refreshDate();
            }, tomorrow.getTime() - now.getTime() + 50);
        };
        const refreshDate = () => {
            dashboardDate.textContent = new Intl.DateTimeFormat(undefined, {
                weekday: 'short',
                month: 'short',
                day: 'numeric',
            }).format(new Date());
            window.clearTimeout(dateTimer);
            scheduleDateRefresh();
        };

        scheduleDateRefresh();
        window.addEventListener('focus', refreshDate);
        document.addEventListener('visibilitychange', refreshDate);
    }

    const sidebar = document.getElementById('dashboardSidebar');
    const toggle = document.querySelector('[data-sidebar-toggle]');
    const scrim = document.querySelector('[data-sidebar-close]');

    if (!sidebar || !toggle || !scrim) return;

    const setSidebarOpen = (isOpen) => {
        sidebar.classList.toggle('is-open', isOpen);
        document.body.classList.toggle('dashboard-sidebar-open', isOpen);
        scrim.hidden = !isOpen;
        toggle.setAttribute('aria-expanded', String(isOpen));
    };

    toggle.addEventListener('click', () => {
        setSidebarOpen(!sidebar.classList.contains('is-open'));
    });
    scrim.addEventListener('click', () => setSidebarOpen(false));
    document.addEventListener('keydown', (event) => {
        if (event.key === 'Escape') setSidebarOpen(false);
    });
});