// Products page: search/filter, add/edit pop-up, stock pop-up, remove confirmation.
// All saving is done by Flask (the forms post to app.py); this script only helps
// the user fill the forms correctly before they are sent.
(function () {
  "use strict";

  const $ = (selector, root = document) => root.querySelector(selector);
  const rows = [...document.querySelectorAll("tr[data-product]")];

  // ---------- Small form helpers ----------
  function setError(input, message) {
    const errorEl = document.getElementById(input.id + "-error");
    if (errorEl) errorEl.textContent = message;
    input.setAttribute("aria-invalid", message ? "true" : "false");
    return !message;
  }

  function clearErrors(form) {
    form.querySelectorAll("[aria-invalid]").forEach((el) => el.removeAttribute("aria-invalid"));
    form.querySelectorAll(".field__error").forEach((el) => (el.textContent = ""));
  }

  // Returns the number, or null if the field isn't a valid number.
  function readNumber(input) {
    const raw = input.value.trim();
    if (raw === "") return null;
    const n = Number(raw);
    return Number.isFinite(n) ? n : null;
  }

  function wireCloseButtons(dialog) {
    dialog.querySelectorAll("[data-close]").forEach((b) => b.addEventListener("click", () => dialog.close()));
  }

  function setBusy(button, busy, label) {
    button.disabled = busy;
    if (label) button.textContent = label;
  }

  // ---------- Search & filter ----------
  const search = $("#product-search");
  const stockFilter = $("#stock-filter");
  const resultCount = $("#result-count");
  const noResults = $("#no-results");

  function applyFilters() {
    const q = search.value.trim().toLowerCase();
    const status = stockFilter.value;
    let shown = 0;
    rows.forEach((row) => {
      const text = (row.dataset.name + " " + row.dataset.sku).toLowerCase();
      const matchesText = !q || text.includes(q);
      // "Low stock" also lists out-of-stock items, since both need restocking.
      const matchesStatus = !status || row.dataset.status === status || (status === "low" && row.dataset.status === "out");
      row.hidden = !(matchesText && matchesStatus);
      if (!row.hidden) shown++;
    });
    resultCount.textContent = shown === rows.length ? `${rows.length} products` : `Showing ${shown} of ${rows.length}`;
    noResults.hidden = shown > 0;
  }

  if (search) {
    search.addEventListener("input", applyFilters);
    stockFilter.addEventListener("change", applyFilters);
    applyFilters();
  }

  // ---------- Add / edit product ----------
  const productDialog = $("#product-dialog");
  const productForm = $("#product-form");
  const pf = {
    name: $("#pf-name"),
    sku: $("#pf-sku"),
    description: $("#pf-description"),
    unitPrice: $("#pf-unit-price"),
    costPrice: $("#pf-cost-price"),
    stock: $("#pf-stock"),
    reorder: $("#pf-reorder"),
  };
  const pfSubmit = $("#pf-submit");
  let editingRow = null;

  wireCloseButtons(productDialog);

  function openProductDialog(row) {
    editingRow = row || null;
    const isEdit = Boolean(row);
    productForm.reset();
    clearErrors(productForm);

    $("#product-dialog-title").textContent = isEdit ? "Edit product" : "Add product";
    pfSubmit.textContent = isEdit ? "Save changes" : "Add product";
    setBusy(pfSubmit, false);
    productForm.action = isEdit ? row.dataset.editUrl : productForm.dataset.addUrl;

    // Opening stock only applies to new products; edits change stock via the Stock pop-up.
    productForm.querySelectorAll("[data-add-only]").forEach((el) => (el.hidden = isEdit));
    productForm.querySelectorAll("[data-edit-only]").forEach((el) => (el.hidden = !isEdit));
    pf.stock.disabled = isEdit;

    if (isEdit) {
      pf.name.value = row.dataset.name;
      pf.sku.value = row.dataset.sku;
      pf.description.value = row.dataset.description;
      pf.unitPrice.value = row.dataset.unitPrice;
      pf.costPrice.value = row.dataset.costPrice;
      pf.reorder.value = row.dataset.reorderLevel;
    }

    productDialog.showModal();
    pf.name.focus();
  }

  function validateProductForm() {
    let firstInvalid = null;
    const check = (input, message) => {
      if (!setError(input, message) && !firstInvalid) firstInvalid = input;
    };

    check(pf.name, pf.name.value.trim() ? "" : "Enter the product name.");

    const sku = pf.sku.value.trim();
    const duplicate = rows.find((r) => r !== editingRow && r.dataset.sku.toLowerCase() === sku.toLowerCase());
    check(pf.sku, !sku ? "Enter a SKU." : duplicate ? `Already used by “${duplicate.dataset.name}”.` : "");

    const price = readNumber(pf.unitPrice);
    check(pf.unitPrice, price === null ? "Enter the selling price." : price < 0 ? "Price can't be negative." : "");

    const cost = readNumber(pf.costPrice);
    check(pf.costPrice, cost === null ? "Enter the cost price (0 if unknown)." : cost < 0 ? "Cost can't be negative." : "");

    if (!pf.stock.disabled) {
      const stock = readNumber(pf.stock);
      check(pf.stock, stock === null || !Number.isInteger(stock) || stock < 0 ? "Enter a whole number, 0 or more." : "");
    }

    const reorder = readNumber(pf.reorder);
    check(pf.reorder, reorder === null || !Number.isInteger(reorder) || reorder < 0 ? "Enter a whole number, 0 or more." : "");

    return firstInvalid;
  }

  productForm.noValidate = true;
  productForm.addEventListener("submit", (event) => {
    const firstInvalid = validateProductForm();
    if (firstInvalid) {
      event.preventDefault();
      firstInvalid.focus();
      return;
    }
    pf.sku.value = pf.sku.value.trim();
    pf.name.value = pf.name.value.trim();
    setBusy(pfSubmit, true, editingRow ? "Saving…" : "Adding…");
  });

  document.querySelectorAll("[data-open-add]").forEach((b) => b.addEventListener("click", () => openProductDialog()));

  // ---------- Stock in / out / count ----------
  const stockDialog = $("#stock-dialog");
  const stockForm = $("#stock-form");
  const sfQuantity = $("#sf-quantity");
  const sfSubmit = $("#sf-submit");
  let stockRow = null;

  // Same rules as inventory.move_stock() on the server (and the Telegram bot).
  const MOVEMENTS = {
    STOCK_IN: {
      label: "Quantity received", button: "Record stock in",
      hint: "Items received, e.g. a supplier delivery.",
      after: (now, qty) => now + qty,
    },
    STOCK_OUT: {
      label: "Quantity going out", button: "Record stock out",
      hint: "Damaged, expired or used items. Record customer sales on the New sale page instead.",
      after: (now, qty) => now - qty,
    },
    ADJUSTMENT: {
      label: "Quantity counted on the shelf", button: "Save count",
      hint: "Enter how many you counted. The stock is corrected to this number.",
      after: (now, qty) => qty,
    },
  };

  wireCloseButtons(stockDialog);

  function currentType() {
    return stockForm.elements.movement_type.value;
  }

  function updateStockPreview() {
    const movement = MOVEMENTS[currentType()];
    const now = Number(stockRow.dataset.stock);
    const qty = readNumber(sfQuantity);
    const valid = qty !== null && Number.isInteger(qty) && qty >= (currentType() === "ADJUSTMENT" ? 0 : 1);
    $("#sf-type-hint").textContent = movement.hint;
    $("#sf-quantity-label").textContent = movement.label;
    sfSubmit.textContent = movement.button;
    $("#sf-now").textContent = now;
    $("#sf-after").textContent = valid ? movement.after(now, qty) : now;
  }

  function validateStockForm() {
    const qty = readNumber(sfQuantity);
    const now = Number(stockRow.dataset.stock);
    const type = currentType();
    let message = "";
    if (type === "ADJUSTMENT") {
      if (qty === null || !Number.isInteger(qty) || qty < 0) message = "Enter the number you counted (0 or more).";
      else if (qty === now) message = `That matches the current stock (${now}), so nothing needs to change.`;
    } else if (qty === null || !Number.isInteger(qty) || qty < 1) {
      message = "Enter a whole number, 1 or more.";
    } else if (type === "STOCK_OUT" && qty > now) {
      message = now === 0 ? "This product is out of stock." : `Only ${now} in stock.`;
    }
    return setError(sfQuantity, message);
  }

  function openStockDialog(row) {
    stockRow = row;
    stockForm.reset();
    clearErrors(stockForm);
    setBusy(sfSubmit, false);
    $("#sf-product-id").value = row.dataset.id;
    $("#sf-product-name").textContent = `${row.dataset.name} · ${row.dataset.sku}`;
    updateStockPreview();
    stockDialog.showModal();
    sfQuantity.focus();
  }

  stockForm.addEventListener("change", (event) => {
    if (event.target.name === "movement_type") {
      updateStockPreview();
      if (sfQuantity.value) validateStockForm();
    }
  });
  sfQuantity.addEventListener("input", () => {
    updateStockPreview();
    if (sfQuantity.getAttribute("aria-invalid") === "true") validateStockForm();
  });

  stockForm.noValidate = true;
  stockForm.addEventListener("submit", (event) => {
    if (!validateStockForm()) {
      event.preventDefault();
      sfQuantity.focus();
      return;
    }
    setBusy(sfSubmit, true, "Saving…");
  });

  // ---------- Row buttons ----------
  rows.forEach((row) => {
    row.querySelector('[data-action="edit"]').addEventListener("click", () => openProductDialog(row));
    row.querySelector('[data-action="stock"]').addEventListener("click", () => openStockDialog(row));

    const deleteForm = row.querySelector("[data-delete-form]");
    deleteForm.addEventListener("submit", async (event) => {
      event.preventDefault();
      const ok = await UI.confirm({
        title: "Remove product?",
        message: `“${row.dataset.name}” will be removed from the product list. Its sales and stock history are kept.`,
        confirmLabel: "Remove product",
        danger: true,
      });
      if (ok) deleteForm.submit();
    });
  });
})();
