/* Patchsmith - injector for web games (generated automatically, do not edit).
 * Replaces the displayed texts that match an entry of the dictionary, whole or with values in it ("Coins: {0}"):
 * text nodes, title/placeholder/aria-label/alt attributes, buttons, the page title and text
 * drawn on canvas. The game's code is not changed.
 * To go back to the original: python -I smith.py restore <profile>
 */
(function () {
  "use strict";
  var DICTIONARY = /*__DICTIONARY__*/{};
  var map = new Map();
  Object.keys(DICTIONARY).forEach(function (k) { map.set(k, DICTIONARY[k]); });
  if (!map.size) return;
  var RPGMAKER = /*__RPGMAKER__*/false;
  // (no \p{L} here: the older RPG Maker games run on a browser that does not know it)
  var LETTER = new RegExp("[A-Za-z\\u00C0-\\u02AF\\u0370-\\u1FFF\\u2C00-\\u2DFF\\u3005-\\u3007\\u3041-\\uD7FF" +
                          "\\uF900-\\uFDFF\\uFE70-\\uFEFC\\uFF21-\\uFF3A\\uFF41-\\uFF5A\\uFF66-\\uFFDC]");
  // the texts with values, the most precise first: [parts around the values, translation, weakness] (see web_texts.py)
  var RULES = /*__RULES__*/[];
  var PIECES = /*__PIECES__*/{}; // their parts, for the pages that keep a value in a tag of its own
  var ONLY_WHOLE = /*__ONLY_WHOLE__*/{}; // also words of the translations in the game's files: not with signs around
  function entry(s) { return ONLY_WHOLE.hasOwnProperty(s) ? undefined : map.get(s); }
  // "Gold: 150", "Level 5", "Wood x3", "12 turns left": the code of a game writes the number next to the text
  var NUMBER_AFTER = /^(\D*[^\d\s])(\s*\d[\d\s.,:\/%+-]*)$/, NUMBER_BEFORE = /^(\d[\d\s.,:\/%+-]*\s)(\D+)$/;
  var SIGN = /^(.*[^\s:+-])(\s*[:+-]|\s+x)$/;
  function withNumber(s) {
    var m = NUMBER_AFTER.exec(s);
    if (m) {
      if (entry(m[1]) !== undefined) return entry(m[1]) + m[2];
      var sign = SIGN.exec(m[1]);
      return sign && entry(sign[1]) !== undefined ? entry(sign[1]) + sign[2] + m[2] : undefined;
    }
    m = NUMBER_BEFORE.exec(s);
    return m && entry(m[2]) !== undefined ? m[1] + entry(m[2]) : undefined;
  }

  // "You have 12 gold coins": the values between the parts of a rule, or null if the text is another
  function valuesOf(s, parts) {
    var last = parts.length - 1, from = parts[0].length, end = s.length - parts[last].length, values = [];
    if (end < from || s.slice(0, from) !== parts[0] || s.slice(end) !== parts[last]) return null;
    for (var i = 1; i < last; i++) {
      var at = s.indexOf(parts[i], from);
      if (at < 0 || at + parts[i].length > end) return null;
      values.push(s.slice(from, at));
      from = at + parts[i].length;
    }
    values.push(s.slice(from, end));
    return values;
  }
  // a value, translated if it is a text of the game. undefined: the text only looks like the one of the rule
  function valueOf(v, weakness, depth) {
    var core = v.trim();
    if (onlyNumbers(core)) return v;
    var t = lookup(core, depth + 1);
    if (t !== undefined) return v.replace(core, function () { return t; });
    return (weakness === 0 ? core.length <= 60 : weakness === 1 && isName(core)) ? v : undefined;
  }
  function onlyNumbers(s) { // 12, 3/10, 1.5K, 2h 5m
    return !LETTER.test(s.replace(/\d[\d.,:]*\s?[A-Za-z]{1,2}(?![A-Za-z])/g, ""));
  }
  function isName(s) {
    var first = s.charAt(0);
    return (first !== first.toLowerCase() || first >= "\u2E80") && s.length <= 30 && s.split(" ").length <= 3;
  }
  var rulesByEnds = new Map(); // first and last letter of a text -> the rules it may follow
  function rulesFor(s) {
    var ends = s.charAt(0) + s.charAt(s.length - 1), rules = rulesByEnds.get(ends);
    if (!rules) {
      rules = RULES.filter(function (rule) {
        var first = rule[0][0], last = rule[0][rule[0].length - 1];
        return (!first || first.charAt(0) === ends.charAt(0)) && (!last || last.slice(-1) === ends.slice(-1));
      });
      rulesByEnds.set(ends, rules);
    }
    return rules;
  }
  function withValues(s, depth) {
    var rules = rulesFor(s);
    for (var i = 0; i < rules.length; i++) {
      var values = valuesOf(s, rules[i][0]);
      if (!values) continue;
      for (var j = 0; j < values.length && values[j] !== undefined; j++) {
        values[j] = valueOf(values[j], rules[i][2], depth);
      }
      if (values.indexOf(undefined) < 0) {
        return rules[i][1].replace(/\{(\d+)\}/g, function (all, n) { return values[n]; });
      }
    }
    return undefined;
  }
  // "\u26A1 Hard ground", "Fire Sword!": the game adds the signs around a text
  function withSigns(s, depth) {
    var a = 0, b = s.length;
    while (a < b && !LETTER.test(s.charAt(a)) && !/\d/.test(s.charAt(a))) a++;
    while (b > a && !LETTER.test(s.charAt(b - 1)) && !/\d/.test(s.charAt(b - 1))) b--;
    var t = b - a < s.length && b > a ? lookup(s.slice(a, b), depth) : undefined;
    return t === undefined ? undefined : s.slice(0, a) + t + s.slice(b);
  }
  // "Fire Sword: Golden", "Main Hall, 6/6", "You win! Press a key.": more texts on a line, if they are all known
  var END = /^(?:[.!?\u2026]\s|[\u3002\uFF01\uFF1F])/;
  var CUT = /[.!?\u2026]\s+|[\u3002\uFF01\uFF1F]|\s*[:,;|()\[\]\/\u00B7\u2013\u2014\u2022\u3001\uFF0C\uFF1A]\s*|\s-\s/g;
  function joined(s, depth, failed) {
    var cuts = [], m;
    CUT.lastIndex = 0;
    while (cuts.length < 16 && (m = CUT.exec(s))) { // (the sign is between the texts, or the second begins with it)
      var at = m.index + m[0].search(/\S/);
      if (at) cuts.push([m.index, at]);
      cuts.push([m.index + (END.test(m[0]) ? 1 : 0), m.index + m[0].length]);
    }
    for (var i = cuts.length - 1; i >= 0; i--) {
      var left = s.slice(0, cuts[i][0]), sign = s.slice(cuts[i][0], cuts[i][1]), right = s.slice(cuts[i][1]);
      var a = onlyNumbers(left) ? left : lookup(left, depth + 1);
      if (a === undefined && /^[:\uFF1A]/.test(sign) && isName(left)) a = left; // "Ann: Hello!"
      if (a === undefined) continue;
      var b = onlyNumbers(right) ? right : lookup(right, depth + 1);
      if (b === undefined && !failed.has(right)) b = joined(right, depth, failed);
      if (b !== undefined && (a !== left || b !== right)) return a + sign + b;
    }
    failed.add(s);
    return undefined;
  }
  function lookup(core, depth) { // depth: 1 for a value or a piece of a text, 2 for a piece of it
    var t = entry(core);
    if (t === undefined) t = withNumber(core);
    if (t === undefined && depth < 2) t = withValues(core, depth);
    if (t === undefined && depth < 2) t = withSigns(core, depth);
    if (t === undefined && !depth) t = joined(core, depth, new Set());
    return t;
  }
  var known = new Map(); // a game on canvas draws the same texts at every frame
  function remembered(core) {
    if (known.has(core)) return known.get(core);
    if (known.size >= 3000) known.clear();
    var t = map.get(core);
    try { if (t === undefined) t = lookup(core, 0); } catch (e) { /* (never stop the game for a text) */ }
    known.set(core, t);
    // the game shows again what it reads in the page ("Bonus 5" -> "Bonus +5"): a translation is not a text of the game
    var ours = t === undefined ? "" : t.replace(/\s+/g, " ").trim();
    if (ours && !map.has(ours) && !known.has(ours)) known.set(ours, undefined);
    return t;
  }

  var ATTRIBUTES = ["title", "placeholder", "aria-label", "alt"];
  var IGNORE = { SCRIPT: 1, STYLE: 1, TEXTAREA: 1, NOSCRIPT: 1, CODE: 1, PRE: 1 };
  var writtenText = new WeakMap(); // text node -> {ours: value written by us, game: the text of the game}
  var writtenAttr = new WeakMap(); // element -> {attribute: value written by us}

  function translate(s, beside) { // beside: there is something else next to the text, perhaps a value in its tag
    // no minimum length: in Japanese/Chinese/Korean a menu can be 1-2 characters
    if (typeof s !== "string" || !s || s.length > 2000) return null;
    if (RPGMAKER && s.length < 2) return null; // (it draws the sentences one letter at a time)
    var t = map.get(s);
    if (t === undefined) {
      var core = s.replace(/\s+/g, " ").trim();
      if (!core) return null;
      t = remembered(core);
      if (t === undefined && beside && PIECES.hasOwnProperty(core)) t = PIECES[core];
      if (t === undefined) return null;
    }
    var start = s.length - s.replace(/^\s+/, "").length;
    var end = s.replace(/\s+$/, "").length;
    return s.slice(0, start) + t + s.slice(end);
  }

  // Key names (<kbd>, class="key"...): they stay untranslated, as on the keyboard.
  var KEY_CLASSES = ["key", "kbd", "keycap", "hotkey", "keybind", "shortcut-key"];
  function keyContext(el) {
    for (var i = 0; el && el.nodeType === 1 && i < 3; i++, el = el.parentNode) {
      if (el.nodeName === "KBD") return true;
      for (var j = 0; el.classList && j < KEY_CLASSES.length; j++) {
        if (el.classList.contains(KEY_CLASSES[j])) return true;
      }
    }
    return false;
  }

  function textNode(n) {
    var p = n.parentNode;
    if (!p || IGNORE[p.nodeName]) return;
    var current = n.nodeValue, game = current, last = writtenText.get(n);
    var beside = !!(n.previousSibling || n.nextSibling);
    if (last && last.ours === current) return;
    // el.textContent += "x": the game writes a text one letter at a time, after what it reads, which is the translation
    // (or one word at a time: with more, it is another text that happens to begin like the translation)
    if (last && last.ours && current.slice(0, last.ours.length) === last.ours &&
        /^\s*\S*\s*$/.test(current.slice(last.ours.length))) {
      game = last.game + current.slice(last.ours.length);
    }
    var t = translate(game, beside);
    if (t === null && game !== current) {
      t = translate(current, beside);
      if (t === null) t = game; else game = current;
    }
    if (t === null || p.isContentEditable || keyContext(p)) return;
    // <option> without value: its value is the text, which the game may read as data
    if (p.nodeName === "OPTION" && !p.hasAttribute("value")) p.setAttribute("value", p.value);
    writtenText.set(n, { ours: t, game: game });
    if (t !== current) n.nodeValue = t;
  }

  function attribute(el, name, v) {
    var written = writtenAttr.get(el);
    if (written && written[name] === v) return;
    var t = translate(v);
    if (t === null || t === v) return;
    if (!written) { written = {}; writtenAttr.set(el, written); }
    written[name] = t;
    el.setAttribute(name, t);
  }

  function element(el) {
    if (!el.getAttribute) return;
    for (var i = 0; i < ATTRIBUTES.length; i++) {
      var v = el.getAttribute(ATTRIBUTES[i]);
      if (v) attribute(el, ATTRIBUTES[i], v);
    }
    // <input> buttons: only if the value is not sent as data (no name attribute)
    if (el.nodeName === "INPUT" && (el.type === "button" || el.type === "submit") && !el.name && el.value) {
      var tv = translate(el.value);
      if (tv !== null && tv !== el.value) el.value = tv;
    }
  }

  function visit(root) {
    if (!root) return;
    if (root.nodeType === 3) { textNode(root); return; }
    if (root.nodeType !== 1 && root.nodeType !== 9 && root.nodeType !== 11) return;
    if (root.nodeType === 1) {
      if (IGNORE[root.nodeName]) return;
      element(root);
    }
    var w = document.createTreeWalker(root, NodeFilter.SHOW_ELEMENT | NodeFilter.SHOW_TEXT);
    var n;
    while ((n = w.nextNode())) {
      if (n.nodeType === 3) textNode(n); else element(n);
    }
  }

  var observer = new MutationObserver(function (mutations) {
    var added = new Set();
    for (var i = 0; i < mutations.length; i++) {
      var m = mutations[i];
      if (m.type === "characterData") textNode(m.target);
      else if (m.type === "attributes") element(m.target);
      else for (var j = 0; j < m.addedNodes.length; j++) {
        var node = m.addedNodes[j], gone = writtenText.get(m.removedNodes[j]); // (textContent = ... makes a new node)
        if (gone && node.nodeType === 3 && !writtenText.has(node)) writtenText.set(node, gone);
        added.add(node);
      }
    }
    // visit only the added nodes whose ancestor was not already added in the same round
    added.forEach(function (n) {
      for (var a = n.parentNode; a; a = a.parentNode) if (added.has(a)) return;
      if (n.isConnected !== false) visit(n);
    });
  });
  observer.observe(document.documentElement || document, {
    subtree: true, childList: true, characterData: true,
    attributes: true, attributeFilter: ATTRIBUTES.concat(["value"])
  });

  // Construct runs the game, and draws its texts, in a worker: another program, which this script cannot reach. When
  // the browser does not have OffscreenCanvas it runs in the page instead, a way of working that its games all have.
  if (/*__CONSTRUCT__*/false) {
    try { window.OffscreenCanvas = undefined; } catch (e) { /* it stays in the original language */ }
  }

  // RPG Maker MV and MZ: the sentences pass from here whole, before being drawn one letter at a time
  if (RPGMAKER) {
    var CODES = /\\(?:[A-Za-z]+(?:\[[^\]]*\])?|[^A-Za-z])/g; // \C[2], \I[5], \!
    var inMessage = function (win, text) { // a message goes on a new line where the window ends
      if (!window.Window_Message || !(win instanceof window.Window_Message) || !win.contents) return text;
      var face = window.$gameMessage && window.$gameMessage.faceName && window.$gameMessage.faceName() ? 168 : 0;
      var room = win.contents.width - face, line = "", lines = [];
      text.split(" ").forEach(function (word) {
        var longer = line ? line + " " + word : word;
        if (!line || win.textWidth(longer.replace(CODES, "")) <= room) { line = longer; return; }
        lines.push(line);
        line = word;
      });
      return lines.concat(line).join("\n");
    };
    var waiting = setInterval(function () {
      var W = window.Window_Base && window.Window_Base.prototype;
      if (!W || !W.convertEscapeCharacters || !window.SceneManager || !window.SceneManager._scene) return;
      clearInterval(waiting); // (the plugins are all there)
      var convert = W.convertEscapeCharacters;
      W.convertEscapeCharacters = function (text) {
        if (typeof text !== "string") return convert.apply(this, arguments);
        var self = this, args = Array.prototype.slice.call(arguments);
        try {
          var whole = translate(text);
          args[0] = whole !== null ? inMessage(self, whole) : text.split("\n").map(function (line) {
            var t = translate(line);
            return t === null ? line : inMessage(self, t);
          }).join("\n");
        } catch (e) { args[0] = text; } // (a window changed by a plugin: the text stays in the original)
        return convert.apply(this, args);
      };
    }, 10);
  }

  // Text drawn on canvas (HTML5 games: Phaser, RPG Maker MV/MZ, ...)
  var C = window.CanvasRenderingContext2D && window.CanvasRenderingContext2D.prototype;
  if (C) {
    ["fillText", "strokeText", "measureText"].forEach(function (name) {
      var original = C[name];
      if (typeof original !== "function") return;
      C[name] = function (text) {
        var t = typeof text === "string" ? translate(text) : null;
        if (t === null) return original.apply(this, arguments);
        var args = Array.prototype.slice.call(arguments);
        args[0] = t;
        return original.apply(this, args);
      };
    });
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", function () { visit(document.documentElement); });
  } else {
    visit(document.documentElement);
  }
})();
