"""Games made with TyranoScript (see patchsmith/adapter_tyrano.py): fake games written here, in Japanese and in English,
with loose files, in app.asar and in package.nw. A small reader of the scenario files, written for this test, counts the
pieces of each file as the engine does: the saved games hold a number of piece, so they must stay the same.

Usage: python -I test/test_tyrano.py <test_folder_that_does_not_exist>
"""
import json
import os
import re
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from patchsmith import adapter_tyrano, auto as automatic, detection, project  # noqa: E402
from test_web_archive import (ELECTRON, NWJS, asar, asar_files, fingerprints, program, read, restored,  # noqa: E402
                              translate, write, zipped)
import test_rpgmaker  # noqa: E402
import test_web_archive as packed  # noqa: E402

check, OUTCOMES = packed.check, packed.OUTCOMES


# --- a scenario file as the engine reads it --------------------------------------------------------------------------

def values(tag, old):
    """{parameter: value} of a tag; the old versions delete the spaces inside the values."""
    found = {}
    for m in re.finditer(r'''([^\s=]+)\s*=\s*("[^"]*"|'[^']*'|[^ ]*)''', tag):
        value = m.group(2)
        value = value[1:-1] if value[:1] in "\"'" else value
        found[m.group(1)] = (value.replace(" ", "") if old else value).strip()
    return found


def pieces(text, old=False):
    """[(line, kind, content)]: ("tag", (name, parameters)), ("text", ...), ("name", ...), ("label", ...)."""
    found, comment, script = [], False, False
    for n, line in enumerate(text.split("\n")):
        line = line.strip()
        script = script and "endscript" not in line
        if line in ("/*", "*/") and comment == (line == "*/"):
            comment = not comment
        elif comment or not line or line[0] == ";":
            continue
        elif line[0] == "#":
            found.append((n, "name", line[1:].strip().split(":")[0]))
        elif line[0] == "*":
            found.append((n, "label", line))
        elif line[0] == "@":
            found.append((n, "tag", (line[1:].split(" ")[0], values(line[1:], old))))
        else:
            line, at, word = line[1:] if line[0] == "_" else line, 0, ""
            while at < len(line):
                if line[at] != "[" or script:
                    word, at = word + line[at], at + 1
                    continue
                if word:
                    found.append((n, "text", word))
                    word = ""
                end, depth, quote = at, 0, ""
                while True:
                    c = line[end]
                    quote = ("" if c == quote else quote) if quote else c if c in "\"'" and not old else ""
                    depth += (c == "[") - (c == "]") if not quote else 0
                    end += 1
                    if not depth:
                        break
                tag = line[at + 1:end - 1]
                script = tag == "iscript"
                found.append((n, "tag", (tag.split(" ")[0], values(tag, old))))
                at = end
            if word:
                found.append((n, "text", word))
    return found


def screen(text, old=False):
    """What the player reads: the sentences of each page, without the tags that do nothing."""
    pages, page = [], ""
    for _, kind, content in pieces(text, old):
        if kind == "text":
            page += content
        elif kind == "tag" and content[1].get("cond") != "false":
            page += {"r": "\n", "emb": "<%s>" % content[1].get("exp")}.get(content[0], "")
            if content[0] in ("p", "cm", "s", "endlink"):
                pages.append(page.replace("\u200b", ""))
                page = ""
    return pages


# --- the games -------------------------------------------------------------------------------------------------------

NEW_PARSER = b"var start_quot = ''; var keep = that.kag.config.KeepSpaceInParameterValue;"
OLD_PARSER = b"var flag_quot_c = '';"
FIRST = """; the first scene
*start|始まり
[title name="灯台の守り人"]
[cm][clearfix]
[chara_new name="akane" storage="chara/akane/normal.png" jname="あかね"]
[chara_new name="ken" storage="chara/ken/normal.png" jname='健']
/*
これはコメントです。
*/
@bg storage="room.jpg" time=1000
#akane:happy
おはよう、[emb exp="f.name"]さん。[l]今日はいい天気ですね。[l][r]
[ruby text="がっ"]学[ruby text="こう"]校へ行きましょう。[p]
#あかね
広い海の向こうに小さな灯台が見えていて[r]
その光は夜通し消えない。[p]
#少女
\u3000「[font color=red]危険[resetfont]です」[p]
#
名前：健[r]
年齢：17[p]
[iscript]
f.place = "港の近くの古い宿屋";
f.list = ["少女の手紙", 'x'];
[endscript]
[if exp="f.seen=='謎の声'"]
#謎の声
また会ったね。[p]
[endif]
*choice
[glink text="外に出る" target="*out" x=300 y=200 color="blue"]
[glink text="&f.place" target="*out" x=300 y=300]
[button graphic="title/start.png" target="*out" hint="はじめから"]
[link target=*out]はい[endlink][r]
[s]
*out
[ptext layer=1 name="place" text="古い港" x=10 y=10][memory text="幼い日の記憶" kind="夢"]
[dialog type="confirm" text="本当に終了しますか？" label_ok="はい" label_cancel="いいえ"]
[jump storage="scene2.ks" target="*start"]
"""
MACROS = """[macro name="memory"]
[ptext layer=2 text=%text x=0 y=0]
[bg storage=%kind]
[endmacro]
[return]
"""
SCENE2 = """*start
[deffont effect="rotateIn" size=28]
汽笛が鳴った。[l]
誰かが呼んでいる。[p]
"""
ENGLISH = """*start
#Marlo
_ Good evening, [emb exp="f.name"]. The harbor is closed tonight.[l] Come back tomorrow.[p]
#Marlo
Take this [font color=red]old lamp[resetfont] and follow the stairs.[p]
[glink text="Follow the stairs" target="*start"]
"""


