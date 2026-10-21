(function () {
  const table = document.getElementById('ingredient-lines');
  const addBtn = document.getElementById('add-line');
  const tpl = document.getElementById('line-template');
  const total = document.getElementById('id_lines-TOTAL_FORMS');
  const datalist = document.getElementById('ingredient-names');
  const msg = document.getElementById('line-msg');

  // Do nothing if this isn't the recipe form page.
  if (!table || !addBtn || !tpl || !total || !datalist || !msg) return;

  const tbody = table.tBodies[0];
  const norm = s => s.trim().replace(/\s+/g, ' ');
  const known = new Set([...datalist.options].map(o => o.value.toLowerCase()));

  function nameInputs() {
    return [...tbody.querySelectorAll('input[name$="-name"]')];
  }

  // Mark new names and warn about duplicates (the server still enforces it).
  function refresh() {
    const seen = new Set();
    let dup = '';
    for (const input of nameInputs()) {
      const name = norm(input.value);
      const key = name.toLowerCase();
      const flag = input.closest('tr').querySelector('.new-flag');
      if (flag) flag.textContent = key && !known.has(key) ? '(new)' : '';
      if (!key) continue;
      if (seen.has(key)) dup = name;
      seen.add(key);
    }
    msg.textContent = dup ? `"${dup}" is listed more than once.` : '';
  }

  function addRow() {
    const index = Number(total.value);
    const html = tpl.innerHTML.replace(/__prefix__/g, index);
    tbody.insertAdjacentHTML('beforeend', html);
    total.value = index + 1;
    tbody.lastElementChild.querySelector('input[name$="-name"]').focus();
  }

  addBtn.addEventListener('click', addRow);

  // Enter in an ingredient name adds a new row instead of submitting the recipe.
  tbody.addEventListener('keydown', e => {
    if (e.key === 'Enter' && e.target.matches('input[name$="-name"]')) {
      e.preventDefault();
      addRow();
    }
  });

  tbody.addEventListener('input', refresh);

  // Undo = remove a row that was added in this session.
  tbody.addEventListener('click', e => {
    if (e.target.classList.contains('undo')) {
      e.target.closest('tr').remove();
      refresh();
    }
  });

  refresh();
})();