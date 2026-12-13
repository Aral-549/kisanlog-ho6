/* Runs in <head> before first paint so a saved dark theme never flashes white.
   Same key as claude-motion.js and officer.js. External file because CSP is script-src 'self'. */
(function () {
  try {
    if (localStorage.getItem("cm-theme") === "dark") {
      document.documentElement.setAttribute("data-theme", "dark");
      var m = document.querySelector('meta[name="theme-color"]');
      if (m) m.setAttribute("content", "#141413");
    }
  } catch (e) { /* storage blocked: stay light */ }
})();