def game(scenarios, parser=NEW_PARSER, config=b";System.title = Harbor;\r\n;KeepSpaceInParameterValue = 2;\r\n"):
    lang = ('window.tyrano_lang = {\n    word: {\n        go_title: "タイトルに戻ります'
            '。よろしいですか？",\n        tag: "タグ",\n    },\n};\n')
    return {"package.json": b'{"name": "harbor", "main": "index.html"}',
            "main.js": b"const {app} = require('electron')",
            "index.html": b'<!DOCTYPE html><html><head><title>Loading</title><script src="./tyrano/tyrano.js"></script>'
                          b'</head><body></body></html>', "tyrano/tyrano.js": b"(function () {})()",
            "tyrano/lang.js": lang.encode(), "tyrano/plugins/kag/kag.parser.js": parser,
            "data/system/Config.tjs": config, "data/image/title/start.png": bytes(5000),
            **{"data/scenario/" + n: t.replace("\n", "\r\n").encode() for n, t in scenarios.items()}}


JAPANESE = game({"first.ks": FIRST, "system/macro.ks": MACROS, "scene2.ks": SCENE2})
# the translations, in the memory of the game before it is translated
SAID = {"おはよう、{1}さん。": "Good morning, {1}!",
        "今日はいい天気ですね。": "Nice weather today.",
        "学校へ行きましょう。": "Let's go to school.",
        "広い海の向こうに小さな灯台が見えていて"
        "その光は夜通し消えない。":
            "Across the wide sea stands a small lighthouse, whose light never goes out.",
        "「{1}危険{2}です」": "\"It's {1}dangerous{2}!\"",
        "あかね": "Akane Mori", "健": "Ken", "少女": "Girl",
        "名前：健": "Name: Ken", "年齢：17": "* Age: 17",
        "外に出る": "Go [out] \"now\"", "はじめから": "From the start",
        "はい": "Yes", "いいえ": "No", "古い港": "Old harbor",
        "幼い日の記憶": "Memory of a child",
        "本当に終了しますか？": "Do you really want to quit?",
        "また会ったね。": "We meet again.", "汽笛が鳴った。":
            "The whistle blew.", "誰かが呼んでいる。": "Someone is calling."}


def same_pieces(before, after, old=False):
    a, b = pieces(before.decode(), old), pieces(after.decode(), old)
    return len(a) == len(b) and [x[0] for x in a] == [x[0] for x in b] and \
        [x for x in a if x[1] == "label"] == [x for x in b if x[1] == "label"] and \
        before.count(b"\r\n") == after.count(b"\r\n") == after.count(b"\n")


def written(files, translations, dest="en", settings=None):
    """The scenario files of a game after writing the translations, without the rest of the procedure."""
    folder = os.path.join(written.base, "written%d" % written.count)
    written.count += 1
    write(folder, files)
    a = adapter_tyrano.Analysis(folder)
    output, reasons = {}, {}
    for rel, _ in a.files:
        f = adapter_tyrano.TyranoFile(os.path.join(folder, *rel.split("/")), a.settings)
        data, rejected = f.serialize({p: translations[t] for p, t in f.texts() if t in translations}, dest)
        texts = dict(f.texts())
        reasons.update({texts[p]: r for p, r in rejected.items()})
        output[rel] = data
    return a, output, reasons


# --- the tests -------------------------------------------------------------------------------------------------------

