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

  const FORM_UNITS = { ...UNITS, ...COUNT_UNITS };

  // Refill a row's unit dropdown with only the units of its selected type
  function fillUnits(row) {
    const type = row.querySelector('select.unit-type').value;
    const unit = row.querySelector('select[name$="-unit"]');
    const current = unit.value;
    const keys = Object.keys(FORM_UNITS).filter(k => FORM_UNITS[k].dim === type);
    unit.replaceChildren(
      new Option('---', ''),
      ...keys.map(k => new Option(FORM_UNITS[k].label, k))
    );
    unit.value = keys.includes(current) ? current : '';
  }

  // Fill a row's unit type dropdown and pre-select it from the row's current unit
  function setupRow(row) {
    const type = row.querySelector('select.unit-type');
    const unit = row.querySelector('select[name$="-unit"]');
    type.replaceChildren(
      new Option('---', ''),
      ...Object.entries(UNIT_TYPES).map(([value, label]) => new Option(label, value))
    );
    type.value = FORM_UNITS[unit.value]?.dim || '';
    fillUnits(row);
  }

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
    setupRow(tbody.lastElementChild);  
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

  // changing the type refilters that row's units
  tbody.addEventListener('change', e => {
    if (e.target.matches('select.unit-type')) fillUnits(e.target.closest('tr'));
  });

  // save a new unit
  // add a unit without leaving the form
  const unitBox = document.getElementById('unit-add');
  if (unitBox) {
    const $ = id => document.getElementById(id);
    const label = $('new-unit-label'), dim = $('new-unit-dim'), base = $('new-unit-base');
    const metric = $('new-unit-metric'), us = $('new-unit-us'), unitMsg = $('new-unit-msg');
    const csrf = document.querySelector('[name=csrfmiddlewaretoken]').value;

    dim.replaceChildren(...Object.entries(UNIT_TYPES).map(([v, l]) => new Option(l, v)));

    // Count units have no conversion: hide amount + systems; show g or mL for the others
    function syncDim() {
      $('new-unit-convert').hidden = dim.value === 'count';
      $('new-unit-base-unit').textContent = dim.value === 'mass' ? 'g' : 'mL';
    }
    dim.addEventListener('change', syncDim);
    syncDim();

    async function saveUnit() {
      const body = new FormData();
      body.append('label', label.value);
      body.append('dim', dim.value);
      if (dim.value !== 'count') {
        body.append('base', base.value);
        if (metric.checked) body.append('in_metric', 'on');
        if (us.checked) body.append('in_us', 'on');
      }
      unitMsg.textContent = 'Saving…';
      let res, data;
      try {
        res = await fetch(unitBox.dataset.url, { method: 'POST', headers: { 'X-CSRFToken': csrf }, body });
        data = await res.json();
      } catch {
        unitMsg.textContent = 'Could not reach the server.';
        return;
      }
      if (!res.ok) {
        const errors = data.errors
          ? Object.values(data.errors).flat().map(e => e.message)
          : [data.error || 'Could not add the unit.'];
        unitMsg.textContent = errors.join(' ');
        return;
      }
      const u = data.unit;
      FORM_UNITS[u.code] = { label: u.label, dim: u.dim };
      tbody.querySelectorAll('tr.line-row').forEach(fillUnits);
      label.value = '';
      base.value = '';
      unitMsg.textContent = `Added "${u.label}".`;
    }

    $('new-unit-save').addEventListener('click', saveUnit);
    // Enter inside the panel adds the unit instead of submitting the recipe
    unitBox.addEventListener('keydown', e => {
      if (e.key === 'Enter' && e.target.matches('input')) {
        e.preventDefault();
        saveUnit();
      }
    });
  }


  tbody.querySelectorAll('tr.line-row').forEach(setupRow);

  refresh();
})();