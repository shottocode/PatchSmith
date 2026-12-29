// The comparison before/after: the line follows the slider. Until someone touches it, at the end of each movement of the
// line (translate-all in style.css) the next scene of the game comes; whoever asks for less motion sees the first one.
(function () {
  "use strict";
  var screen = document.querySelector(".screen"), input = screen.querySelector("input"), rest = input.value;
  var scenes = screen.querySelectorAll(".scene"), dots = document.querySelector(".scenes"), on = 0, alone = true;
  var buttons = Array.prototype.slice.call(dots.children);

  function show(n) {
    scenes[on].classList.remove("on");
    buttons[on].removeAttribute("aria-current");
    on = n;
    scenes[on].classList.add("on");
    buttons[on].setAttribute("aria-current", "true");
    input.value = rest;
    screen.style.removeProperty("--x");
    screen.style.animation = "none";  // from the beginning
    void screen.offsetWidth;
    screen.style.animation = "";
  }

  input.addEventListener("pointerdown", function () { alone = false; });
  input.addEventListener("input", function () {
    alone = false;
    screen.style.animation = "none";
    screen.style.setProperty("--x", input.value + "%");
  });
  screen.addEventListener("animationend", function (e) {
    if (e.animationName === "translate-all" && alone) show((on + 1) % scenes.length);
  });
  buttons.forEach(function (button, n) {
    button.addEventListener("click", function () { alone = false; show(n); });
  });
  dots.hidden = false;
})();
