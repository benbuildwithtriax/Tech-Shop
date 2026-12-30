// Runs before first paint (a classic script in <head>) so the saved
// theme is applied without a flash. Everything else is an ES module.
(function () {
  var root = document.documentElement;
  root.classList.remove("no-js");
  var saved = null;
  try { saved = localStorage.getItem("ts.theme"); } catch (e) { /* storage blocked: follow the system */ }
  var dark = saved ? saved === "dark" : window.matchMedia("(prefers-color-scheme: dark)").matches;
  root.dataset.theme = dark ? "dark" : "light";
})();
