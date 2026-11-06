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
    } catch (err) {
      box.checked = !wanted;
      console.error("Flag update failed:", err);
    } finally {
      box.disabled = false;
    }
  });
});