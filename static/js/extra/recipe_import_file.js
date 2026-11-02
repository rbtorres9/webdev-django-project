(function () {
  const form = document.getElementById('json-import-form');
  const dataEl = document.getElementById('existing-names');
  // Do nothing unless the preview table is on the page.
  if (!form || !dataEl) return;

  const existing = JSON.parse(dataEl.textContent);  // { "lowercase name": "Actual Name" }
  const overwrite = form.querySelector('input[name="overwrite"]');
  const msg = document.getElementById('import-msg');
  const key = s => s.trim().toLowerCase();
  const rows = () => [...form.querySelectorAll('tr.import-row')];
  const nameOf = row => row.querySelector('input.recipe-name').value.trim();

  // Show "(you already have ...)" next to names that match a saved recipe, as you type.
  function refresh() {
    for (const row of rows()) {
      const match = existing[key(nameOf(row))];
      row.querySelector('.exists-note').textContent = match ? `(you already have "${match}")` : '';
    }
  }

  form.addEventListener('input', e => {
    if (e.target.matches('input.recipe-name')) refresh();
  });

  form.addEventListener('submit', e => {
    if (!e.submitter || e.submitter.value !== 'save') return;  // Cancel goes straight through
    msg.textContent = '';
    overwrite.value = '';

    const names = rows()
      .filter(row => row.querySelector('input[name="pick"]').checked)
      .map(nameOf);

    // Two ticked rows with the same name can't both be saved.
    const seen = new Set();
    for (const name of names) {
      if (seen.has(key(name))) {
        e.preventDefault();
        msg.textContent = `"${name}" is ticked more than once. Rename one of them.`;
        return;
      }
      seen.add(key(name));
    }

    const conflicts = names.filter(name => existing[key(name)]).map(name => existing[key(name)]);
    if (conflicts.length) {
      const ok = confirm(
        'These recipes already exist:\n\n' + conflicts.join('\n') +
        '\n\nOK = overwrite them with the imported versions.' +
        '\nCancel = go back and rename them first.'
      );
      if (!ok) {
        e.preventDefault();
        return;
      }
      overwrite.value = '1';
    }
  });

  refresh();
})();