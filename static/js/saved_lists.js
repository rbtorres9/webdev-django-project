// "+ Save" popup on recipe detail: tick lists / queue new lists, then send everything on Save.
(() => {
  const dialog = document.getElementById("save-dialog");
  if (!dialog) return; // logged out: no popup on the page

  const form = document.getElementById("save-form");
  const openBtn = document.getElementById("save-open");
  const cancelBtn = document.getElementById("save-cancel");
  const listEl = document.getElementById("save-lists");
  const nameInput = document.getElementById("new-list-name");
  const createBtn = document.getElementById("new-list-btn");
  const errorEl = document.getElementById("save-error");
  const noteEl = document.getElementById("saved-in");
  const MAX_SHOWN = 3;

  function showError(msg) {
    errorEl.textContent = msg;
    errorEl.hidden = !msg;
  }

  function makeLink(list, text) {
    const a = document.createElement("a");
    a.href = list.url;
    a.textContent = text;
    return a;
  }

  // lowercase names of every row in the popup (saved + queued)
  function rowNames() {
    return [...listEl.querySelectorAll("li[data-name]")].map((li) => li.dataset.name.toLowerCase());
  }

  // "Create": add a ticked "(new)" row. Nothing is sent until Save.
  function queueNewList() {
    const name = nameInput.value.trim();
    if (!name) return showError("Enter a list name.");
    if (rowNames().includes(name.toLowerCase())) {
      return showError(`You already have a list called "${name}".`);
    }
    showError("");

    const empty = document.getElementById("save-empty");
    if (empty) empty.hidden = true;

    const box = document.createElement("input");
    box.type = "checkbox";
    box.name = "new_lists";
    box.value = name;
    box.checked = true;

    const tag = document.createElement("span");
    tag.className = "hint new-tag";
    tag.textContent = "(new)";

    const label = document.createElement("label");
    label.append(box, " ", name, " ", tag);

    const li = document.createElement("li");
    li.className = "is-new";
    li.dataset.name = name;
    li.append(label);
    listEl.append(li);

    nameInput.value = "";
    nameInput.focus();
  }

  // closed without saving: put the popup back to the last saved state
  function resetForm() {
    listEl.querySelectorAll("li.is-new").forEach((li) => li.remove());
    listEl.querySelectorAll("input[name=lists]").forEach((box) => {
      box.checked = box.defaultChecked;
    });
    const empty = document.getElementById("save-empty");
    if (empty) empty.hidden = false;
    nameInput.value = "";
    showError("");
  }

  // saved: current ticks become the new baseline; queued rows become real lists
  function commit(created) {
    listEl.querySelectorAll("input[name=lists]").forEach((box) => {
      box.defaultChecked = box.checked;
    });
    listEl.querySelectorAll("li.is-new").forEach((li) => {
      const list = created.find((c) => c.name.toLowerCase() === li.dataset.name.toLowerCase());
      if (!list) return li.remove(); // unticked before Save, so never created

      const box = li.querySelector("input");
      box.name = "lists";
      box.value = list.id;
      box.defaultChecked = true;
      li.querySelector(".new-tag").remove();
      li.classList.remove("is-new");
      li.append(" ", Object.assign(makeLink(list, "view"), { className: "hint" }));
    });
    if (created.length) document.getElementById("save-empty")?.remove();
  }

  // "Saved in A, B, C ...and N more."
  function renderNote(savedIn) {
    noteEl.replaceChildren();
    if (!savedIn.length) return;
    noteEl.append("Saved in ");
    savedIn.slice(0, MAX_SHOWN).forEach((list, i) => {
      if (i) noteEl.append(", ");
      noteEl.append(makeLink(list, list.name));
    });
    const extra = savedIn.length - MAX_SHOWN;
    if (extra > 0) {
      noteEl.append(" ...and ", makeLink({ url: noteEl.dataset.allUrl }, `${extra} more.`));
    }
  }

  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    const saveBtn = e.submitter;
    saveBtn.disabled = true;
    showError("");
    try {
      const res = await fetch(form.action, { method: "POST", body: new FormData(form) });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(data.error || `Server returned ${res.status}`);
      commit(data.created);
      renderNote(data.saved_in);
      dialog.close("saved");
    } catch (err) {
      showError(err.message);
    } finally {
      saveBtn.disabled = false;
    }
  });

  createBtn.addEventListener("click", queueNewList);
  nameInput.addEventListener("keydown", (e) => {
    if (e.key === "Enter") {
      e.preventDefault(); // otherwise Enter would submit (Save) the form
      queueNewList();
    }
  });

  openBtn.addEventListener("click", () => {
    dialog.returnValue = "";
    dialog.showModal();
  });
  cancelBtn.addEventListener("click", () => dialog.close());
  dialog.addEventListener("click", (e) => {
    if (e.target === dialog) dialog.close(); // backdrop click
  });

  // every way of closing (Cancel, Esc, backdrop) except a successful Save discards changes
  dialog.addEventListener("close", () => {
    if (dialog.returnValue !== "saved") resetForm();
  });
})();