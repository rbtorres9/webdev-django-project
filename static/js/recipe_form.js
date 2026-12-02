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
    let keys = Object.keys(FORM_UNITS).filter(k => FORM_UNITS[k].dim === type);
    if (type === 'mass') keys = keys.concat(MASS_VOLUME_EXTRAS.filter(k => FORM_UNITS[k]));
    unit.replaceChildren(
      new Option('---', ''),
      ...keys.map(k => new Option(FORM_UNITS[k].label, k))
    );
    unit.value = keys.includes(current) ? current : '';
  }

  // Django fills the type options; only pre-select when nothing was chosen
  function setupRow(row) {
    const type = row.querySelector('select.unit-type');
    const unit = row.querySelector('select[name$="-unit"]');
    if (!type.value) type.value = FORM_UNITS[unit.value]?.dim || '';
    fillUnits(row);
  }

  function nameInputs() {
    return [...tbody.querySelectorAll('input[name$="-name"]')];
  }

  // Mark names that aren't in the ingredient list yet.
  function refresh() {
    for (const input of nameInputs()) {
      const key = norm(input.value).toLowerCase();
      const flag = input.closest('tr').querySelector('.new-flag');
      if (flag) flag.textContent = key && !known.has(key) ? '(new)' : '';
    }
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
    if (e.key === 'Enter' && e.target.matches('input[name$="-name"], input[name$="-texture"]')) {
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


  // --- ADDED: on save, ask for missing tsp/tbsp/cup -> g weights ---
  const recipeForm = document.getElementById('recipe-form');
  const weightEl = document.getElementById('weight-data');
  const FILLED = (weightEl && JSON.parse(weightEl.textContent)) || {};

  // Ask once; returns the grams as text, or '' to use the fallback
  function askGrams(name, unitKey) {
    const label = FORM_UNITS[unitKey].label;
    const fallback = DEFAULT_GRAMS[unitKey] ?? UNITS[unitKey].base;
    const note = `Leave empty to use the default (${fallback} g).`;
    let question = `How many grams is 1 ${label} of ${name}?\n${note}`;
    while (true) {
      const answer = prompt(question, '');
      if (answer === null || answer.trim() === '') return '';    // Cancel or empty -> fallback
      const n = Number(answer.trim());
      if (n > 0) return String(n);
      question = `Please enter a number above 0.\nGrams in 1 ${label} of ${name}?\n${note}`;
    }
  }

  recipeForm.addEventListener('submit', () => {
    const asked = {};                                    // same ingredient + unit on two lines: ask once
    for (const row of tbody.querySelectorAll('tr.line-row')) {
      if (row.querySelector('input[name$="-DELETE"]')?.checked) continue;
      const name = norm(row.querySelector('input[name$="-name"]').value);
      const type = row.querySelector('select.unit-type').value;
      const unitKey = row.querySelector('select[name$="-unit"]').value;
      const grams = row.querySelector('input[name$="-grams"]');
      if (!name || !grams || grams.value) continue;
      if (type !== 'mass' || !MASS_VOLUME_EXTRAS.includes(unitKey)) continue;
      if ((FILLED[name.toLowerCase()] || []).length) continue;

      const key = `${name.toLowerCase()}|${unitKey}`;
      if (!(key in asked)) asked[key] = askGrams(name, unitKey);
      grams.value = asked[key];
    }
  });

  tbody.querySelectorAll('tr.line-row').forEach(setupRow);

  refresh();
})();