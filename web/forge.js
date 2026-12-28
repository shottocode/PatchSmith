// The fire of the page: embers that rise from the bottom and, now and then, a hammer blow. The blow lands on the edge
// of an "anvil" (the picture of the game, the main button) or, on a narrow screen, on the hot line at the bottom: a
// flash, the edge turns hot and cools down, sparks fly off and the anvil recoils. Nothing passes behind the words.
// Without this script, or if the system asks for less motion, the still sparks of style.css stay.
(function () {
  "use strict";
  var calm = window.matchMedia("(prefers-reduced-motion: reduce)");
  if (!window.IntersectionObserver || !window.ResizeObserver || !Element.prototype.animate) return;

  function rand(a, b) { return a + Math.random() * (b - a); }

  // a light ready to be drawn: [position, color] from the middle to the edge
  function light(stops) {
    var c = document.createElement("canvas"), g = c.getContext("2d"), r = g.createRadialGradient(64, 64, 0, 64, 64, 64);
    c.width = c.height = 128;
    stops.forEach(function (s) { r.addColorStop(s[0], s[1]); });
    g.fillStyle = r;
    g.fillRect(0, 0, 128, 128);
    return c;
  }
  var EMBER = light([[0, "#ffe9c4"], [.12, "#ffbe66"], [.2, "#ff9a3cb0"], [.45, "#ff7a2230"], [1, "#ff7a2200"]]);
  var FLASH = light([[0, "#ffe0a0"], [.07, "#ffb34d"], [.22, "#ff8a2ca0"], [.6, "#e0601c28"], [1, "#e0601c00"]]);

  function Fire(forge) {
    var canvas = document.createElement("canvas"), g = canvas.getContext("2d");
    var anvils = Array.prototype.slice.call(forge.querySelectorAll(".screen, .choice.main"));
    var input = forge.querySelector("input");
    var words = forge.querySelectorAll("h1, h2, .lead, .choice, .sides span, .sides b, figcaption p");
    var w = 0, h = 0, keep = [], edges = [], embers = [], sparks = [], flashes = [], waves = [];
    var seen = false, frame = 0, before = 0, held = false, wait = input ? 3.3 : 1.2, taps = [], left = false;

    canvas.setAttribute("aria-hidden", "true");

    function measure() {
      var box = forge.getBoundingClientRect(), range = document.createRange();
      var dots = Math.min(window.devicePixelRatio || 1, 1.5);
      function inside(r) {
        return { l: r.left - box.left, t: r.top - box.top, r: r.right - box.left, b: r.bottom - box.top };
      }
      w = box.width;
      h = box.height;
      if (canvas.width !== Math.round(w * dots) || canvas.height !== Math.round(h * dots)) {  // setting it empties it
        canvas.width = Math.round(w * dots);
        canvas.height = Math.round(h * dots);
        g.setTransform(dots, 0, 0, dots, 0, 0);
      }
      keep = Array.prototype.map.call(words, function (e) {
        range.selectNodeContents(e);
        return inside(range.getBoundingClientRect());
      });
      edges = anvils.map(function (a) { return inside(a.getBoundingClientRect()); });
      var many = Math.round(Math.max(40, Math.min(150, w / 11)));
      while (embers.length < many) embers.push(ember(true));
      embers.length = many;
    }

    // 1 where there is room, 0 on the words, in between around them
    function room(x, y) {
      var free = 1;
      for (var i = 0; i < keep.length; i++) {
        var k = keep[i], dx = Math.max(k.l - x, 0, x - k.r), dy = Math.max(k.t - y, 0, y - k.b);
        free = Math.min(free, Math.max(0, Math.sqrt(dx * dx + dy * dy) - 6) / 22);
      }
      return free;
    }

    function ember(anywhere) {
      var rise = 50 + h * .95 * Math.pow(Math.random(), 1.45), speed = rand(18, 60);
      var e = { x: rand(0, w), y: h + 6, vx: rand(-5, 5), vy: -speed, push: 0, size: rand(.7, 2.3), age: 0,
                life: rise / speed, sway: rand(.5, 1.6), at: rand(0, 6.3), beat: rand(5, 13) };
      if (anywhere) { e.age = Math.random() * e.life; e.y -= e.age * speed; }
      return e;
    }

    // side: -1 the sparks fly to the left, 1 to the right, 0 upwards; force: 1 the blow, less when the hammer bounces
    function strike(x, y, side, force, high, on) {
      var n = Math.round((side ? 58 : 44) * force);
      for (var i = 0; i < n; i++) {
        var a = side ? rand(-1.25, .5) : rand(-2.75, -.4);
        var v = high * force * (.25 + .75 * Math.pow(Math.random(), 1.4));
        sparks.push({ x: x, y: y, vx: Math.cos(a) * v * (side || 1), vy: Math.sin(a) * v, age: 0,
                      life: rand(.35, 1.25), size: rand(.8, 2.1) });
      }
      flashes.push({ x: x, y: y, age: 0, force: force });
      if (!side) waves.push({ x: x, age: 0, force: force });
      embers.forEach(function (e) {  // the air moves too
        var dx = e.x - x, dy = e.y - y, d = Math.sqrt(dx * dx + dy * dy) + 40, p = 9000 * force / d;
        if (d < 420) { e.vx += dx / d * p; e.push += Math.min(0, dy / d * p) - p * .4; }
      });
      if (side) {
        anvils[on].style.setProperty("--hit-x", side < 0 ? "0%" : "100%");
        anvils[on].style.setProperty("--hit-y", (y - edges[on].t) + "px");
        anvils[on].animate([{ opacity: force }, { opacity: 0 }],
                           { duration: 1300 * force + 200, easing: "ease-out", pseudoElement: "::after" });
        anvils[on].animate([{ translate: "0 0" }, { translate: -side * 4 * force + "px 1px", offset: .18 },
                            { translate: "0 0" }], { duration: 260, easing: "ease-out" });
      }
    }

    function blow() {
      measure();  // the page may have moved in the meantime
      var view = forge.getBoundingClientRect(), x, y, side = 0, high = 520, on = -1, places = [];
      edges.forEach(function (e, i) {  // the anvils in sight: how much air they have on the freer side
        var top = Math.max(e.t, -view.top), bottom = Math.min(e.b, window.innerHeight - view.top);
        if (bottom - top > Math.min(e.b - e.t, 120) * .7) {
          places.push({ on: i, top: top, bottom: bottom, small: e.b - e.t < 120, air: Math.max(e.l, w - e.r) });
        }
      });
      var line = view.bottom < window.innerHeight + 10 && view.bottom > 40;
      var wide = places.filter(function (p) { return p.air >= 70; });
      if (wide.length || !line) places = wide.length ? wide : places;
      else places = [];
      if (places.length) {
        var p = places[Math.floor(Math.random() * places.length)], e = edges[p.on];
        on = p.on;
        left = p.small || e.l < 70 || w - e.r < 70 ? e.l > w - e.r : !left;
        side = left ? -1 : 1;
        x = left ? e.l : e.r;
        y = p.top + (p.bottom - p.top) * (p.small ? .5 : rand(.45, .85));
        high = p.small ? 560 : 860;
      } else if (line) {
        x = w * rand(.2, .8);
        y = h - 3;
      } else {
        return 1;  // no anvil in sight: again in a while
      }
      strike(x, y, side, 1, high, on);
      if (Math.random() < .65) {  // the hammer bounces
        taps.push({ in: .19, x: x, y: y, side: side, high: high, on: on });
      }
      return rand(5.5, 9.5);
    }

    function draw(now) {
      var dt = Math.max(0, Math.min(.05, (now - before) / 1000)), i, p, t;  // the first step can be a little behind
      before = now;
      if (!held && (wait -= dt) <= 0) wait = blow();
      taps = taps.filter(function (b) {
        if ((b.in -= dt) > 0) return true;
        strike(b.x, b.y, b.side, .4, b.high, b.on);
        return false;
      });
      g.globalCompositeOperation = "source-over";
      g.clearRect(0, 0, w, h);
      g.globalCompositeOperation = "lighter";

      flashes = flashes.filter(function (f) { return (f.age += dt) < 1; });
      flashes.forEach(function (f) {
        var a = f.force * Math.exp(-f.age * 7), s = 190 + 260 * f.force * (1 - Math.exp(-f.age * 16));
        g.globalAlpha = a;
        g.drawImage(FLASH, f.x - s / 2, f.y - s / 2, s, s);
        g.globalAlpha = .5 * f.force * Math.exp(-f.age * 4);  // and the whole fire flares up
        g.drawImage(FLASH, -w * .2, h - 150, w * 1.4, 420);
      });

      waves = waves.filter(function (r) { return (r.age += dt) < .8; });
      waves.forEach(function (r) {  // the heat runs along the line
        [-1, 1].forEach(function (s) {
          g.globalAlpha = r.force * (1 - r.age / .8);
          g.drawImage(FLASH, r.x + s * r.age * 700 - 90, h - 7, 180, 12);
        });
      });

      for (i = 0; i < embers.length; i++) {
        p = embers[i];
        p.age += dt;
        p.vx += (Math.sin(p.age * p.sway + p.at) * 9 - p.vx) * dt * 1.5;
        p.push -= p.push * dt * 2;
        p.x += p.vx * dt;
        p.y += (p.vy + p.push) * dt;
        t = p.age / p.life;
        if (t >= 1 || p.y < -10) { embers[i] = ember(false); continue; }
        g.globalAlpha = Math.min(1, t * 9 + .2) * Math.pow(1 - t, .8) * room(p.x, p.y) *
                        (.72 + .28 * Math.sin(p.age * p.beat + p.at));
        g.drawImage(EMBER, p.x - p.size * 5, p.y - p.size * 5, p.size * 10, p.size * 10);
      }

      g.lineCap = "round";
      sparks = sparks.filter(function (s) { return (s.age += dt) < s.life; });
      sparks.forEach(function (s) {
        s.vx -= s.vx * 1.5 * dt;
        s.vy += (900 - s.vy * 1.5) * dt;
        s.x += s.vx * dt;
        s.y += s.vy * dt;
        if (s.y > h - 3 && s.vy > 0) { s.y = h - 3; s.vy *= -.35; s.vx *= .6; }
        t = s.age / s.life;
        g.globalAlpha = (1 - t * t) * room(s.x, s.y);
        g.strokeStyle = t < .22 ? "#fff3d8" : t < .6 ? "#ffc163" : "#ff7f2a";
        g.lineWidth = s.size * (1 - .5 * t);
        g.beginPath();
        g.moveTo(s.x, s.y);
        g.lineTo(s.x - s.vx * .03, s.y - s.vy * .03);
        g.stroke();
      });
      frame = window.requestAnimationFrame(draw);
    }

    // it only runs while it can be seen
    function play() {
      var go = seen && !document.hidden && !calm.matches;
      forge.classList.toggle("alive", !calm.matches);
      if (go && !frame) { before = performance.now(); frame = window.requestAnimationFrame(draw); }
      if (!go && frame) { window.cancelAnimationFrame(frame); frame = 0; }
    }

    forge.insertBefore(canvas, forge.firstChild);
    anvils.forEach(function (a) { a.classList.add("anvil"); });
    new ResizeObserver(measure).observe(forge);
    measure();
    if (document.fonts && document.fonts.ready) document.fonts.ready.then(measure);
    new IntersectionObserver(function (list) { seen = list[list.length - 1].isIntersecting; play(); }).observe(forge);
    document.addEventListener("visibilitychange", play);
    calm.addEventListener("change", play);
    if (input) {  // no blows while the line of the comparison is being dragged
      input.addEventListener("pointerdown", function () { held = true; });
      window.addEventListener("pointerup", function () { held = false; wait = Math.max(wait, 1.5); });
      window.addEventListener("pointercancel", function () { held = false; });
    }
  }

  Array.prototype.forEach.call(document.querySelectorAll(".forge"), Fire);
})();
