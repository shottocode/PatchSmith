"""The texts a web game puts together while playing: reading them from its code, and recognizing them in the page.
Everything is fake and written here; with node.js, if present, also the real script of the page.

Usage: python -I test/test_web_texts.py <test_folder_that_does_not_exist>
"""
import json
import os
import random
import shutil
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from patchsmith import adapter_webui, auto as automatic, project, web_texts  # noqa: E402
import test_web_archive as packed  # noqa: E402
from test_web_archive import fingerprints, restored, translate, write  # noqa: E402
from test_web_stories import RUNTIME, dictionary, page  # noqa: E402

check, OUTCOMES = packed.check, packed.OUTCOMES

# --- 1. reading the code ----------------------------------------------------------------------------------------------

# what is checked: [(code, texts to translate)]
CODE = {
    "values joined with +": [
        ('el.textContent = "Coins: " + coins;', ["Coins: {0}"]),
        ('say("You need " + (price - coins) + " more coins");', ["You need {0} more coins"]),
        ('"Time: " + Math.floor(t / 60) + " min"', ["Time: {0} min"]),
        ('n + " visitors/min"', ["{0} visitors/min"]),
        ('"The cave " + "is dark"', ["The cave is dark"]),
        ('a = b\n"The cave is dark"\nc = "It is cold"', ["The cave is dark", "It is cold"])],
    "a text whose pieces are its lines: also each of them, as a game on canvas draws them": [
        ('"Arrows to move\\n" + "Space to jump"', ["Arrows to move Space to jump", "Arrows to move", "Space to jump"]),
        ('"Score: " + s + "\\nBest: " + b', ["Score: {0} Best: {1}", "Score: {0}", "Best: {0}"]),
        ('"Arrows to move\\nSpace to jump"', ["Arrows to move Space to jump", "Arrows to move", "Space to jump"]),
        ('t(`GAME OVER\n\n   Press SPACE`)', ["GAME OVER Press SPACE", "GAME OVER", "Press SPACE"]),
        ('"It is over.\\nthe end"', ["It is over. the end", "It is over.", "the end"]),
        ('"\u30b2\u30fc\u30e0\u30aa\u30fc\u30d0\u30fc\\n\u7d9a\u3051\u308b"',
         ["\u30b2\u30fc\u30e0\u30aa\u30fc\u30d0\u30fc \u7d9a\u3051\u308b",
          "\u30b2\u30fc\u30e0\u30aa\u30fc\u30d0\u30fc", "\u7d9a\u3051\u308b"])],
    "a sentence that goes on in the next line: only whole": [
        ('"You walked for\\nthree days and nights."', ["You walked for three days and nights."]),
        ('"\u6614\u3005\u3001\u3042\u308b\u6751\u306b\\n\u52c7\u8005\u304c\u3044\u307e\u3057\u305f\u3002"',
         ["\u6614\u3005\u3001\u3042\u308b\u6751\u306b \u52c7\u8005\u304c\u3044\u307e\u3057\u305f\u3002"]),
        ('`.card { color: red }\n.Big Card { top: 0 }`', [])],
    "a .json imported by the code: its values, as those of an object": [
        (r"""e.exports=JSON.parse('{"intro":"Won\'t you stay?","id":"old_mill","icon":"img/mill.png","n":1,"q":[{"""
         r""""text":"PLAY","tip":"Say \\"hi\\" to her"},"The caf\\u00e9"],"color":"#fff","Not this key":"idle"}')""",
         ["Won't you stay?", "PLAY", 'Say "hi" to her', "The caf\u00e9"]),
        (r"""const a=JSON.parse("{\"a\":\"It is cold\",\"b\":\"<b>Old</b> \\ud83d\\ude00 lamp\"}" );say("Hi you")""",
         ["It is cold", "Old", "\U0001f600 lamp", "Hi you"]),
        (r"""JSON.parse(`{"a":"It is\\ncold now","b":"GAME OVER\\nTry again"}`)""",
         ["It is cold now", "GAME OVER Try again", "GAME OVER", "Try again"]),
        ("JSON.parse('{\"a\":\"" + "The road is long. " * 50 + "\",\"b\":\"It is cold\"}')", ["It is cold"])],
    "... only if it is all that JSON.parse receives, and it is right": [
        ("""JSON.parse('{"a":"It is cold"}', f); JSON.parse('{"a":"It is cold"'); load('{"a":"It is cold"}')""", []),
        ("""JSON.parse('{"a":"It is cold"}' + b); JSON.parse(`{"a":"${b} is cold"}`); JSON.parse(""", []),
        ("JSON.parse('" + "[" * 3000 + "]" * 3000 + "')", [])],
    "the catalogues of Lingui": [
        ("""JSON.parse('{"a":["You have ",["n"]," coins"],"b":["Start game"],"c":["Hello there ",["0"]],"d":[["n","""
         """"plural",{"one":["#"," coin"],"other":["#"," coins"]}]],"e":["Old Mill",["Cave"]]}')""",
         ["You have {0} coins", "Start game", "Hello there {0}", "{0} coin", "{0} coins", "Old Mill", "Cave"])],
    "single words after the name of a tag": [
        ('V("button",{class:"btn",id:"GO"},"PLAY"),V("span",null,"quit"),h("h1","OPTIONS"),h("p",null,["GOLD",n,"x"])',
         ["PLAY", "quit", "OPTIONS", "GOLD"]),
        ('React.createElement("button",{className:"btn"},"SAIL");r.createElement(B,null,"crew")', ["SAIL", "crew"]),
        ('document.createElement("button");el("div","panel","gold");el.setAttribute("label","BIG");on("click","GO")',
         ["gold"])],
    "single words in a language table": [
        ('const en={menu:{play:"PLAY",quit:"QUIT"},hud:{crew:"crew",gold:"GOLD!"},a:"The gate is closed.",'
         'b:"It is cold",c:"Press a key",lost:n=>"You lost"}',
         ["PLAY", "QUIT", "crew", "GOLD!", "The gate is closed.", "It is cold", "Press a key", "You lost"]),
        ("""JSON.parse('{"menu":{"play":"PLAY","quit":["QUIT"]},"a":"The gate is closed.","b":"It is cold","c":"Go","""
         """"d":"Press a key"}')""", ["PLAY", "QUIT", "The gate is closed.", "It is cold", "Press a key"]),
        ('const en={play:"PLAY",state:"IDLE",type:"BOSS",walk:"run",a:"The gate is closed.",b:"It is cold",c:"Look"}',
         ["PLAY", "The gate is closed.", "It is cold", "Look"])],
    "... not the names in the data of the game": [
        ('x={a:{name:"Iron Sword",state:"idle",say:"GO",tip:"It is old"},b:{name:"Old Axe",state:"walk",say:"HO",'
         'tip:"It is big"}}', ["Iron Sword", "It is old", "Old Axe", "It is big"]),
        ('x={idle:"IDLE",walk:"WALK",run:"run",jump:"jump",fall:"fall",hit:"HIT",end:"END"}', []),
        ('x={type:"BOSS",w:3,h:4,x:1,y:2,title:"Old King",a:"It is old",b:"It is big",c:"UP",d:"It is red",e:"DOWN"}',
         ["Old King", "It is old", "It is big", "It is red"])],
    "single words that a function of the game draws": [
        ('b(1,2,"SAIL");b(1,3,"QUIT");b(4,5,"CREW");b(4,5,"idle")', ["SAIL", "QUIT", "CREW"]),
        ('this.addButton("PLAY",f);this.addButton("LOAD",f);this.addButton("SAVE!",f)', ["PLAY", "LOAD", "SAVE!"])],
    "... not the names that it receives": [
        ('b(1,2,"SAIL");b(1,3,"QUIT");b(1,3,"QUIT")', []),
        ('s("IDLE");s("WALK");s("RUN");on("START",f);on("STOP",f);on("PAUSE",f);emit(a,b,"UP");emit(a,b,"DOWN");'
         'emit(a,b,"LEFT");setState(a,b,"IDLE");setState(a,b,"WALK");setState(a,b,"RUN")', []),
        ('m(1,2,"ORC");m(1,3,"ELF");m(1,4,"IMP");if(k==="ORC")go();x={ELF:1};y=T.IMP;', [])],
    "messages for the player, also from a function named after errors": [
        ('showError("Not enough gold here"); throw new GameError("Not this one")', ["Not enough gold here"])],
    "values inside `...`": [
        ("log(`You bought the ${item} for ${price}.`);", ["You bought the {0} for {1}."]),
        ("`Wave ${fmt(`w${n}`, {a: '}'})} begins`", ["Wave {0} begins"]),
        ("`Nested ${ok ? `very ${good ? 'good' : 'bad'} day` : 'night'} here`",
         ["Nested very good day here", "Nested very bad day here", "Nested night here"])],
    "places for the values": [
        ('t("{0} hits left", hits)', ["{0} hits left"]),
        ('t("Hello {name}, you have %s coins")', ["Hello {0}, you have {1} coins"]),
        ('t("%d%% complete today")', ["{0}% complete today"]),
        ('t("Level {{ level }} of the tower")', ["Level {0} of the tower"]),
        ('t("You gain 50% dodge and 20% speed")', ["You gain 50% dodge and 20% speed"])],
    "words chosen on the spot": [
        ('"You are " + (rich ? "rich" : "poor") + "!"', ["You are rich!", "You are poor!"]),
        ('`${n} coin${n > 1 ? "s" : ""} left`', ["{0} coins left", "{0} coin left"]),
        ('el.textContent = on ? "STOP" : "GO";', ["STOP", "GO"]),
        ('f("a" in b ? "Hello there" : c)', ["Hello there"]),
        ('(name ?? "No one") + " wins the match"', ["No one", "{0} wins the match"])],
    "pieces of HTML": [
        ('box.innerHTML = "<h2>Rules</h2><p>Draw a card</p>";', ["Rules", "Draw a card"]),
        ("html`<p title='Buy it'>You have <b>${n}</b> coins &amp; more</p>`", ["You have", "coins & more", "Buy it"]),
        ('x.innerHTML += "<li>" + name + " sleeps</li>"', ["{0} sleeps"]),
        ('"</b> is hungry<br>"', ["is hungry"]),
        ('"<style>.a { color: red }</style><script>var b = \'Not this one\'</script><i>quit</i>"', ["quit"])],
    "the children of an element, which the page shows one after the other": [
        ('{children:["You have ",n," coin",n!==1?"s":""]}', ["You have {0} coins", "You have {0} coin"]),
        ('{children:[l," potion",l>1&&"s"," left"]}', ["{0} potion left", "{0} potions left"]),
        ('{children:[n," ",n===1?"day":"days"]}', ["{0} day", "{0} days"]),
        ('{children:["You are ",rich?"rich":"poor",name&&", dear "+name,"!"]}',
         ["You are rich!", "You are poor!", "You are rich, dear {0}!", "You are poor, dear {0}!"]),
        ('{children:[`Wave ${a}`," of ",(0,f.t)(b,"now")," tonight"]}', ["Wave {0} of {1} tonight"]),
        ('e.createElement("p",{title:"Some hint"},"You have ",n," coin",1===n?"":"s")',
         ["Some hint", "You have {0} coins", "You have {0} coin"])],
    "... but those with an element in the middle are more texts": [
        ('{children:["Press"," ",(0,o.jsx)("kbd",{children:"E"})," ","to open the door"]}',
         ["Press", "to open the door"]),
        ('{children:[(0,o.jsx)("b",{children:n})," coin",n!==1?"s":""," left"]}', ["coin left", "coins left"]),
        ('{children:[ok?(0,o.jsx)("b",{children:"Yes"}):"No",n," days"]}', ["Yes", "No", "{0} days"]),
        ('{children:[e.map(x=>(0,o.jsx)("li",{children:x.name})),"The end of it"]}', ["The end of it"])],
    "... also alone, if the value beside them may be nothing and leaves its space": [
        ('{children:["Attack ",n>1?`x${n}`:null]}', ["Attack x{0}", "Attack {0}", "Attack"]),
        ('{children:[icon," Start game"]}', ["{0} Start game", "Start game"]),
        ('{children:[icon," ","Play"," ",arrow]}', ["{0} Play {1}", "Play"]),
        ('{children:[n," days"]}', ["{0} days"])],
    "... and each by itself, if many of them may be there or not, or if they are glued": [
        ('e.createElement("p",null,a&&"You are ill. ",b&&"You are cold. ",c&&"You are old. ",d&&"You are lost. ")',
         ["You are ill.", "You are cold.", "You are old.", "You are lost."]),
        ('{children:["Press a key",n>1&&"Hello there"]}', ["Press a key", "Hello there"])],
    "... and what is not a sentence is read as before": [
        ('{children:["Level ",n,", ",name]}', ["Level"]),
        ('{children:["Old Ann","Bob Lee"],name:"Family"}', ["Old Ann", "Bob Lee", "Family"]),
        ('{children:["PLAY"]}; {children:[a,b]}; {children:[]}; document.createElement("canvas")', ["PLAY"]),
        ('{children:["%s ",n," %s"]}' % ("long " * 50, "words " * 50),
         [("long " * 50).strip(), ("words " * 50).strip()]),
        ('{text:["First line","Then this"],label:["On","Off"]}', ["First line", "Then this", "On", "Off"])],
    "what is not for the player": [
        ('ctx.font = "bold " + size + "px Arial"', []),
        ('console.log("The value is " + x); throw new Error("Bad thing " + x)', []),
        ('throw new SaveError("Bad thing here"); showError("You cannot open it.")', ["You cannot open it."]),
        ('"img/" + name + ".png"; "item_" + n; n + "Hidden"; "box|" + a + "|" + b', []),
        ('"rotate(" + a + "deg)"; w + "px solid red"; "/api/save?id=" + id', []),
        ('el.className = "card " + kind; {className: "big " + x}', []),
        ('["uniform float amount;", "if (a > b) {", "vec4 c = texture(s, uv);", "return value + a * b"]', [])],
    "the texts without values stay as they were": [
        ('{label: "play", id: "play"}', ["play"]),
        ('"SMASH!"; "Game over"; "gameOver"; "game-over"', ["SMASH!", "Game over"]),
        ('/"Not this one"/.test(a); // "Nor this"\n/* "Nor that" */ "But this"', ["But this"])],
}


