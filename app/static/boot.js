"use strict";
// Runs before first paint: marks the page as script-enabled and decides whether to play the intro.
(function () {
  var root = document.documentElement;
  root.classList.add("js");
  var reduce = window.matchMedia && matchMedia("(prefers-reduced-motion: reduce)").matches;
  var seen = false;
  try { seen = sessionStorage.getItem("findback.intro") === "1"; } catch (e) { /* storage blocked */ }
  var deepLink = /^#\/(item|report|history)/.test(location.hash);
  if (!reduce && !seen && !deepLink) root.classList.add("is-intro");
})();
