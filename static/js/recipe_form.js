(function () {
  const input = document.getElementById('new-ingredient-input');
  const addBtn = document.getElementById('new-ingredient-add');
  const list = document.getElementById('pending-list');
  const msg = document.getElementById('new-ingredient-msg');
  const existing = document.getElementById('existing-ingredients');

  // Do nothing if this isn't the recipe form page.
  if (!input || !addBtn || !list || !msg || !existing) return;

  const norm = s => s.trim().replace(/\s+/g, ' ');

  function pendingKeys() {
    return [...list.querySelectorAll('li')].map(li => li.dataset.name.toLowerCase());
  }

  function findExistingCheckbox(key) {
    for (const label of existing.querySelectorAll('label')) {
      if (label.textContent.trim().toLowerCase() === key) {
        return label.querySelector('input[type=checkbox]');
      }
    }
    return null;
  }

  function addPending(name) {
    const li = document.createElement('li');
    li.dataset.name = name;

    const text = document.createElement('span');
    text.textContent = name + ' (new)';

    const hidden = document.createElement('input');
    hidden.type = 'hidden';
    hidden.name = 'new_ingredients';
    hidden.value = name;

    const undo = document.createElement('button');
    undo.type = 'button';
    undo.className = 'undo';
    undo.textContent = 'Undo';

    li.append(text, hidden, undo);
    list.appendChild(li);
  }

  function handleAdd() {
    const name = norm(input.value);
    msg.textContent = '';
    if (!name) return;
    const key = name.toLowerCase();

    const box = findExistingCheckbox(key);
    if (box) {
      box.checked = true;
      msg.textContent = 'Already exists, so it was ticked for you.';
    } else if (pendingKeys().includes(key)) {
      msg.textContent = 'Already added.';
    } else {
      addPending(name);
    }
    input.value = '';
    input.focus();
  }

  addBtn.addEventListener('click', handleAdd);

  // Enter should add the ingredient, not submit the whole recipe form.
  input.addEventListener('keydown', e => {
    if (e.key === 'Enter') {
      e.preventDefault();
      handleAdd();
    }
  });

  // Undo = remove that pending item (its hidden input goes with it).
  list.addEventListener('click', e => {
    if (e.target.classList.contains('undo')) {
      e.target.closest('li').remove();
      msg.textContent = '';
    }
  });
})();