def test_files():
    a, new, reasons = written(JAPANESE, SAID)
    first = new["data/scenario/first.ks"]
    text = first.decode()
    pages = screen(text)
    check("every text of the scenes written (%s)" % reasons, not reasons and set(new) == {
        "data/scenario/first.ks", "data/scenario/scene2.ks", "tyrano/lang.js"})
    check("same lines, same pieces, same labels: the saved games stay valid", all(
        same_pieces(JAPANESE[n], new[n]) for n in new if n.endswith(".ks")))
    check("sentences with the player's name, a click in the middle and a space after it (%r)" % pages[1],
          pages[1] == "Good morning, <f.name>! Nice weather today.\nLet's go to school.")
    check("a sentence cut in two by the author's line break becomes one (%r)" % pages[2], pages[2] ==
          "Across the wide sea stands a small lighthouse, whose light never goes out.")
    check("tags of the colors in their place", '\u3000"It\'s [font color=red]dangerous[resetfont]!"[p]' in text)
    check("entries of a list stay on their lines, also one that begins like a label",
          "Name: Ken[r]\r\n_* Age: 17[p]" in text)
    check("names: the shown one is translated in chara_new and after '#', the internal one is not",
          'name="akane" storage="chara/akane/normal.png" jname="Akane Mori"' in text and "\r\n#akane:happy\r\n" in text
          and "\r\n#Akane Mori\r\n" in text and "jname='Ken'" in text and "\r\n#Girl\r\n" in text)
    check("...and one that the scripts compare stays everywhere", a.settings["kept"] == ["謎の声"]
          and "\r\n#謎の声\r\n" in text)
    check("buttons, choices, labels on the screen, dialogs",
          '[glink text="Go (out) \u201cnow\u201d" target="*out" x=300 y=200 color="blue"]' in text
          and 'hint="From the start"' in text and "[link target=*out]Yes[endlink][r]" in text
          and 'text="Old harbor"' in text and
          'text="Do you really want to quit?" label_ok="Yes" label_cancel="No"' in text)
    check("macros of the game: the parameter shown is translated, the one with a file is not",
          '[memory text="Memory of a child" kind="夢"]' in text)
    kept = ["; the first scene", "*start|始まり", "[title name=\"灯台の守り人\"]",
            "これはコメントです。", 'f.place = "港の近くの',
            '[glink text="&f.place" target="*out" x=300 y=300]', "[if exp=\"f.seen=='謎の声'\"]"]
    check("comments, labels, scripts, conditions, variables and the title stay as they are",
          all(k in text for k in kept))
    second = new["data/scenario/scene2.ks"].decode()
    check("sentences on two lines, without a line break: a space between them (%r)" % screen(second)[0],
          screen(second) == ["The whistle blew. Someone is calling."])
    check("effect that would cut the words in two: replaced", '[deffont effect="fadeIn" size=28]' in second)
    for dest in ("zh-CN",):
        _, other, _ = written(JAPANESE, {t: "你好" for t in SAID if "{" not in t}, dest)
        check("...not in a language without spaces", 'effect="rotateIn"' in other["data/scenario/scene2.ks"].decode()
              and "你好[l]\r\n你好[p]" in other["data/scenario/scene2.ks"].decode())
    same = written(JAPANESE, {})[1]
    check("without translations the files are identical", all(same[n] == JAPANESE[n] for n in same))

    # first versions of the engine: they delete the spaces in the values
    files = game({"first.ks": FIRST, "system/macro.ks": MACROS}, OLD_PARSER, b"")
    _, new, reasons = written(files, SAID)
    first = new["data/scenario/first.ks"]
    shown = [v for _, k, v in pieces(first.decode(), True) if k == "tag"]
    names = {v for _, k, v in pieces(first.decode(), True) if k == "name"}
    check("old versions, which delete the spaces in the values: the words stay apart", not reasons and
          same_pieces(files["data/scenario/first.ks"], first, True)
          and any(p.get("text", "").split() == ["Do", "you", "really", "want", "to", "quit?"] for _, p in shown)
          and any(p.get("jname") in names for t, p in shown if t == "chara_new"))

    # the player's name at the beginning of the sentence, and in another place in the translation
    lines = "*a\n[emb exp=f.name]さん、こんにちは。[p]\n彼は[emb exp=\"f['x']\"]だ" \
            "。[l]\n[emb exp=f.a]と[emb exp=f.b]。[p]\n"
    files = game({"first.ks": lines})
    _, new, reasons = written(files, {"{1}さん、こんにちは。": "Hello, {1}! It's you.",
                                      "彼は{1}だ。": "{1} is he.", "{1}と{2}。": "{2}, {1}"})
    text = new["data/scenario/first.ks"].decode()
    check("no piece left for a word: it goes into the tag of the variable (%s)" % text.split("\r\n")[1],
          not reasons and same_pieces(files["data/scenario/first.ks"], new["data/scenario/first.ks"])
          and "[emb exp=\"'Hello, '+(f.name)\"]! It's you.[p]" in text and "[emb exp=f.b], [emb exp=f.a]" in text)

    # a macro of the game with a text of its own, in the middle of a sentence; the values that are not texts
    lines = "[macro name=red][font color=red][emb exp=mp.text][resetfont][endmacro]\n" \
            "これは[red text=\"大事\"]です。[p]\n" \
            "[loading_log preload=notext save=none]\n[loading_log preload=default save=\"保存中\"]\n"
    files = game({"first.ks": lines})
    a, new, reasons = written(files, {
        "これは{1}です。": "This is {1}, you know.", "大事": "important",
        "保存中": "Saving", "notext": "no text", "none": "nothing", "default": "usual"})
    text = new["data/scenario/first.ks"].decode()
    check("a macro inside a sentence: its text is translated too (%s)" % text.split("\r\n")[1], not reasons
          and "This is [red text=\"important\"], you know.[p]" in text
          and same_pieces(files["data/scenario/first.ks"], new["data/scenario/first.ks"]))
    check("...not refused with the sentence, if only the sentence cannot be written", "これは[red text=\"important\"]です" in
          written(files, {"これは{1}です。": "<b>{1}", "大事": "important"})[1]["data/scenario/first.ks"].decode())
    check("the words that tell the engine what to show (none, default, notext) stay",
          "[loading_log preload=notext save=none]" in text and "[loading_log preload=default save=\"Saving\"]" in text)

    # translations that cannot be written: they stay in the original, the others are written
    files = game({"first.ks": "*a\n海は[font size=9]青[resetfont]い。[p]\n空。[p]\n#猫\n火。[p]\n"})
    _, new, reasons = written(files, {"海は{1}青{2}い。": "{2}Blue{1} sea",
                                      "空。": "Sky <b>", "猫": "Cat", "火。": "Fire"})
    text = new["data/scenario/first.ks"].decode()
    check("tags in another order or a character of the pages: that text stays, the others are written (%s)" % sorted(
        reasons.values()), len(reasons) == 2 and "海は[font size=9]青" in text and "空。[p]" in text
          and "#Cat\r\nFire[p]" in text)

    files = game({"first.ks": ENGLISH})
    a, new, reasons = written(files, {"Good evening, {1}. The harbor is closed tonight.": "Buonasera, {1}. Il porto è "
                                      "chiuso.", "Come back tomorrow.": "Torna domani.", "Marlo": "Marlo Rossi",
                                      "Take this {1}old lamp{2} and follow the stairs.":
                                          "Prendi questa {1}vecchia lampada{2} e segui le scale.",
                                      "Follow the stairs": "Segui le scale"}, "it")
    text = new["data/scenario/first.ks"].decode()
    check("English game: the spaces of the original stay", not reasons and screen(text)[:2] == [
        " Buonasera, <f.name>. Il porto è chiuso. Torna domani.", "Prendi questa vecchia lampada e segui le scale."])

    # damaged or unusual lines never stop the reading
    odd = "[\n]\n[ptext text=\"空\n\\[空\\]\n#\n#:\n*\n@\n_\n[emb]空[emb exp=]\n[link][[]]空\n[ptext text=]\n" \
          "[macro]\n[endmacro]\n[chara_new]\n[iscript]\n*\n#a\n[x]\n[endscript]空\n[html]\n空\n[endhtml]\n/*\n空"
    files = game({"first.ks": odd + "\n*/\n空が青い。[p]\n"})
    _, new, reasons = written(files, {"空が青い。": "The sky is blue.", "空": "Sky"})
    after = new["data/scenario/first.ks"].decode()
    check("damaged and unusual lines: read, and left as they are", "The sky is blue.[p]" in after
          and after.count("\n") == odd.count("\n") + 3 and "[html]\r\n空\r\n" in after and "/*\r\n空\r\n*/" in after
          and "[ptext text=\"空\r\n\\[空\\]\r\n" in after)


