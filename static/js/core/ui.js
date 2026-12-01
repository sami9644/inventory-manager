// UI helpers shared by every signed-in page (formatting, escaping, labels).
(function () {
  "use strict";

  const PLURALS = { box: "boxes", piece: "pieces" };
  const relativeTime = new Intl.RelativeTimeFormat("en", { numeric: "auto" });
  const numberFormat = new Intl.NumberFormat("en");

  const TRANSACTION_TYPES = {
    STOCK_IN: { label: "Stock in", badge: "success", verb: "added" },
    STOCK_OUT: { label: "Stock out", badge: "info", verb: "removed" },
    ADJUSTMENT: { label: "Adjustment", badge: "warning", verb: "adjusted" },
  };

  const STOCK_STATUS = {
    ok: { label: "In stock", badge: "success" },
    low: { label: "Low stock", badge: "warning" },
    out: { label: "Out of stock", badge: "danger" },
  };

  const UI = {
    // Always escape mock/user text before putting it into innerHTML.
    escape(value) {
      return String(value ?? "").replace(/[&<>"']/g, (c) =>
        ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]
      );
    },

    number(n) {
      return numberFormat.format(n);
    },

    // "1 bottle", "12 bottles", "3 boxes"
    quantity(n, unit) {
      const plural = PLURALS[unit] || unit + "s";
      return `${UI.number(n)} ${Math.abs(n) === 1 ? unit : plural}`;
    },

    timeAgo(iso) {
      const seconds = (new Date(iso) - Date.now()) / 1000;
      const steps = [
        [60, "second"], [60, "minute"], [24, "hour"], [7, "day"], [4.35, "week"], [12, "month"], [Infinity, "year"],
      ];
      let value = seconds;
      for (const [size, unit] of steps) {
        if (Math.abs(value) < size) return relativeTime.format(Math.round(value), unit);
        value /= size;
      }
    },

    dateTime(iso) {
      return new Date(iso).toLocaleString("en", { dateStyle: "medium", timeStyle: "short" });
    },

    initials(name) {
      return String(name || "?").split(/\s+/).filter(Boolean).slice(0, 2).map((w) => w[0].toUpperCase()).join("");
    },

    roleLabel(role) {
      return role === "admin" ? "Administrator" : "Employee";
    },

    transactionType(type) {
      return TRANSACTION_TYPES[type] || { label: type, badge: "neutral", verb: "changed" };
    },

    stockStatus(status) {
      return STOCK_STATUS[status] || STOCK_STATUS.ok;
    },

    badge(text, variant) {
      return `<span class="badge badge--${variant}">${UI.escape(text)}</span>`;
    },

    // One-line summary of a transaction, e.g. "Dawit Alemu removed 12 bottles of Sparkling Soda 500ml".
    describeTransaction(t) {
      const type = UI.transactionType(t.type);
      const who = `<strong>${UI.escape(t.userName)}</strong>`;
      const what = `<strong>${UI.escape(t.productName)}</strong>`;
      if (t.type === "ADJUSTMENT") {
        const sign = t.delta > 0 ? "+" : "−";
        return `${who} adjusted ${what} by ${sign}${UI.escape(UI.quantity(t.quantity, t.unit))}`;
      }
      return `${who} ${type.verb} ${UI.escape(UI.quantity(t.quantity, t.unit))} of ${what}`;
    },
  };

  window.UI = UI;
})();
