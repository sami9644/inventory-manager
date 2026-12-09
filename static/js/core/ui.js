// Helpers shared by the signed-in pages: escaping, number/money formatting, confirmation pop-up.
(function () {
  "use strict";

  const numberFormat = new Intl.NumberFormat("en");
  const moneyFormat = new Intl.NumberFormat("en", { minimumFractionDigits: 2, maximumFractionDigits: 2 });

  const UI = {
    // Always escape text from the database or the user before putting it into innerHTML.
    escape(value) {
      return String(value ?? "").replace(/[&<>"']/g, (c) =>
        ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]
      );
    },

    number(n) {
      return numberFormat.format(n);
    },

    // 1234.5 → "1,234.50" (same 2-decimal style the server templates use)
    money(n) {
      return moneyFormat.format(Number(n) || 0);
    },

    // Confirmation pop-up. Resolves true if the user confirms, false otherwise.
    //   details: optional [[label, value], …] rows shown under the message.
    confirm({ title, message = "", details = [], confirmLabel = "Confirm", cancelLabel = "Cancel", danger = false }) {
      return new Promise((resolve) => {
        const dialog = document.createElement("dialog");
        dialog.className = "modal modal--sm";
        dialog.setAttribute("aria-labelledby", "confirm-title");
        dialog.innerHTML = `
          <div class="modal__header"><h2 id="confirm-title"></h2></div>
          <div class="modal__body"><p></p><dl class="confirm-details"></dl></div>
          <div class="modal__footer">
            <button type="button" class="btn btn--secondary" data-cancel></button>
            <button type="button" class="btn ${danger ? "btn--danger" : "btn--primary"}" data-ok></button>
          </div>`;
        dialog.querySelector("h2").textContent = title;
        dialog.querySelector("p").textContent = message;
        const list = dialog.querySelector("dl");
        details.forEach(([label, value]) => {
          const dt = document.createElement("dt");
          const dd = document.createElement("dd");
          dt.textContent = label;
          dd.textContent = value;
          list.append(dt, dd);
        });
        if (!details.length) list.remove();

        const ok = dialog.querySelector("[data-ok]");
        const cancel = dialog.querySelector("[data-cancel]");
        ok.textContent = confirmLabel;
        cancel.textContent = cancelLabel;

        let confirmed = false;
        ok.addEventListener("click", () => {
          confirmed = true;
          dialog.close();
        });
        cancel.addEventListener("click", () => dialog.close());
        dialog.addEventListener("close", () => {
          dialog.remove();
          resolve(confirmed);
        });

        document.body.appendChild(dialog);
        dialog.showModal();
        // Destructive actions start on Cancel so Enter doesn't delete by accident.
        (danger ? cancel : ok).focus();
      });
    },
  };

  window.UI = UI;
})();
