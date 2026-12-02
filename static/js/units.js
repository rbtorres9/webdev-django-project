// SHARED UNIT DEFINITIONS, BUILT FROM THE UNIT TABLE

// The template prints the table with {{ unit_data|json_script:"unit-data" }}
// Used by recipe_detail.js and recipe_form.js

const UNIT_ROWS = JSON.parse(document.getElementById("unit-data").textContent);

// Convertible units (mass/volume): key -> { label, dim, base }
// base = grams (mass) or mL (volume) in one of this unit
const UNITS = {};

// Count units (no conversion, form only): key -> { label, dim }
const COUNT_UNITS = {};

// What each system offers
// options = dropdown contents, in display order
// auto    = units that may be picked automatically, smallest to largest
const SYSTEMS = {
  metric: { mass: { options: [], auto: [] }, volume: { options: [], auto: [] } },
  us:     { mass: { options: [], auto: [] }, volume: { options: [], auto: [] } },
};

for (const u of UNIT_ROWS) {                       // rows arrive sorted by type, then order
  if (u.dim === "count") {
    COUNT_UNITS[u.code] = { label: u.label, dim: u.dim };
    continue;
  }
  UNITS[u.code] = { label: u.label, dim: u.dim, base: u.base };
  if (u.in_metric)   SYSTEMS.metric[u.dim].options.push(u.code);
  if (u.in_us)       SYSTEMS.us[u.dim].options.push(u.code);
  if (u.auto_metric) SYSTEMS.metric[u.dim].auto.push(u.code);
  if (u.auto_us)     SYSTEMS.us[u.dim].auto.push(u.code);
}

// auto must run smallest -> largest; fall back to all options if none are marked
for (const sys of Object.values(SYSTEMS)) {
  for (const list of Object.values(sys)) {
    if (!list.auto.length) list.auto = [...list.options];
    list.auto.sort((a, b) => UNITS[a].base - UNITS[b].base);
  }
}

// Unit type dropdown in the recipe form: value -> label
const UNIT_TYPES = { mass: "Mass", volume: "Volume", count: "Count" };

const MASS_VOLUME_EXTRAS = ["tsp", "tbsp", "cup"];

// default fallback values for mass tsp/tbsp/cup to g
const DEFAULT_GRAMS = { tsp: 5, tbsp: 15, cup: 240 };


// units shown as decimals, not fractions (keep in sync with models.py)
const DECIMAL_UNITS = ["g", "kg", "ml", "l"];
