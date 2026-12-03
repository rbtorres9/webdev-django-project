// Inline rename on a saved list's page: "Rename" swaps the title for a text box.
(() => {
  const form = document.querySelector('[data-rename="form"]');
  if (!form) return; // not the owner: no rename form on the page

  const title = document.querySelector('[data-rename="view"]');
  const editBtn = document.querySelector('[data-rename="edit"]');
  const cancelBtn = form.querySelector('[data-rename="cancel"]');
  const input = form.querySelector('input[name="name"]');

  function setEditing(on) {
    title.hidden = on;
    editBtn.hidden = on;
    form.hidden = !on;
    if (on) {
      input.focus();
      input.select();
    } else {
      input.value = input.defaultValue; // drop unsaved typing
      editBtn.focus();
    }
  }

  editBtn.addEventListener("click", () => setEditing(true));
  cancelBtn.addEventListener("click", () => setEditing(false));
  input.addEventListener("keydown", (e) => {
    if (e.key === "Escape") setEditing(false);
  });
})();
