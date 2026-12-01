// Login page: inline validation + sign-in.
// Mock mode (APP_CONFIG.useMockApi): checks credentials with Api.login() against mock users.
// Real mode: the form posts to /login as a normal HTML form and Flask handles it.
(function () {
  "use strict";

  const form = document.getElementById("login-form");
  if (!form) return;

  const alertBox = document.getElementById("login-alert");
  const submitButton = form.querySelector('button[type="submit"]');
  const submitLabel = submitButton.textContent;

  // Already signed in (mock mode): go straight to the dashboard.
  if (Api.isMock && Api.getCurrentUser()) {
    window.location.replace(form.dataset.successUrl);
    return;
  }

  // Without JS, the browser's built-in "required" checks still apply.
  // With JS, we take over so messages appear inline.
  form.noValidate = true;

  const rules = {
    username: (value) => (value.trim() ? "" : "Please enter your username."),
    password: (value) => (value ? "" : "Please enter your password."),
  };

  function validateField(input) {
    const message = rules[input.name](input.value);
    document.getElementById(input.name + "-error").textContent = message;
    input.setAttribute("aria-invalid", message ? "true" : "false");
    return !message;
  }

  function showAlert(message) {
    alertBox.textContent = message;
    alertBox.hidden = !message;
  }

  function setBusy(busy) {
    submitButton.disabled = busy;
    submitButton.textContent = busy ? "Signing in…" : submitLabel;
  }

  Object.keys(rules).forEach((name) => {
    const input = form.elements[name];
    // Re-check as the user fixes a field that was already flagged.
    input.addEventListener("input", () => {
      if (input.getAttribute("aria-invalid") === "true") validateField(input);
    });
    input.addEventListener("blur", () => {
      if (input.value) validateField(input);
    });
  });

  // form.addEventListener("submit", async (event) => {
  //   showAlert("");

  //   let firstInvalid = null;
  //   Object.keys(rules).forEach((name) => {
  //     const input = form.elements[name];
  //     if (!validateField(input) && !firstInvalid) firstInvalid = input;
  //   });
  //   if (firstInvalid) {
  //     event.preventDefault();
  //     firstInvalid.focus();
  //     return;
  //   }

  //   setBusy(true);
  //   if (!Api.isMock) return; // real backend: let the browser submit the form

  //   event.preventDefault();
  //   const result = await Api.login(form.elements.username.value, form.elements.password.value);

  //   if (result.ok) {
  //     window.location.href = form.dataset.successUrl;
  //     return;
  //   }

  //   setBusy(false);
  //   showAlert(result.error);
  //   form.elements.password.value = "";
  //   form.elements.password.focus();
  // });

  // Show / hide password.
  document.querySelectorAll("[data-toggle-password]").forEach((toggle) => {
    const input = document.getElementById(toggle.dataset.togglePassword);
    toggle.addEventListener("click", () => {
      const showing = input.type === "text";
      input.type = showing ? "password" : "text";
      toggle.textContent = showing ? "Show" : "Hide";
      toggle.setAttribute("aria-pressed", String(!showing));
      input.focus();
    });
  });
})();