def test_reading(base):
    for name, cases in CODE.items():
        for code, expected in cases:
            found = list(dict.fromkeys(t for t, _ in web_texts.in_code(code)))
            if sorted(found) != sorted(expected):
                print("   %s\n      read: %s" % (code, found))
        check("code: %s" % name, all(
            sorted({t for t, _ in web_texts.in_code(code)}) == sorted(set(expected)) for code, expected in cases))
    texts, code = web_texts.in_page(
        "<title>The Cave</title><!-- <p>Old text</p> --><p>You have <b>5</b> coins</p><img alt='A lamp'>"
        "<script>el.textContent = 'Coins: ' + n</script><script type='application/json'>{\"a\": \"Some data\"}</script>"
        "<script type='text/template'><p>Level <%= level %> done</p></script>")
    check("page: its texts, attributes, models and the code written in it",
          set(texts) == {"The Cave", "You have", "coins", "A lamp", "Level {0} done"}
          and [t for t, _ in web_texts.in_code(code)] == ["Coins: {0}"])
    texts, code = web_texts.in_page("<script>\n<!--\na = '<!--'; say('It is cold')\n//-->\n</script><p>The Cave</p>"
                                    "<script>b = '<!--'</script><p>A lamp</p><!-- <script>say('Old text')</script> -->")
    check("page: a comment inside a script, and a script inside a comment",
          texts == ["The Cave", "A lamp"] and [t for t, _ in web_texts.in_code(code)] == ["It is cold"])

    pieces = ["'a b'", '"c"', "`x${y+'q'}z`", "${", "/", "/re/g", "(", ")", "[", "]", "{", "}", "?", ":", "+", "=", "x",
              "return", ",", ";", "\n", "//c\n", ".", "`", "\\", "'", "<b>", "||"]
    chance, start = random.Random(7), time.time()
    for _ in range(3000):
        list(web_texts.in_code("".join(chance.choice(pieces) for _ in range(chance.randint(1, 40)))))
    check("code cut or wrong: read without errors", True)
    for hostile in ("(" * 20000, "`${" * 300, "a ? 'b c' : " * 3000, "'a b' + (c ? 'd' : 'e') + " * 2000,
                    "'<b " * 5000, '"' + "<a" * 20000 + '"', '"' + "{" * 20000 + '"', '"' + "a " * 20000 + ';"',
                    '"Some text"+a+' * 100000 + "b", '"<b>' + "<% " * 30000 + '"'):
        list(web_texts.in_code(hostile))
    web_texts.in_page("<!-- " * 100000)
    check("hostile code: read in a short time (%.1f s)" % (time.time() - start), time.time() - start < 30)


