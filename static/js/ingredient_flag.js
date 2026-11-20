// Sends each flag checkbox change to the server without reloading the page.

const csrfToken = document.querySelector("[name=csrfmiddlewaretoken]").value;

document.querySelectorAll(".flag-toggle").forEach((box) => {
  box.addEventListener("change", async () => {
    const row = box.closest("tr");
    const wanted = box.checked;

    const body = new FormData();
    body.append("flag_type", box.dataset.flag_type);
    body.append("active", wanted ? "1" : "0");

    box.disabled = true;
    try {
      const res = await fetch(row.dataset.flagUrl, {
        method: "POST",
        headers: { "X-CSRFToken": csrfToken },
        body,
      });
      if (!res.ok) throw new Error(`Server returned ${res.status}`);
      const data = await res.json();
      box.checked = data.active;
      row.classList.toggle(`flag-${data.flag_type}`, data.active);
      if (row.dataset.category) {
        (data.ingredients || []).forEach((id) => {
          const ingRow = document.querySelector(`tr[data-ingredient-id="${id}"]`);
          if (!ingRow) return;
          const ingBox = ingRow.querySelector(`.flag-toggle[data-flag_type="${data.flag_type}"]`);
          if (ingBox) ingBox.checked = data.active;
          ingRow.classList.toggle(`flag-${data.flag_type}`, data.active);
          const hint = ingRow.querySelector(`.inherited-hint[data-flag_type="${data.flag_type}"]`);
          if (hint) hint.hidden = !data.active;
        });
      } else {
        // a flag ticked or unticked by hand is never a category flag
        const hint = row.querySelector(`.inherited-hint[data-flag_type="${data.flag_type}"]`);
        if (hint) hint.hidden = true;
      }
    } catch (err) {
      box.checked = !wanted;
      console.error("Flag update failed:", err);
    } finally {
      box.disabled = false;
    }
  });
});