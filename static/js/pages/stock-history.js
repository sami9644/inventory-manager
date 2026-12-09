// Stock history page: local times, filters, live totals and CSV export.
// The rows come from Flask; this script only filters and exports what's on the page.
(function () {
  "use strict";

  const $ = (selector) => document.querySelector(selector);
  const rows = [...document.querySelectorAll("tr[data-movement]")];
  const TYPE_LABELS = { STOCK_IN: "Stock in", STOCK_OUT: "Stock out", ADJUSTMENT: "Stock count" };

  // YYYY-MM-DD in the viewer's own time zone
  function localDate(date) {
    const pad = (n) => String(n).padStart(2, "0");
    return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}`;
  }

  // Show times in the viewer's time zone (the server sends them in UTC).
  const timeFormat = new Intl.DateTimeFormat("en", { dateStyle: "medium", timeStyle: "short" });
  rows.forEach((row) => {
    const date = new Date(row.dataset.time);
    row._date = date;
    row._day = localDate(date);
    const timeEl = row.querySelector("[data-local-time]");
    if (timeEl && !Number.isNaN(date.getTime())) timeEl.textContent = timeFormat.format(date);
  });

  if (!rows.length) return;

  // ---------- Filters ----------
  const search = $("#history-search");
  const typeFilter = $("#type-filter");
  const personFilter = $("#person-filter");
  const dateFrom = $("#date-from");
  const dateTo = $("#date-to");
  const clearButton = $("#clear-filters");

  function visibleRows() {
    return rows.filter((row) => !row.hidden);
  }

  function updateTotals(list) {
    let unitsIn = 0;
    let unitsOut = 0;
    list.forEach((row) => {
      const delta = Number(row.dataset.delta);
      if (delta > 0) unitsIn += delta;
      else unitsOut -= delta;
    });
    $('[data-total="count"]').textContent = UI.number(list.length);
    $('[data-total="in"]').textContent = UI.number(unitsIn);
    $('[data-total="out"]').textContent = UI.number(unitsOut);
  }

  function applyFilters() {
    const q = search.value.trim().toLowerCase();
    const type = typeFilter.value;
    const person = personFilter.value;
    const from = dateFrom.value;
    const to = dateTo.value;

    rows.forEach((row) => {
      const text = [row.dataset.name, row.dataset.sku, row.dataset.reason, row.dataset.reference].join(" ").toLowerCase();
      row.hidden = !(
        (!q || text.includes(q)) &&
        (!type || row.dataset.type === type) &&
        (!person || row.dataset.person === person) &&
        (!from || row._day >= from) &&
        (!to || row._day <= to)
      );
    });

    const shown = visibleRows();
    $("#result-count").textContent = shown.length === rows.length ? `${rows.length} movements` : `Showing ${shown.length} of ${rows.length}`;
    $("#no-results").hidden = shown.length > 0;
    clearButton.hidden = !(q || type || person || from || to);
    $("#export-csv").disabled = shown.length === 0;
    updateTotals(shown);
  }

  search.addEventListener("input", applyFilters);
  [typeFilter, personFilter, dateFrom, dateTo].forEach((el) => el.addEventListener("change", applyFilters));
  clearButton.addEventListener("click", () => {
    search.value = typeFilter.value = personFilter.value = dateFrom.value = dateTo.value = "";
    applyFilters();
    search.focus();
  });
  applyFilters();

  // ---------- CSV export (rows currently shown) ----------
  function csvCell(value) {
    let text = String(value ?? "");
    // Stop spreadsheet apps from running text such as "=HYPERLINK(...)" as a formula.
    // (Numbers like "-3" are left alone so the Change column stays numeric.)
    if (/^[=+\-@\t\r]/.test(text) && !/^-?\d+(\.\d+)?$/.test(text)) text = "'" + text;
    return /[",\n\r]/.test(text) ? `"${text.replace(/"/g, '""')}"` : text;
  }

  $("#export-csv").addEventListener("click", () => {
    const header = ["Date", "Product", "SKU", "Type", "Change", "Stock before", "Stock after", "Reason", "Reference", "By", "Via"];
    const lines = visibleRows().map((row) => {
      const d = row.dataset;
      const when = Number.isNaN(row._date.getTime()) ? d.time : `${row._day} ${row._date.toTimeString().slice(0, 5)}`;
      const via = d.source === "telegram" ? "Telegram" : "Web";
      return [when, d.name, d.sku, TYPE_LABELS[d.type] || d.type, d.delta, d.before, d.after, d.reason, d.reference, d.person, via];
    });
    const csv = [header, ...lines].map((line) => line.map(csvCell).join(",")).join("\r\n");

    // The BOM makes Excel open the file as UTF-8.
    const blob = new Blob(["﻿" + csv], { type: "text/csv;charset=utf-8" });
    const link = document.createElement("a");
    link.href = URL.createObjectURL(blob);
    link.download = `stock-history-${localDate(new Date())}.csv`;
    document.body.appendChild(link);
    link.click();
    link.remove();
    setTimeout(() => URL.revokeObjectURL(link.href), 1000);
  });
})();