def test_imported(base):
    """The data of a large .json inside the code, and its language menu: the same as an object."""
    lines = {"k%d" % i: {"id": "d_%d" % i, "say": "The road number %d is long and cold" % i} for i in range(20000)}
    start, text = time.time(), json.dumps(lines)
    found = [t for t, _ in web_texts.in_code("x=JSON.parse(%s)" % json.dumps(text))]
    check("a .json of %.1f MB in the code: read in a short time (%.1f s)" % (len(text) / 1e6, time.time() - start),
          found == [v["say"] for v in lines.values()] and time.time() - start < 20)
    menu = '{"en":"English","it":"Italiano","fr":"Fran\\u00e7ais"}'
    outcomes = []
    for n, code in enumerate(("%s", "JSON.parse('%s')", 'JSON.parse("%s")')):
        data = '{"menu":%s,"texts":[%s]}' % (menu, ",".join(json.dumps(t, ensure_ascii=False) for t in (
            "The gate is closed and the night is long.", "You found a silver key under the bridge.",
            "Bring the oil from the old mill.", "Il cancello \u00e8 chiuso e la notte \u00e8 lunga.",
            "Hai trovato una chiave sotto il ponte.", "Porta qui la lampada dal vecchio mulino.",
            "La porte est ferm\u00e9e et la nuit est longue.", "Vous avez trouv\u00e9 une petite cl\u00e9.",
            "Apportez la lampe du vieux moulin.")))
        game = os.path.join(base, "imported-%d" % n, "Game")
        code = code % (data if not n else data.replace("\\", "\\\\").replace('"', '\\"') if n == 2 else
                       data.replace("\\", "\\\\"))
        write(game, {**RUNTIME, "index.html": page("game.js"), "game.js": ("const d=%s;" % code).encode("utf-8")})
        outcomes.append(translate(game)[0].code)
    check("... its language menu and the texts in the player's language are found: %s" % outcomes,
          outcomes == ["OFFICIAL"] * 3)
    names = '{"en":"English","it":"Italiano","de":"Deutsch","es":"Espa\u00f1ol","pl":"Polski","nl":"Nederlands",' \
            '"sv":"Svenska","tr":"T\u00fcrk\u00e7e"}'
    write(game, {"index.html": page("a.js", "game.js"), "a.js": ("x=JSON.parse(%s)" % json.dumps(names)).encode()})
    check("... also after the table of a library, with languages that the game does not have",
          translate(game)[0].code == "OFFICIAL")


