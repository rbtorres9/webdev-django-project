// "New ingredient" popup (opened by list_create.js): picking base ingredients.
// Type in the box, pick a suggestion (or press Enter) and it becomes a chip; each chip posts one "bases" value.
// A name that isn't an ingredient yet is marked "new" and is added to the list when the form is saved.
(() => {
  const dialog = document.getElementById("create-dialog");
  const input = document.getElementById("base-input");
  if (!dialog || !input) return; // logged out

  const chips = document.getElementById("base-chips");
  const category = dialog.querySelector('[name="category"]');
  const error = dialog.querySelector(".save-error");
  // lowercase name -> name as stored
  const known = new Map([...input.list.options].map((o) => [o.value.toLowerCase(), o.value]));

  const placeholder = input.placeholder;

  input.removeAttribute("name"); // only used without JS; the chips post the values

  // the "Type to search" example is only there while nothing is picked
  function updatePlaceholder() {
    input.placeholder = chips.querySelector(".base-chip") ? "" : placeholder;
  }

  function markNew(chip) {
    if (known.has(chip.querySelector("input").value.toLowerCase())) return;
    const note = document.createElement("small");
    note.textContent = "new";
    chip.querySelector("button").before(note);
  }

  function addChip(name) {
    const picked = [...chips.querySelectorAll("input")].map((i) => i.value.toLowerCase());
    if (picked.includes(name.toLowerCase())) return;

    const chip = document.createElement("span");
    chip.className = "base-chip";
    const value = document.createElement("input");
    value.type = "hidden";
    value.name = "bases";
    value.value = name;
    const remove = document.createElement("button");
    remove.type = "button";
    remove.setAttribute("aria-label", `Remove ${name}`);
    remove.textContent = "×";
    chip.append(name, value, remove);
    markNew(chip);
    chips.append(chip);
    updatePlaceholder();
  }

  // turn the typed text into a chip, spelled as in the ingredient list if it's there
  function addTyped() {
    const text = input.value.trim().replace(/\s+/g, " ");
    if (text) addChip(known.get(text.toLowerCase()) || text);
    input.value = "";
  }

  input.addEventListener("input", (e) => {
    // picked from the suggestions, not typed ("Beef" while typing "Beef broth" must not be added)
    const picked = !e.inputType || e.inputType === "insertReplacementText";
    if (picked && known.has(input.value.trim().toLowerCase())) addTyped();
  });

  input.addEventListener("keydown", (e) => {
    if (e.isComposing) return;
    if (e.key === "," || (e.key === "Enter" && input.value.trim())) {
      e.preventDefault(); // Enter adds the base; it only submits when the box is empty
      addTyped();
    }
  });

  chips.addEventListener("click", (e) => {
    if (e.target.tagName !== "BUTTON") return;
    e.target.closest(".base-chip").remove();
    updatePlaceholder();
    input.focus();
  });

  // text left in the box counts too
  dialog.querySelector("form").addEventListener("submit", addTyped);

  // every "+ New ingredient" click starts empty
  document.querySelector('[data-create="open"]').addEventListener("click", () => {
    category.value = "";
    chips.replaceChildren();
    input.value = "";
    updatePlaceholder();
    if (error) error.remove();
  });

  // the server refused the last one: show the popup again with what was entered
  chips.querySelectorAll(".base-chip").forEach(markNew);
  updatePlaceholder();
  if (dialog.hasAttribute("data-reopen")) dialog.showModal();
})();