def test_speakers():
    """Who says each sentence, for the translations that change with it (speakers.py)."""
    for scenarios, expected in ((JAPANESE, {"あかね", "健", "少女", "謎の声"}), (game({"first.ks": ENGLISH}), {"Marlo"})):
        folder = os.path.join(written.base, "speakers%d" % len(expected))
        write(folder, scenarios)
        a, said = adapter_tyrano.Analysis(folder), []
        for rel, _ in a.files:
            said += adapter_tyrano.TyranoFile(os.path.join(folder, *rel.split("/")), a.settings).said()
        names = {name for _, name in said}
        check("who speaks, with the name that is shown (%a)" % said, said and names <= expected and (
            "おはよう、{1}さん。", "あかね") in said + [("おはよう、{1}さん。", "あかね")] * (len(expected) == 1))


    scene = """[macro name="tom_says"]
#Tom
[endmacro]
[macro name="talk"]
[chara_ptext name=%who]
[endmacro]
[macro name="either"]
[if exp="mp.who == 'a'"]
#Tom
[else]
#Bob
[endif]
[endmacro]
#Eileen
I am tired.[p]
[chara_ptext name="Bob"]
I am Bob.[p]
[tom_says]
I am Tom.[p]
[talk who="Ann"]
I am Ann.[p]
[talk]
Nobody says this.[p]
@chara_ptext name=Eileen
I am here again.[p]
[either who="a"]
Said by one of two.[p]
#Bob
[if exp="f.late"]
#Tom
I am late.[p]
[else]
I am early.[p]
[endif]
Again one of two.[p]
[if exp="f.late"]
#Ann
I am the first.[p]
[elsif exp="f.early"]
#Ann
[else]
#Ann
[endif]
I am always Ann.[p]
[chara_ptext name="Tom" cond="f.late"]
Perhaps Tom.[p]
[chara_ptext name=""]
The rain falls.[p]
"""
    folder = os.path.join(written.base, "speakers in tags")
    write(folder, game({"first.ks": scene}))
    a, said = adapter_tyrano.Analysis(folder), []
    for rel, _ in a.files:
        said += adapter_tyrano.TyranoFile(os.path.join(folder, *rel.split("/")), a.settings).said()
    check("who speaks, with the tag and the macros that change it (%r)" % said, dict(said) == {
        "I am tired.": "Eileen", "I am Bob.": "Bob", "I am Tom.": "Tom", "I am Ann.": "Ann",
        "I am here again.": "Eileen", "I am late.": "Tom", "I am early.": "Bob", "I am the first.": "Ann",
        "I am always Ann.": "Ann"})


