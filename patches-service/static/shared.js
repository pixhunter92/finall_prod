// Общее для всех страниц: тема и состояние входа.
(function () {
    const STORAGE_KEY = '1cpatches-theme';

    function applyTheme(theme) {
        const dark = theme === 'dark';
        document.documentElement.dataset.theme = dark ? 'dark' : 'light';
        document.documentElement.dataset.bsTheme = dark ? 'dark' : 'light';
        const button = document.getElementById('themeToggle');
        if (button) {
            button.textContent = dark ? '☀️' : '🌙';
            button.title = dark ? 'Светлая тема' : 'Тёмная тема';
        }
    }

    function initTheme() {
        const saved = localStorage.getItem(STORAGE_KEY);
        const prefersDark = window.matchMedia
            && window.matchMedia('(prefers-color-scheme: dark)').matches;
        applyTheme(saved || (prefersDark ? 'dark' : 'light'));

        const button = document.getElementById('themeToggle');
        if (button) {
            button.addEventListener('click', function () {
                const next = document.documentElement.dataset.theme === 'dark' ? 'light' : 'dark';
                localStorage.setItem(STORAGE_KEY, next);
                applyTheme(next);
            });
        }
    }

    async function initAuthLink() {
        const link = document.getElementById('authLink');
        if (!link) return;
        try {
            const res = await fetch('/api/me');
            const me = await res.json();
            const canEdit = !!me.can_edit;
            link.textContent = canEdit ? 'Выйти' : 'Войти';
            link.href = canEdit ? '/logout' : '/login';
            link.title = canEdit ? 'Выйти из режима администратора' : 'Войти как администратор';
            link.classList.toggle('is-admin', canEdit);
        } catch (e) {
            // остаётся ссылка «Войти» по умолчанию
        }
    }

    document.addEventListener('DOMContentLoaded', function () {
        initTheme();
        initAuthLink();
    });
})();
