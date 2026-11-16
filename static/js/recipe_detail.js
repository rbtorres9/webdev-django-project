


// --- SAVED PREFERENCES ---

const ingredientList = document.getElementById("ingredient-list");
const STORAGE_KEY = `recipe-units-${ingredientList.dataset.recipe}`;

// Empty prefs: chosen system, serving count, per-row unit choices for each system
function freshPrefs(sys) {
  return { system: sys, serves: null, units: { metric: {}, us: {} } };
}

// Read saved prefs; return null if missing, malformed, or storage is blocked
function loadPrefs() {
  try {
    const saved = JSON.parse(localStorage.getItem(STORAGE_KEY));
    if (saved && SYSTEMS[saved.system] && saved.units?.metric && saved.units?.us) {
      return saved;
    }
  } catch (e) {}
  return null;
}

function savePrefs() {
  try { localStorage.setItem(STORAGE_KEY, JSON.stringify(prefs)); } catch (e) {}
}

function clearPrefs() {
  try { localStorage.removeItem(STORAGE_KEY); } catch (e) {}
}


// --- STATE ---

const checkedRadio = document.querySelector('input[name="units"]:checked');
let prefs = loadPrefs() || freshPrefs(checkedRadio.value);
let system = prefs.system;

const servesInput = document.getElementById("serves");
const originalServings = parseFloat(servesInput.dataset.servings) || 1;

// Valid serving count typed in the box, or null if empty / zero / negative
function readServes() {
  const n = parseFloat(servesInput.value);
  return n > 0 ? n : null;
}

// Restore the saved serving count, then derive the scaling factor from the box
if (prefs.serves > 0) servesInput.value = prefs.serves;
let factor = (readServes() ?? originalServings) / originalServings;

// Make the visible radio match the saved system
document.querySelector(`input[name="units"][value="${system}"]`).checked = true;


// --- HELPERS ---

// Round to 2 decimals and drop trailing zeros: 8.80 -> "8.8", 2.00 -> "2"
function formatQty(n) {
  return String(Number(n.toFixed(2)));
}

// A row's original amount (scaled) converted to grams or mL
function baseQty(li) {
  return parseFloat(li.dataset.qty) * factor * UNITS[li.dataset.unit].base;
}

// Largest candidate unit that still gives a value of 1 or more
function bestUnit(amount, candidates) {
  let pick = candidates[0];
  for (const key of candidates) {
    if (amount / UNITS[key].base >= 1) pick = key;
  }
  return pick;
}


// --- ROWS ---

// Replace the unit <span> with an empty <select> (skips units not in UNITS, e.g. "piece", "pinch")
function setupRow(li) {
  if (!UNITS[li.dataset.unit]) return;
  const select = document.createElement("select");
  select.className = "unit";
  select.setAttribute("aria-label", "Unit");
  select.addEventListener("change", () => {
    prefs.units[system][li.dataset.line] = select.value;
    savePrefs();
    updateQty(li);
  });
  li.querySelector(".unit").replaceWith(select);
}

// Fill a row's dropdown for the current system and pick its unit
function fillOptions(li) {
  const select = li.querySelector("select.unit");
  if (!select) return;
  const stored = li.dataset.unit;
  const list = SYSTEMS[system][UNITS[stored].dim];
  select.replaceChildren(...list.options.map((key) => new Option(UNITS[key].label, key)));

  const saved = prefs.units[system][li.dataset.line];
  if (list.options.includes(saved)) {
    select.value = saved;                                  // user's saved choice
  } else if (list.options.includes(stored)) {
    select.value = stored;                                 // original unit
  } else {
    select.value = bestUnit(baseQty(li), list.auto);       // best automatic fit
  }
}

// Show the row's amount in its selected unit (or just scaled, for rows with no dropdown)
function updateQty(li) {
  const select = li.querySelector("select.unit");
  const qty = select
    ? baseQty(li) / UNITS[select.value].base
    : parseFloat(li.dataset.qty) * factor;
  li.querySelector(".qty").textContent = formatQty(qty);
}


// --- WIRING ---

const rows = ingredientList.querySelectorAll("li[data-qty]");

function renderAll() {
  rows.forEach((li) => {
    fillOptions(li);
    updateQty(li);
  });
}

rows.forEach(setupRow);
renderAll();

// Metric / US radios
document.querySelectorAll('input[name="units"]').forEach((radio) => {
  radio.addEventListener("change", () => {
    system = radio.value;
    prefs.system = system;
    savePrefs();
    renderAll();
  });
});

// Serves box: rescale as the user types
servesInput.addEventListener("input", () => {
  const n = readServes();
  if (n === null) return;              // empty / 0 mid-edit: keep last good amounts
  factor = n / originalServings;
  prefs.serves = n;
  savePrefs();
  rows.forEach(updateQty);             // numbers only, so dropdown choices stay
});

// Serves box: on leaving it, put back the last valid value if it was left invalid
servesInput.addEventListener("change", () => {
  if (readServes() === null) {
    servesInput.value = formatQty(factor * originalServings);
  }
});

// Reset to original data: Metric, stored units, original servings
document.getElementById("reset-units").addEventListener("click", () => {
  prefs = freshPrefs("metric");
  system = "metric";
  factor = 1;
  servesInput.value = servesInput.dataset.servings;
  clearPrefs();
  document.querySelector('input[name="units"][value="metric"]').checked = true;
  renderAll();
});