def test_games(base):
    def content(folder, name, container):
        if container is None:
            return {n: read(folder, *(name + n).split("/")) for n in JAPANESE}
        data = read(folder, *container.split("/"))
        if container.endswith(".asar"):
            return asar_files(data)
        import io
        import zipfile
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            return {n: z.read(n) for n in z.namelist()}

    def beneath(prefix):
        return {prefix + n: d for n, d in JAPANESE.items()}

    for name, files, prefix, container in (
            ("nw", {**NWJS, **JAPANESE}, "", None),
            ("electron", {**ELECTRON, **beneath("resources/app/")}, "resources/app/", None),
            ("page", JAPANESE, "", None),
            ("asar", {**ELECTRON, "resources/app.asar": asar(JAPANESE)}, "", "resources/app.asar"),
            ("package", {**NWJS, "package.nw": zipped(JAPANESE)}, "", "package.nw"),
            ("exe", {**NWJS, "Game.exe": program() + zipped(JAPANESE)}, "", "Game.exe")):
        folder = os.path.join(base, name, "Harbor " + name)
        write(folder, files)
        before = fingerprints(folder)
        e, path, log = translate(folder, "en")
        profile = automatic._read_profile(path) if path else {}
        after = content(folder, prefix, container)
        changed = {n for n in JAPANESE if after[n] != JAPANESE[n]}
        check("%s: translated, only the scenes, the words of the engine and the page change (%s)" % (
            name, sorted(changed)),
              e.written and profile.get("engine") == "tyrano"
              and set(after) - {"patchsmith-traduzione.js"} == set(JAPANESE)
              and changed == {"data/scenario/first.ks", "data/scenario/scene2.ks", "tyrano/lang.js", "index.html"}
              and all(same_pieces(JAPANESE[n], after[n]) for n in changed if n.endswith(".ks")))
        check("...and the outcome says that the texts of the scripts stay in the original", e.code == "PARTIAL"
              and e.reason == automatic.LEFT_IN_CODE and not e.remaining)
        d = {}
        automatic.reapply(folder, lambda _m: None, test=True, outcome=d)
        check("...'Reapply' and a second time: the same files", d["outcome"].code == translate(folder, "en")[0].code
              == "PARTIAL" and not d["outcome"].remaining and content(folder, prefix, container) == after)
        lines = []
        check("...listed by 'Show remaining' without errors", project.Project(
            path, lines.append, test=True).show_status() is None and any("translated (backup" in x for x in lines))
        check("...restored, byte for byte", restored(folder, before))

    # an update adds a sentence: only that one is translated
    folder = os.path.join(base, "nw", "Harbor nw")
    _, path, _ = translate(folder, "en")
    memory = project.memory_path(automatic._read_profile(path), True)
    before = len(json.loads(read(memory)))
    write(folder, {"data/scenario/scene2.ks": JAPANESE["data/scenario/scene2.ks"] +
                   "新しい朝が来た。[p]\r\n".encode()})
    e, _, _ = translate(folder, "en")
    check("update of the game: only the new sentence is translated", not e.remaining
          and len(json.loads(read(memory))) == before + 1)


def test_macros(base):
    """A macro of the game that shows its text with a script: the text stays as it is, and the player is told."""
    macro = '[macro name="say"]\n%s\n[l]\n[endmacro]\n[macro name="move"]\n[iscript]\nf.x = mp.where\n[endscript]\n' \
            '[endmacro]\n[macro name="tune"]\n[iscript]\nf.now = mp.file\n[endscript]\n[playbgm storage="&mp.file"]\n' \
            '[endmacro]\nGood morning, everybody.[p]\n[move where="left"]\n' \
            '[say text="The keeper tells you a story."]\n' \
            '[tune file="the sea at night in winter"]\n[move where="the old school at night.jpg"]\n'
    for name, shown, told in (("script", "[iscript]\n$('.message').text(mp.text)\n[endscript]", True),
                              ("tag", '[emb exp="mp.text"]', False)):
        folder = os.path.join(base, "macros " + name, "Harbor")
        write(folder, {**NWJS, **game({"first.ks": macro % shown})})
        e, _path, _log = translate(folder)
        text = read(folder, "data", "scenario", "first.ks").decode()
        check("a macro that shows its text with a %s (%s)" % (name, e.reason or e.code), e.written and not e.remaining
              and (e.code, e.reason) == (("PARTIAL", automatic.LEFT_IN_CODE) if told else ("OK", ""))
              and ('[say text="The keeper tells you a story."]' in text) == told and '[move where="left"]' in text)


def dictionary(folder):
    """What the script in the page knows, {original: translation}; None if there is no script."""
    path = os.path.join(folder, "patchsmith-traduzione.js")
    return json.loads(re.search(r"var DICTIONARY = (\{.*?\});\n", read(path).decode(), re.S).group(1)) \
        if os.path.exists(path) else None


def scene(folder, name="first.ks"):
    return read(folder, "data", "scenario", name).decode().replace("\r\n", "\n")


