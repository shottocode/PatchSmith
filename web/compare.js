// The comparison before/after: the line follows the slider (the opening movement is in style.css and stops here).
(function () {
  "use strict";
  var screen = document.querySelector(".screen"), input = screen.querySelector("input");
  input.addEventListener("input", function () {
    screen.style.animation = "none";
    screen.style.setProperty("--x", input.value + "%");
  });
})();
