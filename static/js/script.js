// Academic Integrity AI -- small UX enhancements

document.addEventListener("DOMContentLoaded", function () {

  // Stagger the entrance animation of cards/table rows so a page full
  // of results doesn't all pop in at once.
  document.querySelectorAll(".card-grid .card").forEach(function (el, i) {
    el.style.animationDelay = (i * 40) + "ms";
  });

  document.querySelectorAll(".stat-grid .stat-card").forEach(function (el, i) {
    el.style.animationDelay = (i * 60) + "ms";
  });

  document.querySelectorAll(".bar-chart .bar").forEach(function (el, i) {
    el.style.animationDelay = (i * 80) + "ms";
  });

  // Let Tab insert a real tab character inside code/notes textareas
  document.querySelectorAll("textarea.code-input").forEach(function (el) {
    el.addEventListener("keydown", function (e) {
      if (e.key === "Tab") {
        e.preventDefault();
        const start = el.selectionStart;
        const end = el.selectionEnd;
        el.value = el.value.substring(0, start) + "    " + el.value.substring(end);
        el.selectionStart = el.selectionEnd = start + 4;
      }
    });
  });

  // Auto-dismiss flash messages after a few seconds
  document.querySelectorAll(".alert").forEach(function (el, i) {
    setTimeout(function () {
      el.style.transition = "opacity 0.4s ease";
      el.style.opacity = "0";
      setTimeout(function () { el.remove(); }, 400);
    }, 5000 + i * 300);
  });

  // Confirm before submitting destructive forms (e.g. delete). Kept in
  // this external file rather than inline onsubmit="" attributes so the
  // site's Content-Security-Policy can disallow inline scripts entirely.
  document.querySelectorAll("form.confirm-submit").forEach(function (form) {
    form.addEventListener("submit", function (e) {
      const message = form.dataset.confirmMessage || "Are you sure?";
      if (!window.confirm(message)) {
        e.preventDefault();
      }
    });
  });

  // Auto-submit a filter form when one of its selects changes (e.g. the
  // priority filter on the review cases page).
  document.querySelectorAll("select.auto-submit").forEach(function (select) {
    select.addEventListener("change", function () {
      select.form.submit();
    });
  });
});