def test_encodings(base):
    """Pages and scripts that are not UTF-8: the same texts as in UTF-8, and the files as they were."""
    japanese = ("\u52c7\u8005\u306e\u5192\u967a", "\u9b54\u738b\u3092\u5012\u3057\u306b\u884c\u3053\u3046\uff01",
                "\u6728\u306e\u5263")
    texts = {"shift_jis": (*japanese[:2], japanese[2] + " \u2460"),  # (a sign that only the one of Windows has)
             "euc-jp": japanese,
             "gbk": ("\u52c7\u8005\u5192\u9669", "\u53bb\u6253\u8d25\u9b54\u738b\u5427\uff01", "\u6728\u5251"),
             "big5": ("\u52c7\u8005\u5192\u96aa", "\u53bb\u6253\u6557\u9b54\u738b\u5427\uff01", "\u6728\u528d"),
             "windows-1251": ("\u041d\u043e\u0432\u0430\u044f \u0438\u0433\u0440\u0430",
                              "\u0418\u0434\u0451\u043c \u0434\u043e\u043c\u043e\u0439!",
                              "\u0421\u0442\u0430\u0440\u044b\u0439 \u043c\u0435\u0447"),
             "iso-8859-1": ("K\u00f6nig im Turm", "Los geht\u2019s, mein K\u00f6nig!", "Ein gr\u00fcnes Schwert")}
    tag = b"\n" + adapter_webui.TAG.encode()

    def game(name, charset, declared="", attribute=""):
        codec = {"shift_jis": "cp932", "iso-8859-1": "cp1252"}.get(charset, charset)
        folder, (title, one, two) = os.path.join(base, "encoding-" + name, "Game"), texts[charset]
        html = '<html><head><meta charset="%s"></head><body><p>%s</p><script src="js/a%%20b.js?v=2"%s></script>' % (
            declared or charset, title, attribute)
        files = {"index.html": html.encode(declared or codec),
                 "js/a b.js": ('a.textContent="%s";b("%s");c="%s";d="%s"' % (one, two, one, title)).encode(codec)}
        write(folder, {**RUNTIME, **files})
        outcome, path, _ = translate(folder)
        now = {n: packed.read(folder, *n.split("/")) for n in files}
        check("encoding %s: the page changes only for its tag, the code does not" % name,
              now["index.html"].replace(tag, b"") == files["index.html"] and tag in now["index.html"]
              and now["js/a b.js"] == files["js/a b.js"])
        return folder, outcome, path, set(texts[charset]) - set(dictionary(folder))

    for charset in texts:
        folder, outcome, _, missing = game(charset, charset)
        check("encoding %s: the texts of the page and of its script" % charset, outcome.code == "OK" and not missing)
    _, outcome, _, missing = game("in the tag", "shift_jis", "utf-8", " charset='Shift_JIS'")
    check("encoding: the one that the tag of the script declares", outcome.code == "OK" and not missing)
    folder = os.path.join(base, "encoding-broken", "Game")  # a script in UTF-8 with a comment that is not
    write(folder, {**RUNTIME, "index.html": page("game.js"), "help.html": b'<meta charset="iso-8859-1"><p>The help</p>',
                   "game.js": 'a.textContent="Don\u2019t open the caf\u00e9"'.encode() + b"/* Jos\xe9 */"})
    translate(folder)
    check("encoding: the one of a page that does not load the script does not count",
          "Don\u2019t open the caf\u00e9" in dictionary(folder))
    wrong = b'<html><head><meta charset="utf-16le"></head><body>caf\xe9 %s</body></html>'
    check("encoding: a page that says it is UTF-16 changes only for its tag", all(
        adapter_webui.encode_html(adapter_webui.insert_tag(html), how) == data.replace(b"<head>", b"<head>" + tag)
        for data in (wrong % b"a", wrong % b"ab") for html, how in [adapter_webui.decode_html(data)]))
    _, outcome, path, missing = game("unknown", "windows-1251", "utf-8")
    check("encoding: nothing declares it: said at the end", outcome.code == "PARTIAL" and len(missing) == 2
          and outcome.reason == automatic.LEFT_IN_FILES)


# --- 2. recognizing them in the page ----------------------------------------------------------------------------------

DICTIONARY = {
    "Coins: {0}": "Monete: {0}", "You bought the {0} for {1}.": "Per {1} hai preso {0}.",
    "{0} hits left": "Restano {0} colpi", "Iron Sword": "Spada", "{0} of {1}": "{0} di {1}",
    "Welcome, {0}!": "Ciao, {0}!", "You have {0} coins": "Hai {0} monete",
    "\u00b7 \u221225% cash": "\u00b7 \u221225% soldi",
    "Level": "Livello", "Golden": "Dorata", "You win!": "Hai vinto!", "Press a key.": "Premi un tasto.",
    ". At {0}%, they stay away": ". Al {0}% restano lontani", "$& {0} cash now": "$& {0} soldi ora",
    "Same {0}": "Same {0}", "Lost {0} value": "Valore perso", "\u91d1": "Oro", "\u5263": "Spada",
    "\u52dd\u3061": "Vittoria"}
