// Users page: add/edit pop-up, Telegram invite pop-up with copy, confirmations.
// Saving is done by Flask (app.py); this script only opens pop-ups and checks the form.
(function () {
  "use strict";

  const $ = (selector) => document.querySelector(selector);
  const rows = [...document.querySelectorAll("tr[data-user]")];

  function wireCloseButtons(dialog) {
    dialog.querySelectorAll("[data-close]").forEach((b) => b.addEventListener("click", () => dialog.close()));
  }

  // ---------- Add / edit ----------
  const userDialog = $("#user-dialog");
  const userForm = $("#user-form");
  const nameInput = $("#uf-name");
  const submit = $("#uf-submit");
  wireCloseButtons(userDialog);

  function openUserDialog(row) {
    userForm.reset();
    nameInput.removeAttribute("aria-invalid");
    $("#uf-name-error").textContent = "";
    const isEdit = Boolean(row);
    $("#user-dialog-title").textContent = isEdit ? "Edit user" : "Add user";
    submit.textContent = isEdit ? "Save changes" : "Add user";
    submit.disabled = false;
    userForm.action = isEdit ? row.dataset.editUrl : userForm.dataset.addUrl;
    if (isEdit) {
      nameInput.value = row.dataset.name;
      $("#uf-phone").value = row.dataset.phone;
      $("#uf-alerts").checked = row.dataset.alerts === "1";
    }
    userDialog.showModal();
    nameInput.focus();
  }

  userForm.noValidate = true;
  userForm.addEventListener("submit", (event) => {
    if (!nameInput.value.trim()) {
      event.preventDefault();
      nameInput.setAttribute("aria-invalid", "true");
      $("#uf-name-error").textContent = "Enter the person's name.";
      nameInput.focus();
      return;
    }
    submit.disabled = true;
  });

  document.querySelectorAll("[data-open-add]").forEach((b) => b.addEventListener("click", () => openUserDialog()));

  // ---------- Invite link ----------
  const inviteDialog = $("#invite-dialog");
  wireCloseButtons(inviteDialog);

  async function copy(input, button) {
    try {
      await navigator.clipboard.writeText(input.value);
    } catch (e) {
      input.select();
      document.execCommand("copy"); // fallback for older browsers / non-HTTPS
    }
    const label = button.textContent;
    button.textContent = "Copied ✓";
    setTimeout(() => (button.textContent = label), 1800);
  }

  function openInvite(row) {
    $("#invite-name").textContent = row.dataset.name;
    const link = row.dataset.inviteLink;
    $("#invite-with-link").hidden = !link;
    $("#invite-without-link").hidden = Boolean(link);
    $("#invite-link").value = link;
    $("#invite-command").value = `/start ${row.dataset.inviteCode}`;
    inviteDialog.showModal();
    (link ? $("#copy-invite") : $("#copy-command")).focus();
  }

  $("#copy-invite").addEventListener("click", (e) => copy($("#invite-link"), e.currentTarget));
  $("#copy-command").addEventListener("click", (e) => copy($("#invite-command"), e.currentTarget));

  // ---------- Row buttons ----------
  rows.forEach((row) => {
    row.querySelector('[data-action="edit"]').addEventListener("click", () => openUserDialog(row));
    const inviteButton = row.querySelector('[data-action="invite"]');
    if (inviteButton) inviteButton.addEventListener("click", () => openInvite(row));

    const deactivate = row.querySelector("[data-confirm-deactivate]");
    if (deactivate) {
      deactivate.addEventListener("submit", async (event) => {
        event.preventDefault();
        const ok = await UI.confirm({
          title: "Deactivate user?",
          message: `${row.dataset.name} will no longer be able to use the Telegram bot. Their past activity is kept. You can activate them again later.`,
          confirmLabel: "Deactivate",
          danger: true,
        });
        if (ok) deactivate.submit();
      });
    }

    const reset = row.querySelector("[data-confirm-reset]");
    if (reset) {
      reset.addEventListener("submit", async (event) => {
        event.preventDefault();
        const ok = await UI.confirm({
          title: "Create a new invite link?",
          message: `${row.dataset.name}'s current Telegram will be disconnected. Use this if they changed phone or Telegram account.`,
          confirmLabel: "Create new link",
          danger: true,
        });
        if (ok) reset.submit();
      });
    }
  });

  // After adding a user (or creating a new link), show their invite straight away.
  const table = document.querySelector("[data-show-invite]");
  const showId = table && table.dataset.showInvite;
  if (showId) {
    const row = rows.find((r) => r.dataset.id === showId);
    if (row && row.dataset.inviteCode) openInvite(row);
    history.replaceState(null, "", location.pathname); // so a refresh doesn't reopen it
  }
})();
