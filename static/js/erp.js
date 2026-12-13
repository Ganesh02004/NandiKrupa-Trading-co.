(function () {
  "use strict";
  const html = document.documentElement;

  function csrf() {
    const m = document.cookie.match(/(?:^|; )csrftoken=([^;]+)/);
    return m ? decodeURIComponent(m[1]) : "";
  }

  // Theme toggle: saved in browser and in the user's profile
  document.querySelectorAll("[data-theme-toggle]").forEach(function (btn) {
    btn.addEventListener("click", function () {
      const next = html.getAttribute("data-bs-theme") === "dark" ? "light" : "dark";
      html.setAttribute("data-bs-theme", next);
      try { localStorage.setItem("erp-theme", next); } catch (e) {}
      const url = btn.getAttribute("data-url");
      if (url) {
        fetch(url, { method: "POST", headers: { "X-CSRFToken": csrf(), "Content-Type": "application/x-www-form-urlencoded" },
                     body: "theme=" + next, credentials: "same-origin" });
      }
      document.dispatchEvent(new CustomEvent("erp:theme", { detail: next }));
    });
  });

  // Sidebar collapse (desktop) / open (mobile)
  const toggler = document.querySelector("[data-sidebar-toggle]");
  if (toggler) {
    try { if (localStorage.getItem("erp-sidebar") === "collapsed") document.body.classList.add("sidebar-collapsed"); } catch (e) {}
    toggler.addEventListener("click", function () {
      if (window.innerWidth < 992) { document.body.classList.toggle("sidebar-open"); return; }
      document.body.classList.toggle("sidebar-collapsed");
      try { localStorage.setItem("erp-sidebar", document.body.classList.contains("sidebar-collapsed") ? "collapsed" : ""); } catch (e) {}
    });
    document.addEventListener("click", function (e) {
      if (document.body.classList.contains("sidebar-open") && !e.target.closest(".erp-sidebar") && !e.target.closest("[data-sidebar-toggle]")) {
        document.body.classList.remove("sidebar-open");
      }
    });
  }

  // Confirmation before important actions
  document.querySelectorAll("form[data-confirm]").forEach(function (f) {
    f.addEventListener("submit", function (e) { if (!window.confirm(f.getAttribute("data-confirm"))) e.preventDefault(); });
  });

  // Prevent double submit (duplicate postings)
  document.querySelectorAll("form").forEach(function (f) {
    f.addEventListener("submit", function () {
      setTimeout(function () { f.querySelectorAll("button[type=submit]").forEach(function (b) { b.disabled = true; }); }, 0);
    });
  });

  // Keyboard shortcut "/" focuses global search
  document.addEventListener("keydown", function (e) {
    if (e.key === "/" && !/input|textarea|select/i.test(document.activeElement.tagName)) {
      const s = document.querySelector(".erp-search input");
      if (s) { e.preventDefault(); s.focus(); }
    }
  });

  // Auto-hide toasts
  document.querySelectorAll(".toast").forEach(function (t) { new bootstrap.Toast(t, { delay: 5000 }).show(); });

  // Party form: show opening balance fields only when needed
  const ot = document.getElementById("id_opening_type");
  if (ot) {
    const toggle = function () {
      const on = ot.value !== "NONE";
      ["id_opening_balance", "id_opening_date"].forEach(function (id) {
        const el = document.getElementById(id);
        if (el) el.closest(".field-wrap").style.display = on ? "" : "none";
      });
    };
    ot.addEventListener("change", toggle); toggle();
  }
})();