# what is checked: [(text of the game, what is on the screen)]
SCREEN = {
    "a text with its values": [
        ("Coins: 12", "Monete: 12"), ("Coins: 1.5K", "Monete: 1.5K"), (" 3/10 hits left ", " Restano 3/10 colpi "),
        ("$& 3 cash now", "$& 3 soldi ora")],
    "values in another order, translated if they are texts of the game": [
        ("You bought the Iron Sword for 30.", "Per 30 hai preso Spada."),
        ("You bought the old lamp for 30.", "Per 30 hai preso old lamp.")],
    "few words: only numbers and names are values": [
        ("2 of 5", "2 di 5"), ("Lots of love", "Lots of love"), ("Welcome, Ann!", "Ciao, Ann!"),
        ("Welcome, to the jungle!", "Welcome, to the jungle!"),
        ("You have " + "very " * 20 + "many coins", "You have " + "very " * 20 + "many coins")],
    "a number beside a text": [("Level 5", "Livello 5"), ("Golden x3", "Dorata x3"), ("12 Golden", "12 Dorata")],
    "signs around a text": [
        ("\u26a1 Iron Sword", "\u26a1 Spada"), ("\U0001f576\ufe0f Level 85%", "\U0001f576\ufe0f Livello 85%"),
        ("(Golden)", "(Dorata)"), ("\U0001f600 You have 5 coins!", "\U0001f600 Hai 5 monete!")],
    "more texts on a line, if they are all known": [
        ("Iron Sword: Golden", "Spada: Dorata"), ("Iron Sword, 6/6", "Spada, 6/6"), ("Fire, Golden", "Fire, Golden"),
        ("You win! Press a key.", "Hai vinto! Premi un tasto."), ("Ann: You win!", "Ann: Hai vinto!"),
        ("Level 85% \u00b7 \u221225% cash", "Livello 85% \u00b7 \u221225% soldi"),
        ("You have 3 coins. At 60%, they stay away", "Hai 3 monete. Al 60% restano lontani")],
    "Japanese and Chinese": [
        ("\u91d1\uff1a12", "Oro\uff1a12"), ("\u91d1\u3001\u5263", "Oro\u3001Spada"),
        ("\u52dd\u3061\uff01\u91d1", "Vittoria\uff01Oro")],
    "the parts of a text, drawn alone: they may be a line of another one": [(t, t) for t in ("You have ", " coins")],
    "a translation without its value is not used": [("Lost 5 value", "Lost 5 value")],
    "signs only, or nothing": [(t, t) for t in (": ", ", , x", "...", "", " ", ": Nothing here", "1, 2, 3")],
}
PAGE = r"""
var fs = require("fs"), vm = require("vm"), data = JSON.parse(fs.readFileSync(process.argv[1], "utf8"));
function Canvas() {}
Canvas.prototype.fillText = function (t) { this.drawn = t; };
var document = { readyState: "loading", addEventListener: function () {}, documentElement: null };
var w = { CanvasRenderingContext2D: Canvas, document: document, NodeFilter: {}, setInterval: function () {},
          MutationObserver: function () { this.observe = function () {}; } };
w.window = w;
vm.runInNewContext(data.script, w);
var c = new Canvas(), start = Date.now();
var drawn = data.texts.map(function (t) { c.fillText(t); return c.drawn; });
console.log(JSON.stringify({ drawn: drawn, time: Date.now() - start }));
"""


# a page whose element changes while the game runs: [[how, text], ...] -> what is in it at the end of each change; for
# "nodes" ("<>": an element, "<!>": a comment), "set", "add", "insert" and "remove", what is on the screen
LIVE = r"""
var fs = require("fs"), vm = require("vm"), data = JSON.parse(fs.readFileSync(process.argv[1], "utf8"));
var changes = [], notify, text = {
  get nodeValue() { return this.v; },
  set nodeValue(v) { this.v = v; changes.push({ type: "characterData", target: this }); } };
function node(v) { return Object.assign(Object.create(text, {}), { nodeType: 3, v: v, isConnected: true }); }
var p = { nodeType: 1, nodeName: "P", childNodes: [], getAttribute: function () { return null; } };
var button = { nodeType: 1, nodeName: "INPUT", type: "button", getAttribute: p.getAttribute, childNodes: [], v: "",
               get value() { return this.v; },
               set value(v) { this.v = v; changes.push({ type: "attributes", target: this }); } };
function put(list) {
  changes.push({ type: "childList", addedNodes: list, removedNodes: p.childNodes });
  list.forEach(function (n, i) { n.parentNode = p; n.previousSibling = list[i - 1]; n.nextSibling = list[i + 1]; });
  p.childNodes = list;
}
function one(v) {
  return v === "<>" ? { nodeType: 1, nodeName: "B", v: v, getAttribute: p.getAttribute, childNodes: [] } :
    v === "<!>" ? { nodeType: 8, v: "" } : node(v);
}
function change(i, old, added) { // React: insertBefore and removeChild
  var list = p.childNodes.slice(), record = { type: "childList", addedNodes: added, previousSibling: list[i - 1],
                                              nextSibling: list[i + old] };
  record.removedNodes = list.splice.apply(list, [i, old].concat(added));
  put(list);
  changes.pop();
  changes.push(record);
}
function inside() { return p.childNodes.map(function (n) { return n.v; }).join("|"); }
function settle() { for (var i = 0; changes.length && i < 50; i++) notify(changes.splice(0)); return i < 50; }
var w = { document: { readyState: "loading", addEventListener: function () {} }, NodeFilter: {},
          MutationObserver: function (f) { notify = f; this.observe = function () {}; } };
w.window = w;
Object.assign(w.document, { createTreeWalker: function () { return { nextNode: function () { return null; } }; } });
vm.runInNewContext(data.script, w);
console.log(JSON.stringify({ drawn: data.texts.map(function (step) {
  var how = step[0], text = step[1];
  if (how === "typed") { // one letter at a time, each after what is in the page: textContent += letter
    put([]); settle();
    text.split("").forEach(function (c) { put([node(inside() + c)]); settle(); });
  } else if (how === "button") { button.value = text; return settle() ? button.v : "endless"; }
  else if (how === "nodes") { put([]); settle(); put(text.map(one)); }
  else if (how === "set") text.forEach(function (c) { p.childNodes[c[0]].nodeValue = c[1]; });
  else if (how === "add") p.childNodes[text[0]].nodeValue += text[1];
  else if (how === "insert") change(text[0], 0, [one(text[1])]);
  else if (how === "remove") change(text, 1, []);
  else if (how === "again") { put(p.childNodes.map(function (n) { return node(n.v); }).concat(node(text))); }
  else put(text.split("|").map(node));
  var shown = settle() ? inside() : "endless";
  return Array.isArray(text) || how === "remove" ? shown.replace(/[|\uFEFF]/g, "") : shown;
}) }));
"""