STORY = "*start\n#Marlo\nThe harbor is closed tonight.[p]\n%s\n#\nYou walk back to the inn.[p]\n"


def test_parameters(base):
    """Parameters of the game's macros that are called like something of PatchSmith's own, or hold a name."""
    macros = '[macro name="say"]\n#%who\n[emb exp="mp.line"][p]\n[endmacro]\n' \
             '[macro name="sign"]\n[ptext layer=1 text=%word x=0 y=0]\n[ptext layer=1 text=%speaker x=0 y=9]\n' \
             '[endmacro]\n'
    folder = os.path.join(base, "line", "Harbor")
    files = {**NWJS, **game({
        "a.ks": STORY % "", "b.ks": STORY % '[say who="Marlo" line="Nobody goes there after midnight."]\n'
        'Look at [emb exp="f.sign"] now.[p]\n[sign word="The old inn" speaker="Ask inside"]',
        "c.ks": STORY % "", "macro.ks": macros})}
    write(folder, files)
    before = fingerprints(folder)
    e, _, _ = translate(folder)
    text = scene(folder, "b.ks")
    check("a macro with a parameter called 'line', 'word' or 'speaker': its text is translated, like the other files "
          "(%s)" % e.code, e.code == "OK" and not e.remaining
          and '[say who="Marlo" line="(it) Nobody goes there after midnight."]' in text
          and '[sign word="(it) The old inn" speaker="(it) Ask inside"]' in text
          and all("\n(it) You walk back to the inn.[p]" in scene(folder, n) for n in ("a.ks", "b.ks", "c.ks"))
          and same_pieces(files["data/scenario/b.ks"], read(folder, "data", "scenario", "b.ks")))
    a = adapter_tyrano.Analysis(folder)
    said = adapter_tyrano.TyranoFile(os.path.join(folder, "data", "scenario", "b.ks"), a.settings,
                                     files["data/scenario/b.ks"]).said()
    check("...and it is not taken for a sentence of who spoke before (%r)" % said,
          "Nobody goes there after midnight." not in dict(said) and ("The harbor is closed tonight.", "Marlo") in said)
    check("...restored, byte for byte", restored(folder, before))

    # a macro that gives a name to [chara_ptext]: the internal one is not a text
    macros = '[macro name="talk"]\n[chara_ptext name=%who]\n[endmacro]\n[macro name="hail"]\n[talk who=%whom]\n' \
             '[endmacro]\n'
    lines = '[chara_new name="akane" jname="Old friend" storage="a.png"]\n[talk who="akane"]\nHello there.[p]\n' \
            '[hail whom="akane"]\nGood evening.[p]\n[talk who="Ship\'s cook"]\nThe soup is ready.[p]\n#Ship\'s cook\n' \
            'Come and eat.[p]\n'
    a, new, _ = written(game({"first.ks": lines, "macro.ks": macros}), {
        "akane": "wrong", "Old friend": "Vecchia amica", "Ship's cook": "Cuoco: 'Bo'"}, "it")
    text = new["data/scenario/first.ks"].decode()
    check("a name given to a macro: the internal one stays, the shown one is the same as after '#' (%r)" % [
        x for x in text.split("\r\n") if x[:1] == "#"], '[talk who="akane"]' in text and '[hail whom="akane"]' in text
          and 'jname="Vecchia amica"' in text and '[talk who="Cuoco  \u2019Bo\u2019"]' in text
          and "\r\n#Cuoco  \u2019Bo\u2019\r\n" in text)


def test_unforeseen(base):
    """An error nobody foresaw in one scenario file: that file stays in the original, the others are translated."""
    for name in ("_write", "_sentence"):  # while writing the file, and while reading it
        folder = os.path.join(base, "unforeseen" + name, "Harbor")
        files = {**NWJS, **game({"a.ks": STORY % "", "b.ks": STORY % "The bell is broken.[p]", "c.ks": STORY % ""})}
        write(folder, files)
        before = fingerprints(folder)
        for again in (False, True):  # (then with the file already translated: it goes back to the original)
            if again:
                translate(folder)
                check("(the file is translated when there is no error)", "(it) The bell" in scene(folder, "b.ks"))
            original = getattr(adapter_tyrano.TyranoFile, name)

            def broken(self, unit, *rest):
                text = unit["text"] if name == "_write" else "".join(self._elements[k].text for k in unit)
                return {}["tags"] if "bell" in text else original(self, unit, *rest)
            setattr(adapter_tyrano.TyranoFile, name, broken)
            try:
                e, _, log = translate(folder)
            finally:
                setattr(adapter_tyrano.TyranoFile, name, original)
            check("an unforeseen error in one file (%s): it stays in the original, the others do not (%s, %s)" % (
                name, e.code, e.reason), e.written and (e.code, e.reason) == ("PARTIAL", automatic.LEFT_IN_FILES)
                  and read(folder, "data", "scenario", "b.ks") == files["data/scenario/b.ks"] and "b.ks" in log
                  and all("\n(it) The harbor is closed" in scene(folder, n) for n in ("a.ks", "c.ks")))
        check("...restored, byte for byte", restored(folder, before))


