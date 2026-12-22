// Copy buttons on code blocks, and the mobile menu. No dependencies.
document.querySelectorAll(".copy").forEach((btn) => {
  btn.addEventListener("click", async () => {
    const code = btn.parentElement.querySelector("code").innerText;
    try {
      await navigator.clipboard.writeText(code);
      btn.textContent = "Copied";
    } catch {
      btn.textContent = "Press ⌘C";
    }
    setTimeout(() => (btn.textContent = "Copy"), 1400);
  });
});
const menu = document.querySelector(".menu");
if (menu) menu.addEventListener("click", () => {
  const open = document.body.classList.toggle("nav-open");
  menu.setAttribute("aria-expanded", String(open));
});

// Highlight the section in view, in the sidebar.
const links = [...document.querySelectorAll(".side .sections a")];
if (links.length && "IntersectionObserver" in window) {
  const byId = new Map(links.map((a) => [a.getAttribute("href").slice(1), a]));
  const obs = new IntersectionObserver((entries) => {
    for (const e of entries) {
      if (e.isIntersecting) {
        links.forEach((a) => a.classList.remove("active"));
        byId.get(e.target.id)?.classList.add("active");
      }
    }
  }, { rootMargin: "-70px 0px -70% 0px" });
  byId.forEach((_, id) => { const h = document.getElementById(id); if (h) obs.observe(h); });
}
// On phones, close the menu after picking a section.
document.querySelectorAll(".side a").forEach((a) => a.addEventListener("click", () => {
  document.body.classList.remove("nav-open");
  menu?.setAttribute("aria-expanded", "false");
}));

// Documentation set picker: go to the chosen set's first page.
document.getElementById("docset")?.addEventListener("change", (e) => { location.href = e.target.value; });
