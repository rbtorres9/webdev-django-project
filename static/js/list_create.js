// "Create list" opens a popup form
(() => {
  const dialog = document.getElementById("create-dialog");
  if (!dialog) return; // not the owner

  const openBtn = document.querySelector('[data-create="open"]');
  const cancelBtn = dialog.querySelector('[data-create="cancel"]');
  const input = dialog.querySelector('input[name="name"]');

  openBtn.addEventListener("click", () => {
    input.value = "";
    dialog.showModal();
  });
  cancelBtn.addEventListener("click", () => dialog.close());
  dialog.addEventListener("click", (e) => {
    if (e.target === dialog) dialog.close(); // backdrop click
  });
})();