def test_page(base):
    """The texts outside the sentences and the tags: the script in the page translates those shown whole."""
    notice = """[html]
<style>.a { color: red }</style>
<!-- to do -->
<div style="position:absolute; top:80px; left:120px; width:600px" title="A letter">
<h2>Notice to passengers</h2>
<p>The line is closed &amp; the
bar too.</p><p>%s</p>
<button onclick="f('go')">PLAY</button>
</div>
[endhtml]""" % ("The sea was calm and nobody saw the ship. " * 12).strip()
    diary = b"""/* the diary */
(function () {
  "use strict";
  var pages = ["The train left the city.", "My brother didn't come."], faces = {Marlo: "marlo.png"};
  window.openDiary = function (n) { $("<div class='diary'></div>").text(pages[n]).appendTo("#tyrano_base"); };
  window.button = function () { $("#b").html("<b class='big'>Open the diary</b>"); console.log("The diary is open"); };
  alert("\xe6\x97\xa5\xe8\xa8\x98\xe3\x81\x8c\xe3\x81\x82\xe3\x82\x8a\xe3\x81\xbe\xe3\x81\x9b\xe3\x82\x93");
})();
"""
    macros = '[macro name="note"]\n[eval exp="f.note = mp.title"]\n[playse storage="pen.ogg"]\n[endmacro]\n' \
             '[macro name="quest"]\n[note title=%what]\n[endmacro]\n'
    library = b'/*! fancy.js */\nvar a = "Please choose a fancy option first.";\n'
    short = b"var a=" + b"function(b){return b?'Please wait for the image':c(b)};" * 200
    long_list = b'var texts=[' + b'{id:1,t:"The lamp of the keeper"},' * 300 + b'{id:2,t:"A rusty key"}];\n'
    loaded = "".join('[loadjs storage="%s"]\n' % n for n in (
        "diary.js", "lib/fancy.js", "lib/jquery.fancy.js", "short.js", "list.js", "absent.js", "&f.script"))
    for name, lines, expected, left in (
            ("plain", "", None, False),
            ("html", notice, {"A letter", "Notice to passengers", "The line is closed & thebar too.", "PLAY",
                              ("The sea was calm and nobody saw the ship. " * 12).strip()}, False),
            ("html with a value", "[html]\n<p>Dear [emb exp=f.name], the line is closed.</p>\n<p>Good night</p>\n"
             "[endhtml]", {"Dear {0}, the line is closed.", "Good night"}, False),
            ("scripts", loaded, {"The train left the city.", "My brother didn't come.", "Open the diary", "Marlo",
                                 "The lamp of the keeper", "A rusty key"}, False),
            ("tags in a script", "[iscript]\n$('.a').append('<p>The line is closed for the snow.</p>');\n[endscript]",
             {"The line is closed for the snow."}, True),
            ("value kept by a macro", '[note title="Find the keeper of the lighthouse"]\n'
             '[quest what="Ask the captain"]\n[quest what="left"]\n[ptext layer=1 x=0 y=0 text="&f.note"]',
             {"Find the keeper of the lighthouse", "Ask the captain"}, False),
            # (in a message the letters appear one by one)
            ("value written in a message", '[quest what="Find the keeper of the lighthouse"]\n'
             'Now: [emb exp="f.note"][p]', {"Find the keeper of the lighthouse"}, True)):
        folder = os.path.join(base, "page", name, "Harbor")
        files = {**NWJS, **game({"first.ks": STORY % lines, "macro.ks": macros}), "data/others/diary.js": diary,
                 "data/others/unused.js": b'var a = "Nobody loads this file.";', "data/others/list.js": long_list,
                 "data/others/lib/fancy.js": library, "data/others/lib/jquery.fancy.js": library[17:],
                 "data/others/short.js": short}
        write(folder, files)
        before = fingerprints(folder)
        e, path, log = translate(folder)
        found = dictionary(folder)
        check("%s: what the script in the page translates (%s)" % (name, sorted(found or ())), e.written
              and not e.remaining and (found is None if expected is None else set(found) == expected
                                       and all(v == "[it] " + k for k, v in found.items())))
        check("...and the outcome (%s)" % e.code, (e.code, e.reason) == (
            ("PARTIAL", automatic.LEFT_IN_CODE) if left else ("OK", "")))
        # (Marlo is a name that a script looks up)
        after, same = scene(folder), (STORY % lines).split("\n")[3:-3]
        check("...the files of the game have only the sentences translated", ("\n" + "\n".join(same) + "\n").replace(
            "\nNow:", "\n(it) Now:") in after and ("#Marlo" if name == "scripts" else "#(it) Marlo") in after
              and all(read(folder, *n.split("/")) == d for n, d in files.items()
                      if n.endswith(".js") and "lang" not in n))
        check("...restored, byte for byte", restored(folder, before) and dictionary(folder) is None)

    start = time.monotonic()
    found = adapter_tyrano.html_texts("<p>The line is closed</p>" + "<!-- <p>Not yet</p>\n" * 30000)
    check("a comment that is never closed hides the rest, in no time", time.monotonic() - start < 5
          and [t for t in found if t] == ["The line is closed"])
    folder = os.path.join(base, "page", "picture", "Harbor")
    write(folder, {**NWJS, **game({"first.ks": STORY % "[note title=\"Ask the captain\"]", "macro.ks":
                                   '[macro name="note"]\n[eval exp="f.a = \'%s\'; f.note = mp.title"]\n[endmacro]\n'
                                   % ("iVBORw0KGgo" * 9000)})})
    a = adapter_tyrano.Analysis(folder)
    check("a picture written in the code of a macro: read in no time too", time.monotonic() - start < 10
          and a.on_page == ["Ask the captain"])

    # an update of the game begins to look up a name that was translated in the files: it goes back to the original
    folder = os.path.join(base, "page", "name", "Harbor")
    write(folder, {**NWJS, **game({"first.ks": STORY % '[loadjs storage="voices.js"]'}),
                   "data/others/voices.js": b"//"})
    translate(folder)
    check("a name that no script looks up is translated", "#(it) Marlo" in scene(folder))
    for code in (b'if (name == "Marlo") play();', b"var voices = {Anna: 'a.ogg', Marlo: 'm.ogg'};", b"f(['Marlo'])"):
        write(folder, {"data/others/voices.js": code})
        e, _, log = translate(folder)
        check("...one that a loaded script looks up stays, and it is translated on the screen (%s)" % code.decode(),
              e.code == "OK" and "\n#Marlo\n(it) The harbor" in scene(folder) and "Marlo" in dictionary(folder))
        write(folder, {"data/others/voices.js": b"//"})
        translate(folder)
        check("...and is translated again without it", "#(it) Marlo" in scene(folder) and dictionary(folder) is None)


