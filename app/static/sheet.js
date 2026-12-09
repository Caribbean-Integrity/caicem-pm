// Editable tables (Issues, Risks, Stakeholders): click a cell, change it, and it saves by itself.
//
// editableSheet(table, {url, saved, words})
//   url(id)            -> where to send the change, e.g. id => `/register/${id}`
//   saved(row, data)   -> called with the server's answer, to update score, quadrant...
//   words              -> {saving, saved, not_saved} in the visitor's language
// Each row needs data-id; each editable input/select/textarea needs class "cell" and data-field.
function editableSheet(table, opts) {
  if (!table) return;
  const state = table.closest("section").querySelector(".save-state");
  const say = text => { if (state) state.textContent = text; };

  async function save(cell) {
    const row = cell.closest("tr");
    say(opts.words.saving);
    cell.classList.remove("invalid");
    let res;
    try {
      res = await fetch(opts.url(row.dataset.id), {
        method: "PATCH",
        headers: {"Content-Type": "application/json"},
        body: JSON.stringify({field: cell.dataset.field, value: cell.value}),
      });
    } catch (e) {
      res = null;
    }
    if (!res || !res.ok) {
      const data = res ? await res.json().catch(() => ({})) : {};
      cell.classList.add("invalid");
      say(data.error || opts.words.not_saved);
      return;
    }
    const data = await res.json();
    // The server may tidy a value (e.g. an emptied name goes back to the old one).
    if (data[cell.dataset.field] !== undefined && cell.tagName !== "SELECT") {
      cell.value = data[cell.dataset.field] ?? "";
    }
    if (opts.saved) opts.saved(row, data);
    say(opts.words.saved);
  }

  table.querySelectorAll(".cell").forEach(cell => {
    cell.addEventListener("change", () => save(cell));
    // Enter moves down to the same column, like a spreadsheet (Shift+Enter = new line in notes).
    cell.addEventListener("keydown", e => {
      if (e.key !== "Enter" || cell.tagName === "SELECT" || (cell.tagName === "TEXTAREA" && e.shiftKey)) return;
      e.preventDefault();
      const next = cell.closest("tr").nextElementSibling;
      const target = next && next.querySelector(`[data-field=${cell.dataset.field}]`);
      target ? target.focus() : cell.blur();
    });
  });
}
