// Страница проверок: добавление и удаление правил.
(function () {
    async function hideAdminControls() {
        try {
            const res = await fetch('/api/me');
            const me = await res.json();
            if (!me.can_edit) {
                document.querySelectorAll('.js-admin').forEach(el => el.remove());
            }
        } catch (e) {
            document.querySelectorAll('.js-admin').forEach(el => el.remove());
        }
    }

    function showError(message) {
        const box = document.getElementById('ruleError');
        if (box) box.textContent = message || '';
    }

    window.deleteRule = async function (id) {
        if (!confirm('Удалить правило?')) return;
        const res = await fetch('/api/checks/' + id, { method: 'DELETE' });
        if (res.ok) {
            location.reload();
        } else {
            const data = await res.json().catch(() => ({}));
            alert(data.error || 'Не удалось удалить правило');
        }
    };

    document.addEventListener('DOMContentLoaded', function () {
        hideAdminControls();

        const form = document.getElementById('ruleForm');
        if (!form) return;

        form.addEventListener('submit', async function (event) {
            event.preventDefault();
            showError('');

            const payload = {
                title: form.title.value.trim(),
                kind: form.kind.value,
                pattern: form.pattern.value.trim(),
                version: form.version.value.trim(),
                enabled: true,
            };

            const res = await fetch('/api/checks', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify(payload),
            });

            if (res.ok) {
                location.reload();
                return;
            }
            const data = await res.json().catch(() => ({}));
            showError(data.error || 'Не удалось сохранить правило');
        });
    });
})();