def on_screen(base, name, script, texts, page=PAGE):
    path = os.path.join(base, name + ".json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump({"script": script, "texts": texts}, f)
    r = subprocess.run(["node", "-e", page, path], capture_output=True, timeout=100)
    if r.returncode:
        print("   node:", r.stderr.decode("utf-8", "replace")[-600:])
    return json.loads(r.stdout.decode("utf-8"))


def test_screen(base):
    rules, pieces = web_texts.rules({k: v for k, v in DICTIONARY.items() if web_texts.has_values(k)})
    check("rules: the most precise first, and only if the translation has every value",
          [r[0][0] for r in rules[:2]] == [". At ", "You bought the "] and rules[1][1] == "Per {1} hai preso {0}."
          and "Lost " not in [r[0][0] for r in rules] and pieces["You have"] == "Hai"
          and "You bought the" not in pieces)
    script = adapter_webui.generate_script(DICTIONARY)
    check("script: nothing that the browser of the older RPG Maker games does not know",
          "\\p{" not in script.replace("(no \\p{L} here", "") and "=>" not in script and "__/[]" not in script)
    if not shutil.which("node"):
        print("(node.js not found: the script of the page is checked only in the code)")
        return
    for name, cases in SCREEN.items():
        drawn = on_screen(base, "screen", script, [t for t, _ in cases])["drawn"]
        for (text, expected), seen in zip(cases, drawn):
            if seen != expected:
                print("   %r -> %r instead of %r" % (text, seen, expected))
        check("screen: %s" % name, drawn == [expected for _, expected in cases])
    chance = random.Random(3)
    many = {"Rule number %d: {0} of {1} things" % i: "Regola %d: {0} di {1} cose" % i for i in range(1500)}
    words = list(DICTIONARY) + ["1", "2", "foo bar", "6/6", ""]
    texts = ["".join(chance.choice(words) + chance.choice([", ", ": ", ". ", " (", ")", "/", " - "])
                     for _ in range(chance.randint(1, 12))) for _ in range(1500)]
    texts += ["1, " * 300 + "foo", "((" * 300, "a. " * 300, ", " * 300] + ["Score %d" % i for i in range(5000)]
    outcome = on_screen(base, "many", adapter_webui.generate_script({**DICTIONARY, **many}), texts)
    check("screen: thousands of new texts take a short time (%d ms)" % outcome["time"], outcome["time"] < 20000)


SENTENCES = {
    "You have {0} coins": "Hai {0} monete", "You have {0} coin": "Hai {0} moneta", "coin": "moneta", "coins": "monete",
    "{0} of {1} lanterns": "Lanterne: {1} / {0}", "You found a {0}!": "Hai trovato: {0}!", "Iron Sword": "Spada",
    "{0} days": "Giorni: {0}", "{0} day": "Giorno: {0}", "Stage {0}": "Livello {0}", "Golden": "Dorata",
    "{0} pearl{1}": "{0} perla{1}", "Take the {0} to {1}": "Porta a {1} {0}", "(+{0} bonus)": "(+{0} premio)",
    "Inventory: {0}": "Inventario: {0}", "key": "chiave", "The {0}s run away": "Scappano: {0}",
    "You beat {0} {1}s today": "Battuti oggi: {0} {1}", "You beat {0} {1} today": "Battuto oggi: {0} {1}",
    "Welcome to the old cave, brave traveler!": "Benvenuto nella vecchia grotta!"}


def test_sentences(base):
    """A sentence in more text nodes, as React makes it: it keeps the nodes, and writes only those that change."""
    if not shutil.which("node"):
        return
    script = adapter_webui.generate_script(SENTENCES)
    coins, lanterns = ["You have ", "5", " coin", "s"], ["3", " of ", "12", " lanterns"]
    letters = list("Welcome to the old cave, brave traveler!")  # as many as the nodes of a sentence can be
    for name, steps in {
        "the plural of a word": [
            (("nodes", coins), "Hai 5 monete"), (("set", [[1, "1"], [3, ""]]), "Hai 1 moneta"),
            (("set", [[1, "5"], [3, "s"]]), "Hai 5 monete"), (("set", [[1, "7"]]), "Hai 7 monete")],
        "the plural, when its node comes and goes": [
            (("nodes", coins[:1] + ["1", " coin"]), "Hai 1 moneta"), (("insert", [3, "s"]), "Hai 1 monete"),
            (("set", [[1, "5"]]), "Hai 5 monete"), (("remove", 3), "Hai 5 moneta"),
            (("set", [[1, "1"]]), "Hai 1 moneta")],
        "values in another order": [
            (("nodes", lanterns), "Lanterne: 12 / 3"), (("set", [[0, "4"]]), "Lanterne: 12 / 4"),
            (("set", [[2, "4"]]), "Lanterne: 4 / 4"), (("set", [[0, "12"], [2, "30"]]), "Lanterne: 30 / 12")],
        "a text before the first value, or after the last one": [
            (("nodes", ["5", " day", "s"]), "Giorni: 5"), (("set", [[0, "1"], [2, ""]]), "Giorno: 1"),
            (("nodes", ["Stage ", "2"]), "Livello 2"), (("set", [[1, "3"]]), "Livello 3")],
        "values that are texts of the game, or names": [
            (("nodes", ["You found a ", "Iron Sword", "!"]), "Hai trovato: Spada!"),
            (("set", [[1, "Golden"]]), "Hai trovato: Dorata!"), (("set", [[1, "lamp"]]), "Hai trovato: lamp!"),
            (("nodes", ["Take the ", "Iron Sword", " to ", "Ann"]), "Porta a Ann Spada")],
        "a value in a tag, and comments between the nodes": [
            (("nodes", ["You have ", "<>", " coin", "s"]), "Hai <> monete"), (("remove", 3), "Hai <> moneta"),
            (("nodes", ["You have ", "<!>", "5", "<!>", " coin", "s"]), "Hai 5 monete"),
            (("set", [[2, "1"], [5, ""]]), "Hai 1 moneta")],
        "a sentence that becomes another one": [
            (("nodes", coins), "Hai 5 monete"), (("insert", [1, "<>"]), "Hai <>5 monete"),
            (("remove", 1), "Hai 5 monete"), (("insert", [4, " of gold"]), "Hai 5 monete of gold"),
            (("remove", 4), "Hai 5 monete")],
        "a word in two nodes that is not known stays whole": [
            (("nodes", ["You own ", "5", " key", "s"]), "You own 5 keys"),
            (("nodes", ["5", " pearl", "s"]), "5 pearls"), (("nodes", ["1", " pearl", ""]), "1 perla")],
        "a sentence beside another one, from another part of the code": [
            (("nodes", ["You have ", "5", " coins", " (+", "3", " bonus)"]), "Hai 5 monete (+3 premio)"),
            (("set", [[1, "1"], [2, " coin"]]), "Hai 1 moneta (+3 premio)"),
            (("nodes", ["Stage ", "1", ", ", "Stage ", "2"]), "Livello 1, Livello 2")],
        "a value in more nodes: each is a text of its own": [
            (("nodes", ["Inventory: ", "Iron Sword", ", ", "Golden"]), "Inventario: Spada, Dorata"),
            (("nodes", ["Inventory: ", "Iron Sword, ", "lamp, "]), "Inventario: Spada, lamp, ")],
        "a word that gets its plural and loses it, more than once": [
            (("nodes", ["Your", " key"]), "Your chiave"), (("insert", [2, "s"]), "Your keys"),
            (("remove", 2), "Your chiave"), (("insert", [2, "s"]), "Your keys"), (("remove", 2), "Your chiave")],
        "the plural of a value": [
            (("nodes", ["You beat ", "3", " ", "goblin", "s", " today"]), "Battuti oggi: 3 goblin"),
            (("set", [[1, "1"], [3, "boss"], [4, ""]]), "Battuto oggi: 1 boss"),
            (("nodes", ["You beat 1 boss today"]), "Battuto oggi: 1 boss"),
            (("nodes", ["The goblins run away"]), "Scappano: goblin")],
        "a node that the game goes on writing after what it reads": [
            (("nodes", ["You have ", "5 coins"]), "Hai 5 monete"), (("add", [1, " "]), "Hai 5 monete "),
            (("add", [1, "l"]), "Hai 5 coins l"), (("add", [1, "eft"]), "Hai 5 coins left")],
        "a node for each letter": [
            (("nodes", list("Stage one")), "Stage one"), (("nodes", letters), "Benvenuto nella vecchia grotta!"),
            (("insert", [len(letters), " "]), "".join(letters) + " "),
            (("insert", [len(letters) + 1, "x"]), "".join(letters) + " x")],
        "texts beside each other that are not a sentence": [
            (("nodes", ["Stage 1", "Stage 2"]), "Livello 1Livello 2"),
            (("nodes", ["Golden", " ", "coin"]), "Dorata moneta"),
            (("nodes", ["x"] * 60 + [" coin", "s"]), "x" * 60 + " coins")],
    }.items():
        seen = on_screen(base, "sentences", script, [s for s, _ in steps], LIVE)["drawn"]
        if seen != [e for _, e in steps]:
            print("   ", seen)
        check("sentences: %s" % name, seen == [e for _, e in steps])
    numbers = on_screen(base, "numbers", script, [("put", "|".join(coins)), ("put", "|".join(lanterns))], LIVE)["drawn"]
    check("sentences: the numbers stay in their nodes if they can, and no node is removed",
          numbers == ["Hai |5| monete|\ufeff", "Lanterne: 12 / 3|\ufeff|\ufeff|\ufeff"])


def test_live(base):
    """The page that changes while the game runs, and the script that reads its own translations."""
    words = {"You have a long way to go.": "La strada \u00e8 lunga.", "You have {0} coins": "Hai {0} monete",
             "Stage {0}": "Stage Livello {0}", "Come": "Vieni", "Golden": "Dorata", "Old key": "Chiave"}
    found = web_texts.inside_translations(words, [
        ("How?", "Come?"), ("Hi, friend", "Golden, amico"), ("Take: Old key!", "Prendi: Old key!")])
    check("words that are also in the translations of the files: those that the script would find there, and not the "
          "names that are the same in both", found == {"Come"})
    if not shutil.which("node"):
        return
    script = adapter_webui.generate_script(words, only_whole=found)
    check("... they are translated only as they are", on_screen(base, "whole", script, [
        "Come", "Come?", "Ann: Come?", "Come 5", "Golden?"])["drawn"] == [
        "Vieni", "Come?", "Ann: Come?", "Come 5", "Dorata?"])
    for name, steps in {
        "a text written one letter at a time after what is in the page": [
            (("typed", "You have a long way to go."), "La strada \u00e8 lunga."),
            (("typed", "You have 12 coins"), "Hai 12 monete"), (("typed", "You have a dog"), "You have a dog")],
        "the parts of a text whose value is in a tag": [
            (("put", "You have |5| coins"), "Hai |5| monete"), (("put", "You have "), "You have ")],
        "a text that begins like the translation of the one before is another text": [
            (("put", "Golden"), "Dorata"), (("put", "Dorata is my name today"), "Dorata is my name today")],
        "what the game reads in the page and writes again is not translated twice": [
            (("put", "Stage 1"), "Stage Livello 1"), (("again", "Stage 2"), "Stage Livello 1|Stage Livello 2"),
            (("button", "Stage 3"), "Stage Livello 3"), (("put", "x|Stage Livello 1"), "x|Stage Livello 1")],
    }.items():
        seen = on_screen(base, "live", script, [s for s, _ in steps], LIVE)["drawn"]
        if seen != [e for _, e in steps]:
            print("   ", seen)
        check("live: %s" % name, seen == [e for _, e in steps])


# --- 3. a whole game --------------------------------------------------------------------------------------------------

CANVAS = """
function f(s){ s.split("\\n").forEach(l => ctx.fillText(l, 1, 2)); }
f("GAME OVER\\nPress SPACE to start"); el.textContent = "GAME OVER\\nPress SPACE to start";
"""


def test_lines(base):
    """The same text whole, in an element of the page, and one line at a time, on a canvas."""
    game = os.path.join(base, "lines", "Game")
    write(game, {**RUNTIME, "index.html": page("game.js"), "game.js": CANVAS.encode()})
    translate(game)
    if shutil.which("node"):
        script = packed.read(game, adapter_webui.SCRIPT_NAME).decode("utf-8")
        check("lines: drawn one by one", on_screen(base, "lines", script, ["GAME OVER", "Press SPACE to start"])[
            "drawn"] == ["[it] GAME OVER", "[it] Press SPACE to start"])
        check("lines: whole in an element", on_screen(base, "lines", script, [
            ("put", "GAME OVER\nPress SPACE to start")], LIVE)["drawn"] == ["[it] GAME OVER Press SPACE to start"])


GAME = """
const t = (s, ...v) => s.replace(/\\{(\\d)\\}/g, (_, i) => v[i]);
title.textContent = "Coins: " + coins;
log(`You bought the ${item} for ${price} coins.`);
hint.textContent = t("{0} hits left before the wall falls", hits);
box.innerHTML = "<h2>Rules of the game</h2><p class='a'>Draw a card</p>";
say("Welcome to the old cave, traveler");
score.textContent = "Score: " + (parseInt(score.textContent.replace("Score: ", "")) + 10);
button.textContent = button.textContent === "Pause" ? "Resume" : "Pause";
say("Pause the game"); say("Score: 0");
"""


def test_game(base):
    game = os.path.join(base, "whole", "Game")
    write(game, {**RUNTIME, "index.html": page("game.js"), "game.js": GAME.encode()})
    before = fingerprints(game)
    outcome, _, _ = translate(game)
    found = dictionary(game)
    check("game: texts with values and those written as HTML are in the dictionary", outcome.code == "OK" and {
        "Coins: {0}", "You bought the {0} for {1} coins.", "{0} hits left before the wall falls", "Rules of the game",
        "Draw a card", "Welcome to the old cave, traveler"} <= set(found))
    check("game: the pieces between the values are not texts of their own",
          not {"You bought the", "coins.", "Coins:"} & set(found))
    check("game: what its code reads in the page stays as it is, or it would not find it",
          not {"Score: {0}", "Score:", "Score: 0", "Pause"} & set(found) and {"Resume", "Pause the game"} <= set(found))
    if shutil.which("node"):
        with open(os.path.join(game, adapter_webui.SCRIPT_NAME), encoding="utf-8") as f:
            drawn = on_screen(base, "game", f.read(), ["Coins: 7", "You bought the lamp for 3 coins.", "Draw a card"])
        check("game: they are translated on the screen", drawn["drawn"] == [
            "[it] Coins: 7", "[it] You bought the lamp for 3 coins.", "[it] Draw a card"])
    script = packed.read(game, adapter_webui.SCRIPT_NAME)
    translate(game)
    check("game: translated again, the same script", packed.read(game, adapter_webui.SCRIPT_NAME) == script)
    check("game: Restore originals", restored(game, before))


REACT = """const Shop=({coins:n,lives:l})=>(0,o.jsxs)("main",{children:[(0,o.jsx)("h1",{children:"Lantern Shop"}),
(0,o.jsxs)("p",{children:["You have ",n," coin",n!==1?"s":""]}),
(0,o.jsxs)("p",{children:[l," potion",l!==1?"s":""," left in your bag"]}),
(0,o.jsx)("button",{children:"Start a new game"})]});"""


def test_react(base):
    game = os.path.join(base, "react", "Game")
    write(game, {**RUNTIME, "index.html": page("game.js"), "game.js": REACT.encode()})
    before = fingerprints(game)
    outcome, _, _ = translate(game)
    found = dictionary(game)
    check("React: the sentences are whole, and no word is without its plural", outcome.code == "OK" and {
        "You have {0} coins", "You have {0} coin", "{0} potions left in your bag", "{0} potion left in your bag",
        "Lantern Shop", "Start a new game"} <= set(found) and not {"You have", "coin", "potion"} & set(found))
    if shutil.which("node"):
        seen = on_screen(base, "react", packed.read(game, adapter_webui.SCRIPT_NAME).decode(), [
            ("nodes", ["You have ", "5", " coin", "s"]), ("set", [[1, "1"], [3, ""]]), ("set", [[1, "5"], [3, "s"]]),
            ("nodes", ["3", " potion", "s", " left in your bag"])], LIVE)["drawn"]
        check("React: they are translated on the screen, and again when they change", seen == [
            "[it] You have 5 coins", "[it] You have 1 coin", "[it] You have 5 coins",
            "[it] 3 potions left in your bag"])
    check("React: Restore originals", restored(game, before))


def main(base):
    base = os.path.abspath(base)
    os.makedirs(base)
    project.DATA_ROOT = os.path.join(base, "data_folder")
    automatic.PROFILES_FOLDER = os.path.join(project.DATA_ROOT, "profiles")
    for test in (test_reading, test_imported, test_encodings, test_screen, test_live, test_lines, test_sentences,
                 test_game, test_react):
        test(base)
    failed = [n for n, ok in OUTCOMES if not ok]
    print("\nRESULT: %d/%d checks passed" % (len(OUTCOMES) - len(failed), len(OUTCOMES)))
    return 1 if failed else 0


if __name__ == "__main__":
    if len(sys.argv) < 2:
        raise SystemExit(__doc__)
    sys.exit(main(sys.argv[1]))
