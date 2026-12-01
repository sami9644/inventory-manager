// Dashboard: fills the summary cards, stock movement, restock list and recent activity
// from Api.getDashboard(). All numbers come from the shared data, nothing is hardcoded.
(function () {
  "use strict";

  if (!window.App || !App.user) return; // not signed in: app-shell.js is redirecting

  const $ = (selector) => document.querySelector(selector);
  const PERIOD_LABEL = { 1: "today", 7: "in the last 7 days", 30: "in the last 30 days" };

  function greeting() {
    const hour = new Date().getHours();
    const part = hour < 12 ? "Good morning" : hour < 18 ? "Good afternoon" : "Good evening";
    return `${part}, ${App.user.fullName.split(" ")[0]}. Here's how your stock looks.`;
  }

  function plural(n, word, pluralWord = word + "s") {
    return `${UI.number(n)} ${n === 1 ? word : pluralWord}`;
  }

  function renderTotals(totals) {
    Object.entries(totals).forEach(([key, value]) => {
      const el = document.querySelector(`[data-stat="${key}"]`);
      if (el) el.textContent = UI.number(value);
    });
  }

  function renderMovement(m) {
    const period = PERIOD_LABEL[m.days];
    $('[data-movement="in-units"]').textContent = plural(m.stockIn.units, "unit");
    $('[data-movement="in-count"]').textContent = `${plural(m.stockIn.count, "delivery", "deliveries")} ${period}`;
    $('[data-movement="out-units"]').textContent = plural(m.stockOut.units, "unit");
    $('[data-movement="out-count"]').textContent = `${plural(m.stockOut.count, "transaction")} ${period}`;
    $('[data-movement="adjustments"]').textContent =
      m.adjustments.count === 0
        ? `No stock adjustments ${period}.`
        : `${plural(m.adjustments.count, "stock adjustment")} ${period}.`;
  }

  function renderAttention(products) {
    const list = $("#attention-list");
    if (!products.length) {
      list.innerHTML = `<li class="empty">All products are above their minimum stock.</li>`;
      return;
    }
    list.innerHTML = products
      .map((p) => {
        const status = UI.stockStatus(p.stockStatus);
        return `
          <li class="list-item">
            <div class="list-item__main">
              <span class="list-item__title">${UI.escape(p.name)}</span>
              <span class="list-item__meta">${UI.escape(p.categoryName)} · ${UI.escape(p.sku)}</span>
            </div>
            <div class="stock-level">
              <strong>${UI.number(p.stock)}</strong>
              <span class="muted">/ min ${UI.number(p.minStock)}</span>
            </div>
            ${UI.badge(status.label, status.badge)}
          </li>`;
      })
      .join("");
  }

  function renderActivity(transactions) {
    const list = $("#activity-list");
    if (!transactions.length) {
      list.innerHTML = `<li class="empty">No activity yet.</li>`;
      return;
    }
    list.innerHTML = transactions
      .map((t) => {
        const type = UI.transactionType(t.type);
        const source = t.source === "telegram" ? "via Telegram" : "via web";
        const note = t.note ? ` · ${UI.escape(t.note)}` : "";
        return `
          <li class="list-item">
            ${UI.badge(type.label, type.badge)}
            <div class="list-item__main">
              <span class="list-item__text">${UI.describeTransaction(t)}</span>
              <span class="list-item__meta">${source}${note}</span>
            </div>
            <time class="list-item__time" datetime="${UI.escape(t.createdAt)}" title="${UI.escape(UI.dateTime(t.createdAt))}">${UI.escape(UI.timeAgo(t.createdAt))}</time>
          </li>`;
      })
      .join("");
  }

  let currentDays = 7;

  async function load() {
    const data = await Api.getDashboard({ days: currentDays });
    renderTotals(data.totals);
    renderMovement(data.movement);
    renderAttention(data.attention);
    renderActivity(data.recentActivity);
  }

  // Period switcher (Today / 7 days / 30 days)
  $("#period").addEventListener("click", (event) => {
    const button = event.target.closest("button[data-days]");
    if (!button) return;
    currentDays = Number(button.dataset.days);
    document.querySelectorAll("#period button").forEach((b) => b.setAttribute("aria-pressed", String(b === button)));
    load();
  });

  $("#greeting").textContent = greeting();
  load();
})();
