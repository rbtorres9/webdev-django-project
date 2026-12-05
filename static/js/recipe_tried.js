// "I tried this" toggle on recipe detail
document.addEventListener("DOMContentLoaded", () => {
  const form = document.getElementById("tried-form");
  if (!form) return;  // logged out: there's no button

  const btn = document.getElementById("tried-btn");
  const wanted = form.querySelector('input[name="tried"]');
  const countBox = document.getElementById("tried-count");
  const num = document.getElementById("tried-num");
  const plural = document.getElementById("tried-s");

  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    btn.disabled = true;
    try {
      const res = await fetch(form.action, { method: "POST", body: new FormData(form) });
      const data = await res.json();
      if (!res.ok) throw new Error(data.error || "Could not update.");

      btn.textContent = data.tried ? "★ Tried it" : "★ I tried this";
      btn.setAttribute("aria-pressed", data.tried);
      wanted.value = data.tried ? "0" : "1";

      num.textContent = data.count;
      plural.textContent = data.count === 1 ? "" : "s";
      countBox.hidden = data.count === 0;
    } catch (err) {
      alert(err.message);
    } finally {
      btn.disabled = false;
    }
  });
});
