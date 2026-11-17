// Управление пользователями.
(function () {
    function showError(message) {
        const box = document.getElementById('userError');
        if (box) box.textContent = message || '';
    }

    async function send(url, method, body) {
        const res = await fetch(url, {
            method,
            headers: { 'Content-Type': 'application/json' },
            body: body ? JSON.stringify(body) : undefined,
        });
        const data = await res.json().catch(() => ({}));
        if (!res.ok) {
            alert(data.error || 'Не удалось выполнить операцию');
            return null;
        }
        return data;
    }

    window.toggleUser = async function (id, active) {
        if (await send('/api/users/' + id, 'PUT', { is_active: active })) {
            location.reload();
        }
    };

    window.resetPassword = async function (id) {
        const password = prompt('Новый пароль (не короче 6 символов):');
        if (!password) return;
        if (await send('/api/users/' + id, 'PUT', { password })) {
            alert('Пароль изменён');
        }
    };

    window.deleteUser = async function (id) {
        if (!confirm('Удалить пользователя?')) return;
        if (await send('/api/users/' + id, 'DELETE')) {
            location.reload();
        }
    };

    document.addEventListener('DOMContentLoaded', function () {
        const form = document.getElementById('userForm');
        if (form) {
            form.addEventListener('submit', async function (event) {
                event.preventDefault();
                showError('');
                const payload = {
                    username: form.username.value.trim(),
                    password: form.password.value,
                    role: form.role.value,
                };
                if (await send('/api/users', 'POST', payload)) {
                    location.reload();
                }
            });
        }

        document.querySelectorAll('.role-select').forEach(select => {
            select.addEventListener('change', async function () {
                const id = select.dataset.id;
                const result = await send('/api/users/' + id, 'PUT', { role: select.value });
                if (!result) select.value = select.value === 'admin' ? 'viewer' : 'admin';
                else location.reload();
            });
        });
    });
})();