def test_refused(base):
    secret = bytes(range(128, 256)) * 20
    files = {**NWJS, **{n: secret if n.endswith(".ks") else d for n, d in JAPANESE.items()}}
    folder = os.path.join(base, "encrypted", "Harbor")
    write(folder, files)
    before = fingerprints(folder)
    e, path, _ = translate(folder, "en")
    check("encrypted scenes: refused with the reason, nothing touched", e.code == "NOT_SUPPORTED" and path is None
          and "(.ks)" in e.reason and "protections" in e.reason and fingerprints(folder) == before)
    # one encrypted scene among the others, and a font of the game without the accented letters
    folder = os.path.join(base, "one-encrypted", "Harbor")
    css = b"/* @font-face { font-family: a; src: url('no.ttf') } */ @font-face { font-family: \"Sea\";" \
          b" src: url(\"../../data/others/sea.ttf?x\") format(\"truetype\"); }"
    write(folder, {**NWJS, **game({"first.ks": ENGLISH, "second.ks": ENGLISH, "third.ks": ENGLISH}),
                   "data/scenario/third.ks": secret, "tyrano/css/font.css": css,
                   "data/others/sea.ttf": test_rpgmaker.font("abcdefghijklmnopqrstuvwxyzéè")})
    e, path, log = translate(folder)
    check("one encrypted scene: left as it is, said in the outcome (%s)" % e.code, e.code == "PARTIAL" and e.written
          and e.reason == automatic.LEFT_IN_FILES and read(folder, "data", "scenario", "third.ks") == secret
          and "third.ks" in log)
    check("letters that the game's own font lacks: said in the log",
          "sea.ttf lacks some letters (àìòùÈ)" in log)
    folder = os.path.join(base, "official", "Harbor")
    write(folder, {**NWJS, **JAPANESE, "data/others/lang/en.json": b'{"scenes": {}}'})
    e, path, _ = translate(folder, "en")
    check("a translation made by the authors (version 6): that one", e.code == "OFFICIAL" and path is None)
    folder = os.path.join(base, "other-name", "Harbor")  # the main script of the engine with another name
    write(folder, {**NWJS, **{n.replace("tyrano/tyrano.js", "tyrano/t.min.js"): d for n, d in JAPANESE.items()}})
    check("recognized by the engine's folder too", detection.tyrano(detection.detect(folder)))
    lines = []
    detection.print_summary(detection.detect(folder), lines.append)
    check("the 'detect' command calls it supported", any("(.ks)" in x and "Supported" in x for x in lines))


def main(base):
    base = os.path.abspath(base)
    os.makedirs(base)
    project.DATA_ROOT = os.path.join(base, "data_folder")
    automatic.PROFILES_FOLDER = os.path.join(project.DATA_ROOT, "profiles")
    written.base, written.count = base, 0
    test_files()
    test_speakers()
    test_games(base)
    test_macros(base)
    test_parameters(base)
    test_unforeseen(base)
    test_page(base)
    test_refused(base)
    failed = [n for n, ok in OUTCOMES if not ok]
    print("\nRESULT: %d/%d checks passed" % (len(OUTCOMES) - len(failed), len(OUTCOMES)))
    return 1 if failed else 0


if __name__ == "__main__":
    if len(sys.argv) < 2:
        raise SystemExit(__doc__)
    sys.exit(main(sys.argv[1]))
