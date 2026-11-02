(function () {
  const input = document.getElementById('search');
  if (!input) return;

  const rows = document.querySelectorAll('tr.search-row');
  const noMatch = document.getElementById('search-no-match');
  const clearBtn = document.getElementById('search-clear');

  function filterRows() {
    const term = input.value.trim().toLowerCase();
    let shown = 0;

    rows.forEach(function (row) {
      const match = row.dataset.name.includes(term);
      row.hidden = !match;
      if (match) shown++;
    });

    if (noMatch) {
      noMatch.hidden = shown > 0 || rows.length === 0;
      noMatch.querySelector('span').textContent = input.value.trim();
    }
  }

  input.addEventListener('input', filterRows);

  if (clearBtn) {
    clearBtn.addEventListener('click', function () {
      input.value = '';
      filterRows();
      input.focus();
    });
  }

  filterRows();
})();