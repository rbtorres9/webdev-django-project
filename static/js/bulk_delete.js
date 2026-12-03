// Select-then-confirm for tables: start -> tick rows -> Confirm -> popup -> submit the form.
// Used by the saved lists page (delete lists) and a list's page (remove recipes).
document.querySelectorAll(".bulk-delete").forEach((form) => {
  const part = (name) => form.querySelector(`[data-bulk="${name}"]`);
  const startBtn = part("start");
  if (!startBtn) return; // nothing to select (empty table)

  const controls = part("controls");
  const confirmBtn = part("confirm");
  const cancelBtn = part("cancel");
  const dialog = part("dialog");
  const summary = part("summary");
  const namesEl = part("names");
  const backBtn = part("back");
  const allBox = part("all");


  const boxes = () => [...form.querySelectorAll("input[name=ids]")];
  const picked = () => boxes().filter((box) => box.checked);

  function syncAll() {
    const count = picked().length;
    const total = boxes().length;
    allBox.checked = total > 0 && count === total;
    allBox.indeterminate = count > 0 && count < total;
    confirmBtn.disabled = count === 0;
  }


  function setSelecting(on) {
    form.classList.toggle("is-selecting", on);
    startBtn.setAttribute("aria-pressed", on);
    controls.hidden = !on;
    if (!on) boxes().forEach((box) => (box.checked = false));
    syncAll();
  }

  startBtn.addEventListener("click", () => setSelecting(!form.classList.contains("is-selecting")));
  cancelBtn.addEventListener("click", () => setSelecting(false));

  // "Select all" ticks/unticks every row; a row tick updates "Select all"
  form.addEventListener("change", (e) => {
    if (e.target === allBox) {
      boxes().forEach((box) => (box.checked = allBox.checked));
    }
    if (e.target === allBox || e.target.name === "ids") syncAll();
  });

  confirmBtn.addEventListener("click", () => {
    const rows = picked();
    const { verb, noun } = form.dataset;
    summary.textContent = `${verb} ${rows.length} ${noun}${rows.length === 1 ? "" : "s"}?`;
    namesEl.replaceChildren(
      ...rows.map((box) => Object.assign(document.createElement("li"), { textContent: box.dataset.label }))
    );
    dialog.showModal();
  });

  backBtn.addEventListener("click", () => dialog.close());
  dialog.addEventListener("click", (e) => {
    if (e.target === dialog) dialog.close(); // backdrop click
  });
});