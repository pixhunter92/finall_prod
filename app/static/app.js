'use strict';

const search = document.getElementById('search');
const nodeFilter = document.getElementById('nodeFilter');
const showArchived = document.getElementById('showArchived');
const summary = document.getElementById('summary');

const groups = Array.from(document.querySelectorAll('.group'));

function esc(value) {
  return String(value ?? '').replace(/[&<>"']/g, (ch) => ({
    '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;',
  }[ch]));
}

function apply() {
  const term = search.value.trim().toLowerCase();
  const node = nodeFilter.value;
  const withArchive = showArchived.checked;
  const filtering = Boolean(term) || Boolean(node);

  let visible = 0;

  groups.forEach((group) => {
    const isArchive = group.dataset.group === 'archived';
    let groupTotal = 0;

    group.querySelectorAll('.node-group').forEach((block) => {
      const rows = Array.from(block.querySelectorAll('tbody tr[data-name]'));
      let shown = 0;

      rows.forEach((row) => {
        const matchesTerm = !term || row.dataset.name.includes(term);
        const matchesNode = !node || row.dataset.node === node;
        const show = matchesTerm && matchesNode;

        row.style.display = show ? '' : 'none';
        if (show) shown += 1;
      });

      const counter = block.querySelector('.count');
      if (counter) counter.textContent = shown;

      block.style.display = shown > 0 ? '' : 'none';
      if (shown > 0 && filtering) block.open = true;

      groupTotal += shown;
    });

    const counter = group.querySelector(':scope > summary > .count');
    if (counter) counter.textContent = groupTotal;

    const showGroup = groupTotal > 0 && (isArchive ? withArchive : true);
    group.style.display = showGroup ? '' : 'none';
    if (showGroup && filtering) group.open = true;

    if (!isArchive) visible += groupTotal;
  });

  summary.textContent = `актуальных: ${visible}`;
}

[search, nodeFilter, showArchived].forEach((element) => {
  if (!element) return;
  element.addEventListener('input', apply);
  element.addEventListener('change', apply);
});

apply();
