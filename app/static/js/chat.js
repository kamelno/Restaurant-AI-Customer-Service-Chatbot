(() => {
  "use strict";
  const $ = (id) => document.getElementById(id);
  const messages = $("messages"), input = $("input"), send = $("send"), typing = $("typing"),
        errorBox = $("error"), chips = $("suggestions"), badge = $("mode-badge");
  const KEY = "restaurant-chat-session";
  let sessionId = localStorage.getItem(KEY) || null;
  let busy = false;

  function el(tag, cls, text) {
    const n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text !== undefined) n.textContent = text;   // always textContent: no HTML injection
    return n;
  }
  function scroll() { messages.scrollTop = messages.scrollHeight; }
  function say(who, text) { messages.appendChild(el("div", "msg " + who, text)); scroll(); }
  function showError(text) { errorBox.textContent = text || ""; errorBox.hidden = !text; }
  function money(v, cur) {
    try { return new Intl.NumberFormat(undefined, { style: "currency", currency: cur }).format(v); }
    catch (_) { return v.toFixed(2); }
  }

  function renderCards(cards, currency) {
    if (!cards || !cards.length) return;
    const wrap = el("div", "cards");
    cards.forEach((c) => {
      const card = el("div", "dish");
      const line = el("div", "dish-line");
      line.append(el("span", "dish-name", c.name), el("span", "dish-leader"), el("span", "dish-price", money(c.price, currency)));
      card.append(line, el("p", null, c.description));
      (c.tags || []).forEach((t) => card.appendChild(el("span", "tag", t.replace("_", " "))));
      wrap.appendChild(card);
    });
    messages.appendChild(wrap);
  }

  function renderTicket(r) {
    if (!r) return;
    messages.appendChild(el("div", "ticket",
      `Request #${r.id}: ${r.date} at ${r.time}, ${r.guests} guest${r.guests === 1 ? "" : "s"}. Status: ${r.status} (awaiting confirmation from the restaurant)`));
  }

  function renderChips(list) {
    chips.replaceChildren();
    (list || []).forEach((s) => {
      const b = el("button", null, s);
      b.type = "button";
      b.addEventListener("click", () => submit(s));
      chips.appendChild(b);
    });
  }

  function setBusy(v) { busy = v; send.disabled = v; input.disabled = v; typing.hidden = !v; if (v) scroll(); }

  async function submit(text) {
    text = (text || "").trim();
    if (!text || busy) return;
    showError("");
    say("user", text);
    input.value = "";
    renderChips([]);
    setBusy(true);
    try {
      const res = await fetch("/api/chat", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ message: text, session_id: sessionId }),
      });
      let body = null;
      try { body = await res.json(); } catch (_) { /* non-JSON error page */ }
      if (!res.ok || !body || !body.success) {
        const msg = res.status === 429 ? "You're sending messages too fast. Please wait a moment and try again."
          : (body && body.error && body.error.message) || "Something went wrong. Please try again.";
        showError(msg);
        return;
      }
      const d = body.data;
      sessionId = d.session_id;
      localStorage.setItem(KEY, sessionId);
      say("bot", d.reply);
      renderCards(d.cards, d.currency);
      renderTicket(d.reservation);
      renderChips(d.suggestions);
      if (d.mode === "fallback") badge.textContent = "AI temporarily unavailable: basic mode";
    } catch (_) {
      showError("Can't reach the server. Check your connection and try again.");
    } finally {
      setBusy(false);
      input.focus();
    }
  }

  function start() {
    say("bot", "Welcome! I can answer questions about our menu and hours, suggest dishes, and send a table request to the team. What can I help with?");
    renderChips(["Book a table", "Show the menu", "Vegetarian options", "Opening hours"]);
  }

  $("composer").addEventListener("submit", (e) => { e.preventDefault(); submit(input.value); });
  $("new-chat").addEventListener("click", () => {
    localStorage.removeItem(KEY); sessionId = null; messages.replaceChildren(); showError(""); start();
  });
  start();
})();
