// Runs on every signed-in page: opens and closes the sidebar menu on phones and tablets.
// (Sign-in, the user's name and sign-out are handled by Flask and the layout template.)
(function () {
  "use strict";

  const openButton = document.querySelector("[data-nav-open]");
  const backdrop = document.querySelector(".sidebar-backdrop");
  if (!openButton || !backdrop) return;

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
