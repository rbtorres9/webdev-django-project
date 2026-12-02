


// --- SAVED PREFERENCES ---

const ingredientList = document.getElementById("ingredient-list");
const STORAGE_KEY = `recipe-units-${ingredientList.dataset.recipe}`;
const ORIGINAL = "original";


// Empty prefs: chosen system, serving count, per-row unit choices for each system
function freshPrefs(sys) {
  return { system: sys, serves: null, units: { metric: {}, us: {} } };
}

// Read saved prefs; return null if missing, malformed, or storage is blocked
function loadPrefs() {
  try {
    const saved = JSON.parse(localStorage.getItem(STORAGE_KEY));
    // "original" is also a valid saved system 
    const validSystem = SYSTEMS[saved?.system] || saved?.system === ORIGINAL;
    if (saved && validSystem && saved.units?.metric && saved.units?.us) {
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

// 1.5 -> "1½", 0.333 -> "⅓"; metric units and other amounts stay decimal
const FRACTION_GLYPHS = { "1/2": "½", "1/3": "⅓", "2/3": "⅔", "1/4": "¼", "3/4": "¾",
                          "1/8": "⅛", "3/8": "⅜", "5/8": "⅝", "7/8": "⅞" };

function formatAmount(n, unitKey) {
  if (DECIMAL_UNITS.includes(unitKey)) return formatQty(n);
  const whole = Math.floor(n);
  const rest = n - whole;
  for (const d of [2, 3, 4, 8]) {
    const num = Math.round(rest * d);
    if (num === 0 && !whole) continue;               // e.g. 0.004: don't show "0"
    if (Math.abs(rest - num / d) <= 0.005) {
      if (num === 0) return String(whole);
      if (num === d) return String(whole + 1);       // 0.999 -> "1"
      const glyph = FRACTION_GLYPHS[`${num}/${d}`];
      return whole ? `${whole}${glyph}` : glyph;
    }
  }
  return formatQty(n);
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

// weights come from IngredientWeight rows
// This row's ingredient weights: { unit code: grams in 1 of that unit }, read once per row
function rowWeights(li) {
  if (!li._weights) {
    try { li._weights = JSON.parse(li.dataset.weights || "{}"); } catch (e) { li._weights = {}; }
  }
  return li._weights;
}

// Grams in 1 mL, from the largest volume unit that has a weight; null when there is none
function gramsPerMl(li) {
  const volume = Object.entries(rowWeights(li))
    .filter(([key, grams]) => UNITS[key]?.dim === "volume" && grams > 0)
    .sort(([a], [b]) => UNITS[b].base - UNITS[a].base);
  return volume.length ? volume[0][1] / UNITS[volume[0][0]].base : null;
}

// empty weights fall back to DEFAULT_GRAMS; volume rows can show mass too
// True when the ingredient has any weight row (filled in or not)
function hasWeights(li) {
  return Object.keys(rowWeights(li)).length > 0;
}

// Grams in 1 of a volume unit for this row's ingredient
function gramsIn(li, key) {
  const exact = rowWeights(li)[key];
  if (exact > 0) return exact;                        // filled in for this unit
  const gpm = gramsPerMl(li);
  if (gpm) return UNITS[key].base * gpm;              // worked out from another filled-in unit
  return DEFAULT_GRAMS[key] ?? UNITS[key].base;       // fallback (or 1 g per mL)
}

// Size of 1 `key` in the row's base amount (grams for mass rows, mL for volume rows)
function unitSize(li, key) {
  const unit = UNITS[key];
  const stored = li.dataset.unit;
  if (unit.dim === UNITS[stored].dim) return unit.base;
  if (UNITS[stored].dim === "mass") return gramsIn(li, key);       // tsp/tbsp/cup on a mass row
  const gramsPerMlHere = gramsIn(li, stored) / UNITS[stored].base;  // g/oz on a volume row
  return unit.base / gramsPerMlHere;
}

// Mass lines (as_mass) 
// True when the line was entered as Mass with tsp/tbsp/cup
function isMassLine(li) {
  return li.dataset.asMass === "1" && UNITS[li.dataset.unit]?.dim === "volume";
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
    updateFallbackNotice();
  });
  li.querySelector(".unit").replaceWith(select);
}

// Fill a row's dropdown for the current system and pick its unit
function fillOptions(li) {
  const select = li.querySelector("select.unit");
  if (!select) return;
  const stored = li.dataset.unit;
  // Original mode: only the saved unit, locked
  select.disabled = system === ORIGINAL;
  if (system === ORIGINAL) {
    select.replaceChildren(new Option(UNITS[stored].label, stored));
    select.value = stored;
    return;
  }
  // Mass lines list only weight units, picked by their weight in grams 
  const massLine = isMassLine(li);
  const list = SYSTEMS[system][massLine ? "mass" : UNITS[stored].dim];
  // any weight row -> mass rows get tsp/tbsp/cup, tsp/tbsp/cup rows get g/oz
  let extras = [];
  if (!massLine && hasWeights(li)) {
    if (UNITS[stored].dim === "mass") {
      extras = MASS_VOLUME_EXTRAS.filter((key) => SYSTEMS[system].volume.options.includes(key));
    } else if (MASS_VOLUME_EXTRAS.includes(stored)) {
      extras = SYSTEMS[system].mass.options;
    }
  }
  const options = [...list.options, ...extras];
  select.replaceChildren(...options.map((key) => new Option(UNITS[key].label, key)));

  const saved = prefs.units[system][li.dataset.line];
  // amount used for the automatic pick: grams for Mass lines, otherwise grams or mL as before
  const autoAmount = massLine
    ? parseFloat(li.dataset.qty) * factor * gramsIn(li, stored)
    : baseQty(li);
  if (options.includes(saved)) {
    select.value = saved;                                  // user's saved choice
  } else if (options.includes(stored)) {
    select.value = stored;                                 // original unit
  } else {
    select.value = bestUnit(autoAmount, list.auto);        // best automatic fit
  }
}

// Show the row's amount in its selected unit (or just scaled, for rows with no dropdown)
function updateQty(li) {
  const select = li.querySelector("select.unit");
  const qty = select
    ? baseQty(li) / unitSize(li, select.value)
    : parseFloat(li.dataset.qty) * factor;
  const unitKey = select ? select.value : li.dataset.unit;
  li.querySelector(".qty").textContent = formatAmount(qty, unitKey);
}


// Notice for amounts that use DEFAULT_GRAMS
// The tsp/tbsp/cup unit whose default weight this row is using right now, or null
function fallbackUnit(li) {
  const select = li.querySelector("select.unit");
  if (!select || gramsPerMl(li)) return null;                // no dropdown, or a real weight is set
  const stored = li.dataset.unit;
  const shown = select.value;
  if (UNITS[shown].dim === UNITS[stored].dim) return null;   // no weight <-> volume conversion
  return UNITS[stored].dim === "volume" ? stored : shown;    // the volume unit being converted
}

// Show or hide the notice, listing each ingredient and default once
function updateFallbackNotice() {
  const notice = document.getElementById("fallback-notice");
  if (!notice) return;
  const items = new Set();
  rows.forEach((li) => {
    const key = fallbackUnit(li);
    if (!key) return;
    const grams = DEFAULT_GRAMS[key] ?? UNITS[key].base;
    items.add(`${li.dataset.name} (1 ${UNITS[key].label} ≈ ${formatQty(grams)} g)`);
  });
  notice.querySelector(".fallback-list").textContent = [...items].join(", ");
  notice.hidden = items.size === 0;
}


// --- WIRING ---

const rows = ingredientList.querySelectorAll("li[data-qty]");

function renderAll() {
  rows.forEach((li) => {
    fillOptions(li);
    updateQty(li);
  });
  updateFallbackNotice();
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

// Reset goes to Original (saved units) with the original servings
document.getElementById("reset-units").addEventListener("click", () => {
  prefs = freshPrefs(ORIGINAL);
  system = ORIGINAL;
  factor = 1;
  servesInput.value = servesInput.dataset.servings;
  clearPrefs();
  document.querySelector(`input[name="units"][value="${ORIGINAL}"]`).checked = true;
  renderAll();
});