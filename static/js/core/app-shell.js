// Runs on every signed-in page: sign-in check, user info, sign-out, mobile menu.
(function () {
  "use strict";

  const shell = document.querySelector(".app");
  if (!shell) return;

  // Mock sign-in check. With the real backend, Flask's @login_required does this
  // and the template fills in the user's name, so the mock session is ignored.
  const user = Api.isMock ? Api.getCurrentUser() : null;
  if (Api.isMock && !user) {
    window.location.replace(shell.dataset.loginUrl);
    return;
  }

  // Pages read the signed-in user from here.
  window.App = { user };

  if (user) {
    document.querySelectorAll("[data-user-name]").forEach((el) => (el.textContent = user.fullName));
    document.querySelectorAll("[data-user-role]").forEach((el) => (el.textContent = UI.roleLabel(user.role)));
    document.querySelectorAll("[data-user-initials]").forEach((el) => (el.textContent = UI.initials(user.fullName)));
  }

  // Sign out
  document.querySelectorAll("[data-logout]").forEach((link) => {
    link.addEventListener("click", async (event) => {
      if (!Api.isMock) return; // real backend: follow the link to its logout route
      event.preventDefault();
      await Api.logout();
      window.location.href = link.href;
    });
  });

  // Mobile menu
  const openButton = document.querySelector("[data-nav-open]");
  const backdrop = document.querySelector(".sidebar-backdrop");

  function setNav(open) {
    document.body.classList.toggle("nav-open", open);
    backdrop.hidden = !open;
    openButton.setAttribute("aria-expanded", String(open));
    if (open) document.querySelector(".sidebar .nav-link").focus();
    else openButton.focus();
  }

  openButton.addEventListener("click", () => setNav(true));
  document.querySelectorAll("[data-nav-close]").forEach((el) => el.addEventListener("click", () => setNav(false)));
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && document.body.classList.contains("nav-open")) setNav(false);
  });
})();
