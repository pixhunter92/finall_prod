/* Задания на установку расширений. */
(function () {
    'use strict';

    var STATUS_LABELS = {
        pending: ['Ожидает', 'bg-warning text-dark'],
        installed: ['Установлено', 'bg-success'],
        deleted: ['Удалено', 'bg-success'],
        failed: ['Ошибка', 'bg-danger'],
    };

    function esc(value) {
        return String(value === undefined || value === null ? '' : value)
            .replace(/&/g, '&amp;').replace(/</g, '&lt;')
            .replace(/>/g, '&gt;').replace(/"/g, '&quot;');
    }

    function notify(text, kind) {
        if (window.showNotification) {
            window.showNotification(kind === 'danger' ? 'Ошибка' : 'Готово', text, kind || 'success');
        } else {
            alert(text);
        }
    }

    function plural(count, one, few, many) {
        var rest100 = count % 100;
        var rest10 = count % 10;
        if (rest100 >= 11 && rest100 <= 14) return many;
        if (rest10 === 1) return one;
        if (rest10 >= 2 && rest10 <= 4) return few;
        return many;
    }

    function dateOf(task) {
        var parts = String(task.created_at || '').split(' ');
        return parts[0] || 'без даты';
    }

    function statusOf(task) {
        return STATUS_LABELS[task.status] || [task.status || 'неизвестно', 'bg-secondary'];
    }

    function taskRow(task) {
        var status = statusOf(task);
        var version = task.version ? esc(task.version) : '—';

        var message = task.message
            ? '<br><small class="muted">' + esc(task.message) + '</small>'
            : '';

        var file = task.file_id
            ? '<a href="/api/tasks/' + task.id + '/file">' + esc(task.file_name) + '</a>' +
              '<br><span class="muted">' + esc(task.file_size) + '</span>'
            : '<span class="muted">нет</span>';

        return '<tr>' +
            '<td class="muted small">' + esc(task.created_at) + '<br>' + esc(task.created_by) + '</td>' +
            '<td><span class="badge bg-secondary">' + esc(task.node_name) + '</span></td>' +
            '<td class="mono small">' + (task.kind === 'delete' ? '🗑 ' : '') +
                esc(task.extension_name) + '</td>' +
            '<td class="mono small">' + version + '</td>' +
            '<td><span class="badge ' + status[1] + '">' + status[0] + '</span>' + message + '</td>' +
            '<td class="small">' + file + '</td>' +
            '<td class="text-end">' +
            '<button class="btn btn-sm btn-outline-danger js-admin" ' +
            'onclick="deleteTask(' + task.id + ')" title="Удалить"><i class="bi bi-trash"></i></button>' +
            '</td></tr>';
    }

    function groupByDate(tasks) {
        var order = [];
        var byDate = {};

        tasks.forEach(function (task) {
            var date = dateOf(task);
            if (!byDate[date]) {
                byDate[date] = [];
                order.push(date);
            }
            byDate[date].push(task);
        });

        return order.map(function (date) {
            return { date: date, items: byDate[date] };
        });
    }

    function groupTotals(group) {
        var installed = 0;
        var deleted = 0;
        var failed = 0;
        var pending = 0;

        group.items.forEach(function (task) {
            if (task.status === 'installed') installed += 1;
            else if (task.status === 'deleted') deleted += 1;
            else if (task.status === 'failed') failed += 1;
            else pending += 1;
        });

        var count = group.items.length;
        var parts = [count + ' ' + plural(count, 'задание', 'задания', 'заданий')];

        if (installed) parts.push('установлено: ' + installed);
        if (deleted) parts.push('удалено: ' + deleted);
        if (failed) parts.push('ошибок: ' + failed);
        if (pending) parts.push('ждут: ' + pending);

        return parts.join(' · ');
    }

    function groupBlock(group, expanded) {
        var head = '<thead><tr>' +
            '<th>Создано</th><th>Нода</th><th>Расширение</th><th>Версия</th>' +
            '<th>Статус</th><th>Файл</th><th></th></tr></thead>';

        var body = group.items.map(taskRow).join('');

        return '<details class="task-day"' + (expanded ? ' open' : '') + '>' +
            '<summary><span class="task-day-date">' + esc(group.date) + '</span>' +
            '<span class="task-day-totals">' + groupTotals(group) + '</span></summary>' +
            '<div class="table-responsive"><table class="table table-sm align-middle mb-3">' +
            head + '<tbody>' + body + '</tbody></table></div>' +
            '</details>';
    }

    function renderTasks(tasks) {
        var box = document.getElementById('tasksTable');
        if (!box) return;

        if (!tasks.length) {
            box.innerHTML = '<p class="muted mb-0">Заданий пока нет.</p>';
            return;
        }

        var h = '';
        groupByDate(tasks).forEach(function (group, index) {
            // свежая дата раскрыта, остальные свёрнуты
            h += groupBlock(group, index === 0);
        });

        box.innerHTML = h;
        if (window.applyPermissions) window.applyPermissions();
    }

    window.loadTasks = function () {
        var stamp = document.getElementById('tasksUpdated');

        fetch('/api/tasks').then(function (res) {
            if (res.status === 401) {
                document.getElementById('tasksTable').innerHTML =
                    '<p class="muted mb-0">Требуется вход.</p>';
                return null;
            }
            return res.json();
        }).then(function (data) {
            if (!data) return;
            renderTasks(data);
            if (stamp) {
                stamp.textContent = 'обновлено ' + new Date().toLocaleTimeString('ru-RU');
            }
        }).catch(function () {
            document.getElementById('tasksTable').innerHTML =
                '<p class="text-danger mb-0">Не удалось загрузить задания.</p>';
        });
    };

    window.toggleAllNodes = function (button, selector) {
        var boxes = document.querySelectorAll(selector || '.install-node');
        var allChecked = Array.prototype.every.call(boxes, function (box) { return box.checked; });
        Array.prototype.forEach.call(boxes, function (box) { box.checked = !allChecked; });
        button.textContent = allChecked ? 'Выбрать все' : 'Снять все';
    };

    window.createDeleteTask = function () {
        var name = document.getElementById('deleteName').value.trim();
        var hint = document.getElementById('deleteHint');

        if (!name) {
            notify('Укажите имя расширения', 'danger');
            return;
        }

        var nodeIds = Array.prototype.map.call(
            document.querySelectorAll('.delete-node:checked'),
            function (box) { return Number(box.value); }
        );

        if (!nodeIds.length) {
            notify('Отметьте хотя бы одну ноду', 'danger');
            return;
        }

        var button = document.getElementById('createDeleteBtn');
        button.disabled = true;
        hint.textContent = 'Отправляем…';

        fetch('/api/tasks/delete', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                extension_name: name,
                version: document.getElementById('deleteVersion').value.trim(),
                node_ids: nodeIds,
            }),
        })
            .then(function (res) {
                return res.json().then(function (body) { return { ok: res.ok, body: body }; });
            })
            .then(function (result) {
                if (!result.ok) throw new Error(result.body.error || 'не удалось создать задание');

                hint.textContent = 'Заданий создано: ' + result.body.created +
                    (result.body.skipped ? ', уже ждали: ' + result.body.skipped : '');
                notify('Задание на удаление отправлено', 'success');
                document.getElementById('deleteName').value = '';
                loadTasks();
            })
            .catch(function (error) {
                hint.textContent = '';
                notify('Ошибка: ' + error.message, 'danger');
            })
            .then(function () {
                button.disabled = false;
            });
    };

    window.createTask = function () {
        var input = document.getElementById('installFile');
        var hint = document.getElementById('installHint');

        if (!input.files.length) {
            notify('Выберите файл .cfe', 'danger');
            return;
        }

        var nodeIds = Array.prototype.map.call(
            document.querySelectorAll('.install-node:checked'),
            function (box) { return box.value; }
        );
        if (!nodeIds.length) {
            notify('Отметьте хотя бы одну ноду', 'danger');
            return;
        }

        var form = new FormData();
        form.append('file', input.files[0]);
        form.append('extension_name', document.getElementById('installName').value.trim());
        form.append('version', document.getElementById('installVersion').value.trim());
        nodeIds.forEach(function (id) { form.append('node_ids', id); });

        var button = document.getElementById('createTaskBtn');
        if (button) button.disabled = true;

        hint.textContent = 'Отправка…';
        fetch('/api/tasks', { method: 'POST', body: form })
            .then(function (res) { return res.json().then(function (d) { return [res, d]; }); })
            .then(function (pair) {
                var res = pair[0];
                var data = pair[1];
                if (button) button.disabled = false;

                if (!res.ok) {
                    hint.textContent = '';
                    notify(data.error || 'Не удалось создать задание', 'danger');
                    return;
                }

                hint.textContent = 'Создано заданий: ' + data.created +
                    (data.skipped ? ' · уже ждут: ' + data.skipped : '');
                if (data.skipped) {
                    notify('Для нод ' + data.skipped_nodes.join(', ') +
                        ' такое задание уже ждёт установки', 'success');
                }
                input.value = '';
                window.loadTasks();
            })
            .catch(function () {
                if (button) button.disabled = false;
                hint.textContent = '';
                notify('Сервер не ответил', 'danger');
            });
    };

    window.deleteTask = function (taskId) {
        if (!confirm('Удалить задание?')) return;
        fetch('/api/tasks/' + taskId, { method: 'DELETE' }).then(function () {
            window.loadTasks();
        });
    };

    document.addEventListener('DOMContentLoaded', function () {
        window.loadTasks();
        // статусы меняет 1С на своей стороне — подтягиваем их сами
        setInterval(window.loadTasks, 15000);
    });
})();
