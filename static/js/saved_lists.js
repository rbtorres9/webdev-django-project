// Save menu on recipe detail: tick a list to save/unsave this recipe, or create a new list.
(() => {
  const menu = document.getElementById("save-menu");
  if (!menu) return; // logged out: no menu on the page

  const csrfToken = menu.querySelector("[name=csrfmiddlewaretoken]").value;
  const recipeId = menu.dataset.recipe;
  const listEl = document.getElementById("save-lists");
  const nameInput = document.getElementById("new-list-name");
  const createBtn = document.getElementById("new-list-btn");
  const errorEl = document.getElementById("save-error");
  const openBtn = document.getElementById("save-open");
  const dialog = document.getElementById("save-dialog");

  function showError(msg) {
    errorEl.textContent = msg;
    errorEl.hidden = !msg;
  }

  function updateSummary() {
    openBtn.textContent = listEl.querySelector(".save-toggle:checked") ? "✓ Saved" : "+ Save";
  }

  async function post(url, fields) {
    const body = new FormData();
    for (const [key, value] of Object.entries(fields)) body.append(key, value);
    const res = await fetch(url, { method: "POST", headers: { "X-CSRFToken": csrfToken }, body });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(data.error || `Server returned ${res.status}`);
    return data;
  }

  // builds the same <li> markup as the template, for a list created on this page
  function addListRow(list, checked) {
    document.getElementById("save-empty")?.remove();

    const box = document.createElement("input");
    box.type = "checkbox";
    box.className = "save-toggle";
    box.dataset.url = list.toggle_url;
    box.checked = checked;

    const label = document.createElement("label");
    label.append(box, " ", list.name);

    const link = document.createElement("a");
    link.href = list.url;
    link.className = "hint";
    link.textContent = "view";

    const li = document.createElement("li");
    li.append(label, " ", link);
    listEl.append(li);
  }

  // one listener on the <ul> also covers rows added later by addListRow
  listEl.addEventListener("change", async (e) => {
    const box = e.target;
    if (!box.classList.contains("save-toggle")) return;

    const wanted = box.checked;
    box.disabled = true;
    showError("");
    try {
      const data = await post(box.dataset.url, { recipe: recipeId, active: wanted ? "1" : "0" });
      box.checked = data.active;
    } catch (err) {
      box.checked = !wanted;
      showError(err.message);
    } finally {
      box.disabled = false;
      updateSummary();
    }
  });

  async function createList() {
    const name = nameInput.value.trim();
    if (!name) return showError("Enter a list name.");

    createBtn.disabled = true;
    showError("");
    try {
      const data = await post(menu.dataset.createUrl, { name, recipe: recipeId });
      addListRow(data.list, data.active);
      nameInput.value = "";
      updateSummary();
    } catch (err) {
      showError(err.message);
    } finally {
      createBtn.disabled = false;
    }
  }

  createBtn.addEventListener("click", createList);
  nameInput.addEventListener("keydown", (e) => {
    if (e.key === "Enter") {
      e.preventDefault();
      createList();
    }
  });

  openBtn.addEventListener("click", () => {
    showError("");
    dialog.showModal();
  });

  dialog.addEventListener("click", (e) => {
    if (e.target === dialog) dialog.close();
  });
})();
