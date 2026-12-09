// Login page: inline validation and show/hide password.
// The form posts to /login as a normal HTML form; Flask checks the credentials.
(function () {
  "use strict";

  const form = document.getElementById("login-form");
  if (!form) return;

  const submitButton = form.querySelector('button[type="submit"]');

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

  form.addEventListener("submit", (event) => {
    let firstInvalid = null;
    Object.keys(rules).forEach((name) => {
      const input = form.elements[name];
      if (!validateField(input) && !firstInvalid) firstInvalid = input;
    });
    if (firstInvalid) {
      event.preventDefault();
      firstInvalid.focus();
      return;
    }
    // Valid: let the browser send the form, and prevent a double click.
    submitButton.disabled = true;
    submitButton.textContent = "Signing in…";
  });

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
