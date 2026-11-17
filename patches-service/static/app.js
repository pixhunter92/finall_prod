        // Экранирование любых данных, попадающих в innerHTML.
        // Имена расширений приходят из 1С и из JSON-импорта, поэтому
        // подставлять их в разметку без обработки нельзя.
        function esc(value) {
            return String(value === null || value === undefined ? '' : value)
                .replace(/&/g, '&amp;')
                .replace(/</g, '&lt;')
                .replace(/>/g, '&gt;')
                .replace(/"/g, '&quot;')
                .replace(/'/g, '&#39;');
        }
        let nodes = [];
        let extensions = [];
        let currentNodeId = null;
        let selectedExtensions = new Set();

        let canEdit = false;
        let matrixFilter = 'all';
        let lastCompareData = null;

        // Скрывает элементы изменения для тех, кто не администратор.
        function applyPermissions() {
            if (!isAuthenticated) {
                document.querySelectorAll('.js-auth').forEach(el => el.remove());
            }
            if (canEdit) return;
            document.querySelectorAll('.js-admin').forEach(el => el.remove());
        }

        async function loadPermissions() {
            try {
                const res = await fetch('/api/me');
                const me = await res.json();
                canEdit = !!me.can_edit;
                isAuthenticated = me.username && me.username !== 'anonymous';
            } catch (e) {
                canEdit = false;
            }
            applyPermissions();

        }

        let nodeModal, importModal, extensionModal, compareNodesModal, historyModal, noteModal, patchEditModal, toast;
        let currentPatchFiles = [];
        let patchEditId = null;
        let reopenHistoryAfterEdit = false;
        let pendingPatchEdit = false;
        let notesMap = {};
        let historyExtensionName = '';
        let patchMap = {};
        let isAuthenticated = false;
        let noteTarget = null;

        document.addEventListener('DOMContentLoaded', function() {
            nodeModal = new bootstrap.Modal(document.getElementById('nodeModal'));
            importModal = new bootstrap.Modal(document.getElementById('importModal'));
            extensionModal = new bootstrap.Modal(document.getElementById('extensionModal'));
            compareNodesModal = new bootstrap.Modal(document.getElementById('compareNodesModal'));
            historyModal = new bootstrap.Modal(document.getElementById('historyModal'));
            noteModal = new bootstrap.Modal(document.getElementById('noteModal'));
            patchEditModal = new bootstrap.Modal(document.getElementById('patchEditModal'));

            document.getElementById('historyModal').addEventListener('hidden.bs.modal', function () {
                if (!pendingPatchEdit) return;
                pendingPatchEdit = false;
                patchEditModal.show();
            });

            document.getElementById('patchEditModal').addEventListener('hidden.bs.modal', function () {
                if (!reopenHistoryAfterEdit) return;
                reopenHistoryAfterEdit = false;
                const ext = extensions.find(e => e.Имя === historyExtensionName);
                if (ext) showHistory(ext.id);
            });
            toast = new bootstrap.Toast(document.getElementById('notificationToast'));
            loadPermissions().then(loadNotes).then(loadPatches).then(loadNodes);
        });

        function showNotification(title, message, type) {
            document.getElementById('toastTitle').textContent = title;
            document.getElementById('toastMessage').textContent = message;
            document.getElementById('notificationToast').className = `toast bg-${type} text-white`;
            toast.show();
        }

        async function loadNodes() {
            try {
                const res = await fetch('/api/nodes');
                nodes = await res.json();
                renderNodes();
                if (nodes.length > 0) selectNode(nodes[0].id);
            } catch(e) { showNotification('Ошибка', 'Не удалось загрузить ноды', 'danger'); }
        }

        let nodeFilterTimer = null;

        function nodeFilterValue() {
            const input = document.getElementById('nodeFilter');
            return input ? input.value.trim() : '';
        }

        // имя, описание и адрес — по адресу удобно искать, когда нод много
        function nodeMatchesFilter(n) {
            const filter = nodeFilterValue().toLowerCase();
            if (!filter) return true;

            const host = (n.host || '') + (n.port ? ':' + n.port : '');
            return [n.name, n.description, n.host, host]
                .join(' ')
                .toLowerCase()
                .includes(filter);
        }

        function onNodeFilterInput() {
            const input = document.getElementById('nodeFilter');
            const clear = document.getElementById('nodeFilterClear');
            if (clear) clear.style.display = input.value ? '' : 'none';

            // задержка, чтобы не дёргать сервер на каждую букву
            clearTimeout(nodeFilterTimer);
            nodeFilterTimer = setTimeout(applyNodeFilter, 250);
        }

        function applyNodeFilter() {
            renderNodes();

            const filter = nodeFilterValue();
            if (!filter) return;

            const visible = nodes.filter(nodeMatchesFilter);
            // единственное совпадение — сразу открываем, чтобы не кликать
            if (visible.length === 1 && visible[0].id !== currentNodeId) {
                selectNode(visible[0].id);
            }
        }

        function clearNodeFilter() {
            const input = document.getElementById('nodeFilter');
            if (input) input.value = '';

            const clear = document.getElementById('nodeFilterClear');
            if (clear) clear.style.display = 'none';

            renderNodes();
        }

        function renderNodes() {
            const c = document.getElementById('nodesList');
            if (nodes.length === 0) { c.innerHTML = '<p class="text-center text-muted">Нет нод. Добавьте ноду.</p>'; return; }

            const filter = nodeFilterValue();
            const visible = nodes.filter(nodeMatchesFilter);

            updateFilterHint(filter);

            if (visible.length === 0) {
                c.innerHTML = '<p class="text-center text-muted small mb-0">Ничего не найдено</p>';
                applyPermissions();
                return;
            }

            let h = '';
            visible.forEach(n => {
                h += `<div class="node-card ${currentNodeId === n.id ? 'active' : ''}" onclick="selectNode(${n.id})">
                    <div class="d-flex justify-content-between align-items-start gap-1">
                        <div class="min-width-0">
                            <div class="node-name">${esc(n.name)}${noteIcon('node', n.id)} <span class="badge ${n.freshness === 'ok' ? 'bg-success' : n.freshness === 'stale' ? 'bg-warning text-dark' : n.freshness === 'old' ? 'bg-danger' : 'bg-secondary'}" style="font-size:0.6rem;">${esc(n.age)}</span></div>
                            <div class="node-meta">${n.host}:${n.port}${n.description ? ' — ' + n.description : ''}</div>
                        </div>
                        <button class="btn btn-sm p-0 text-danger border-0 js-admin" onclick="deleteNode(${n.id}, event)" title="Удалить"><i class="bi bi-x-lg" style="font-size: 0.75rem;"></i></button>
                    </div>
                </div>`;
            });
            c.innerHTML = h;
            applyPermissions();
        }

        function updateFilterHint(filter) {
            const hint = document.getElementById('nodeFilterHint');
            if (!hint) return;

            const selected = nodes.find(n => n.id === currentNodeId);
            if (filter && selected && !nodeMatchesFilter(selected)) {
                hint.style.display = '';
                hint.innerHTML = 'Показана нода <strong>' + esc(selected.name) +
                    '</strong> — под фильтр не подходит. <a href="#" onclick="clearNodeFilter(); return false;">сбросить</a>';
            } else {
                hint.style.display = 'none';
            }
        }

        async function selectNode(id) {
            currentNodeId = id;
            renderNodes();
            const n = nodes.find(x => x.id === id);
            if (n) {
                document.getElementById('currentNodeInfo').style.display = 'block';
                document.getElementById('currentNodeName').textContent = n.name;
            }
            await loadExtensions(id);
            await loadNodeStats(id);
        }

        async function loadNodeStats(nodeId) {
            try {
                const res = await fetch(`/api/statistics?node_id=${nodeId}`);
                const s = await res.json();
                document.getElementById('nodeStats').innerHTML = `
                    <div class="row text-center">
                        <div class="col-4"><h5>${s.total}</h5><small>Всего</small></div>
                        <div class="col-4"><h5 class="text-success">${s.active}</h5><small>Активных</small></div>
                        <div class="col-4"><h5 class="text-danger">${s.inactive}</h5><small>Неактивных</small></div>
                    </div>
                `;
            } catch(e) {}
        }

        function showAddNodeModal() {
            document.getElementById('nodeName').value = '';
            document.getElementById('nodeDescription').value = '';
            document.getElementById('nodeHost').value = '';
            document.getElementById('nodePort').value = '';
            nodeModal.show();
        }

        async function saveNode() {
            const data = {
                name: document.getElementById('nodeName').value,
                description: document.getElementById('nodeDescription').value,
                host: document.getElementById('nodeHost').value,
                port: document.getElementById('nodePort').value
            };
            if (!data.name) { showNotification('Ошибка', 'Введите имя ноды', 'danger'); return; }
            try {
                const res = await fetch('/api/nodes', { method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(data) });
                if (res.ok) { nodeModal.hide(); showNotification('Успех', 'Нода добавлена', 'success'); loadNodes(); }
                else { const r = await res.json(); showNotification('Ошибка', r.error, 'danger'); }
            } catch(e) { showNotification('Ошибка', 'Не удалось', 'danger'); }
        }

        async function deleteNode(id, ev) {
            ev.stopPropagation();

            const node = nodes.find(n => n.id === id);
            const name = node ? node.name : 'нода';

            // Удаление ноды уносит с собой её выгрузки и расширения,
            // поэтому подтверждаем вводом имени — случайный клик по ×
            // стоил нам всей базы.
            if (!confirm(`Удалить ноду "${name}"? Вместе с ней удалятся все её выгрузки и расширения.`)) return;

            const typed = prompt(`Для подтверждения введите имя ноды: ${name}`);
            if ((typed || '').trim() !== String(name)) return;
            try {
                await fetch(`/api/nodes/${id}`, { method: 'DELETE' });
                if (currentNodeId === id) { currentNodeId = null; document.getElementById('currentNodeInfo').style.display = 'none'; }
                showNotification('Успех', 'Нода удалена', 'success');
                loadNodes();
            } catch(e) { showNotification('Ошибка', 'Не удалось', 'danger'); }
        }

        async function loadExtensions(nodeId) {
            await loadPatches(nodeId);
            try {
                const res = await fetch(`/api/extensions?node_id=${nodeId}`);
                extensions = await res.json();
                updateStats();
                renderTable();
                const sessionsRes = await fetch(`/api/sessions?node_id=${nodeId}`);
                const sessions = await sessionsRes.json();
                if (sessions.length > 0) document.getElementById('currentNodeSession').textContent = new Date(sessions[0].session_date).toLocaleDateString('ru-RU');
                document.getElementById('currentNodeCount').textContent = `${extensions.length} расширений`;
            } catch(e) { showNotification('Ошибка', 'Не удалось загрузить', 'danger'); }
        }

        async function updateStats() {
            if (!currentNodeId) return;
            try {
                const res = await fetch(`/api/statistics?node_id=${currentNodeId}`);
                const s = await res.json();
                document.getElementById('stats-container').innerHTML = `
                    <div class="col-6 col-sm-3 col-md-2"><div class="stat-tile p-1 text-center"><h6 class="mb-0">${s.total}</h6><small class="text-muted" style="font-size:0.7rem;">Всего</small></div></div>
                    <div class="col-6 col-sm-3 col-md-2"><div class="stat-tile p-1 text-center"><h6 class="mb-0 text-success">${s.active}</h6><small class="text-muted" style="font-size:0.7rem;">Активных</small></div></div>
                    <div class="col-6 col-sm-3 col-md-2"><div class="stat-tile p-1 text-center"><h6 class="mb-0 text-danger">${s.inactive}</h6><small class="text-muted" style="font-size:0.7rem;">Неактивных</small></div></div>
                    <div class="col-6 col-sm-3 col-md-2"><div class="stat-tile p-1 text-center"><h6 class="mb-0 text-warning">${s.distributed}</h6><small class="text-muted" style="font-size:0.7rem;">Распределенных</small></div></div>
                `;
            } catch(e) {}
        }

        // Сортировка таблицы расширений
        let sortField = 'name';
        let sortDir = 1;

        function setSort(field) {
            if (sortField === field) {
                sortDir = -sortDir;
            } else {
                sortField = field;
                sortDir = 1;
            }
            renderTable();
        }

        function sortValue(e, field) {
            if (field === 'active') return e.Активно ? 0 : 1;
            if (field === 'version') return (e.Версия || '').toLowerCase();
            if (field === 'purpose') return (e.Назначение || '').toLowerCase();
            return (e.Имя || '').toLowerCase();
        }

        function updateSortIndicators() {
            document.querySelectorAll('.sort-ind').forEach(el => {
                el.textContent = el.dataset.ind === sortField ? (sortDir > 0 ? '▲' : '▼') : '';
            });
        }

        function renderTable() {
            const tbody = document.getElementById('extensionsTableBody');
            const search = document.getElementById('searchInput').value.toLowerCase();
            const purpose = document.getElementById('purposeFilter').value;
            let filtered = extensions.filter(e => {
                if (search && !(e.Имя || '').toLowerCase().includes(search) && !(e.Синоним || '').toLowerCase().includes(search)) return false;
                if (purpose && e.Назначение !== purpose) return false;
                return true;
            });

            filtered.sort((a, b) => {
                const va = sortValue(a, sortField);
                const vb = sortValue(b, sortField);
                if (va < vb) return -1 * sortDir;
                if (va > vb) return 1 * sortDir;
                return 0;
            });

            let h = '';
            filtered.forEach(e => {
                h += `<tr>
                    <td><input type="checkbox" value="${e.id}" ${selectedExtensions.has(e.id) ? 'checked' : ''} onchange="toggleSelection(${e.id}, this.checked)"></td>
                    <td><span class="${e.Активно ? 'badge-active' : 'badge-inactive'}">${e.Активно ? '✓ Активно' : '✕ Отключено'}</span></td>
                    <td><a href="#" class="ext-link" onclick="showHistory(${e.id}); return false;" title="История по нодам">${esc(e.Имя)}</a>${patchIcon(e.Имя, e.id)}${noteIcon('extension', e.Имя)}</td>
                    <td>${esc(e.Версия)}</td>
                    <td class="col-optional">${esc(e.Назначение)}</td>
                    <td>
                        <button class="btn btn-sm btn-outline-primary js-admin" onclick="editExtension(${e.id})"><i class="bi bi-pencil"></i></button>
                        <button class="btn btn-sm btn-outline-danger js-admin" onclick="deleteExtension(${e.id})"><i class="bi bi-trash"></i></button>
                    </td>
                </tr>`;
            });
            tbody.innerHTML = h || '<tr><td colspan="6" class="text-center">Нет данных</td></tr>';
            updateSortIndicators();
            applyPermissions();
        }

        function noteKey(type, key) { return type + ':' + key; }

        function getNote(type, key) { return notesMap[noteKey(type, key)]; }

        function noteIcon(type, key) {
            const note = getNote(type, key);
            if (!note) return '';
            return ` <i class="bi bi-sticky-fill note-mark" title="${esc(note.text)}" onclick="event.stopPropagation(); openNote('${type}', '${esc(String(key))}')"></i>`;
        }

        async function loadPatches(nodeId) {
            try {
                const target = nodeId === undefined ? currentNodeId : nodeId;
                const url = target
                    ? '/api/patches?limit=500&node_id=' + encodeURIComponent(target)
                    : '/api/patches?limit=500';
                const res = await fetch(url);
                const rows = await res.json();
                patchMap = {};
                rows.forEach(item => {
                    const key = (item.extension_name || '').toLowerCase();
                    patchMap[key] = (patchMap[key] || 0) + 1;
                });
            } catch (e) {
                patchMap = {};
            }
        }

        function patchIcon(name, extensionId) {
            const count = patchMap[(name || '').toLowerCase()];
            if (!count) return '';
            const label = count === 1 ? 'прикреплён файл' : `прикреплено файлов: ${count}`;
            return ` <i class="bi bi-paperclip patch-mark" title="${esc(label)}"` +
                   ` onclick="event.stopPropagation(); showHistory(${extensionId}); return false;"></i>`;
        }

        async function loadNotes() {
            try {
                const res = await fetch('/api/notes');
                const rows = await res.json();
                notesMap = {};
                rows.forEach(note => { notesMap[noteKey(note.entity_type, note.entity_key)] = note; });
            } catch (e) {
                notesMap = {};
            }
        }

        function openNote(type, key) {
            const note = getNote(type, key) || {};
            noteTarget = { type, key };
            document.getElementById('noteTitle').textContent =
                (type === 'node' ? 'Заметка к ноде ' : 'Заметка к расширению ') + key;
            const area = document.getElementById('noteText');
            area.value = note.text || '';
            area.disabled = !canEdit;
            document.getElementById('noteMeta').textContent = note.updated_at
                ? `Изменено ${note.updated_at}${note.author ? ' (' + note.author + ')' : ''}`
                : '';
            noteModal.show();
        }

        async function saveNote() {
            if (!noteTarget || !canEdit) return;
            const text = document.getElementById('noteText').value.trim();
            const res = await fetch('/api/notes', {
                method: 'PUT',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ entity_type: noteTarget.type, entity_key: String(noteTarget.key), text }),
            });
            if (res.ok) {
                noteModal.hide();
                await loadNotes();
                renderNodes();
                renderTable();
            } else {
                const data = await res.json().catch(() => ({}));
                showNotification('Ошибка', data.error || 'Не удалось сохранить', 'danger');
            }
        }

        async function deleteNote() {
            if (!noteTarget || !canEdit) return;
            document.getElementById('noteText').value = '';
            await saveNote();
        }

        async function showHistory(extensionId) {
            const ext = extensions.find(e => e.id === extensionId);
            if (!ext) return;

            const nodeId = currentNodeId;
            const node = nodes.find(n => n.id === nodeId);
            const nodeName = node ? node.name : '';

            document.getElementById('historyTitle').textContent =
                'История: ' + (ext.Имя || '') + (nodeName ? ' — нода ' + nodeName : '');

            const body = document.getElementById('historyBody');
            body.innerHTML = '<div class="text-center py-3"><div class="loading"></div></div>';
            historyModal.show();

            let url = '/api/checks/history?name=' + encodeURIComponent(ext.Имя || '');
            if (nodeId) url += '&node_id=' + encodeURIComponent(nodeId);

            try {
                const res = await fetch(url);
                const rows = await res.json();
                if (!rows.length) {
                    body.innerHTML = '<p class="text-muted mb-0">По этой ноде записей нет.</p>';
                    return;
                }
                let h = '<div class="table-responsive"><table class="table table-sm mb-0"><thead><tr>' +
                        '<th>Дата выгрузки</th><th>Версия</th><th>Статус</th></tr></thead><tbody>';
                rows.forEach(r => {
                    h += `<tr><td>${esc(r.date)}</td><td class="mono">${esc(r.version) || '—'}</td>` +
                         `<td>${r.active ? '<span class="badge-active">✓ Активно</span>' : '<span class="badge-inactive">✕ Отключено</span>'}</td></tr>`;
                });
                h += '</tbody></table></div>';

                historyExtensionName = ext.Имя || '';
                const filesUrl = '/api/patches?extension_name=' + encodeURIComponent(historyExtensionName)
                    + (nodeId ? '&node_id=' + encodeURIComponent(nodeId) : '');
                const filesRes = await fetch(filesUrl);
                const files = await filesRes.json();
                currentPatchFiles = files;
                h += renderPatchFiles(files);
                body.innerHTML = h;
                applyPermissions();
            } catch (e) {
                body.innerHTML = '<p class="text-danger mb-0">Не удалось загрузить историю.</p>';
            }
        }

        function renderPatchFiles(files) {
            let h = '<hr><h6 class="mt-3 mb-2">Файлы патча (' + files.length + ')</h6>';
            if (files.length) {
                h += '<div class="table-responsive"><table class="table table-sm mb-2"><thead><tr>' +
                     '<th>Версия</th><th>Файл</th><th>Размер</th><th>Загружен</th>' +
                     '<th>Комментарий</th><th></th></tr></thead><tbody>';
                files.forEach(file => {
                    // скачивание открыто всем, поэтому кнопка есть всегда
                    const download = `<a class="btn btn-sm btn-outline-primary" href="/api/patches/${file.id}/download" title="Скачать"><i class="bi bi-download"></i></a>`;
                    h += `<tr><td class="mono">${esc(file.version) || '—'}</td>` +
                         `<td>${esc(file.original_name)}</td>` +
                         `<td class="text-nowrap">${esc(file.size_human)}</td>` +
                         `<td class="muted small">${esc(file.uploaded_at) || '—'}<br>${esc(file.uploaded_by) || ''}</td>` +
                         `<td class="muted small">${esc(file.comment) || '—'}</td>` +
                         `<td class="text-nowrap">${download} ` +
                         `<button class="btn btn-sm btn-outline-secondary js-admin" onclick="editPatch(${file.id})" title="Описание"><i class="bi bi-pencil"></i></button> ` +
                         `<button class="btn btn-sm btn-outline-danger js-admin" onclick="deletePatch(${file.id})" title="Удалить"><i class="bi bi-trash"></i></button></td></tr>`;
                });
                h += '</tbody></table></div>';
            } else {
                h += '<p class="muted small mb-2">Файлов нет.</p>';
            }

            if (canEdit) {
                h += '<div class="row g-2 align-items-end js-admin">' +
                     '<div class="col-2"><input class="form-control form-control-sm" id="patchVersion" placeholder="Версия"></div>' +
                     '<div class="col-4"><input class="form-control form-control-sm" id="patchComment" placeholder="Комментарий"></div>' +
                     '<div class="col-3"><input class="form-control form-control-sm" type="file" id="patchFile"></div>' +
                     '<div class="col-3"><button class="btn btn-primary btn-sm w-100" onclick="uploadPatch()">Загрузить файл</button></div>' +
                     '</div>';
            }
            return h;
        }

        async function uploadPatch() {
            const input = document.getElementById('patchFile');
            const version = document.getElementById('patchVersion');
            const comment = document.getElementById('patchComment');
            if (!input || !input.files.length) {
                showNotification('Ошибка', 'Выберите файл', 'warning');
                return;
            }
            const form = new FormData();
            form.append('file', input.files[0]);
            form.append('extension_name', historyExtensionName);
            form.append('version', version ? version.value.trim() : '');
            form.append('comment', comment ? comment.value.trim() : '');
            if (currentNodeId) form.append('node_id', currentNodeId);

            const res = await fetch('/api/patches', { method: 'POST', body: form });
            const data = await res.json().catch(() => ({}));
            if (res.ok) {
                showNotification('Готово', 'Файл загружен', 'success');
                await loadPatches();
                renderTable();
                const id = extensions.find(e => e.Имя === historyExtensionName);
                showHistory(id ? id.id : null);
            } else {
                showNotification('Ошибка', data.error || 'Не удалось загрузить', 'danger');
            }
        }

        function editPatch(patchId) {
            const file = currentPatchFiles.find(item => item.id === patchId);
            if (!file) return;
            patchEditId = patchId;
            document.getElementById('patchEditVersion').value = file.version || '';
            document.getElementById('patchEditComment').value = file.comment || '';
            document.getElementById('patchEditMeta').textContent =
                `${file.original_name} · ${file.size_human}` +
                (file.node_name ? ` · нода ${file.node_name}` : '') +
                (file.uploaded_at ? ` · загружен ${file.uploaded_at}` : '');

            // Bootstrap не умеет вложенные модалки: второе окно оказывается
            // за первым. Поэтому историю закрываем и открываем её снова
            // после сохранения или отмены.
            reopenHistoryAfterEdit = true;
            pendingPatchEdit = true;
            historyModal.hide();
        }

        async function savePatchEdit() {
            if (!patchEditId) return;
            const version = document.getElementById('patchEditVersion').value.trim();
            const comment = document.getElementById('patchEditComment').value.trim();

            const res = await fetch('/api/patches/' + patchEditId, {
                method: 'PUT',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ version: version, comment: comment }),
            });
            if (!res.ok) {
                const data = await res.json().catch(() => ({}));
                showNotification('Ошибка', data.error || 'Не удалось сохранить', 'danger');
                return;
            }
            await loadPatches();
            renderTable();
            patchEditModal.hide();
        }

        async function deletePatch(patchId) {
            if (!confirm('Удалить файл?')) return;
            const res = await fetch('/api/patches/' + patchId, { method: 'DELETE' });
            if (res.ok) {
                await loadPatches();
                renderTable();
                const id = extensions.find(e => e.Имя === historyExtensionName);
                showHistory(id ? id.id : null);
            } else {
                showNotification('Ошибка', 'Не удалось удалить файл', 'danger');
            }
        }

        // Без страниц таблица рендерит все строки, поэтому ввод в поиск
        // притормаживаем: иначе перерисовка на каждое нажатие.
        let filterTimer = null;
        function filterExtensions() {
            clearTimeout(filterTimer);
            filterTimer = setTimeout(renderTable, 250);
        }
        function toggleSelection(id, checked) { checked ? selectedExtensions.add(id) : selectedExtensions.delete(id); }
        function toggleSelectAll() {
            const chk = document.getElementById('selectAll').checked;
            document.querySelectorAll('#extensionsTableBody input[type="checkbox"]').forEach(cb => {
                cb.checked = chk;
                chk ? selectedExtensions.add(parseInt(cb.value)) : selectedExtensions.delete(parseInt(cb.value));
            });
        }

        function showAddModal() {
            if (!currentNodeId) { showNotification('Внимание', 'Выберите ноду', 'warning'); return; }
            document.getElementById('modalTitle').textContent = 'Добавить расширение';
            document.getElementById('extensionId').value = '';
            document.getElementById('name').value = '';
            document.getElementById('version').value = '';
            document.getElementById('purpose').value = '';
            document.getElementById('synonym').value = '';
            document.getElementById('isActive').checked = true;
            extensionModal.show();
        }

        function editExtension(id) {
            const e = extensions.find(x => x.id === id);
            if (!e) return;
            document.getElementById('modalTitle').textContent = 'Редактировать';
            document.getElementById('extensionId').value = e.id;
            document.getElementById('name').value = e.Имя || '';
            document.getElementById('version').value = e.Версия || '';
            document.getElementById('purpose').value = e.Назначение || '';
            document.getElementById('synonym').value = e.Синоним || '';
            document.getElementById('isActive').checked = e.Активно;
            extensionModal.show();
        }

        async function saveExtension() {
            const id = document.getElementById('extensionId').value;
            const data = {
                Имя: document.getElementById('name').value,
                Версия: document.getElementById('version').value,
                Назначение: document.getElementById('purpose').value,
                Синоним: document.getElementById('synonym').value,
                Активно: document.getElementById('isActive').checked
            };
            if (!data.Имя) { showNotification('Ошибка', 'Имя обязательно', 'danger'); return; }
            try {
                const url = id ? `/api/extensions/${id}` : '/api/extensions';
                const method = id ? 'PUT' : 'POST';
                if (!id && currentNodeId) data.node_id = currentNodeId;
                const res = await fetch(url, { method, headers: {'Content-Type': 'application/json'}, body: JSON.stringify(data) });
                if (res.ok) { extensionModal.hide(); showNotification('Успех', 'Сохранено', 'success'); loadExtensions(currentNodeId); }
            } catch(e) { showNotification('Ошибка', 'Не удалось', 'danger'); }
        }

        async function deleteExtension(id) {
            if (!confirm('Удалить?')) return;
            try {
                await fetch(`/api/extensions/${id}`, { method: 'DELETE' });
                selectedExtensions.delete(id);
                showNotification('Успех', 'Удалено', 'success');
                loadExtensions(currentNodeId);
            } catch(e) { showNotification('Ошибка', 'Не удалось', 'danger'); }
        }

        async function downloadSelectedFiles() {
            const names = extensions
                .filter(e => selectedExtensions.has(e.id))
                .map(e => e.Имя)
                .filter(Boolean);

            if (!names.length) {
                showNotification('Ошибка', 'Не выбрано ни одного расширения', 'warning');
                return;
            }

            const res = await fetch('/api/patches/download-zip', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ names: names, node_id: currentNodeId }),
            });

            if (!res.ok) {
                const data = await res.json().catch(() => ({}));
                showNotification('Ошибка', data.error || 'Не удалось скачать файлы', 'danger');
                return;
            }

            // имя архива берём из заголовка, иначе браузер сохранит blob
            let filename = 'patches.zip';
            const disposition = res.headers.get('Content-Disposition') || '';
            const match = disposition.match(/filename\*?=(?:UTF-8'')?"?([^";]+)"?/i);
            if (match) filename = decodeURIComponent(match[1]);

            const blob = await res.blob();
            const url = URL.createObjectURL(blob);
            const link = document.createElement('a');
            link.href = url;
            link.download = filename;
            document.body.appendChild(link);
            link.click();
            link.remove();
            URL.revokeObjectURL(url);
            showNotification('Готово', `Скачано расширений: ${names.length}`, 'success');
        }

        async function bulkDelete() {
            if (selectedExtensions.size === 0) return;
            const count = selectedExtensions.size;
            if (!confirm(`Удалить ${count} расширений? Действие необратимо.`)) return;
            // Крупную пачку подтверждаем словом: случайно нажатая кнопка
            // «Удалить» уносила сотни строк без возможности отката.
            if (count > 20) {
                const typed = prompt(`Для подтверждения введите УДАЛИТЬ (${count} записей)`);
                if ((typed || '').trim().toUpperCase() !== 'УДАЛИТЬ') return;
            }
            try {
                await fetch('/api/extensions/bulk-delete', { method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({ids: Array.from(selectedExtensions)}) });
                selectedExtensions.clear();
                showNotification('Успех', 'Удалено', 'success');
                loadExtensions(currentNodeId);
            } catch(e) { showNotification('Ошибка', 'Не удалось', 'danger'); }
        }

        async function bulkToggle(activate) {
            if (selectedExtensions.size === 0) return;
            try {
                await fetch('/api/bulk-toggle', { method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({ids: Array.from(selectedExtensions), activate}) });
                selectedExtensions.clear();
                showNotification('Успех', activate ? 'Активировано' : 'Деактивировано', 'success');
                loadExtensions(currentNodeId);
            } catch(e) { showNotification('Ошибка', 'Не удалось', 'danger'); }
        }

        function showImportModal() {
            const select = document.getElementById('importNodeId');
            let opts = '<option value="">Выберите ноду</option>';
            nodes.forEach(n => { opts += `<option value="${n.id}" ${currentNodeId === n.id ? 'selected' : ''}>${esc(n.name)}</option>`; });
            select.innerHTML = opts;
            importModal.show();
        }

        async function importData() {
            const nodeId = document.getElementById('importNodeId').value;
            const file = document.getElementById('fileInput').files[0];
            if (!nodeId) { showNotification('Ошибка', 'Выберите ноду', 'danger'); return; }
            if (!file) { showNotification('Ошибка', 'Выберите файл', 'danger'); return; }
            const fd = new FormData();
            fd.append('file', file);
            fd.append('node_id', nodeId);
            try {
                const res = await fetch('/api/import', { method: 'POST', body: fd });
                const r = await res.json();
                if (res.ok) { importModal.hide(); showNotification('Успех', `Импортировано ${r.imported}`, 'success'); loadNodes(); selectNode(nodeId); }
                else showNotification('Ошибка', r.error, 'danger');
            } catch(e) { showNotification('Ошибка', 'Не удалось', 'danger'); }
        }

        function exportToExcel() {
            window.location.href = currentNodeId ? `/api/export/excel?node_id=${currentNodeId}` : '/api/export/excel';
        }

        function showCompareNodesModal() {
            const container = document.getElementById('nodeCheckboxes');
            let h = '';
            nodes.forEach(n => {
                h += `<div class="node-checkbox-item"><input class="form-check-input node-compare-cb" type="checkbox" value="${n.id}" id="node_${n.id}"><label for="node_${n.id}">${esc(n.name)}</label></div>`;
            });
            container.innerHTML = h;
            document.getElementById('compareResults').style.display = 'none';
            compareNodesModal.show();
        }

        function selectAllNodes(select) {
            document.querySelectorAll('.node-compare-cb').forEach(cb => cb.checked = select);
        }

        async function performCompareNodes() {
            const selected = Array.from(document.querySelectorAll('.node-compare-cb:checked')).map(cb => cb.value);
            if (selected.length < 2) { showNotification('Ошибка', 'Выберите минимум 2 ноды', 'warning'); return; }
            try {
                const res = await fetch('/api/compare/all-nodes', { method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({node_ids: selected}) });
                const data = await res.json();
                if (res.ok) { lastCompareData = data; displayCompareResults(data); }
                else showNotification('Ошибка', data.error, 'danger');
            } catch(e) { showNotification('Ошибка', 'Не удалось сравнить', 'danger'); }
        }

        function displayCompareResults(data) {
            let summaryHtml = '';
            data.nodes.forEach(n => { summaryHtml += `<span class="node-stat-badge"><strong>${esc(n.name)}</strong>: ${n.total} расш. <span class="text-success">(${n.active} акт.)</span></span>`; });
            document.getElementById('compareSummary').innerHTML = summaryHtml;
            document.getElementById('totalUnique').textContent = data.summary.total_unique;
            document.getElementById('commonAll').textContent = data.summary.common_all;
            
            let matrixHtml = '<thead><tr><th>Расширение</th>';
            data.nodes.forEach(n => { matrixHtml += `<th>${esc(n.name)}<br><small class="text-white-50">${n.session_date || 'нет данных'}</small></th>`; });
            matrixHtml += '</tr></thead><tbody>';
            let rows = data.matrix;
            if (matrixFilter === 'missing') rows = rows.filter(r => !r.all_present);
            else if (matrixFilter === 'versions') rows = rows.filter(r => r.version_differs);

            const counter = document.getElementById('matrixCount');
            if (counter) counter.textContent = `Показано ${rows.length} из ${data.matrix.length}`;
            if (rows.length === 0) {
                const empty = matrixFilter === 'versions'
                    ? 'Версии на выбранных нодах совпадают'
                    : 'Расхождений нет — наборы расширений совпадают';
                matrixHtml += '<tr><td colspan="' + (data.nodes.length + 1) + '" class="text-center text-muted py-3">' + empty + '</td></tr>';
            }
            rows.forEach(row => {
                const versions = (row.versions && row.versions.length)
                    ? row.versions
                    : (row.version ? row.version.split(', ') : []);

                const rowVersions = versions.length > 1
                    ? versions.map(v => '<span class="badge bg-warning text-dark ms-1">' + esc(v) + '</span>').join('')
                    : (versions.length ? '<small class="text-muted">v' + esc(versions[0]) + '</small>' : '');

                matrixHtml += '<tr>';
                matrixHtml += `<td><strong>${esc(row.name)}</strong><br>${rowVersions}</td>`;
                row.presence.forEach(p => {
                    if (!p.present) {
                        matrixHtml += '<td class="present-no"><i class="bi bi-x-circle"></i></td>';
                        return;
                    }
                    const cellVersion = p.version ? '<small class="d-block">' + esc(p.version) + '</small>' : '';
                    matrixHtml += '<td class="present-yes"><i class="bi bi-check-circle-fill"></i>' + cellVersion + '</td>';
                });
                matrixHtml += '</tr>';
            });
            matrixHtml += '</tbody>';
            document.getElementById('matrixTable').innerHTML = matrixHtml;
            
            const commonExtensions = data.matrix.filter(r => r.all_present);
            let commonHtml = '';
            if (commonExtensions.length === 0) commonHtml = '<p class="text-center text-muted py-3">Нет расширений, общих для всех выбранных нод</p>';
            else {
                commonExtensions.forEach(r => {
                    const ext = r.presence.find(p => p.present)?.extension;
                    const synonym = ext ? (ext.Синоним || '').substring(0, 80) : '';
                    commonHtml += `<div class="common-item"><div class="d-flex"><i class="bi bi-check-circle-fill text-success me-2 mt-1"></i><div><strong>${esc(r.name)}</strong> <span class="badge bg-secondary ms-2">v${esc(r.version)}</span>${ext ? `<span class="badge ${ext.Активно ? 'bg-success' : 'bg-danger'} ms-1">${ext.Активно ? 'Активно' : 'Неактивно'}</span>` : ''}${synonym ? `<br><small class="text-muted">${esc(synonym)}${synonym.length >= 80 ? '...' : ''}</small>` : ''}</div></div></div>`;
                });
            }
            document.getElementById('commonList').innerHTML = commonHtml;
            
            let uniqueHtml = '';
            data.nodes.forEach(node => {
                const uniqueForNode = data.matrix.filter(r => r.present_count === 1 && r.presence.find(p => p.node_id === node.id)?.present);
                if (uniqueForNode.length > 0) {
                    uniqueHtml += `<div class="unique-node-header"><i class="bi bi-hdd"></i> ${esc(node.name)} (${uniqueForNode.length} уникальных)</div>`;
                    uniqueForNode.forEach(r => {
                        const ext = r.presence.find(p => p.node_id === node.id)?.extension;
                        const synonym = ext ? (ext.Синоним || '').substring(0, 80) : '';
                        uniqueHtml += `<div class="unique-item"><div class="d-flex"><i class="bi bi-star-fill text-warning me-2 mt-1"></i><div><strong>${esc(r.name)}</strong> <span class="badge bg-secondary ms-2">v${esc(r.version)}</span>${ext ? `<span class="badge ${ext.Активно ? 'bg-success' : 'bg-danger'} ms-1">${ext.Активно ? 'Активно' : 'Неактивно'}</span>` : ''}${synonym ? `<br><small class="text-muted">${esc(synonym)}${synonym.length >= 80 ? '...' : ''}</small>` : ''}</div></div></div>`;
                    });
                }
            });
            if (uniqueHtml === '') uniqueHtml = '<p class="text-center text-muted py-3">Нет уникальных расширений</p>';
            document.getElementById('uniqueList').innerHTML = uniqueHtml;
            document.getElementById('compareResults').style.display = 'block';
        }

        function setMatrixFilter(mode) {
            matrixFilter = mode;
            if (lastCompareData) displayCompareResults(lastCompareData);
        }

        async function exportCompareToExcel() {
            const selected = Array.from(document.querySelectorAll('.node-compare-cb:checked')).map(cb => cb.value);
            if (selected.length < 2) { showNotification('Ошибка', 'Выберите минимум 2 ноды для экспорта', 'warning'); return; }
            try {
                const res = await fetch('/api/compare/export-excel', { method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({node_ids: selected}) });
                if (res.ok) {
                    const blob = await res.blob();
                    const url = window.URL.createObjectURL(blob);
                    const a = document.createElement('a');
                    a.href = url;
                    a.download = `compare_matrix_${new Date().toISOString().slice(0,10)}.xlsx`;
                    document.body.appendChild(a);
                    a.click();
                    window.URL.revokeObjectURL(url);
                    document.body.removeChild(a);
                    showNotification('Успех', 'Экспорт начат', 'success');
                } else {
                    const err = await res.json();
                    showNotification('Ошибка', err.error, 'danger');
                }
            } catch(e) { showNotification('Ошибка', 'Не удалось экспортировать', 'danger'); }
        }
