// New sale page: quantity pickers, live order summary, checks and confirmation.
// Flask records the sale (create_sale in app.py) and re-checks stock and prices;
// this script only helps the cashier fill the form correctly.
(function () {
  "use strict";

  const form = document.getElementById("sale-form");
  if (!form) return;

  const $ = (selector) => document.querySelector(selector);
  const rows = [...document.querySelectorAll("tr[data-sale-row]")];
  const cart = $("#cart");
  const errorBox = $("#sale-error");
  const submitButton = $("#sale-submit");
  const paymentMethod = $("#payment-method");
  const txRefField = $("#tx-ref-field");
  const txRef = $("#tx-ref");

  rows.forEach((row) => {
    row._input = row.querySelector(".qty__input");
    row._price = Number(row.dataset.price);
    row._stock = Number(row.dataset.stock);
  });

  // Quantity as typed; NaN if it isn't a whole number.
  function quantityOf(row) {
    const raw = row._input.value.trim();
    if (raw === "") return 0;
    const n = Number(raw);
    return Number.isInteger(n) ? n : NaN;
  }

  function problemWith(row) {
    const qty = quantityOf(row);
    if (Number.isNaN(qty) || qty < 0) return `${row.dataset.name}: enter a whole number.`;
    if (qty > row._stock) return `${row.dataset.name}: only ${row._stock} available.`;
    return "";
  }

  function showError(message) {
    errorBox.textContent = message;
    errorBox.hidden = !message;
  }

  // ---------- Order summary ----------
  function render() {
    let total = 0;
    let units = 0;
    const lines = [];

    rows.forEach((row) => {
      const problem = problemWith(row);
      row._input.setAttribute("aria-invalid", problem ? "true" : "false");
      row.classList.toggle("is-selected", !problem && quantityOf(row) > 0);

      const qty = quantityOf(row);
      if (problem || qty <= 0) return;
      const lineTotal = qty * row._price;
      total += lineTotal;
      units += qty;
      lines.push({ row, qty, lineTotal });
    });

    cart.innerHTML = lines
      .map(
        ({ row, qty, lineTotal }, i) => `
        <li class="cart__line">
          <div class="cart__info">
            <span class="cart__name">${UI.escape(row.dataset.name)}</span>
            <span class="cart__meta">${qty} × ${UI.money(row._price)}</span>
          </div>
          <strong class="cart__amount">${UI.money(lineTotal)}</strong>
          <button type="button" class="icon-btn cart__remove" data-remove="${i}" aria-label="Remove ${UI.escape(row.dataset.name)}">×</button>
        </li>`
      )
      .join("");
    cart.querySelectorAll("[data-remove]").forEach((button) => {
      button.addEventListener("click", () => {
        const { row } = lines[Number(button.dataset.remove)];
        row._input.value = 0;
        render();
      });
    });

    $("#cart-empty").hidden = lines.length > 0;
    $("#sale-total").textContent = UI.money(total);
    $("#sale-bar-total").textContent = UI.money(total);
    $("#sale-bar").hidden = lines.length === 0;
    $("#item-count").textContent = units ? `(${units} item${units === 1 ? "" : "s"})` : "";
    submitButton.disabled = lines.length === 0;

    const firstProblem = rows.map(problemWith).find(Boolean);
    showError(firstProblem || "");
    return { lines, total, units, firstProblem };
  }

  // ---------- Quantity controls ----------
  rows.forEach((row) => {
    row._input.addEventListener("input", render);
    row._input.addEventListener("blur", () => {
      if (row._input.value.trim() === "") row._input.value = 0;
      render();
    });
    row.querySelectorAll("[data-step]").forEach((button) => {
      button.addEventListener("click", () => {
        const current = Number.isNaN(quantityOf(row)) ? 0 : quantityOf(row);
        const next = Math.min(row._stock, Math.max(0, current + Number(button.dataset.step)));
        row._input.value = next;
        render();
      });
    });
  });

  // ---------- Search ----------
  const search = $("#sale-search");
  function applySearch() {
    const q = search.value.trim().toLowerCase();
    let shown = 0;
    rows.forEach((row) => {
      const text = (row.dataset.name + " " + row.dataset.sku).toLowerCase();
      // Products already in the order stay visible.
      row.hidden = !(!q || text.includes(q) || quantityOf(row) > 0);
      if (!row.hidden) shown++;
    });
    $("#result-count").textContent = shown === rows.length ? `${rows.length} products in stock` : `Showing ${shown} of ${rows.length}`;
    $("#no-results").hidden = shown > 0;
  }
  search.addEventListener("input", applySearch);

  // ---------- Payment ----------
  function updatePaymentFields() {
    const isCash = paymentMethod.value === "CASH";
    txRefField.hidden = isCash;
    if (isCash) txRef.value = ""; // don't send a stale reference with a cash sale
  }
  paymentMethod.addEventListener("change", updatePaymentFields);

  // ---------- Submit ----------
  form.noValidate = true;
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    const { lines, total, units, firstProblem } = render();

    if (firstProblem) {
      const badRow = rows.find((row) => problemWith(row));
      badRow.hidden = false;
      badRow._input.focus();
      return;
    }
    if (!lines.length) {
      showError("Add at least one product to the sale.");
      search.focus();
      return;
    }

    const confirmed = await UI.confirm({
      title: "Record this sale?",
      message: "Stock will be reduced for every product in the order.",
      details: [
        ["Products", String(lines.length)],
        ["Items", String(units)],
        ["Payment", paymentMethod.options[paymentMethod.selectedIndex].text],
        ["Total", UI.money(total)],
      ],
      confirmLabel: "Record sale",
    });
    if (!confirmed) return;

    // The backend can't read empty quantities, so send 0 instead.
    rows.forEach((row) => {
      if (row._input.value.trim() === "") row._input.value = 0;
    });
    submitButton.disabled = true;
    submitButton.textContent = "Recording sale…";
    form.submit();
  });

  updatePaymentFields();
  applySearch();
  render();
})();
