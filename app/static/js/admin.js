(() => {
  "use strict";
  const $ = (id) => document.getElementById(id);
  const csrf = document.querySelector('meta[name="csrf-token"]').content;
  const state = { page: 1, perPage: 20, total: 0 };
  const NEXT = {
    pending: [["Confirm", "confirmed"], ["Cancel", "cancelled", true]],
    confirmed: [["Complete", "completed"], ["No-show", "no_show", true], ["Cancel", "cancelled", true]],
  };

  function showError(msg) { const b = $("admin-error"); b.textContent = msg || ""; b.hidden = !msg; }

  async function api(path, opts = {}) {
    const res = await fetch(path, {
      ...opts,
      headers: { "Content-Type": "application/json", "X-CSRF-Token": csrf, ...(opts.headers || {}) },
    });
    let body = null;
    try { body = await res.json(); } catch (_) {}
    if (res.status === 401) { location.reload(); throw new Error("Session expired"); }
    if (!res.ok || !body || !body.success) throw new Error((body && body.error && body.error.message) || "Request failed");
    return body.data;
  }

  function cell(text, cls) { const td = document.createElement("td"); td.textContent = text; if (cls) td.className = cls; return td; }

  function row(r) {
    const tr = document.createElement("tr");
    tr.append(cell(r.id), cell(r.date), cell(r.time), cell(r.guests), cell(r.name), cell(r.phone), cell(r.special_requests || ""));
    const st = document.createElement("td");
    const badge = document.createElement("span");
    badge.className = "badge " + r.status; badge.textContent = r.status.replace("_", " ");
    st.appendChild(badge); tr.appendChild(st);
    const actions = document.createElement("td"); actions.className = "actions";
    (NEXT[r.status] || []).forEach(([label, status, danger]) => {
      const b = document.createElement("button");
      b.type = "button"; b.textContent = label; if (danger) b.className = "danger";
      b.addEventListener("click", async () => {
        if (danger && !window.confirm(`${label} reservation #${r.id} for ${r.name}?`)) return;
        b.disabled = true;
        try { await api(`/api/reservations/${r.id}`, { method: "PATCH", body: JSON.stringify({ status }) }); await load(); }
        catch (e) { showError(e.message); b.disabled = false; }
      });
      actions.appendChild(b);
    });
    tr.appendChild(actions);
    return tr;
  }

  async function load() {
    showError("");
    const p = new URLSearchParams({ page: state.page, per_page: state.perPage });
    if ($("f-status").value) p.set("status", $("f-status").value);
    if ($("f-date").value) p.set("date", $("f-date").value);
    if ($("f-q").value.trim()) p.set("q", $("f-q").value.trim());
    try {
      const [list, stats] = await Promise.all([api("/api/reservations?" + p), api("/api/reservations/stats")]);
      state.total = list.total;
      $("rows").replaceChildren(...list.items.map(row));
      $("empty").hidden = list.items.length > 0;
      const pages = Math.max(1, Math.ceil(list.total / state.perPage));
      $("page-info").textContent = `Page ${state.page} of ${pages} (${list.total} total)`;
      $("prev").disabled = state.page <= 1; $("next").disabled = state.page >= pages;
      $("stats").replaceChildren(...Object.entries(stats.by_status).map(([k, v]) => {
        const d = document.createElement("div"); d.className = "stat";
        const b = document.createElement("b"); b.textContent = v;
        d.append(b, document.createTextNode(k.replace("_", " "))); return d;
      }));
    } catch (e) { showError(e.message); }
  }

  $("filters").addEventListener("submit", (e) => { e.preventDefault(); state.page = 1; load(); });
  $("f-clear").addEventListener("click", () => { $("filters").reset(); state.page = 1; load(); });
  $("prev").addEventListener("click", () => { state.page -= 1; load(); });
  $("next").addEventListener("click", () => { state.page += 1; load(); });
  load();
})();
