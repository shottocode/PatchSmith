# PatchSmith: technical details

*How PatchSmith works engine by engine, every check, the command line, the tests and how to add an adapter. To just use it, the [README](../README.md) is enough (in Italian: [LEGGIMI](../LEGGIMI.md)). Italian version of this document: [TECNICO.md](TECNICO.md).*

PatchSmith's source code is in English, interface texts and the keys of the saved data included. The files written by earlier versions, with Italian keys, are still read (`patchsmith/legacy.py`; at startup profiles, records and settings are rewritten with the English names, the original kept next to it as `.italian-keys`): see [CONTRIBUTING.md](../CONTRIBUTING.md). The other languages of the interface come from the files in `patchsmith/ui_language/`.

## Interface language

The program's texts are written in English in the code; every other language is a file `patchsmith/ui_language/<code>.json`:

```json
{"name": "Italiano", "flag": {"vertical": ["#009246", "#ffffff", "#ce2b37"]}, "texts": {"Create report": "Crea rapporto", "Engine: %s": "Motore: %s"}}
```

- Translation happens when the window shows a text: buttons, labels, titles, menus, dialogs and log lines. An entry with `%s`, `%d`... applies to every line of that shape (`"Translated %d of %d"` translates "Translated 400 of 1654"), and the pieces of text inside are translated in turn. Whatever is not in the file stays in English; the log saved on disk is in English.
- **Adding a language** (e.g. Polish): `python -I smith.py interface --create pl --name Polski --flag "{\"horizontal\": [\"#ffffff\", \"#dc143c\"]}"`. PatchSmith extracts from the code every text meant for the user and translates it with the local translator (the `%s`, `%d` placeholders are protected; entries already in the file are kept, so corrections made by hand are never lost). Then it is worth reviewing the window's texts by hand: machine translation gets single button words wrong most often. `test_ui_language.py` checks every file: no text missing, the placeholders in the same order, and the buttons called in the sentences as on the buttons.
- The flag is made of stripes (`{"vertical": [colors]}` or `{"horizontal": [colors]}`), or a 24x16 PNG image next to the file (`{"file": "pt.png"}`).
- At the first start the language is Windows' own if PatchSmith has it (today Italian, Spanish, Portuguese, French, German and Russian), otherwise English. The language chosen with the flag button is saved and used from then on.

## The easy way: the graphical interface

Double-click **`PatchSmith.exe`** (or `PatchSmith.pyw`, or run `python -I smith.py gui`). `PatchSmith.exe` is a small launcher with the program's icon: it opens PatchSmith with the installed Python (the newest from 3.10 up) and, if Python is missing, explains what to install. PatchSmith compiles it itself with the C# compiler that every Windows has (source: `patchsmith/launcher.cs`), without downloading anything: if it is missing, it appears the first time `PatchSmith.pyw` is opened. It can be pinned to Start or copied to the Desktop as a shortcut.

The window's icon (a hammer over a folder, the game's) is drawn by `patchsmith/icon.py`, with no downloaded files: `python -I patchsmith/icon.py` rebuilds the images in `patchsmith/icon/` (a PNG for every size and `PatchSmith.ico`) and `PatchSmith.exe`.

1. **Browse…**: choose the game's folder (the one containing its executable). Or **Installed games…**: a small window with the games installed by the stores, in alphabetical order, each with its store, and a search field (it also finds the store and the state: "gog", "translated"); double click, Enter or **Choose** puts the game's folder in the field. The third column says which games are translated (**Translated**), which got new files after the translation (**Game updated**) and which lost it because the game put its files back or was installed again (**Translation lost**): in the last two cases press **Analyze and translate**. It is read from the results of the after-play check, without writing anything; the translated games that no store lists are there too ("Other folder"), and those uninstalled (their program is gone, only PatchSmith's files are left) are not. Or drag the game's folder onto the window (`patchsmith/drop.py`); a shortcut on the Desktop, also Steam's, or the game's executable stands for its folder. The field can only be filled in these ways: it cannot be typed into, so no wrong paths.
   - The list (`patchsmith/gui_games.py`, `patchsmith/stores.py`) comes from what the stores write on the PC, read only and without network:

     | Store | Where it is read |
     |---|---|
     | Steam | `appmanifest_<appid>.acf` in all its libraries (`steam.installed_games`) |
     | Epic Games | `ProgramData\Epic\EpicGamesLauncher\Data\Manifests\*.item` |
     | GOG | registry `GOG.com\Games`, and the `goggame-<id>.info` files in the library of GOG Galaxy and in `GOG Games` |
     | Ubisoft Connect | registry `Ubisoft\Launcher\Installs`; the names from the list of installed programs |
     | EA app | registry `EA Games`, and the programs that EA's installer put in the list of installed programs |
     | itch.io | the receipts of its app in `%APPDATA%\itch\apps` (the default folder only) |
     | Xbox | `<drive>\XboxGames`, or the folder named in `<drive>\.GamingRoot`; only the games with a `MicrosoftGame.config` in a folder that can be changed |

   - Left out: add-ons (DLC), engines and tools, games not completely installed, folders that are no longer there, and what is in `WindowsApps`. The same folder appears once (Steam's data come first). A store with missing or damaged data does not hide the others.
   - If there are no games, the window says so: **Browse…** works for any game.
2. The languages usually need no change:
   - **From** is "Detect automatically": the program recognizes the game's language from its texts, offline. It looks at the script (Japanese, Chinese, Korean, Cyrillic…) and, for Latin-script languages, at the most frequent words. In a Unity game with several languages it starts from English, if the game has it.
   - **To** starts from the Windows language (Brazilian Portuguese for a Windows of Brazil, Latin American Spanish for one of Mexico, Argentina and the others: see "Translators", regional languages).

   The menus show names, for example "English (en)", and you can only choose from the list. A saved language no longer in the list goes back to the default one.
3. **Translator:** choose which one to use (see "Translators" below). The default is the **local translator**, even on a PC where it is not installed yet: next to it there is "to install" with the **Install…** button, which says for each model how much it downloads, how much free space it needs and how long it takes, and starts only after you choose one. There is no need to install it first: **Analyze and translate** reads the game, and proposes it only if there is something to translate. Next to it you choose the model: "Fast (1.8B)" or "Quality (7B)"; whoever downloaded the models of the versions before 0.8.0 also finds "Previous Fast (4B)" and "Previous Quality (12B, slower)". Without a suitable graphics card (graphics integrated in the processor, old cards or cards with less than 2 GB of memory) the local translator still works but uses the processor, even 10-20 times slower: the install window says so before downloading (and also warns with less than 8 GB of RAM), suggesting DeepL as an alternative. If you have not downloaded any model yet, PatchSmith suggests the one suited to your graphics card: Quality with at least 8 GB of video memory, otherwise Fast (the memory is read with the NVIDIA driver's `nvidia-smi`, from the Windows registry or from WMI; nothing is downloaded). After the install it translates a test sentence ("Start game") and the bottom line says whether it works, whether it uses the graphics card and how long it takes (if the test fails, a dialog explains why); if it only uses the processor, "slow: without a graphics card" appears next to the translator (installed and fast: no text). Free Google is labelled "unofficial" and, when you choose it, a dialog explains the blocks. For DeepL paste your key; for MyMemory you can give your email; for the AI service choose which one, paste its key and choose the model (**List models** asks the service which ones it has, **Check** tries key and model). Next to it you see whether the service is paused after a block.
4. Press **Analyze and translate**. Before starting, PatchSmith runs some quick checks (see "Before starting") and the **Stop** button interrupts at the first safe point: the translations made so far stay saved.
5. Start the game.

The other buttons:

| Button | What it does |
|---|---|
| **Try 20 phrases** | Translates a few phrases of the game with the chosen translator and shows them under the originals, before you decide to translate everything. Nothing goes into the game (see "Try 20 phrases" below) |
| **Fix translations…** | Opens the window with all the game's translations, search and the lists of texts worth checking (left untranslated, too long, suspicious…). Fix a line and press "Save and apply to the game": PatchSmith writes it into the game on its own (see "Fixing translations") |
| **Glossary…** | The terms you want translated your way in this game (see "The glossary" below) |
| **Shared translation…** | Puts the game's translation in one small file for whoever has the same game, or uses a file someone gave you (see "Giving a translation to someone else" below) |
| **Restore originals** | Puts back the original files, identical byte for byte. The translations stay saved: "Analyze and translate" brings them back right away, without translating them again (it only translates new texts, if a game update added some) |
| **Something wrong?** (bottom right) | You say what you see in the game, PatchSmith looks for the cause and offers the fix (see "Something wrong?" below) |
| **Create report** (bottom right) | Creates on the Desktop a zip to send to whoever helps you, without your keys (DeepL, AI services) and without the email (see below) |

**A newer version.** On opening, at most once a day, PatchSmith asks GitHub for the number of the latest release (`patchsmith/github.py`: one request to `api.github.com`, with nothing about the user, the PC or the games). If it is newer, a line at the bottom says so, with the **Update** button (see below) and **What's new**, which opens the release in the browser; **Don't check again** turns the check off (`"updates": false` in `settings.json`; the same button, or setting it to `true`, turns it back on). Nothing is downloaded or installed on its own; without a connection nothing is said. The environment variable `PATCHSMITH_UPDATES=0` turns it off too (the tests use it), and the command line never asks.

**Update** (`patchsmith/updater.py`, `patchsmith/update_swap.py`) starts only when you press it:

1. It downloads the zip of the latest release into `patchsmith-update/`, next to the program. Address, size and SHA-256 are the ones GitHub publishes for that release: a different file is discarded. The fingerprint protects from damaged or replaced downloads, not from someone who could publish releases in the project's place.
2. It extracts it there (a zip with unexpected files, for example among your data, is refused) and tests that the new version starts on this PC with its portable Python. Up to here nothing has changed: **Stop** or an error only delete that folder.
3. PatchSmith closes. A small program that runs on its own renames the old files away and the new ones into place (same disk: it takes a moment), then opens PatchSmith again. If a file is in use, everything goes back as it was and the previous version opens, saying why. If the PC is turned off halfway, the replacement is finished the next time PatchSmith opens; if a file is still in use then, PatchSmith.exe tries again for ten seconds.
4. PatchSmith says how it went and deletes `patchsmith-update/`.

Only the program's files are replaced: profiles, translations, settings, logs, downloaded components, compiled plugins and the files you added in `docs/`, `data/` and among the interface languages are not touched. It does not start while a game is open with PatchSmith's translator on, or with another PatchSmith window open: they use the same files. Who runs PatchSmith from the source code, or in a folder that cannot be written to, sees **Open the download page** instead.

**While it translates** the bar fills up, with how much is done and how much time is left next to it ("45% translated, about 25 minutes left"). The time comes from the speed seen on this PC in the last minutes, without the loading of the model, and it moves towards a new estimate a little at a time, so it does not jump at every group of texts (`patchsmith/progress.py`). In the phases without a count (engine detection, second attempts of the discarded texts, writing into the game) and after **Stop** the bar goes back and forth, as before. The log and the command line keep their line every 10%.

**At the end of every operation** a dialog says how it went, with buttons for the next step:

| Outcome | What the dialog says | Buttons |
|---|---|---|
| Translated | How to see the translation in the game (for Unity: ALT+T, and who translates new lines while you play; if there is no translator right now it explains so), how many texts are translated | OK, Start the game (`patchsmith/launch.py`: through Steam if the game comes from there, otherwise its executable; only when it is clear which one it is), Install the local translator (if new lines would stay untranslated) |
| Partly translated | How many texts stayed untranslated and why; what PatchSmith already retried on its own (see "Discarded texts and translations to redo") and the corrections made by hand that the game cannot display | Start the game, Show remaining, Fix translations (with the right list already chosen), Use/Install the local translator |
| Translation interrupted | The translator stopped (for example Google paused after a block): the translations made so far stay | Use/Install the local translator, Show remaining |
| The game is open | Nothing was touched, or the translations are ready but not written yet | Try again, Reapply |
| Some files could not be written | Which files and why (in use by another program, protected, disk full): the translations are saved, only the writing is missing. A file marked as read-only is written all the same, and stays read-only | Reapply |
| Game not supported yet | The reason in plain words (for example a 32-bit Unity IL2CPP game without text tables, tables without the source language, a binary catalog or a file checksum that cannot be removed) and that nothing was changed | Create report |
| Official language | The game already has Italian: choose it in its menu | Translate anyway (where possible) |
| Anti-cheat, translator not ready, locked files, wrong folder, nothing to do, already original | The reason and what to do | Install the local translator, Try again, Create report (where useful) |
| Unexpected error | The kind of error; the technical details are in the saved log | Create report |

**Try again** repeats the last operation on the game with the same choices; after installing the local translator, a report or an error in a window command it is not offered (they are unrelated to the game). **Use the local translator** appears if it is already installed and is not the chosen one: it selects it and repeats "Analyze and translate" with the same choices (also after "Translate anyway"); if it is not installed, the button is **Install the local translator**.

If the engine is not supported yet but there are files with text, PatchSmith proposes an **experimental** translation.

### Before starting: the quick checks

Before "Analyze and translate", "Restore originals" and "Reapply" (offered by the end-of-operation dialogs and by the after-play check: it rewrites the saved translations offline, without translating new texts) PatchSmith checks in a moment what you would otherwise find out only after minutes (or hours) of work. For every problem found a dialog explains what is going on, and the operation starts only if you choose to continue:

| What it checks | When | The dialog | Buttons |
|---|---|---|---|
| The game is open | always | Close it and press "Try again" | Try again (checks again), Cancel |
| The From/To languages | Analyze and translate | Language not recognized, or From and To are the same: choose from the list. A code outside the list can be used | OK, or Continue anyway / Cancel |
| The game folder is writable (a test file, removed right away) | always | Windows denies access: with the game in "Program Files" it explains how to move it (Steam: Move install folder) or to reopen PatchSmith as administrator; otherwise "Controlled folder access" or the antivirus. Nothing is touched | OK |
| Free space: at least 500 MB on the game's disk (for a packed web game, room for a copy of its archive) and 100 MB on the one with PatchSmith's data | Analyze and translate, Reapply | With a full disk the operation would stop halfway | Cancel, Continue anyway |
| An Unreal game that may ignore the translation (5.6 or later with IoStore) | Analyze and translate, the first time | The texts may stay in the original language; the game's files are not changed | Cancel, Continue anyway |
| The chosen online translator is paused after a block | Analyze and translate | Until when, and that the local translator has no blocks | Use the local translator (or Install the local translator), Continue anyway (only the translations already saved), Cancel |
| The same game is already translated in another folder (see below) | Analyze and translate, folder without translations | Which game it is and how many texts it has saved | Yes, reuse them; No, translate from scratch; Cancel |

"Use the local translator" selects it and starts again; "Install" installs it (with the test sentence) and then starts again on its own, if the test sentence works (if not, a dialog says why). While one of these dialogs is open, the after-play check at opening waits: the operation you choose starts anyway.

**The local translator still to be installed** (`patchsmith/gui_install.py`). It is not a question before starting: the game is read first. If it is not supported, or already has your language, nothing is downloaded. Otherwise PatchSmith stops before changing the game (in Unity also before installing BepInEx) and a dialog says how many texts there are and, for each model, the download, the free space needed and the time for this game: "Install Quality (7B)", "Install Fast (1.8B)", Cancel. The first one is the one suited to the graphics card; the Quality model is not offered to a card with less than 6 GB, nor a model that does not fit on the disk. After the install the translation starts by itself.

**Try 20 phrases** (`patchsmith/trial.py`, `patchsmith/gui_trial.py`) reads the game as "Analyze and translate" does and stops at the first text to translate. There it takes 20 texts, spread from the beginning to the end of the game: 16 sentences and 4 short texts (menus, names), without numbers, codes, texts over 200 characters, or the same text with another number. For the same game they are always the same ones, so you can compare two translators or two models. A window shows each original with its translation below, how many texts the whole game still has to translate and how long they take, at the pace just measured; **Translate the whole game** starts from there.
- Nothing is written into the game: the functions that would do it refuse during a trial. No translation is saved: the profiles and the memory are read and written in a temporary copy, thrown away at the end, so they stay as they were also if you close PatchSmith halfway. (What PatchSmith has read in the data of an Unreal game without language files is kept, because reading it takes minutes.) The glossary and your corrections are used as in a real translation.
- Only the open game and the languages are checked before starting. If the game already has your language, the window says it without activating it.
- With an AI service the amount asked before starting is that of the 20 phrases.
- In a web game with encrypted texts there is nothing to try: PatchSmith sees them only while you play. In a Unity game the phrases are those found in its files.
- From the command line: `python -I smith.py auto <folder> --try`.

**After Stop.** If some texts are already translated, a dialog says how many and asks whether to put them in the game at once ("Put them in the game", "Not now"). The others stay in the original language, and "Analyze and translate" resumes from there. During translations, installations and checks the PC does not go to sleep (`system.stay_awake`; the screen can turn off).

**The same game in another folder.** If you copy, move or reinstall an already translated game, the new folder has no translations: PatchSmith recognizes the same game (same Unity product, same Steam game, an executable with the same name, or failing that the same folder name) and proposes to **reuse its translations**, in the same language. If the previous folder still exists (a copy), the new profile starts with a copy of the memory (your corrections too), of the glossary, of the shared translation you received and of the names not to translate: only the missing texts are translated. If it no longer exists (game moved), the old profile moves to the new folder. To recognize a moved game the profile remembers its data (`identity`); profiles from earlier versions are recognized by their folder, if it still exists, or by name.

### Fixing translations

**Fix translations…** opens a window with all the translations of the chosen game: on the left the original text, then the translation and the problem found; for games that reveal how much room their texts have (GameMaker with line breaks) also the "Limit" column: longest line of the translation / characters that fit in the game. For Unity the translation is the one the game really shows (XUnity's cache), including the lines translated while you played.

- **Search** finds a text in the original or in the translation (case-insensitive).
- **Show** picks the list, with how many texts it has:

  | List | What it contains |
  |---|---|
  | Left untranslated | texts without a translation (also those the translator discarded) and translations identical to the English; for Unity cache lines like `Open the door=Open the door` |
  | Too long | texts that overflow their room: in games that reveal it (GameMaker with language files) the longest line among the game's versions, measured as the game writes it; in the others, short labels (up to 3 words) that became at least twice as long as the original; and labels that PatchSmith already asked shorter without success (see "Letters the fonts lack and labels that are too long") |
  | Not written to the game | translations the game could not display (characters its fonts lack, a shape different from the original), with the reason |
  | Using numbers or placeholders | texts with numbers or codes like `{0}`: first those where they do not match |
  | In another language | translations in another language, or copied from an official translation in another language |
  | Suspicious | saved translations that fail the checks, lines translated while you played without all the checks, a word that became a sentence, a button with an infinitive verb ("Esportare" instead of "Esporta") |
  | Fixed by hand | your corrections |
  | From a shared translation | the translations that came from a file someone gave you, with the button to take them out (see "Giving a translation to someone else") |

- Choose a line and fix the translation in the box below. While you type PatchSmith shows the length (and how much room there is in the game) and warns if a placeholder is missing or extra, or if numbers or lines differ from the original. Below it also shows the line's full problem.
- **Save and apply to the game** saves the corrections (all together) and closes the window; then PatchSmith writes them into the game on its own, like "Reapply" (checks first: if the game is open, close it and press "Try again"). An empty translation is not saved; with a placeholder that does not match PatchSmith asks whether to save anyway. Closing the window with unsaved corrections asks whether to save them.
- Corrections go into the game's memory with the same lock as the live translator (the file always stays valid); `.automatiche.json` keeps the machine translation (so they are recognized and PatchSmith never touches them again; for a text that was not there, the previous one, or an empty entry if it had stayed untranslated); they leave the list of untranslated texts, and short texts go into the shared memory of all games. For Unity the XUnity cache line is replaced only with the game closed: until it is written it stays in `memory/<game>.<language>.da_scrivere.json`, and it is written by "Try again" (with the game closed), the next "Reapply" or "Analyze and translate" or, if you pressed nothing, by the after-play check the next time PatchSmith opens. If that line was changed by hand in the file in the meantime, it is left as it is.
- **Re-translate selected…** re-translates the chosen lines (Shift or Ctrl to choose more than one) with new requests every time you press it, so the translation can come out different, also for lines fixed by hand. With the local translator you choose the model (Fast or Quality, among those downloaded). If the new translation fails the checks, the previous one stays. Then it writes them into the game.
- **Open the file (advanced)** opens the translations file as before; if Windows has no program for that file type, with Notepad. If the translations file is damaged (for example edited by hand with a mistake), the window does not open and says so, offering to open the file.
- **Keyboard:** Ctrl+F searches; Enter (or F2) from the list goes to the translation; Ctrl+Enter confirms and moves to the next line; Esc undoes the line's edit (from the list it closes the window); Ctrl+S saves; Alt+arrows (or Ctrl+PgDn/PgUp) change page; Ctrl+A selects all the lines of the page. The list shows 300 lines per page, so it stays fast even with tens of thousands of texts.

In the end-of-operation dialogs, with texts left untranslated, translations the game cannot display or labels that are too long, there is the **Fix translations** button, which opens the window already on the right list; it is also in "Show remaining".

### The glossary

**Glossary…** opens the terms of the game in the chosen folder, for its language: "Slime" = "Melma" in Italian, or a term that stays as it is. Only you fill it in. It is saved in `memory/<game>.<language>.glossary.json`, and follows the game if you copy or move it. The game must have been translated once.

- A text that is only the term gets your translation at once, with any translator, with the capitals of the text.
- A term that stays as it is, is protected in the sentences too, with any translator, like the game's names.
- Inside the sentences the other terms go to the local translator and to the AI services as an instruction. If the answer does not have the term (plurals, articles and accents do not count) the line is asked once more; then the translation is kept, and "Fix translations" shows it with the reason. Google, DeepL and MyMemory do not take instructions: with them the sentences do not change.
- When you save a change, PatchSmith says how many machine translations do not respect the glossary and can redo only those at once (**Re-translate now**); otherwise the next **Analyze and translate** does, once for each version of the term. What you fixed by hand is never touched. For Unity games this includes the sentences met while playing.
- A term with a capital letter ("Hope") is looked for only with the capital letter; one in lowercase in any way. Whole words only, except in Chinese, Japanese and Korean.
- The translations that depend on your glossary do not go into the memory shared among the games.

**The main character** is a choice in the same window: a woman, a man, or not specified (as before). In English "You look tired" is the same for everyone, in Italian it is "Sembri stanca" or "Sembri stanco". It is there for the languages where the words change: Italian, Spanish, French, Portuguese, Romanian, Russian, Ukrainian, Polish, Czech, Greek, Hebrew, Arabic and Hindi.

- Only the sentences said to someone count ("you", an order, a greeting). For those the main character says ("I'm tired") see the characters, below.
- The local translator is asked two more times for each of these sentences, as said to a woman and as said to a man; from the answer only the words that change with the gender go into the normal translation (`main_character.py`). If those words are not in the normal translation, the whole sentence is taken from the answer; in doubt the normal translation stays. If nothing changed, a sentence in English is asked again with a name in front ("Maria, …" and "Marco, …"): this also changes words that the first question left masculine ("da solo", "sei pigro").
- If the sentence already has a translation, that is the starting point: with the local translator only the words for your character change. The AI services receive the choice as an instruction and translate the sentence again, so the rest of it can change too. Google, DeepL and MyMemory do not take instructions.
- With the Fast model, out of 36 sentences written for the test 34 came out right for a woman (7 without the choice) and 31 for a man. Out of 110 sentences of a real game, never used before, it changed 16: 12 right, 2 wrong and 2 only said in another way; about 6 more stayed masculine. It can make mistakes: "Fix translations" corrects them.
- After a change, only the machine translations of these sentences are redone, at once or at the next **Analyze and translate**; what you fixed by hand is never touched. If instead you ask to re-translate, for example with the Quality model, the sentences are really translated from scratch. They do not go into the memory shared among the games. The choice is in `memory/<game>.<language>.character.json` and follows the game if you copy or move it.

**Characters** is the tab with who speaks in the game, those with more sentences first. It is there in the games that write who says each sentence, which are Ren'Py, TyranoScript and RPG Maker (in MZ the name field; in the others the `\n<Name>` codes of the plugins), and in the same languages. Choose one or more characters and say who they are: a woman, a man or the main character. Then "I'm tired" said by her becomes "Sono stanca". PatchSmith guesses nothing from the names.

- The sentences that count are those where who speaks says something of themself. In English they are the ones with "I", "me", "we" and the like, thanks, apologies and sentences of a few words; in the other languages all of them. A sentence said by more characters counts only if they are all the same; a line that is in the messages of two characters is asked for each of them.
- The local translator is asked as above: a woman or a man speaking about themself or, if the sentence is also said to someone, speaking to that person. So who speaks and who listens each change their own words.
- With the Fast model, out of 36 sentences written for the test 32 came out right for a woman and 35 for a man. Out of 110 sentences of a real game, said by women, it changed 4, all of them right, and one stayed masculine: in the others there was nothing to change. In a small TyranoScript game, with all the characters as women, it checked 226 translations in two minutes and changed 14: 11 right, one said in another way and 2 doubtful.
- The names and the sentences are in `memory/<game>.<language>.speakers.json`: they are updated at every **Analyze and translate** and, for a game translated before 0.10.0, when you open the glossary (`speakers.py`).

**To check** is the tab with the terms that the translations of this game call in different ways, for example "relic" translated "reliquia" in 20 texts and "oggetto" in 10. Choose one to see a sentence for each word used; press a word (or write another one), correct it if needed, and **Add or change** puts it in your terms. Nothing enters the glossary without you: in our tests a glossary filled in by the program also repeated the wrong words everywhere.

- `terms.py` compares the originals with the translations already saved, without asking any translator. The terms are the names and labels of the game that also appear inside other texts, the words with a capital letter inside a sentence and, in English, the nouns that come back often. Which word of a translation stands for a term is learned from all the texts of the game together (statistical word alignment, IBM model 1). Plurals and endings count as the same word.
- A term is listed if it is in at least four different texts and no word covers more than 85% of them. The first ones are those with more texts to change; at most 60 are shown. It takes about a second for a game with 20,000 short texts, in the background.
- It is a list to look at, not a list of mistakes: "light" can rightly be "luce" in one place and "leggero" in another. If a word has two meanings, leave it out of the glossary.
- Not available when the original or the translation is in a language written without spaces (Japanese, Chinese, Thai).

### Giving a translation to someone else

**Shared translation…** has two choices.

**Export translation…** writes `<game>.<language>.patchsmith` from the game's saved translations (corrections included; for Unity also the lines of XUnity's cache). The file is a gzip of JSON lines: one about the file (format, version of PatchSmith, name, engine and Steam appid of the game, languages, number of texts, salt), then one for each text.
- Instead of the original there is a **fingerprint**: 128 bits of the SHA-256 of the text (accents in one form, line breaks and outer spaces evened out) with a salt that is different in every file. It recognizes a text in a copy of the game, and does not give the text back. Someone who already knows a text can check whether it is in the file.
- A text that stays as it is (a name) has the fingerprint only.
- Left out, and counted in the dialog at the end: translations that whoever receives them could not use (see the checks below), and those with an e-mail address, a path or one of the user's names (Windows account, PC, Steam accounts). Names that are in the game's own files stay, except in the engines where texts are also collected while playing (Unity, Godot, web games translated live), where they may be the player's: there all the texts with that name are left out.
- The file is written with a temporary name, read back, and only then takes its name.

**Use a shared translation…** reads the first line, refuses another language, asks once more if the game seems another one (different Steam appid, or no similar name), then starts **Analyze and translate** with the file.
- The received translations go in `memory/<game>.<language>.received.json`. They take the place of the machine translations already saved; the corrections made by hand stay. Those saved by very old versions, which did not note which ones were corrected, stay too.
- Every engine then looks there first (`Project.translate_texts`), before the memory of all the games and the translator. The outcome says how many of the game's texts the file has and how many were refused. Your glossary comes first: a line of the file that does not respect it is translated again, with the translators that take instructions.
- Without a translator ready (the local one not installed, or no key), the file's texts go in the game and the others stay in the original language. The same if you say no to the cost of an AI service.
- The texts not met yet stay in `received.json`: they are found after an update of the game, and by the translator started by the game (Unity, live web games), which looks there before asking a translator.
- They count as machine translations of this game (so "Fixed by hand" stays true) and never enter the memory of all the games. `memory/<game>.<language>.from-shared.json` notes them with what was there before: **Fix translations** has the list "From a shared translation" and the button **Remove the shared translation…**, which puts the previous translations back (or takes them out, also from XUnity's cache) and writes the game again. "Re-translate everything" leaves them alone; "Start over" sets them aside with the rest.

The file comes from strangers, so nothing in it is run or used as a path (`patchsmith/shared_translation.py`):
- limits on the file (32 MB), on its unpacked content (128 MB, checked while unpacking), on the texts (500,000) and on each line and translation; types, languages and counts checked; a file that is cut, damaged or of a newer format is refused as a whole;
- a translation is used only if it passes the checks of the saved translations (length, numbers, line breaks, language) **and** has exactly the codes of the original: a tag, a placeholder, a command, a link or an address that the original does not have is refused. In Ren'Py this includes every square bracket;
- PatchSmith cannot tell a bad or offensive translation from a good one: the dialog says so before starting.

Limits: a text that changed even by one letter in another version of the game is not recognized; two texts that differ only in the outer spaces share one translation; for the web games translated live the outcome does not say how many texts the file covers (they are only known while playing).

### Letters the fonts lack and labels that are too long

Two things that used to show up only while playing, PatchSmith now checks on its own, for every engine.

**Letters the game's fonts cannot draw.** In their place the game would show a little box (or nothing, or with XNA it would crash). PatchSmith does not block the translation: it only replaces those letters with the closest one the font has (`è` becomes `e'`, `ò` becomes `ó` if the font has it, otherwise `o'`; typographic quotes and dashes become plain ones). A translation that cannot be fixed this way (for example with an emoji) stays in the original language, goes into the "Not written to the game" list and, if PatchSmith wrote it, is redone without those characters at the next translation. In the memory the translation stays the real one: the adaptation only applies to that game.

| Engine | How it knows which letters the fonts have |
|---|---|
| GameMaker, XNA/MonoGame | it reads the game's fonts (as before) |
| Unity Localization (text tables) | it reads the game's TextMeshPro fonts, in the bundles and in the `_Data` files. A letter is fine if at least one font can draw it (TextMeshPro looks for the ones missing from the other fonts); a "dynamic" font counts with every letter of its `.ttf` file. If it cannot tell (no TextMeshPro font, dynamic fonts without their `.ttf`, Windows fonts) it limits nothing. The first time on a big game it can take up to a few minutes (SWORN: 8 seconds); then the result stays in `memory/<game>.unity/font.json` until the game's files change |
| Unity with XUnity | while playing: PatchSmith turns on in BepInEx's log (`BepInEx.cfg`, `[Logging.Disk] WriteUnityLog = true`) Unity's messages, where TextMeshPro writes every letter it does not find (*"The character with Unicode value è was not found in the [...] font asset"*). The after-play check reads them (also from `Player.log`) and fixes them (see the table below) |
| Unreal | the letters of the game's official translations in Latin-script languages (French, German, Spanish...): if they use them, the font has all the common accented letters (also `ì` and `ò`). Without official translations with accented letters it limits nothing |
| Web | no limit: the browser uses Windows' fonts |

**Labels that are too long.** After translating, PatchSmith looks at the short labels (up to 3 words: buttons, menu items) it translated automatically. One is too long if it goes beyond the room it usually has:
- if the game has official translations of that text (or, in GameMaker, the width of its lines): more than 1.3 times the original plus 2 characters and more than the longest official translation;
- otherwise: at least twice the original and 7 more characters (`Credits` → `Ringraziamenti`, `Slider` → `Dispositivo di scorrimento`). In the memories of the games already translated these are 3-8% of the labels; the 1.3 rule alone caught 15-30%, even the ordinary `Statistiche` and `Combattimento`.

With the **local translator** labels that are too long are requested again, once, giving the maximum number of characters: the shortest translation that passes the checks is kept (`Credits` → `Crediti`). Those still too long, and with the other translators all of them, go into the **"Too long"** list of "Fix translations", with the original text, and the end dialog says so. (An AI service is told the room of each label from the start; DeepL, MyMemory and Google know nothing of a maximum length.) Labels noted with an online translator are requested shorter (once) at the first translation with the local translator; with the local translator, "Re-translate" on an item of the "Too long" list also requests it with its room. Your corrections by hand are never touched.

### After playing: the automatic check

After a session the game leaves traces on disk: the Unity and BepInEx logs, the crash folders, the new-lines translator's journal, files an update put back to the original. **When you open PatchSmith** the program looks (only at the files' dates, in a moment) at which translated games have new traces since the last check and checks them on its own, in the background: the result appears in the window's log. Only if there is something to do, the **Last session details** and **Re-translate N phrases** buttons appear at the bottom of the window (to the left of "Create report"). The check at opening only does the quick things on its own (crashes, configuration, new-lines translator, files put back by the game); it leaves the journal's lines to re-translate to the **Re-translate N phrases** button (or "Re-translate the phrases" in the Details): re-translating them would mean loading the local translator or waiting for Google's pauses with the buttons frozen. If you already started another operation in the meantime, the check starts on its own as soon as it ends (the log says so). From the **Details** dialogs the buttons ("Restore originals", "Reapply", "Create report"...) apply to the game of that dialog: the chosen folder becomes its folder. From the command line: `python -I smith.py check <folder>` (without a folder: all games); with `--dry-run` it says what it would do without touching anything.

Only the traces that arrived **after the last time PatchSmith wrote into the game** count (install, Reapply, a correction): a crash from before the correction no longer counts. Unity's log and crash folders are the same for every copy of a game: a log only counts if it belongs to the right copy (the game's path written inside: `Mono path[0]`, or `Discovering subsystems at path` in IL2CPP games). Of very large logs (over 2 MB) the beginning and the end are read. After a PatchSmith update, Unity games are checked again once at opening, to bring them to the new version's configuration.

| What it finds | What it does on its own |
|---|---|
| Unity: the game closes at startup while BepInEx starts (crash inside `Application:.cctor`, or `LogOutput.log` without "startup complete") | BepInEx starts later, at the first MonoBehaviour, with any Unity version. If the game closes **even after**, with a real crash (a Unity crash folder with BepInEx in the stack, or a crash in the Windows log), it proposes "Restore originals" (it does not do it on its own): the game probably does not accept mods. An incomplete `LogOutput.log` without a crash (for example the game closed while loading, with BepInEx already starting at the first MonoBehaviour as in Unity 6 games) is just for your information |
| Unity IL2CPP: BepInEx 6 could not prepare itself for the game, which starts without the translation | If this version of PatchSmith has a newer BepInEx 6 that can read the game, and the folder has no other mods, it proposes "Analyze and translate", which replaces it and keeps the translations. Otherwise it proposes "Restore originals" and a report |
| Unity: the new-lines translator stopped (XUnity with Google giving errors, "Failed:", the anti-spam check, too many errors in a row) | It puts PatchSmith's translator back in the game. If it already was PatchSmith's, the remaining lines are re-translated from the journal; with no translators available it proposes "Install the local translator" |
| Unity: new lines are requested from Google by XUnity (or by nobody), for example in a game translated with an old version; Google may be paused | It hands them to PatchSmith's translator. If no translator is available right now, it proposes "Install the local translator" |
| Unity: installed with a different version of PatchSmith, XUnity or BepInEx configuration changed (for example an XUnity test option turned on, or Unity's messages not written to BepInEx's log) | It puts back this version's configuration and writes the version in the manifest |
| Unity: PatchSmith's translator cannot start (Python or PatchSmith moved, the plugin writes that something was missing) | It rebuilds the plugin and its command |
| Unity in Arabic, Hebrew or Hindi: the plugin that writes them is missing (for example in a game translated before 0.6.1) | It adds it. If it is there but did not start in the last session, it says so and proposes a report |
| Unity: the translation's install was interrupted halfway | Nothing on its own: it proposes "Restore originals" and then "Analyze and translate" |
| Unity: installed files are missing (for example removed by the antivirus) | It puts them back from the components already downloaded; if they go missing again it proposes "Reapply" and a report |
| Unity (also Unity Localization, from `Player.log`): letters of the translations the game's fonts cannot draw (TextMeshPro warnings) | It notes them in the game's profile (`missing_chars`): from then on every translation written into the game, also by the new-lines translator, replaces them (`è` → `e'`, only with plain letters). It fixes those already written right away: with XUnity the cache lines written by PatchSmith (those changed by hand stay, and it tells you), with Unity Localization with "Reapply". Letters found only in the game's texts, not in the translations, do not count |
| Unity: journal lines left untranslated or translated without all the checks while you played, lines translated but not saved | Lost lines go back into the memory right away. The others stay to do at opening, with the **Re-translate N phrases** button; with that button or from the command line they are re-translated with the chosen translator and put into XUnity's cache (a temporary line is only replaced if it is still the journal's: your corrections stay). The next "Analyze and translate" retries them too. If the chosen translator is the local one and it is not installed, the dialog proposes "Install the local translator" |
| Unity: corrections made in "Fix translations" with the game open and not written yet (you did not press "Try again") | It writes them into XUnity's cache, without reinstalling anything. A line changed by hand in the file after the correction stays as it is |
| Temporary files left in the memory by an interrupted save | It removes them |
| Games with translated files: the game put back its original files (update, Steam file verification), or removed the added language; Unity Localization: an update put the checksum check back in the bundles' catalog | "Reapply" on its own (for GameMaker it also puts the added language back in the options: the game had changed it) |
| Unreal, XNA, Godot, Ren'Py, gettext catalogues: the files PatchSmith had added are no longer in the game (for example after an update) | "Reapply" on its own |
| Games with translated files, Unreal, XNA, Godot, Ren'Py, gettext catalogues: the game was updated with new texts | It proposes "Analyze and translate" |
| GameMaker: another language is chosen in the game's options | It just tells you: it may be your choice |
| Ren'Py: the game left an error page (`traceback.txt`, `errors.txt`) after the translation was added | It proposes "Restore originals", and says whether the error is in the translation files |
| Unreal: the game's log says the translation pak was not loaded, or that another language is chosen | It tells you, with the report or the language to choose |
| Other engines: the game closed suddenly (Windows Application log, events 1000 and 1026) | It proposes "Restore originals", which asks for confirmation |

The rules of the automatic fixes:
- **only with the game closed**: if the game is open nothing is touched and nothing is written, not even the result; it retries at the next check;
- **only once per trace**: every attempt stays in `profiles/<game>.controllo.json` with the date and how it went; if the problem comes back, it stays "to do" with the right button and the report;
- **reversible**: they only touch PatchSmith's files in the game (BepInEx and XUnity configuration, plugin, translations cache) and the memory, or put back the saved translations; "Restore originals" removes everything as always;
- **never the game's saves**;
- everything ends up in the log (`logs/...-controllo.log` for the check at opening) and in the **Details** dialog.

If PatchSmith is updated while its window is open, at the next operation a warning says to close and reopen it (otherwise the old code would still be used).

### Something wrong?

**Something wrong?** asks what you see in the game of the chosen folder. With the game closed, PatchSmith first runs the check above; if that explains what you see, the window says what it found and fixed. Otherwise (`symptoms.py`):

| What you see | What PatchSmith does |
|---|---|
| The game is still in its original language | It puts the translation back ("Reapply") and says how to see it, with the language to choose in the game if it is needed; in GameMaker games with an added language it chooses it in the options. For Unity games it says if the game has not been started from this folder since the translation. If the translation is in another copy of the game, it says where |
| Some phrases are not translated | It says how many are left, what it cannot read in this game and whether the translation while playing is off; it offers "Analyze and translate" and "Fix translations" |
| Some phrases are wrong, or too long | It opens "Fix translations" |
| A name, or the gender of a character, is wrong (only the name, for the languages where the words don't change) | It opens the "Glossary" |
| Some letters are missing, or show as squares | It offers to write the translations without the letters that the game's own texts do not have (`è` → `e'`, `ß` → `ss`), in every engine and also later (`missing_chars` in the profile); the saved translations stay as they are, and the same window puts the letters back. For a language that has no common letters, such as Russian in a game without them, it says so |
| The game doesn't start, or closes by itself | It looks for the crash in the logs of Unity and Windows, and offers "Restore originals": if the game still closes, it is not the translation |

**Logs and report.** The log of every operation is also saved on disk, in `logs/` (one file per operation, `YYYYMMDD-HHMMSS-<game>.log`; the last 30 are kept), with the technical details of unexpected errors that the window does not show. **Create report** puts in a zip on the Desktop:
- the logs of the last 5 operations on the game and the latest of each general log (window errors, local translator install, check at opening, update of PatchSmith), the profile, the settings **without your keys (DeepL, AI services) and without the email**, the translators' state;
- the engine detection, PatchSmith's manifests in the game, the list of the game's files that were changed and PatchSmith's version;
- the game folder's files in short (`files.txt`): how many and how big by extension and by folder (two levels), and the 20 largest files with their first 16 bytes, the signature of the format (`UnityFS`, `PK`, `GDPC`...). Only names, sizes and signatures: it is what is needed to recognize an engine PatchSmith does not know yet;
- the list of texts left untranslated with the reason (`memory/<game>.<language>.problemi.json`), the corrections not yet written into the game (Unity: `<game>.<language>.da_scrivere.json`) and the letters the game's fonts can draw (Unity Localization: `font.json`);
- the result of the after-play check (`profiles/<game>.controllo.json`: traces seen, fixes tried and how they went);
- for Unity: `BepInEx/LogOutput.log`, the XUnity and BepInEx configuration, the translator's startup state (`BepInEx/patchsmith-servizio-stato.txt`), the end of the live translator's log and journal, `Player.log`, `Player-prev.log` and the `Player.log` of the last crash;
- for Unreal: the game's log (`%LOCALAPPDATA%\<project>\Saved\Logs\<project>.log`), from which the after-play check tells whether the translation pak was loaded and which language is chosen.

No game files and no saves. If a key or the email had ended up in a log (even inside a web address), in the report they become `<removed>`; your Windows user folder becomes `%USERPROFILE%`. If the Desktop is not writable (for example with Windows' "Controlled folder access"), the report goes in the `logs/` folder and the dialog says where.

## From the command line

```bash
python -I smith.py auto "D:\Games\MyGame"
```

This command does everything automatically: it detects the engine, finds the texts, translates and applies. The Italian names of commands and options from before (`traduci`, `--forza`...) still work.

| Command | What it does |
|---|---|
| `python -I smith.py detect <folder>` | Recognizes the engine and the suggested route |
| `python -I smith.py auto <folder> --try` | Translates only 20 phrases and shows them, without writing into the game |
| `python -I smith.py auto <folder> --shared <file.patchsmith>` | Uses a translation of the game made by someone else, then translates the rest |
| `python -I smith.py export <folder> <file.patchsmith>` | Puts the game's translation in a file for whoever has the same game (without the game's own texts) |
| `python -I smith.py scan <folder> --name my-game` | Creates the profile to check by hand (for RPG Maker, TyranoScript and packed web games use `auto`) |
| `python -I smith.py translate my-game` | Translates the missing texts and applies them |
| `python -I smith.py apply my-game` | Reapplies from the memory, offline |
| `python -I smith.py restore my-game` | Puts back the originals; also accepts the game's folder, and also restores the language set by PatchSmith |
| `python -I smith.py status my-game` | How many texts are translated, with examples |
| `python -I smith.py package` | Builds the release package (see "Release package") |
| `python -I smith.py check <folder>` | After-play check (see above); without a folder all games, `--dry-run` fixes nothing. Exits with 0 if nothing is left to do, 2 if something is left (also a fix postponed because the game is open, or not done with `--dry-run`), 1 for an error |

Useful options:
- `--from` and `--to`: the languages. `--from` defaults to `auto` (language detected from the texts), `--to` to the Windows language. They accept codes (`en`) or Italian names (`inglese`);
- `--backend locale` / `deepl` / `mymemory` / `google` / `ai`: the translator to use. If you do not give it: the local one; if it is not installed, the error gives the command to install it. The DeepL key, the MyMemory email and the local model are read from `settings.json` (the interface saves them) or from the variables `PATCHSMITH_DEEPL` / `PATCHSMITH_EMAIL` / `PATCHSMITH_MODEL` (`1.8b` or `7b`). The same for the AI service (`ai`): `PATCHSMITH_AI_SERVICE`, `PATCHSMITH_AI_KEY`, `PATCHSMITH_AI_MODEL`, `PATCHSMITH_AI_ADDRESS`;
- `--accept-cost` (for `auto`, `translate` and `check`): with `--backend ai`, accepts what the service will charge without the question in the console. How much is going to be sent is written anyway;
- `python -I smith.py local`: state of the local translator and, if it is not installed, the model suggested for your graphics card; `--install 7b` (or `1.8b`, or both) downloads and installs it, then translates a test sentence (exits with 2 if the test fails);
- `python -I smith.py services`: state of the translators (pauses after a block); `--reset google` turns it back on (for a disabled translator the list says so too);
- `--backend fake`: technical test offline, prefixes `[it]` to the texts. Only available from the command line, not in the graphical interface;
- `--force` (for `auto`): also tries with engines that are not supported;
- `--regenerate`: recreates the profile from scratch.

Messages talk about the interface's buttons; when there is a command to fix something (for example installing the local translator), the command line writes it under the error. The exit codes stay the usual ones: 0 done (also when the game already has the official language), 2 partly done, nothing to do or not possible, 1 error.

**Where your data lives.** Profiles (`profiles/`), translation memories (`memory/`, with the machine translations, the texts with problems, the origin of the shared memory, the corrections to write into XUnity's cache, your glossaries, the shared translations you received and, in `memory/unreal/`, the texts found in the data of the Unreal games), settings (`settings.json`), translators' state (`services.json`), languages that were set (`languages/`, `configurations/`), copies of saves (`save-backups/`), logs of the operations done from the interface (`logs/`) and the result of the after-play check (`profiles/<game>.controllo.json`) live next to the program. With the environment variable `PATCHSMITH_DATA` they go into another folder; the program and the downloaded components (`components/`) stay where they are. The automatic tests use it so they never touch the real data. **A new version extracted into another folder** starts without data: at its first start it copies there the data of the copy used last, logs excluded, and says so in the window (`patchsmith/other_copy.py`). Nothing in the other folder changes. Each copy with translations notes its folder in `%LOCALAPPDATA%\PatchSmith\local-translator.json`; the versions before 0.7.2 are found through their local translator, whose folder is noted there too, or in the folders next to the new one whose name starts with "PatchSmith". The copy used last is the one whose profiles or translation memories were written last. The Unity games' live translator is started by the game, which normally does not have the variable: it uses the data next to the program. Development versions before 0.1.0 used Italian names (`profili`, `memoria`, `registri`, `salvataggi`, `configurazioni`, `lingue`, `componenti`, `impostazioni.json`, `stato_servizi.json`): at startup PatchSmith moves them to the new names on its own, without copying or deleting anything (a folder in use stays where it is and is used until it can be moved), and a game translated earlier that asks for the profile with the old path finds it.

## How it works

1. **Detection.** It uses SteamDB's rules on file names (about 125 engines, MIT license), checks the first bytes of files (Godot `.pck`, GameMaker `data.win`, KiriKiri `.xp3`, Ren'Py `.rpa`, `UnityFS`...) and recognizes web frameworks inside Electron/NW.js. Every engine gets a score with the evidence. It also reports anti-cheats: a game that has one is refused once, whatever its engine, before any adapter looks at its files (only the game's own official language comes first, because it is just a setting; not even that for Kingdom Hearts, where it would change the executables). It recognizes **games made for a console** and run on the PC by an emulator or a port (Xbox `.xbe`, Xbox 360 `.xex`, PlayStation `SYSTEM.CNF` and the disc's serial such as `SLES_531.92`, PSP `EBOOT.PBP`, PS3/PS4/Vita `PARAM.SFO`, GameCube/Wii `.dol`, Wii U `.rpx`, Switch `main.npdm`/`.nsp`, 3DS, DS, Game Boy, N64, NES/SNES): if no PC engine is found, PatchSmith says so and stops before looking for texts, because the readable files would be the emulator's or the port's, and the game's texts are in its own formats. A PC game with console games inside (e.g. a collection made with Unity) stays a PC game. It opens the **web games packed in one archive** (Electron's `resources/app.asar`, NW.js's `package.nw` or the zip appended to its executable; see "Packed web games"). If the archive is protected or damaged, or the `.ks` files of a TyranoScript game are encrypted, the outcome is "not supported" with that reason, even when there are other readable files next to them (a launcher, a manual): those are translated only if you ask for the experimental translation, and the outcome is then "partially translated". With both `resources/app.asar` and a `resources/app` folder it looks at which one that Electron starts (the archive since version 15); an archive with only the program that opens the window, with the pages outside it, does not count.
2. **Texts in the data (`web-json` adapter).** It looks for JSON files with readable text and chooses which fields to translate. It automatically excludes:
   - technical keys such as `id`, `url`, `path`, `author`, `...Id`, `...Type`;
   - values that are not text: file names, colors, identifiers such as `room_12` or `UnlockFirstNewRule`, lines of code, values of 1–2 characters;
   - the **project data of Construct** (`data.json` of the export, `{"project": [...]}`): its strings are the names of layouts, objects, animations, sounds and variables that the game looks up, and translated the game no longer finds them (empty buttons). It is never translated; if an older version translated it, "Analyze and translate" puts the original back. The game's own text tables next to it (e.g. a `Database.json` with one field per language) are translated as usual.

   Also:
   - **JSON with comments** (`//` and `/* */`) and with a comma before `}` or `]`: many games accept them, and PatchSmith reads them. It rewrites them changing only the translated sentences: comments, spaces, line breaks and numbers stay identical byte for byte;
   - **language files** `{key: text}`, also split into sections (`"menu": {"_play": "Play"}`): such a file, or a file present in several languages (`lang/en.json`, `lang/fr.json`, `stringsEN.json`, `stringsFR.json`), is translated entirely, **single words too** (`wood`, `PLAY`, `quit`). Identifiers stay out (`icons/wood.png`, `menu_title_2`). Files with a list of objects are not language files (`[{"id": "sword", "name": "Sword"}]`: that is game data, like the sounds' `PluginInfo.json`, where only sentences are translated with the usual rules), nor, for files without the language in their name, saves and options files;
   - **CSV tables with one column per language** (`translations.csv` with `id,english,french,...`): the column of the original language is translated (see "GameMaker games"). If the Italian column is already filled, it is the official translation;
   - in **GameMaker** and **XNA/MonoGame** games that end up here (no recognized language file: experimental translation), the profile remembers the engine and the translations adapt to the characters the game's fonts can draw, as in the other cases;
   - in the log: the skipped files, with how many there are (invalid or too large `.json`, files with few texts left out, web game files too large for the menus).
3. **Web games' menus (`web-ui` adapter).** Menu texts are inside the JavaScript code. **The game's code is not changed.** Instead the tool:
   - extracts the strings with a small JavaScript reader;
   - translates them;
   - generates `patchsmith-traduzione.js` (the dictionary plus the injector) and adds a `<script>` line to `index.html`.

   While you play, the injector only replaces **displayed** texts that exactly match a dictionary entry: on-screen texts, tooltips, placeholders, the window title, text drawn on a canvas. A string extracted by mistake does no harm, because it never appears on screen.

   **One-word buttons** (`PLAY`, `OK`, `quit`) also enter the dictionary, when they are surely visible: the text and the visible attributes of the HTML and, in the JavaScript, the strings given to `textContent`, `innerText`, `title`…, drawn with `fillText` or `add.text`, or written as `label:` or `text:`. Code, CSS, camelCase names or names with an underscore, keys and fonts stay out.

   **Names the game looks up** (`patchsmith/web_names.py`). A value of the JSON data that is also the key of an object, the value of a technical key (`id`, `type`…) or a string in the game's code stays in the original in the file: translated, the game would no longer find its room or its item. It goes into the dictionary (`keep` and `names` in the profile), and is translated where it is shown. The language files are not affected.

   **Stories written in ink** (`patchsmith/adapter_ink.py`): `{"inkVersion": …, "root": […]}` in a `.json` file or inside the JavaScript. The lines and the choices are translated; tags, variables, comparisons and orders for the game stay as they are, and so does the name of who speaks. The `^` before each text never reaches the translator.

   **Construct 2 and 3.** `data.json` is never changed: the texts of the objects and of the events go into the dictionary. The injector hides `OffscreenCanvas`, so the game runs in the page and not in a worker that the injector cannot reach.

   **What stays in the original language** is said at the end (`auto.LEFT_IN`): a JavaScript file still over 10 MB without the pictures and sounds written inside it (`large`), the texts drawn with pictures of the letters, like Construct's Sprite Font (`letters`), and the long sentences of the games that draw them one line at a time, like those made with Phaser, PixiJS or Construct (`drawn`).
4. **The game's language.** With "From" on automatic it is recognized from the extracted texts:
   - first from the script: kana → Japanese, hangul → Korean, ideograms → Chinese, then Cyrillic, Greek, Arabic and others;
   - for the Latin script, from the most frequent words (English, Italian, French, German, Spanish, Portuguese, Dutch, Polish, Turkish, Swedish; and, when their words are clearly more, Indonesian, Vietnamese, Danish, Norwegian, Finnish, Czech, Hungarian, Romanian).

   If the game is already in the target language, the program does not translate it.
5. **Translation.** It uses the chosen translator (the default is the local translator, on your PC; see "Translators"):
   - with online translators the requests go in blocks (with Google of about 4,500 characters), with pauses and retries;
   - line breaks are kept;
   - placeholders and codes (`{name}`, `%d`, `<b>`, `\C[3]`, `**`, color and font tags such as `[yellow1]…[/c]`) are protected.
6. **Translation memory.** The file `memory/<game>.it.json` contains `{"original": "translation"}`. It can be edited by hand, and sentences already translated are not sent again. Next to it there are:
   - `<game>.it.automatiche.json`: the translations as PatchSmith wrote them. A memory entry different from this one is your correction, and PatchSmith never touches it; an entry missing here (translated by a version that did not keep this file) counts as automatic;
   - `<game>.it.problemi.json`: the texts with a problem, with the reason (see "Discarded texts and translations to redo"), also labels too long for their room;
   - `<game>.it.fast.json`: the texts translated by the local translator's Fast model. When "Analyze and translate" is pressed with Quality chosen, the final dialog says how many there are and in how long Quality can redo them (**Redo with Quality**); the ones you corrected are not among them. The translations of versions before 0.7.2 are not noted;
   - `<game>.it.da_scrivere.json` (Unity only): the XUnity cache lines to change with the corrections made in "Fix translations", until the game is closed;
   - `<game>.unity/font.json` (Unity Localization): the letters the game's fonts can draw, until the game's files change. The letters the game said it lacks are kept in the profile instead (`"missing_chars"`): removing them from there, PatchSmith writes them again;
   - `<game>.it.glossary.json`: the terms of your glossary (see "The glossary");
   - `<game>.it.character.json`: whether the main character is a woman or a man, and which translations were made for that (see "The glossary");
   - `<game>.it.speakers.json`: who says each sentence, in the games that write it, and who you said they are (see "The glossary");
   - `<game>.it.received.json` and `<game>.it.from-shared.json`: the translations of a file someone gave you, and which of them are in use, with what was there before (see "Giving a translation to someone else");
   - `unreal/`: the texts found in the data of the Unreal games without `.locres`, so as not to read them again.

   To fix a translation use "Fix translations" (see "Fixing translations"): the window saves the memory without ever damaging it and writes the corrections into the game.
   - **The game's names:** the studio and the title stay as they are ("Cup Dog Games" does not become "Giochi di cani da coppa"). PatchSmith reads them, without changing anything, from Unity games' `app.info`, from the executables' version information (Properties > Details: company and product) and from the game's name on Steam; it writes them in the profile (`"do_not_translate"`, where you can add more by hand, or remove one if for example you want the title translated: a removed name does not come back, because the ones already found stay in `"found_names"`) and protects them like the game's codes. A one-word name that also appears in lowercase in the texts (for example "Control") is an ordinary word, and is translated.
7. **Safe writing.**
   - The original is saved next to it as `*.patchsmith-originale`. The copy is verified first and then renamed, so a half-written backup can never remain.
   - Next to the backup there is `*.patchsmith-info`, with the original's checksum, the checksums of everything the program wrote and the files it created. It lives inside the game's folder, so it works for any profile and even if you move the tool.
   - The checksum of what it is about to write is recorded **before** writing.
   - If a backup turns out to be altered, the program stops and touches nothing.
   - Before writing a JSON it checks that the structure is **identical**: only the chosen strings change, and no `NaN` or `Infinity`. A JSON with comments is rewritten replacing only the translated sentences, and read back to check; the same for CSV tables.
   - The generated script is checked with Node.js, if it is installed.
8. **Game updates.** If a file was changed by someone else (an update), the new file becomes the original, the previous one is kept with a version number and only the new sentences are translated. Restoring never overwrites a file updated by the game.
9. **Restore.** It brings back to the original **all** the changed files in the game's folder, even without a profile. Then it deletes backups, information and scripts.
10. **Tests.** The test translator (`fake`) uses a separate memory (`*.prova.json`), so it does not spoil the real one.

The program recognizes the same game even if you choose a parent or child folder, and reuses the same profile.

**Japanese, Chinese and Korean.** Texts in these languages have their own rules:
- entries of 1–2 characters are allowed (設定, はい, 시작);
- long sentences without spaces and texts with digits are allowed;
- file paths (`img/背景`), file names and code stay excluded.

The menu injector also recognizes entries of 1–2 characters.

## Unity games

**Games with Unity Localization (also IL2CPP).** Many recent Unity games keep each language's texts in tables inside Addressables bundles, for example `StreamingAssets/aa/StandaloneWindows64/localization-string-tables-english(en)_assets_all.bundle`. For IL2CPP games, without any mod, PatchSmith:
- reads the bundles (UnityFS, LZ4 or LZMA compression) and the serialized files inside them, following the type tree;
- translates the texts of the English table (each entry's `m_Localized` field), protecting codes such as `{action.HeavyAttack}` and the `<b>`, `<color>` tags;
- rewrites the bundle without compression, which Unity reads all the same. It only changes those texts, and reads it back to check that everything matches;
- keeps the verified backup of the original and puts it back with "Restore originals".

Each bundle's language is recognized even when the name lacks the code in parentheses: from the content (the language code written in the tables, for example `localization-string-tables-english_assets_all.bundle`, `localization_en_assets_all.bundle` or `chinese(simplified)`) and, if the bundle cannot be read, from the language's name. The asset tables (images and sounds) are not touched. If the source language has several bundles, they are all translated. Without tables in the source language PatchSmith says so, with the languages the game has: choosing one of them in "From:" and retrying translates that one.

With fewer than 300 texts the tables may be only a part of the game (its menu, for example): the tables are translated, and BepInEx and XUnity are installed for the rest. If they cannot start in the game, and its files clearly have more texts than the tables, the outcome is "Translation partially installed" and says so.

**Checksum (CRC).** Some games write in their catalog (`StreamingAssets/aa/catalog.json`) the checksum of each bundle and refuse a changed bundle. Then PatchSmith, before rewriting the bundle, sets to 0 the checksum **of that bundle only** in the catalog: the file keeps the same length and the rest is identical. The catalog has its backup like the other files: "Restore originals" puts it back, and if the game puts it back on its own (update, Steam file verification) the after-play check reapplies the translation. PatchSmith changes nothing and explains why when:
- the catalog is binary (`catalog.bin`, in the most recent Unity games) and the bundle's record cannot be found with certainty. Usually it is found: each bundle has a record with checksum, name, CRC and size, and only the CRC's 4 bytes are zeroed;
- the catalog checks the checksum but does not name the bundle to translate.

First of all it checks for an anti-cheat, for these games too: with an anti-cheat it changes no file.

In the game English stays selected. If the game already has the target language among its tables (also recognized from the content), PatchSmith says to choose it in the menu, for Mono games too.

**Fonts.** Before rewriting a table PatchSmith looks at which letters the game's TextMeshPro fonts can draw (see "Letters the fonts lack and labels that are too long"): a letter that no font has becomes the closest one (`è` → `e'`) only in the game's table. "Dynamic" fonts draw every letter of their `.ttf` file. On SWORN, Megabonk, Rogue Blight, LumenTale, LEGO Party, MOUSE P.I. and Vampire Crawlers the fonts have every Italian letter: nothing changes. If after a session `Player.log` says a letter is missing, the after-play check notes it and rewrites the tables without it.

**Unity Mono games.**

For Unity (Mono) games PatchSmith **does not change the game's files**. It downloads, only once and from the official releases on GitHub, BepInEx 5 and XUnity.AutoTranslator. The versions are pinned and the SHA-256 checksum is verified; the files stay in `components/` and serve every game.

Then it installs them in the chosen game's folder: `BepInEx/`, `winhttp.dll`, `doorstop_config.ini`, `.doorstop_version`.

**Unity IL2CPP games with text tables of their own.** Many small games keep their texts in JSON files that the build packs as `TextAsset` objects in `resources.assets` or `sharedassetsN.assets`, loose or inside `data.unity3d`. PatchSmith (`adapter_unity_assets.py`) recognizes them by their contents, when there are at least two languages:
- a field for each language: `{"key": "use", "ko": "사용", "en": "Use"}`, also `descriptionKo` / `descriptionEn`;
- a block for each language: `{"languages": [{"code": "ko", ...}, {"code": "en", ...}]}` or `{"en": {...}, "ko": {...}}`;
- a file for each language: `texts_en` and `texts_ko`, or with the code inside. Here, and in the blocks, a string that is the same in all the other languages is an identifier and stays as it is.

It writes the translation in the place of the source language: in the game, keep that language selected. How many different texts the tables have decides the rest:
- 300 or more: they are the texts of the whole game, and no mod is needed. If the target language is already there, for at least half of the texts, PatchSmith says so and changes nothing;
- from 50 to 299: they could be only a part of the game (for example those of an online service), so BepInEx and XUnity are installed too. If they cannot start in the game (32-bit, unknown metadata), only the tables are translated;
- fewer: BepInEx and XUnity do it all, and those texts go into the pre-translation.

In the file:
- only the translated strings change. If the JSON gets longer, first the spaces between its elements are removed; if that is not enough, the object goes to the end of its file and only its position in the table of objects changes;
- in `data.unity3d` only the blocks touched are rewritten, not compressed; the others are copied as they are. An archive encrypted by the developers is not opened;
- the new file is read back before it replaces the original, which has its verified backup.

**The other Unity IL2CPP games (64-bit)** work the same way, with **BepInEx 6** and XUnity.AutoTranslator for IL2CPP. BepInEx 6 exists only as builds of its official build server (`builds.bepinex.dev`): PatchSmith uses build 794, with the SHA-256 checksum pinned. That server is sometimes slow or down: PatchSmith tries three times and then gives the address, the name of the file and the folder where to put it by hand (the same for every component; the checksum is verified all the same). Its package also brings the .NET it runs on (`dotnet/`): it is in the list of installed files and goes away with "Restore originals", together with what BepInEx generates at the first start (`BepInEx/interop/`, `BepInEx/unity-libs/`). The **first start takes a few minutes longer**: BepInEx downloads Unity's libraries for that version once (from `unity.bepinex.dev`, so it needs the internet) and prepares its files. PatchSmith's translator plugin is compiled against BepInEx 6 and its .NET (`-define:IL2CPP`). The pre-translation reads the game's files as for Mono, but not the code: the metadata (`global-metadata.dat`) mixes the game's strings with thousands of technical messages of the engine and of the libraries, so the lines written in the code are translated while you play. 32-bit IL2CPP games are not supported yet. BepInEx 6 prepares itself by reading the game's IL2CPP metadata (`global-metadata.dat`) with Cpp2IL: build 794 reads versions 23–108 (written in `components.py` next to the build), Unity 6.5.1 and later (version 107) included; build 785, used up to PatchSmith 0.4.0, stopped at 106. With newer or encrypted metadata it could not start in the game. PatchSmith reads the version before installing and, if it is not among those, says so without installing anything (and proposes "Restore originals" if an earlier version had already installed it). An older BepInEx 6 that an earlier PatchSmith installed and that never managed to prepare itself (no `BepInEx/interop/`), or that has lost some files, is replaced by "Analyze and translate" and the translations stay; one that works is left as it is, and so is a folder with other mods. If BepInEx 6 still fails at the start, the after-play check reads it in its log ("Unable to execute IL2CPP chainloader") and says that the translation is not active.

- **Pre-translation:** before you play, PatchSmith reads the texts directly from the game's files (read-only), translates them in blocks and puts them into XUnity's cache. So lines appear **translated from the very first time**. It reads, in this order:
  - the Unity Localization text tables in the game's language, if there are any (not those of the other languages);
  - the files in `<game>_Data`, in pieces (even those of several GB, without filling the memory). Of each file it reads the list of its objects, and then only those that can have texts (`patchsmith/unity_objects.py`): the game's own components and data, the text files and the old text components, not the names of animations, objects and shaders;
  - the game's code: `Assembly-CSharp` and also the game's other modules (for example `SunHaven.Core.dll`, `Mouse.dll`, and older games' `Assembly-UnityScript`), not the engine's, .NET's or third-party libraries;
  - the compressed files: `data.unity3d` and the bundles in `StreamingAssets`, without images and sounds, first those that usually have texts. At most 400 MB and one minute: the log says how many it read, and the texts left out are translated while you play.
  - Automatic filters: no object names (`Paper (17)`), internal names (`Level_Grass_0`) or texts in other languages already in the game. A text too short to recognize ("Settings", "Ajustes") has the language of the object it is in, if that is all in one language, or of its place among the translations of a text (`patchsmith/unity_texts.py`).
  - At most 20,000 texts (600,000 characters): the others are translated while you play.
- **IMGUI interfaces:** XUnity usually does not translate texts drawn with IMGUI (`OnGUI`). If the game's code uses them, in `Assembly-CSharp` or in another of its modules (not in third-party libraries), PatchSmith turns their translation on. For games already installed the after-play check does it, putting the configuration back in order. In IL2CPP games XUnity has no IMGUI support: those texts can be translated only in the game's tables.
- **Texts placed in the game world (`TextMesh`):** XUnity leaves the old `UnityEngine.TextMesh` component off too, because with it on it searches every object the game activates for these texts. PatchSmith turns it on only if the game's own code uses that component (read from the .NET metadata of the same modules; TextMeshPro's demonstration classes, `TMPro.Examples`, do not count). These texts have no line wrapping: a longer translation can stick out. In IL2CPP games the name of the component in `global-metadata.dat` decides (the build keeps only the classes that are used), unless those demonstration classes are there too.
  - The names of languages in the menus (English, Español, 日本語…) stay unchanged.
  - Translations already in the cache, including your corrections, are not overwritten. The exception are the wrong lines **written by PatchSmith**: at every "Analyze and translate" (and "Reapply") PatchSmith checks the cache and flags the lines left identical to the original (with at least two frequent words: "Xbox" or "Codec" are names and stay), in another language, with more or fewer lines than the original, with a lost `{{A}}` or with a translated game name; plus the live translator's temporary answers (in the journal: `relaxed`, `rejected`, `deferred`). It redoes only those whose translation is exactly the one from the memory, the machine translations or the journal, and replaces them only with a new translation that does not have the same problem. A line changed by hand (or written by others, for example by XUnity with Google before PatchSmith) stays as it is, even if it looks wrong.
- **Live translation:** lines not found in the files, for example those composed on the fly such as "Previous save was 3 mins ago", are translated while you play. The first time they appear in the original for a moment, then translated. XUnity's batching is turned off because with Google it made mistakes and doubled the wait. In the game: **ALT+T** toggles original and translation, **ALT+R** reloads the translations after a correction.
- **New lines are always translated by PatchSmith**, whatever translator you chose: XUnity sends them to PatchSmith's translator on your PC, which uses the game's memory and the shared one, checks the translations and respects the online translators' pauses.
  - Examples: lines with numbers in games with an IMGUI interface, such as "Hold RMB 0.65s to leap up to 25 m". XUnity removes the numbers (`{{A}}`) and puts them back later; PatchSmith protects them together with the attached unit, such as `{{A}}s`.
  - **Translators in a row:** first the local translator, if it is installed (with the Fast model, if present: the graphics card also serves the game); then the online translator you chose (DeepL with your key, MyMemory); then free Google, if it is not paused. If you chose the AI service also for the lines met while playing (it is asked for each game), it takes the place of the first two. If one does not answer or is paused it moves to the next. Google goes through the same cautious limits as the translation: if it would have to wait more than a minute, the line stays in the original for now. After a network error (or if DeepL asks to wait) it retries once after a few seconds, then moves to the next translator: XUnity does not wait minutes for an answer.
  - **Never an error for a hard line:** XUnity stops asking for translations after 5 errors in a row. If every translator discards a line (for example because the translation loses a `{{A}}` or is too long), PatchSmith retries once the pieces between the numbers and answers with the best translation, as long as it has all the `{{A}}` and is in Italian; otherwise it answers with the original. These fallback answers do not go into the memory. The error reaches XUnity only if no translator is reachable; while the game is closing the translator no longer translates anything.
  - **Lines journal:** every line requested while you play ends up in `memory/<game>.richieste.jsonl`, one row per line with text, outcome (`ok`, `relaxed` = fallback answer, `rejected` = left in the original, `deferred` = postponed, `error`, `interrupted` = interrupted), translator and reason. Lines that are not `ok` are those to re-translate with the game closed. Beyond 2 MB the journal becomes `.richieste.jsonl.1`.
  - How it works: a small plugin (`BepInEx/plugins/Patchsmith/Patchsmith.Servizio.dll`) starts, when the game opens and without windows, `smith.py xunity-service` (games set up by earlier versions call it by its Italian alias, `servizio-xunity`, which still works).
    - The service only answers on `127.0.0.1`, on a fixed port for each game, and is connected to XUnity with `Endpoint=CustomTranslate`, without XUnity's anti-spam check (which would turn the translation off when many new lines appear together) and with texts up to 2500 characters.
    - The plugin is compiled with Windows' `csc` using the game's own libraries; the source is `components/plugin/PatchsmithServizio.cs`.
    - The command is written in `BepInEx/config/patchsmith-servizio.cfg`. If the Python it names no longer exists (moved or updated), the plugin tries the Windows Python launcher (`py -3`). How the startup went is written in `BepInEx/patchsmith-servizio-stato.txt`.
  - It starts Ollama and loads the model right away, so the first line does not wait.
  - **It closes on its own** when you close the game and frees the graphics card. It stops receiving lines at once (so, if you reopen the game, the new translator starts); a line being translated finishes and is saved before closing.
  - Log: `components/ollama/servizio-xunity.log`.
  - The choice stays in the game's profile (`"live": "service"`): "Reapply" also puts PatchSmith's translator back. Writing `"live": "google"` by hand, new lines are requested from Google by XUnity on its own.
  - If the plugin cannot be prepared (for example Windows' C# compiler is missing), new lines are requested from Google by XUnity on its own, but **never while Google is paused**: then they stay in the original and the final dialog says so.
- **Shared memory:** the game's memory, the machine translations and the shared memory are written both by the interface and by the translator started by the game. Whoever saves takes a lock (`<file>.lock`), reads the file again and adds only its own changes: nobody deletes the other's lines. If the `.lock` cannot be opened for a moment (another program is removing it), it retries instead of saving without the lock. The same rules hold for the texts with problems (`problemi.json`) and for the shared memory's origin. A file damaged by hand is kept as `<file>.illeggibile` before being rewritten; the `.tmp` files left by an interrupted save are removed by the translator at startup.
- **Saved translations:** `BepInEx/Translation/<language>/Text/_AutoGeneratedTranslations.txt` contains `original=translation` lines. "Fix translations" shows these lines together with the game's memory and, when saving, replaces the corrected ones (with the game closed); "Open the file (advanced)" opens this file.
- **Letters the fonts lack:** PatchSmith turns on in `BepInEx.cfg` the writing of Unity's messages to BepInEx's log (`[Logging.Disk] WriteUnityLog = true`; in games already installed the after-play check does it). There TextMeshPro writes every letter the game's fonts lack: after the session PatchSmith notes it in the profile and replaces it in the cache lines it wrote, and from then on the pre-translation and the new-lines translator avoid it too (the memory keeps the real translation).
- **Letters without a similar one:** for Russian, Ukrainian, Greek, Japanese, Chinese, Korean, Thai, Hindi, Hebrew, Arabic, Vietnamese, Turkish, and for Polish, German, French, Danish and Norwegian (`ł`, `ß`, `œ`, `ø`), PatchSmith gives XUnity a font of Windows (`FallbackFontTextMeshPro`: Segoe UI, Yu Gothic, Microsoft YaHei...), which TextMeshPro uses only for the letters missing from the game's fonts. Nothing is copied into the game. In the other languages the accents are still replaced, so that the text keeps one look. A font you set by hand stays. It needs a TextMeshPro that can create fonts while playing: where it can't, XUnity writes it in the log and the letters are handled as above. The letters are not enough for Arabic, Hebrew and Hindi: see the next point.
- **Translations too long for their space:** PatchSmith puts a second plugin in the game (`BepInEx/plugins/Patchsmith/Patchsmith.Writing.dll`, compiled like the other one from `components/plugin/PatchsmithWriting.cs`, `PatchsmithTyping.cs` and `PatchsmithShaping.cs`), which sees every translation at the moment XUnity gives it to the text component (a Harmony patch on XUnity's `SetTranslatedText`). XUnity makes a text smaller by itself only with the old `UnityEngine.UI.Text`; with TextMesh Pro the plugin does it.
  - One frame after the component gets the translation, it measures the original and the translation with the component's own function (`GetPreferredValues`), at the size chosen by the game: by then the game has set the size of the letters and has made its own box larger, if it follows the text. A component without a size yet is looked at again in the next frames (120 at most). If the original was inside its rectangle and the translation is not, it turns on TextMesh Pro's own resizing (`enableAutoSizing`), from the game's size down to 60% of it: the text becomes only as small as needed.
  - Where the game already resizes the text by itself but stops too early for the translation (seen in Megabonk), only its lower limit changes, to 60% of its largest size.
  - When the component gets another text, the game's size comes back first (or the new one, if the game has chosen another in the meantime), and the measure is done again.
  - While XUnity shows the original texts (ALT+T) nothing is measured.
  - Left as they are: texts that scroll or are divided into pages, and rectangles where the original did not fit either (many games use a tiny one and let the text come out of it).
  - If the plugin cannot be compiled, the game is translated all the same: the log's details say so.
- **Dialogues written one letter at a time:** many games give the text component one more letter every few hundredths of a second. XUnity asks for the translation of a text that has not changed for a moment, and with PatchSmith's translator that moment is short (0.1 seconds, `EnableShortDelay`), so that the new texts are translated soon: a dialogue written more slowly than that had "T", "Th", "The"… translated one by one. The same plugin (`PatchsmithTyping.cs`, a patch on XUnity's `WaitForTextStablization`) recognizes the components whose text changes many times in a moment, and only those wait 0.9 seconds, as XUnity does by itself.
  - A component is one of these after two changes less than 0.9 seconds apart (a dialogue, by letters or by words; a counter that runs), and no longer is after three slower ones. From the first dialogue on, a text that begins with at most 3 letters in a new component waits too, and so does a text with letters in a color that can't be seen (`<color=#00000000>`): some games write this way.
  - Points added at the end ("Loading.", "Loading..") don't count: they are few texts, soon all translated.
  - Only the wait changes: what is on the screen is left to XUnity. A sentence already translated appears in your language with its last letter.
  - If the plugin is not in the game, `EnableShortDelay` is off: every text waits 0.9 seconds.
- **Arabic, Hebrew and Hindi:** Unity's text components draw the characters one by one, from left to right. For these languages the same plugin, compiled with one more part (`-define:SHAPING`), also prepares every translation (patches on XUnity's `SetText` and `TranslateOrQueueWebJob` too). XUnity's cache and the memory keep the texts as they are read, so "Fix translations" and the checks don't change.
  - **Arabic:** each letter takes the form it has at that point of the word (Unicode's presentation forms, which Segoe UI and Arial have), and lam + alef become one letter. The vowel signs are left out, as in most texts.
  - **Order (Arabic and Hebrew):** a short version of Unicode's bidirectional algorithm. Numbers with their sign or unit (`+10%`, `12:30`, `10-20`) and words in Latin letters keep their direction, brackets are mirrored, tags such as `<color=red>` go on covering the same letters.
  - **TextMesh Pro** draws from right to left by itself (`isRightToLeftText`), so long sentences also go to a new line the right way; the setting goes back when the game shows a text in another alphabet. In those components kerning is turned off (`enableKerning`): the Arabic letters of Segoe UI have pairs that also move the letter, and TextMesh Pro uses that value without scaling it to the font's size, so `ر`, `ز` and `و` ended up in the middle of another word. For the old `UnityEngine.UI.Text` the lines are divided by the plugin, with the component's own width; for the other components (`TextMesh`, IMGUI) the text is only put in the order in which it is drawn.
  - **Hindi:** the vowel sign `ि` goes before its consonant. The groups of consonants stay separate, with the sign that joins them (virama) in sight: joining them needs the font's own rules, which Unity does not read.
  - A text that the game shows already in the language (from its own tables, or copied from another component) is prepared too, without asking for its translation.
  - IL2CPP games translated in their own tables get BepInEx and XUnity too, for these languages only; translating again into another one removes them. In 32-bit games, or where BepInEx 6 cannot start, only the tables are translated: PatchSmith says so before translating and in the final dialog.
  - The plugin writes `Patchsmith writing: ready` in BepInEx's log: the after-play check looks for it.
- **Newer XUnity:** if the game has the one of an earlier PatchSmith, "Analyze and translate" puts today's in its place (all of it or nothing). It stays as it is if somebody changed its files, or without internet.
- **After-play check:** PatchSmith does it on its own at opening (see "After playing"). `python -I smith.py status <game>` reads `BepInEx/LogOutput.log` and says whether BepInEx and XUnity started (only with "Chainloader startup complete": "Chainloader started" is there even when the game closes right after) and how many lines were translated.
- **Version:** the `patchsmith-unity.json` manifest remembers which PatchSmith version wrote the configuration (`patchsmith_version`, also in the Unreal and XNA manifests and in the translated files' information); the after-play check updates games installed with a different version. XUnity's test options (`EnableTextPathLogging`, `EnableTranslationHelper`, `CopyToClipboard`) always stay off.
- **Restore:**
  - it only removes the files put there by PatchSmith and those created by BepInEx/XUnity;
  - mods you added stay where they are;
  - before removing everything it saves the translations in the memory (`memory/<game>.unity/`), which come back with "Analyze and translate".
- **Safety:**
  - it does not install if the game is open, if there is already another mod loader or if there is an anti-cheat;
  - everything it adds is listed, with checksums, in `patchsmith-unity.json`;
  - if the install is interrupted, it is rolled back.

## Unreal Engine 4 games

For Unreal games (UE4, classic `.pak` archives) PatchSmith **does not change the game's files** and downloads nothing.

- **Texts:** it reads the game's `.pak` files read-only and finds the `.locres` localization files of the original language. The language comes from the `.locmeta` file (even if it is in another pak), for example `DDS/Content/Localization/Game/en/Game.locres`. Small paks "mounted" in a deeper folder also count (in Remnant `pakchunk1` starts from `Remnant/Content/`): the patch pak always uses full paths.
- **Regional languages:** if the `.locmeta` says `en` and the paks only have `en-US` and `en-GB`, PatchSmith translates `en-US` (then `en-GB`, then the others; the same for the other languages: `fr-FR` before `fr-CA`). The other regions with the same keys get the same translation, because which one the game loads depends on the PC; a region with different keys stays as it is. If the native language is not in the paks at all, the English `.locres` is translated.
- **Which language is replaced:** the one chosen in "From", if the game has it. With "Detect automatically", in a game whose native language is not English: English, if its `.locres` have at least 90% of the native texts (and are not mostly a copy of them), otherwise the native language. Unreal starts a game in English when it does not have the language of the PC. The final dialog names the language to select; the choice is kept in the profile (`replaced_language`) and in `patchsmith-unreal.json` (`culture`).
- **Translation:** it translates the sentences with the chosen translator, protecting:
  - placeholders such as `{count}`;
  - style tags such as `<Bold>…</>`;
  - separators such as `;-;`.
- **Fonts:** the letters the game's official translations in Latin-script languages use, the font can draw; if they use accented ones, the font has all the common accented letters (also `ì` and `ò`). A character that no language of the game uses becomes the closest one (`—` → `-`); if that is not possible (for example `★`) the sentence stays in the original, goes into the "Not written to the game" list and at the next translation PatchSmith redoes it without it. Without official translations with accented letters there is no limit. On Dungeon Defenders: Awakened (French, German, Spanish, Portuguese) nothing changes.
- **Patch pak:** it writes a new pak, `Content/Paks/zz_Patchsmith_<language>_999_P.pak`, with the translated `.locres` files **at the same path** as the originals. The `_P` suffix and the high number make Unreal load it with a higher priority than all the others, official patches included. So the game shows the translation instead of the English.
  - Like Unreal, PatchSmith gives the patches (`_P`) precedence over the other paks, and orders them by number: `_10_P` wins over `_2_P`.
  - **In the game the language that was replaced must be selected**, usually English.
- **Checks:**
  - the translated `.locres` is read back and must have keys and header identical to the original;
  - the written pak is read back and must contain exactly the expected files.
  - The pak is first written with a temporary name and put in place only at the end, so an interruption is always undone with "Restore originals".
- **Restore:** it only removes the added pak, if its checksum matches the one listed in `patchsmith-unreal.json`. The original paks were never touched.
- **Game without `.locres`** (or with empty or almost empty ones: fewer than 500 texts): every text of Unreal has a namespace and a key, and while playing the engine looks for its translation in the `.locres` of the folders listed in the game's settings (`LocalizationPaths`; Unreal itself lists `<Project>/Content/Localization/Game`), also when the game never made that folder. So PatchSmith:
  - reads the assets of the paks and of the IoStore containers, never changing them, and collects namespace, key and source text from the widgets, the data tables, the string tables and the code of the Blueprints (`unreal_assets.py`, `unreal_iostore.py`);
  - puts in the patch pak a `.locres` with the translations and the `.locmeta` that the game lacks (`unreal_texts.py`). The language to keep in the game stays the original one.
  - Left in the original language: the texts without a key or fixed by the developer (Unreal never looks them up; PatchSmith counts them), the names of the enumerations (a Blueprint can compare them), what looks like an identifier or a note of the developers, the texts of the engine, those written in the game's program (`.exe`).
  - If the only folder in the game's settings already has a `.locres` with a few texts, the patch pak has the same file with its entries (and their hashes) plus the texts of the assets. If the other texts cannot be translated, or some archives cannot be read, the outcome is "partially installed", with the reason.
  - Refused with the reason: a game that keeps its texts as plain strings in a format of its own (The Devil in Me), one without `.locres` whose settings leave no folder for the translations, one with almost no texts, encrypted containers.
  - On a big game the reading takes from a few seconds to some minutes; it shows the progress and can be stopped. What was found is saved in `memory/unreal/` and used again as long as the archives of the game stay the same (their sizes and indexes are compared).
  - If the `.locres` files exist but outside the archives, or some archives cannot be read, PatchSmith says so. An unreadable pak is skipped, without stopping the search in the others.
- **Updates:** `status` reports whether the game was updated. In that case press "Analyze and translate": only the new sentences are translated.
- **Safety:** it does not install if the game is open, if there is an anti-cheat or if the paks are signed (`.sig`), because an added pak would be refused.
- **Unreal 4.26+ and 5:** the paks of version 10–12 (encoded entries and directory index) are read, and the patch pak is written in the same version as the game's pak. Version 12 (recent versions of Unreal 5) is like 11, but the names of the files in the directory index are in UTF-8 and without a terminator. In UE5 games with IoStore (`.utoc`/`.ucas`) the `.locres` files stay in the `.pak`, so they are translated in the same way.
- **Unreal 5.6+ with IoStore:** these versions refuse a `.pak` without its container (`.utoc` and `.ucas`), also when the pak only has files that never go in a container, like the `.locres`. PatchSmith recognizes them from the text `utoc not found` in the game's program, together with the `.utoc` files, and writes next to its pak an **empty container** with the same name, in the same version as the game's own (the smallest one is read to know it). The container has only the list of its packages, with none in it, so it changes nothing else in the game. "Restore originals" removes the three files. If the game's containers have a version PatchSmith does not know, or are signed, only the pak is written, and PatchSmith says before starting that the game may ignore it. Games built in modules (the engine in separate DLLs) are not recognized.
- **Oodle:** many of these games compress their files with Oodle (Kraken, Mermaid, Selkie, Leviathan). PatchSmith reads them by itself: `oodle_reader.py` is a rewriting in Python of [lztans](https://github.com/patodois/lztans) (MIT License), written by its author from a description of the format. It does not need, look for or download the Oodle library, which is proprietary. A `.locres` takes less than a second; to read all the assets of a big game (gigabytes) the work is shared among up to 8 processors, and it takes a minute or two. The patch pak it writes is not compressed.
- **Limits:**
  - unencrypted pak versions 3–12 (Unreal 4.x and 5), with uncompressed, zlib or Oodle files;
  - encrypted paks are not handled;
  - text drawn into textures and the texts that Unreal never looks up (see "Game without `.locres`") stay in the original.

## XNA / FNA / MonoGame games (.NET)

Many .NET games keep their texts in **.NET resources**. The original version is inside the executable (for example `RogueCastle.Resources.LocStrings.resources` in `RogueLegacy.exe`). Next to it there is a "satellite assembly" for each language: `de/RogueLegacy.resources.dll`, `fr/...` and so on. When the game asks for a language, .NET looks for its satellite first.

PatchSmith **does not change the game's files** and downloads nothing:
1. **Reading:** it reads the resources from the executable read-only. The .NET reader and the XNB font reader are written in Python.
2. **Translation:** it translates the texts protecting placeholders and codes such as `{0}`, `[x]`, `[Input:12]`, `[Button:LeftStick]` and `\n`.
3. **Fonts:** in XNA a character missing from the font **makes the game crash**. PatchSmith reads the game's fonts (`Content/**/*.xnb`) and only uses the characters that every text font can draw.
   - If the accented letters are missing, the accent becomes an apostrophe: `è` becomes `e'`, `perché` becomes `perche'`.
   - "Typographic" quotes and dots become plain ones.
   - Sentences impossible to adapt stay in the original.
4. **Satellites:** it creates **new** satellites, for example `en/RogueLegacy.resources.dll` and `it/RogueLegacy.resources.dll`. It compiles them with the C# compiler that every Windows has, the .NET Framework one, and verifies them by reading them back.
   - The original language's satellite (`en`) serves games that choose the language from the menu.
   - The target language's one (`it`) serves games that follow the Windows language. For Brazilian Portuguese and Latin American Spanish it is `pt` and `es`, where .NET looks for every region without a satellite of its own; if the game already has it, the regional one (`pt-BR`, `es-419`).
5. **Restore:** it only removes the satellites **created by PatchSmith**, which it recognizes by an internal marker. It works even if the `patchsmith-xna.json` manifest is lost, and the game's files are never touched.
   - If the game already has the target language (an official translation), PatchSmith does not translate and says to choose it in the game's menu.
   - If an `.xnb` font cannot be read (for example it is compressed), to be safe it only uses ASCII characters.
6. **Updates:** `status` reports whether the game was updated.

**In the game the original language must be selected**, usually English.

**Limits:**
- it needs a game with localized .NET resources (with at least one satellite). Without them, PatchSmith looks for the game's text files (JSON, CSV tables) and proposes the experimental translation: there too translations adapt to the game's XNB fonts, because a missing character would make it close;
- texts written directly in the code and texts in the game's own data formats stay in the original;
- strong-name signed assemblies are not handled yet.

## GameMaker games

Many GameMaker games read their texts from **localization files** next to the executable, one per language. For example, Dokimon has `Localization/english_ui.txt` and `Localization/french/ui.txt`.

PatchSmith:
1. **Finds the files** of the original language. It recognizes the language from the path (`english_`, `french/`, `en/`…). The other languages' files are not touched.
2. **Reads the "lines with id" format** and recognizes on its own the two kinds of file:
   - **line based:** `0 Fight`, `5  do next?`. The space after the number is part of the text: it is there to attach it to a name;
   - **block based:** a line with just the number, then one line per dialog box, closed by a line with `.`. An entry can have several sections, for example before and after a fight.

   `//` comments, numbers, empty lines, `.` lines and line breaks (CRLF or LF) stay **identical byte for byte**. Anomalous lines in the original files are not touched.
3. **Translation:** it translates protecting codes such as `/name/` (the player's name), `/n/` (line break) and `/region/`. Multi-line dialogs keep the same number of boxes.
4. **Fonts:** in GameMaker a character the font lacks **shows as a little box** (▯). PatchSmith reads the fonts inside `data.win`, read-only, and adapts the characters. For Italian: if the font has the acute accent but not the grave one, `ì` becomes `í`, `ò` becomes `ó` and `ù` becomes `ú` (so, può, più → cosí, puó, piú); otherwise they become apostrophes. Fonts used only for other languages do not count, that is those with mostly another script (a Korean font, or a Japanese one with a few letters such as `ç ê ñ`: more than 10 times the characters of the other script compared to accented letters), nor libraries' fallback fonts (`scribble_fallback_font`, ASCII only), nor those without any of the accented letters of the game's official translations (for example the chat font). A font with a few accented letters does count instead: it may be the very font of the English texts (in Another Door one font has only the `Á ç é ô` the English file uses), so there `è` becomes `e'`. If a font cannot be read, PatchSmith only uses ASCII characters.
   - **Checks on each translation**, according to how these games read the files:
     - an extra `/` would be taken for the start of a code and would delete the rest of the line, so it becomes `-` (Attiva/disattiva → Attiva-disattiva);
     - the codes must be the same as in the original, and a code ending the line is closed with a space;
     - a dialog line cannot start with a number different from the original, because the game would mistake it for another entry;
     - a line cannot become empty nor turn into the closing `.`.

     A translation that fails the checks stays in the original, without blocking the others.
5. **Safe writing:** as for web games, the original goes next to it as `*.patchsmith-originale` with the checksums. After writing, the file is read back and the structure must be identical. "Restore originals" puts everything back byte for byte.

**In the game the original language stays selected**, usually English, except when the translation becomes a new language (see below). If the game already has the target language, PatchSmith does not translate and says to choose it in the menu.

If you edit an already translated file by hand, PatchSmith notices: it does not mistake it for a game update, so the English original is never lost, not even if you then translate the game into another language. To fix a translation use "Fix translations".

**JSON localization files.** Some games, for example Forager, use one dictionary per language (`local/english.json`, `local/french.json`…). Others have the language code attached to the name (Another Door: `localization/stringsEN.json`, `stringsIT.json`, `stringsJP.json`, `stringsBR.json`), texts split into sections (`"menu": {"_play": "Play"}`), `//` comments and a comma after the last entry: PatchSmith recognizes them all, and rewrites the file changing only the translated sentences (comments and layout stay identical byte for byte). PatchSmith:
- **Only translates the original language's file.** The others are the game's official translations and stay intact. A language file that cannot be read is written in the log.
- **Every value is an interface text,** even a single word ("wood"). Only the identifiers left in place of a missing text stay out (`Structure.NuclearFurnace`).
- **Recognizes the game's conventions** by comparing the official translations, and respects them:
  - **line breaks written with a sign** (in Forager `*`: `iron*ore`): the whole sentence is translated, then the line breaks are put back at balanced points between the words, in the same number or fewer (`minerale di*ferro`);
  - **paragraphs** (`**`) and **a symbol at the start of a paragraph** (in Forager `U `): they stay in place;
  - **sentences split by a paragraph** (`U items discarded from your**inventory are instantly**sold instead`): a piece without a symbol, starting in lowercase after a piece without final punctuation, continues the sentence (if the previous piece is a list item or has at least three words: a title such as `Controls**move with WASD` stays on its own). The whole sentence is translated and then put back on the same lines. In Forager there are 42 such cases, and the official translations merge almost all of them in the same way;
  - **placeholders** such as `{game mode}`: protected.
- **Fonts:** to decide which characters can be used, it looks at the fonts the official translations really use. ASCII-only ones, such as the chat or the numbers, do not count.
- **A new language instead of replacing the original.** If the game loads on its own every file in the languages folder (PatchSmith looks for the mask, e.g. `local/*.json`, among the game's strings or in the executable), the translation becomes one more file, `local/italiano.json`, and English stays intact. It really matters: in Forager, with the English language, the main menu's buttons are images with the English text already drawn, and the translated text only shows with another language.
  - If the game has already saved its options (Forager: `%LOCALAPPDATA%\Forager\config.txt`), PatchSmith sets the new language there, so the game starts already translated. It only does so with the game closed, only if the language appears in a single place, with a backup copy in `save-backups/` and touching only that value. Otherwise in the game you choose "italiano" in Options > Language.
  - "Reapply" also sets the added language. If in the meantime you chose another language in the game, PatchSmith leaves it.
  - "Restore originals" puts the previous language back in the options, then removes the added language. It only does so if PatchSmith set it for that folder: the options live in `%LOCALAPPDATA%` under the game's name, so a copy of the game shares them with the real one.
  - A file with the same name that does not belong to PatchSmith, for example a fan translation or an official `italiano.json` arrived with an update, is never overwritten or deleted.
  - An added language fixed by hand, before being rewritten or removed, is set aside as `<file>.patchsmith-modificato`, which the game does not load. To fix a translation it is still better to use "Fix translations".
- **Games written in lowercase, with uppercase letters as icons.** Forager draws text with an **image font** (one letter per frame of a sprite). Lowercase letters look like block capitals, and the font's few uppercase letters are icons: `H` the heart, `EP` the yellow "XP", `U` the bullet, `C` the coin. PatchSmith:
  - finds the image font's character map (in the game or in the executable, when it is YYC-compiled);
  - recognizes the style from the texts: almost no word with mixed case;
  - protects the original's icons (`EP`, `H`) like placeholders;
  - writes the translation all in lowercase, except icons and placeholders (before, `mostra*FPS:` showed "MOSTRA / P" with a yellow P);
  - adapts the characters the font lacks: `ì` becomes `í`, `ò` becomes `ó`, `"` becomes `'`, `;` becomes `,`.

  Texts with normal capitalization, for example system messages, stay as the translator writes them and use the characters of the game's normal fonts: the game draws them with those, not with the image font.
- **Room for lines.** For each text PatchSmith looks at the longest line and the number of lines of the original and of the official translations using the same font. If a translated line goes beyond that room, the line breaks are redistributed between the words, adding lines only as far as the game's versions have them (`vsync:` becomes `sincronizzazione*verticale:`, like the French `synchro*verticale :`).
  - A short label that does not fit stays as it is if at least two official translations leave it identical to the original (`vsync:`, `extras`).
  - One-line labels longer than all the game's versions, with the local translator, are requested shorter once, with that number of characters (see "Letters the fonts lack and labels that are too long").
  - Texts that stay too long are listed in the log (with the English text), to be shortened with "Fix translations": they are in the "Too long" list, and while you type the window says how much room there is.

**CSV tables with one column per language.** Some games keep all their texts in a table (Megaloot: `translations.csv`, with `id,english,french,german,...,koreana,schinese,tchinese`). PatchSmith:
- recognizes the columns from the language's name or code (`english`, `en`, `English (US)`, `koreana`, `schinese`, `textEN`…) and requires a column that is not a language, the key (for example `id`): without it, the game might look texts up by their English value, and the table is not touched;
- translates the original language's column in place: in the game that language stays selected. An Italian column already filled is the official translation (an empty column is not: it is a planned but untranslated language);
- rewrites only the translated cells: separator (`,` `;` or tab), quotes, BOM and line breaks stay as the game wrote them, and the file is read back to check. Many games read the table by splitting the lines on commas (in Megaloot no English text has a comma, `;` is used instead): if the table does not use quotes the CSV way, in the translations `,` becomes `;` and `"` becomes `'`, as the game's texts do. A translation with an extra line break stays in the original;
- skips a `.csv` with its `.csv.import` next to it (Godot source: the game uses the compiled file).

**Texts in the code (`data.win`).** If the game has no text files, its texts are written in its code. In the games compiled for GameMaker's virtual machine (VM) they are in the `STRG` chunk of `data.win`, mixed with the names of variables and assets, the keys of the saves and the file names: changing one of those breaks the game. PatchSmith (`gamemaker_code.py`):
1. **Reads the code** (`CODE`, bytecode versions 15, 16 and 17: GameMaker Studio 1.4 and GameMaker 2, up to the 2024 versions) and checks what it reads: the instructions must fill each piece of code exactly, and the chain of the uses of each variable and function must end with its name. If something does not match, the game is not touched.
2. **Follows each text** instruction by instruction, simulating the stack: through variables, script parameters and results, lists, maps, functions kept in a variable and the functions that join or cut texts, up to where it ends.
3. **Chooses:** a text is translated if it ends up in a function that draws or shows it (`draw_text…`, `show_message…`, `scribble`), or if it is clearly a sentence and nothing else happens to it. It stays as it is if anywhere in the game it is compared with another one, used as a key, looked for inside other texts, given to a function that is not known to be harmless (files, saves, Steam, network…), if it is also the name of something in the game, or if the code around it could not be followed. The same text written in two places counts as one. When in doubt it stays in the original: an untranslated line is better than a broken game.
4. **Writes** the translations at the end of the file, inside the last chunk, and changes only their place in the `STRG` list (the code refers to a text by its position there, the names point straight to the string): nothing else moves. The file is then read back: every other byte must be the same as before.

The words that the code replaces in the texts (`@name@`) are protected like the placeholders, the signs it looks for (for example `|`) must be there as many times as in the original, and `#` is treated as a line break where the game does so (GameMaker Studio 1, `string_hash_to_newline`). Fonts, backup, "Restore originals", "Reapply" and the updates of the game work as for the text files. If some texts that the player may see stay in the original language, the outcome is "Translation partially installed" and says so; the log has how many, and why.

**Texts in the game's program (YYC).** In the games compiled with YYC the code is machine code, inside the `.exe`, and so are its texts. If the program is 64-bit, PatchSmith (`gamemaker_native.py`, with the reader of machine code `x86.py`):
1. **Reads the program:** its functions, the table with the names of the scripts, of the variables and of GameMaker's functions, and the constants with the texts, which are recognized because they are also in the `STRG` list of `data.win`. The functions that compare, join and copy the values are recognized by what they do and by the errors they can give, not by their address, which changes from game to game.
2. **Follows each text** as in the games for the virtual machine, here through registers and stack, also into the code that runs only after an error (`try`/`catch`), and **chooses** with the same rules. Where the way of a value is lost (an instruction that is not known, a jump that can go anywhere, too many possible values) its texts stay as they are. It takes one or two minutes.
3. **Asks for your consent**, because the program has to be changed (see "Changes to executables"), and remembers a yes for that game. If you say no, only the text files are translated, if the game has them. If they have more texts than the program, it does not ask.
4. **Writes** the translations in a new section at the end of the program (`.psmith`, data that can only be read), and changes only the instructions that say where each translated text is. The program is then read back: every other byte must be the same as before, except the header. A program with something else after its end, or without room for another section, is not changed, and PatchSmith says so before the translation. If the folder has more than one program of the game, only the one with the name written in `data.win` is translated.

Not translated: the YYC games with a 32-bit program and the versions of the code that do not pass the checks. There is no line wrapping to adapt: a translation much longer than the original may go out of its space, and can be shortened with "Fix translations".

**Without recognized language files,** if there are other files with text, PatchSmith proposes their experimental translation (see "How it works"): the profile remembers that the game is GameMaker, so there too translations adapt to the game's fonts and the one-word labels of `{key: text}` files are translated.

**Limits:**
- Italian is longer than English: some texts may go slightly beyond their room (the log lists them);
- if the text files have fewer than 300 texts, and the code (`data.win`) has at least 50 others and no fewer than the files, both are translated. With more texts in the files, the code must have at least 300 others, and at least a quarter of those of the files; otherwise they stay in the original;
- other localization formats (INI, UTF-16 JSON files) are not handled yet.

## Ren'Py games

`patchsmith/adapter_renpy.py`. For visual novels made with **Ren'Py 6.18 or newer** (2014). The translation is made of **new files only**: PatchSmith does not change, replace or move any file of the game.

**What it reads:**
- the scripts `.rpy` and `.rpyc`, loose in `game/` or inside `.rpa` archives (RPA-3.0 and RPA-2.0). As in the engine, loose files count more than archives. If both a `.rpyc` and its `.rpy` are there, it checks with the fingerprint written in the `.rpyc` that one was made from the other (since 8.4 the engine adds a mark of its own to it, which is read from `renpy/script.py`): if so it reads the `.rpyc`, which is what the game runs, otherwise the `.rpy`;
- a `.rpyc` contains Python objects (*pickle*), a format that can run any program when it is opened in the ordinary way. PatchSmith reads it with a reader of its own that never runs anything: the engine's classes become empty containers, and any other name (`os.system`, `eval`...) stops the reading. Before that it looks at the operations written in the file, without carrying them out: ten bytes are enough to ask for 32 GB of memory, and such a file is refused at once. The same for the index of the archives;
- the version of the engine, from `renpy/vc_version.py` or `renpy/__init__.py`. If it can't tell, or it is older than 6.18, it adds nothing.

**Which texts:** dialogues, choices and questions of the menus, texts marked by the developer (`_("...")`, `__("...")`, `_p("""...""")`), texts, buttons, labels and tooltips of the screens, characters' names only if marked, and Ren'Py's own menus ("Are you sure you want to quit?"). It leaves out the code, the names of files (also those marked for the images and voices of each language), the web addresses, the title of the game and the names of the languages. The names of days and months in the dates of the saves (`{#weekday_short}Sun`, `{#month}March`) come from Windows, not from the translator: alone, they are also a star and a walk. In the help screen that Ren'Py puts in every game, Enter, Esc and Tab stay as they are printed on the keyboard, and the local translator is told what the other labels are (a key, the mouse, quick save); these words do not go into the memory shared between games.

**What it writes** in `game/patchsmith/` (next to the game's scripts):
- `patchsmith_texts_01.rpy`, `_02`... with the pairs in Ren'Py's own format, `translate patchsmith_it strings:` with `old` and `new`. Each text appears once, because Ren'Py stops with an error at a repeated one;
- `patchsmith_start.rpy`, which at the start of the game puts those pairs in place of the original language. The language chosen by the player is not changed, and the other languages of the game stay as they are in its menu, where PatchSmith's own does not appear: **the language to select is the original one**. If the game has a language menu, PatchSmith names it at the end. Some games are written in a language and start in another (`config.default_language`, `config.language`, or the language of Windows): that one gives way too, strings and dialogues, so the translation is seen without changing anything. The same when the author has called the game's own language by name (`"english"` without a folder of translations), because the engine then no longer looks among the texts of the original. In a game without a language menu all its languages give way. The preference of the player is never written;
- `patchsmith-renpy.json`, in the folder of the game, with the list of the added files and their fingerprints.

The texts are written as the engine looks for them: `%%` becomes `%`, `extend` repeats the line before it (also when it is in one of the ways of an `if`), several questions of a menu become one text.

If something stays in the original language (scripts that can't be read, archives left closed, dialogues with old variables) the outcome is "Translation partially installed", with the reason.

**Safety:** a translation that lost, added or moved a `[variable]`, a `{tag}` or a `%d` of the original is left out and that text stays in the original language: in Ren'Py a wrong code stops the game. Before writing, the files are read back with PatchSmith's own reader and compared with the translations; if anything does not match, nothing is written. A font without most of the letters of the game's own texts (icons, symbols) does not count.

**Letters that the game's fonts lack.** A letter with an accent is replaced as in the other engines (`è` → `e'`, `ą` → `a`), so that the text keeps one look. If a letter of the translation has no replacement (Cyrillic, Greek, Japanese, Chinese, Korean, Thai, Hindi, Hebrew, Arabic, but also the Polish `ł` or the German `ß`), PatchSmith keeps the real letters in the whole game and has the missing ones drawn with another font:
- first the engine's own (`DejaVuSans`, already inside every game: Latin, Cyrillic, Greek, Hebrew, Arabic), otherwise a font of Windows (Yu Gothic, Meiryo, MS Gothic, YaHei, JhengHei, Malgun, Leelawadee, Nirmala, Segoe UI...). The choice is made by reading which characters each file really has. From Ren'Py 8.5 on `DejaVuSans` is compressed as `.woff2`, which Python can't read: its characters are written in PatchSmith;
- **no font is copied or downloaded.** `patchsmith_start.rpy` gives the engine the file from the folder of Windows, with the engine's own hook for opening files (`config.file_open_callback`; the game's own, if it has one, keeps working);
- the choice is letter by letter. The engine divides every text into pieces with one font (`TextSegment.subsegment`, which it also uses for its groups of fonts): the same script divides them again, and only the letters that a font lacks change font. The table of what each font of the game lacks is made when the translation is added. Fonts not in the table and fonts made of images are left alone;
- if the font is not on the PC where the game is played, or the engine has another shape, the script changes nothing: the game starts in its original language;
- Thai has no spaces between the words and the engine does not divide them: a space of no width is added before the vowels that always begin a syllable, so a long sentence stays in its box.

If no font has the letters, or the files of the game's engine do not show those two points, PatchSmith says that the fonts don't have the letters and adds nothing. It was seen in Ren'Py 8.6.2 on The Question with a font of Latin letters only, in Japanese, simplified Chinese, Korean, Russian, Thai, Hindi, Arabic, Hebrew, Polish and Vietnamese. Limits: the added letters may look heavier or lighter than those of the game; in older engines the shapes of Hindi and Arabic depend on what that version can do.

**Translation already in the game:** a language in `tl/` counts as official only if at least a quarter of the dialogues are really translated. Ren'Py's launcher also creates empty folders, or with only the engine's menus.

**Restore originals** removes the added files, also the `.rpyc` that Ren'Py makes from them at the first start, and the folder. A script changed by hand stays. If the list of the added files is lost or damaged, they are recognized by their name and first line. Translating again replaces all of them, also those changed by hand: a text in two files would stop the game.

**Limits:**
- encrypted scripts and archives in the developer's own format are refused: PatchSmith does not bypass protections;
- dialogues with the old `%(name)s` variables and texts built by the code while playing stay in the original language, and so do texts drawn in images;
- the copy for macOS (`*.app`) is left alone;
- the format comes from the engine's source code (from 6.18.3 to 8.6.2). It was tried in the engine itself on the two games that come with the Ren'Py 8.6.2 kit, The Question and the tutorial (with their sources, compiled only, and packed in an `.rpa`): Ren'Py's own check (`lint`) and the games' own play-throughs give the same results as before the translation, every text drawn on the screen is translated except titles and language names, and the other languages of the menu work as before. `lint` adds a note about the init priority of `patchsmith_start.rpy` (1999): it is on purpose, to come after the game's scripts, and only that report looks at it.

## RPG Maker MV and MZ games

These games run in a browser window and keep everything in JSON files: `www/data/` in MV, `data/` in MZ. Next to the dialogs, though, there are the names of pictures and sounds, scripts and plugin commands: changing one of those can stop the game. So PatchSmith (`patchsmith/adapter_rpgmaker.py`) does not guess: it only translates the fields and the event commands it knows to be text for the player.

| Translated | Never touched |
|---|---|
| Messages (command 101 with its 401 lines), scrolling texts (105 with its 405 lines) | Scripts (355, 655), the other plugin commands (356, 357, 657), comments (108, 408) |
| Choices (102) and the label of their branches (402), kept identical to each other: the engine goes by position | Labels (118, 119), conditions (111), movement routes, pictures, sounds |
| The speaker's name in MZ, changes of name, nickname and profile (320, 324, 325) | Names of events, common events, enemy groups, switches and variables |
| Items, weapons, armor, skills, states, classes, enemies: names, descriptions, battle messages | Notes (`<Tag: value>`), damage formulas, the code of the plugins (`js/plugins/`) |
| The map's name shown on entering, menu words, currency, elements and types in `System.json` | The game's title, file names, animations, tilesets |
| What the plugins show: their parameters in `js/plugins.js`, the arguments of their commands, their own JSON files (see below) | Every value of a plugin that may be a file, a key or a setting |

How it works:
1. **Names the game looks up.** Many plugins look for an item or a skill by its name (`<Weapon Unleash Fire: 20%>`). A name of the database, a choice or a speaker that also appears between quotes in `js/plugins.js`, in the plugins or in the events' scripts, in a plugin command, in a note's tag or in the lines between two tags (`<Ingredients>` ... `</Ingredients>`), also in the events' comments, stays in the original, and the log says how many there are. Plain answers ("Yes", "No", "Cancel") are translated anyway: the engine goes by their position.
2. **Texts of the plugins** (`patchsmith/rpgmaker_plugins.py`). The parameters in `js/plugins.js` mix menu labels and messages with names of files, switches, keys and code. PatchSmith reads the header the plugin's author wrote for the editor (`@param`, `@command`, `@arg`, `@type`, `@text`, `@desc`, `/*~struct~Name:`) and looks only at free texts: numbers, files, switches, choices of a list are never texts. Of these it takes two things only: whole sentences, and labels whose parameter says that they are one ("Menu Label", "Message Text", "Quest Title"). The JSON that the editor nests inside the strings (structures, lists, notes) is opened and written again with the same nesting. A value that also appears between quotes in the code of a plugin, in a script or in a note, or that is equal to a value left out (a file, a key), stays in the original; so does a plugin that is turned off, or that has no header.
   - **Plugin commands**: in MZ (357) the arguments, with the same rules; in MV (356), where a command is one line without types, only `D_TEXT` and `GabText`, which write on the screen exactly what follows them.
   - **The plugins' own files**: the JSON files in `data/` or in a folder of their own (quests, books, scenarios, the texts of one language). Whole sentences are translated, and titles next to them; a file that is a list of event commands is treated like an event. Keys and structure never change.

   The log says how many of these texts there are.
3. **Characters.** The actors' names stay as they are, also inside the sentences: they go into the game's names not to translate (see "How it works"). A name made of ordinary words of the game ("Knight", "Old Harold") is translated. In a Japanese or Chinese game the names are translated too, or nobody could read them.
4. **Whole sentences.** In the editor every line of a message is a command, and the author breaks the sentences by hand. PatchSmith joins them and translates them whole; the name of who speaks, lists, blank lines and sentences ended on purpose stay on their own line. Japanese and Chinese lines are joined without spaces.
5. **Line breaks.** The engine does not wrap messages, so the translation is wrapped again:
   - no longer than the longest line the game itself uses for that kind of message (with or without a face, scrolling text, description), measured with the widths of the game's font; codes such as `\C[2]`, `\V[1]`, `\!`, `\FS[20]`, `<br>` are never split and take no room, icons take theirs;
   - a message can need more lines than before. Beyond four, PatchSmith first uses the few letters left to the edge of the window and gives up the line breaks between the sentences; if they are still too many the engine opens a new page by itself, with the same face, and waits for a key;
   - descriptions only show two rows (or as many as the game uses): a translation that does not fit is requested shorter, and if it still does not fit it stays in the original. In a Japanese or Chinese game it is shortened with "…";
   - if a plugin wraps the messages by itself (Yanfly's or VisuStella's Message Core, or the `<WordWrap>` tag) the translation is a single line, with the plugin's own `<br>`. These plugins only break at the spaces: in Japanese, Chinese and Thai PatchSmith adds the `<br>` itself;
   - a word wider than the whole line is divided, or the end of it would not be seen: Thai has no spaces between the words.
6. **Font.** PatchSmith reads the characters of the game's font (`fonts/gamefont.css` in MV, `System.json` in MZ; `.ttf`, `.otf` and `.woff`) and adapts the letters it lacks (`è` → `e'`). If a letter has no replacement (Cyrillic, Japanese, the Polish `ł`...) all the translations keep the real letters: the engine is a browser, which draws each missing letter with a Windows font. This was checked with a page of its own in Chromium, with a font of only ASCII on a canvas as MV does, in 13 languages.
7. **Safe writing.** Only the translated texts are replaced in the file: one record per line, indentation, BOM and `\u` codes stay as they were. Before writing, the new file is read back and compared with the original: everything that is not text for the player must be identical. Backup, "Restore originals", "Fix translations" and the check after playing work as for the other games; with the game open nothing is written.

Games translated with the previous experimental procedure go back to the original first; the translations already made are kept.

The game's folder is the one with its program, even when the texts are some folders below (`www/`, or `resources/app/` with Electron): that is how PatchSmith notices that the game is open. A copy of the game inside its own folder (e.g. `www - Copy`) stays as it is.

If the sentences are in a file for each language or in a CSV table (some plugins do so), PatchSmith translates the original language's one along with the rest, and if your language is already there it says so.

**Limits:**
- names written with a plugin code inside the message (`\n<Name>`) stay in the original; so do the texts of the plugins that PatchSmith is not sure about (no header, unclear parameter, a word that the code also uses), the plugin commands of MV other than the two above, and the plugins' files that are not JSON (`.txt`, `.csv`, `.yaml`). With 20 sentences or more in the `.csv`, `.tsv` and `.txt` files that the plugins read, the outcome is "Translation partially installed" and says so;
- **saved games** keep the names, nicknames and profiles of the characters as they were when saving: they appear translated in a new game. The rest comes from the game's files, so it is translated in the old saves too;
- games whose data is encrypted are not translated: PatchSmith says so without touching anything. Those packed in `package.nw`, `app.asar` or the NW.js program are translated inside the archive (see "Packed web games"); not those packed by other programs (Enigma Virtual Box);
- games made with RPG Maker 2000 and 2003 keep their texts in another format and are not supported. For XP, VX and VX Ace see the next section.

## RPG Maker XP, VX and VX Ace games

These games keep the same things as MV and MZ (events, database, words of the menus), in files that Ruby writes with `Marshal`: `Data/*.rxdata` (XP), `*.rvdata` (VX), `*.rvdata2` (VX Ace). `patchsmith/ruby_marshal.py` reads and writes that format (version 4.8, from its public documentation): nothing in the file is executed, everything is kept (links between objects, encodings, the binary tables of the maps), and a file that would not come back identical byte for byte when nothing changes is left alone. `patchsmith/adapter_rgss.py` then uses the same procedure as MV and MZ: same choice of the texts, sentences joined and wrapped again, names that the scripts look up left in the original, file read back and compared before it takes the place of the original, backup and "Restore originals".

What is different:
- **Messages.** XP keeps the first line in the command 101 and shows four lines: a longer translation goes on in another message. VX and VX Ace open a new page by themselves.
- **Windows.** The widths are those of the engine (messages 440 pixels in XP, 512 in VX, 520 in VX Ace, less with a face), wider if a script changes the screen with `Graphics.resize_screen`. The size of a font in these games is its whole height, not that of its letters: PatchSmith takes this from the font. Descriptions have one line in XP and VX, which the engine squeezes a little when it is long, two in VX Ace; one that does not fit stays in the original.
- **Font.** Windows draws the letters with the font named in the scripts (`Font.default_name`), from the folder `Fonts` or installed on the PC. Letters it lacks are adapted (`è` → `e'`); a text with a letter that cannot be replaced stays in the original, and a language whose alphabet the font lacks (e.g. Japanese with Verdana) is refused: these games would show empty squares.
- **Words of the menus.** They are in `System` and, in VX and VX Ace, also in the script `Vocab` ("Buy", "%s levelled up!"). Of that script PatchSmith changes only the constants of the module that are a plain string on one line, with the same `%s` and `%d` in the same order. All the other scripts keep their bytes.

**Encrypted archives.** With the engine's option to encrypt the data the game has a single `Game.rgssad`, `.rgss2a` or `.rgss3a`. PatchSmith does not open it: it says so and changes nothing, also when a folder `Data` lies next to it.

**Limits:**
- texts written inside the other scripts (menus made by the author, messages of a custom battle system) stay in the original: with 20 sentences or more, the outcome is "Translation partially installed" and says so;
- texts of XP and VX that are not UTF-8 (written by other tools) stay as they are;
- **saved games** keep the map where the game was saved and the names of the characters: the dialogues of that map appear translated once you leave it and come back, the names in a new game;
- the widths come from the engine and from the game's own lines; a message window redrawn by a script with other sizes is only known through those lines.

## Packed web games

Many web games come in one archive: Electron's `resources/app.asar`, NW.js's `package.nw`, or the zip after the NW.js program. PatchSmith translates them inside the archive (`patchsmith/archive.py`), without unpacking the game.

The rest of PatchSmith sees files: the texts of the archive are extracted into a temporary folder and have paths such as `resources/app.asar!/data/Map001.json` in the game profile. They are translated there like the files of any web game, and at the end the changed ones go into the archive, once.

- The archive keeps all its bytes where they are: the changed files are added after the end and only the index is written again (in an asar it is at the beginning; if it grows, the few files it would cover are copied after the end too). Electron takes the place of each file from the index, so the order does not matter and unused bytes are ignored, in every version. The per-file fingerprints (`integrity`) are computed again when the archive has them; the files kept out of it (`app.asar.unpacked`) are translated where they are.
- The backup (`app.asar.patchsmith-originale`) is only the old index, a few KB to a few MB even for an archive of hundreds of MB; for a zip it is empty. "Restore originals" writes it back, cuts what was added and checks the fingerprint of the whole file. While writing, room for one copy of the archive is needed on the game's disk: it is checked first.
- The new archive is written next to the old one, read back and compared, and only then takes its place. If the archive is in use, nothing changes.
- Never changed: an archive checked by Electron (switch `EmbeddedAsarIntegrityValidation` on in the program) or by NW.js (`verified_contents.json`), a program with a digital signature and the game inside it, encrypted files, an index that does not add up. "Reapply" checks this again, in case the protection came with an update.
- Limits: zip archives over 4 GB; single files over 64 MB inside the archive are not read; the libraries (`node_modules`) stay as they are.

## TyranoScript games

Visual novels made with TyranoScript, or with TyranoBuilder and TyranoStudio, which write it (`patchsmith/adapter_tyrano.py`). The story is in the scenario files `data/scenario/**/*.ks`, also inside a packed game.

Translated: the sentences, the names shown with them (`#name`, `jname` of `chara_new`), and the texts of the tags that show one (`ptext`, `mtext`, `glink`, `button` hint, `dialog`, `edit` placeholder...), also when they reach the tag through a macro of the game. Labels, comments, `[iscript]`, conditions, variables and file names stay as they are.

- The saved games hold a position in the file: the index of the piece (tag, text, label) among those the engine finds. So each line keeps the same number of pieces. A piece no longer needed becomes `[r cond="false"]`, which does nothing; a word that has no piece of its own goes into the tag of the variable next to it (`[emb exp="'Hello, '+(f.name)"]`). The file is read back, and a translation the engine would read differently is not written.
- Tags inside a sentence are numbered placeholders for the translator. A sentence that the author split over several lines is translated whole.
- A name that the game's scripts compare stays in the original everywhere, so the scripts keep working.
- Word wrap: the engine does not cut words, except with the effects that move the letters one by one; in a Japanese game translated into a language with spaces those effects of `font` and `deffont` become `fadeIn`. If the game's settings (`WordBreak`, `defaultChEffect`) still cut words, the log says so.
- Versions before 2022 delete the spaces in the values of the tags: tabs are written in their place.
- Fonts: letters that the game's own font (`tyrano/css/font.css`) lacks are listed in the log; the engine, a browser, draws them with another font.
- Left in the original: texts written in the scripts, or given to a macro whose script uses them (the outcome is then "partial" and says so), texts in pictures, the title of the window, encrypted scenarios. Games of version 6 with the authors' own translation in the chosen language are left alone.

## Godot 3 and 4 games

PatchSmith only reads the game's data pack (`.pck`, also inside the executable) and never changes it. It puts next to the executable `override.cfg` (Godot's intended way to change the project's settings), a small script that Godot starts with the game, and the translations. There are three cases.

**The game has translation tables** (`.translation`, or gettext files `.po` and `.mo`): the script replaces the tables of the original language with a bridge to the translation. In gettext files the messages are often the English texts themselves, with no English table: the script then adds one. If the messages are names (`MENU_START`) and there is no table in the original language, PatchSmith says so and changes nothing. A Godot 3 `.po` file with plural forms is skipped by the engine itself, up to 3.6.

**The game has no tables**: its texts are in the scripts and in the scenes (`patchsmith/godot_texts.py`). Even then, Godot looks up every text of a label or a button in the tables before showing it, so the script can answer at that moment.

- **Finding the texts.** Scripts are read in text form (Godot 4.0-4.2) and compiled (`.gdc`, formats 100 and 101, from 4.3 on), scenes and resources in both forms, plus the `.json`, `.csv` and `.txt` files in the pack. File and node names, animations, messages for the developers and the like are left out. The scripts also say which variables end up on the screen (`label.text = option_name`, `menu.add_item(choice)`): the values that the scenes give them are texts even when they look like a word of the code ("fullscreen", "on"). A word taken by mistake does no harm: only what is shown gets looked up, and the game's code keeps seeing its own texts.
- **Texts composed while playing.** `"Pay %s to dig at %s?"` becomes `Pay {0} to dig at {1}?` for the translator, and an expression that recognizes the finished sentence for the script. What fills the gaps is translated too if it is a text of the game ("Mud Pit"). BBCode, numbers and capital letters are left out of the comparison.
- **Texts written one letter at a time.** If the game stops at the length of its own text, the script shows the rest of a longer translation too.
- **Texts nobody foresaw** stay in the original language and are noted in `patchsmith-visti.json`, next to the executable. The check after playing translates them, and so does the next "Analyze and translate". "Restore originals" removes that file with the others.

**The game has small tables next to its own texts** (often those of a menu made by others): with fewer than 300 texts in the tables, and at least 50 others in the scenes and scripts, no fewer than those of the tables, both are translated. The script also answers for the keys of the tables. A language that only the small tables have does not count as a translation of the game.

**Godot 3** (3.0-3.6, `patchsmith/godot3.py`) works in the same way, with these differences:

- **The pack** has format 1: no flags, and positions that count from the start of the file on disk even inside an executable. The compiled scripts (`.gdc`) have formats 12 (3.0) and 13, with other numbers for the words of the language and its functions. Encrypted scripts (`.gde`) are never opened: a game without tables that has them is refused, one with tables is translated from the tables.
- **Games with tables.** The script changes the tables in memory while the game starts. A `PHashTranslation` only knows its keys as hashes, so PatchSmith prepares its texts beforehand, in the same places; if an update of the game changed that table, it stays as it is until the next "Analyze and translate".
- **Games without tables.** From 3.4 the engine asks the script for each text, as in Godot 4. Up to 3.3 it cannot: the known texts go into the engine's tables at the start, and those composed while playing go there when a label or a button shows them. `RichTextLabel`, which in Godot 3 never looks for a translation, is translated by the script, unless the label contains something its text does not say (parts added with `append_bbcode`, links): those would be lost, so they stay in the original language.
- **Letters.** Godot 3 does not look for missing letters in the fonts of Windows. The script adds one (Segoe UI, or the font for Japanese, Chinese, Korean, Thai...) to the game's own as a reserve. Bitmap fonts cannot have a reserve.

Not covered in Godot 3, besides what is listed below: `ItemList` and `Tree`, which do not look for a translation.

Not covered: texts drawn without a label (`draw_string`) or added to a `RichTextLabel` with `append_text` and `add_text`, controls with automatic translation turned off, and texts inside images.

## Gettext catalogues

Many games made with Python, Lua or C++ keep one catalogue for each language: `locale/fr/LC_MESSAGES/game.mo`, `po/fr.po`, `lang/game_fr.mo` (`patchsmith/adapter_gettext.py`; the files are read and written by `patchsmith/gettext_files.py`, without other programs).

- **Finding them.** Catalogues with the same path and another language form a group. Those of Python packages, GTK, Qt, wxWidgets, launchers and installers are left out, and so is a game with fewer than 10 texts.
- **The original texts** are the messages themselves or, if these are names (`menu.start`), the texts of the English catalogue. The translator also receives the game's own translations in up to three other languages, as an aid to the meaning.
- **What is written.** A catalogue for the new language, with the code written as the game writes the others (`it`, `it_IT`, `ita`, `Italian`), its character set and the plural rule of the language. The same catalogue also takes the place of the original language, because PatchSmith cannot know whether the game's menu lists only fixed languages. If the game has no file for the original language, one is added; if it has one, it is replaced after a backup. The final window says which language to choose. The catalogues of the other languages are not touched.
- **Safety.** Each catalogue is read back before it takes its place. "Restore originals" removes the added files and folders and puts the replaced ones back, byte for byte. The check after playing notices catalogues removed or changed by an update.
- **A translation the game left halfway** is completed: its own texts stay. If at least half of the texts are already in your language, PatchSmith says to choose it in the game instead.

Limits: languages with three or more plural forms (Russian, Polish...) get the same translated plural in all the forms after the first; the fonts of these games are not checked; games made with web technologies that use catalogues are not covered.

## Files with a key=text on each line

Some games keep one file for each language, with a line for each text: `texts/en_US.lang`, `lang/english.txt`, `it.ini` (`patchsmith/adapter_lines.py`, the search is in `patchsmith/scan.py`).

- **Finding them.** The language must be in the path. A `.lang` file is enough on its own; `.txt`, `.ini` and `.loc` files, which can be anything, count only if the game has the same one in at least two languages. At least 95% of the lines, without comments and `[sections]`, must be `key=text`, and in the last three kinds at least 40% of the values must read like texts (not the keys and fonts of each language). The settings and the files of launchers and installers are left out.
- **What is translated.** Only the text: the key, the spaces, the quotes around it, a `;` or `,` after them and a comment after a tab stay as they are, and so do names for the game (`mob.pig.say`), addresses, files, colors and numbers. Minecraft's colors (`§e`) and icons (`:horse_ride:`) are protected like the other placeholders.
- **Where it is written.** In the file of the original language, with a backup. If your language is already among the files, PatchSmith says to choose it in the game instead. When the game's engine is not recognized it asks first, as for the other files.

## Official language: when the game already has it

Before translating, PatchSmith checks whether the game **already has the official translation** in the target language. If it does, it does not make a machine translation, which would be worse: it uses the official one.

**How it finds out:**
- **Steam:** for a game installed from Steam it reads, offline, Steam's cache with the official languages. It recognizes the install even through junctions and links. `patchsmith/steam.py` knows the cache's two layouts:
  - one file, `appcache/appinfo.vdf` (until autumn 2026);
  - 256 files, `appcache/appinfo/appinfo_00.vdf` … `appinfo_ff.vdf` (later versions of Steam): the appid says in which one the game is, and only that one is read. The format is described in the README of [SteamAppInfo](https://github.com/SteamDatabase/SteamAppInfo).

  If both are there, `appinfo.vdf` counts first: the new Steam moves its content into the 256 files and deletes it. Nothing is ever written in Steam's folder. The checksums in the 256 files are verified: a file that does not add up (Steam may be rewriting it) is read again a few times and then left alone. When the languages are not known, the log on disk says why (Steam's data not found, no data on that game, no list of languages).
- **A folder that is not a Steam install:** the game can be recognized by comparing the folder's executables with the games' launch paths in Steam's cache. The recognition is cautious:
  - installers (vcredist, DirectX, .NET...) and generic names (`start_protected_game.exe`, `game.exe`, `launcher.exe`...) do not count;
  - an executable launched by several games does not count;
  - on a tie nobody wins.

  Even so it only counts if the game's files say nothing **and** the folder's name resembles the game's; otherwise it is just a note, which does not block the translation.
- **Steam's store** (`patchsmith/steam_store.py`), only when Steam's data on the PC does not know the game's languages and its files do not have yours: usually two requests to `store.steampowered.com` (a search and the game's page), about a second in all, with nothing but the game's name or its Steam number. Everything it sends is in the log.
  - What it tries, in order: the number in `steam_appid.txt` next to the game's program, if its page has a name like the game's (a mod may keep the number of the original); the name given by the store that installed it; Unity's `app.info`; the version information of the main program; the name of the folder the program is in, if it does not say something else than the names before.
  - Nothing is asked for a disk, the user's own folders (Desktop, Documents, Downloads, OneDrive...) and a folder with more games in it, and a folder's name with the Windows user's name in it is never sent.
  - The name must be exactly the page's, apart from capitals, spaces, punctuation and trademark signs. DLC and demos do not count; with more games of the same name, only the languages they all have; a page at least six years newer than the program is a remake and does not count (not checked for Unity games, whose program is the engine's). The message shows the page's name and year.
  - If the files list two or more languages without the one you chose, they win, and the page is only a note in the log (for a game installed by Steam the page wins: the language may still have to be downloaded). If the page has the language, the sentences of a Unity game are not read. A game made for a console is never asked.
  - No connection, an odd answer or more than about 12 seconds in all: it goes on as before. To turn it off: `"ask_steam": false` in `settings.json` (with PatchSmith closed), or the environment variable `PATCHSMITH_ASK_STEAM=0` (the tests use it).
- **The game's files**, engine by engine:
  - Unreal: per-language `.locres` in the paks, including those of UE 4.26+/UE5 if they are not encrypted; only the game's texts count, not the engine's or the plugins'. Also the languages that have their own version of the assets with the texts (`Content/L10N/<language>/`, in paks and IoStore containers). Unreal 3 and older: the files of texts that end with the name of their language (`Localization/ITA/*.ita`, `System/*.itt`; not the engine's own messages), for the languages with at least half as many files as the largest one;
  - Unity: active languages of I2 Localization and Unity Localization. If they say nothing and Steam doesn't know the game, the language of each sentence in its files: the language is there with at least 150 different sentences, a fifth of those of the largest translation and a twentieth of the English ones. A game in one language only has no translations;
  - XNA/.NET: language satellites;
  - GameMaker: per-language files (also JSON with comments and the code attached to the name, like `stringsIT.json`) and filled columns of CSV tables.

Variants matter: for Chinese the script (zh-TW and zh-CN are different languages and are never swapped); for the other languages the exact code is preferred, then the language without region.

Portuguese and Spanish have two varieties each. The one you chose comes first; if the game only has the other one (for example only the Portuguese of Portugal and you want the Brazilian one), PatchSmith still says that there is an official translation, naming the one that is there: "The game already has an official translation in Portuguese (pt) (you chose Brazilian Portuguese (pt-BR))". You can choose it, or translate anyway. A code without a region in the game's files (`pt`) does not say which variety it is: if Steam lists the Brazilian one, that holds.

**What it does:**
- **Unreal:** it sets the language in the user's `GameUserSettings.ini`, `[Internationalization]` section. It only changes the `Language`/`Locale`/`Culture` keys already there, otherwise it adds `Culture`. It uses the exact name of the language folder, for example `it-IT`. It looks for the file in `%LOCALAPPDATA%\<Project>`, in the game's folder and in `Documents\My Games\<Project>`. It only does so with the game closed, and does not write if the game has its own language setting: in that case it gives instructions. Each line keeps its own line ending, even when they are mixed in the file.
- **Unity with I2 Localization:** it sets the "I2 Language" preference, in the Windows registry, to the language's exact name (for example "Italiano"). It only touches that value, with the game closed, and only if the game has already been started once. If the game changed I2 to save the language its own way (for example `LastSelectedLanguage`), it touches nothing and gives instructions. Even when it sets it, it is an attempt: if the game starts in another language, it must be chosen in its menu.
- **Steam:** it says where to choose it. The "Properties > General > Language" menu only appears if the language can be selected from Steam; otherwise it must be chosen in the game's options. PatchSmith does not change Steam's files.
- **In the other cases:** it explains exactly how to turn it on.

Every changed setting is recorded in `languages/`. "Restore originals" puts it back as it was, line by line, but only where the game or the user did not change it in the meantime. It does this last: if it cannot (game open, read-only file), the rest of the restore goes on and the record stays for a retry.

If it does not find the game's settings, the first time it asks to start the game once. The following times it says to choose the language in the menu.

If a PatchSmith machine translation is still installed, the message says so.

To translate anyway: `--translate-anyway` from the command line, or "Yes" in the interface's question. In that case the official language check is not done, and a language set earlier by PatchSmith goes back to how it was, so the installed translation shows. `smith auto` exits with 0 also when it handled the official language.

PatchSmith **does not change** unofficial components, such as files that replace Steam in non-original copies.

## Configurator: game settings changed from outside

Some games have Italian inside them, but no setting to choose it. The configurator changes what is needed **in the game's own files**, always reversibly:
- **verified backup** next to every touched file (`.patchsmith-originale` + `.patchsmith-info`, as for translations): "Restore originals" puts everything back, even without a record;
- **record** in `configurations/`: what was changed, when, and the consents given;
- **all or nothing**: if a file cannot be written, those already written go back to how they were;
- **with the game closed**, checking free space and read-only files;
- if a game update replaces a file, the new file becomes the original (the old backup is kept) and the change is reapplied.

**Changes to executables.** They are made only with your consent: PatchSmith asks the first time for each game, then remembers it (for example to reapply after an update). From the command line: `smith auto <folder> --modify-executables`. The digital signature of changed executables is no longer valid: if Windows' Smart App Control is on, PatchSmith does not change them, because Windows would block them. Some antivirus might flag them.

Knowledge about individual games lives in **profiles of games** (`patchsmith/games.py`). Each one finds the changes by a verified **byte pattern**, never by a fixed address: a different version of the game is refused without touching anything.

### Game profile: KINGDOM HEARTS HD 1.5+2.5 ReMIX
- **How it chooses the language:** each of the 6 programs (KH1, Re:CoM, KH2, BBS, launcher menu, Theater) asks the platform (Steam/Epic) for the language and converts it into a code (English 1, German 3, French 4, Spanish 5, Italian 6). For any other answer it uses a default value: English. It has no other language setting. The texts of all these languages are already installed.
- **What PatchSmith does:** it changes the default value, 1 byte in each of the 6 executables. So the answer "English" leads to Italian, while French, German and Spanish chosen by the platform stay respected. The game works as with Italian chosen in Steam: Italian texts, menus, fonts and images with writing; the voices stay the original ones.
- **What it does not touch:** the protected launcher (`ReMIX.exe`) and Steam's components.
- Before the first change it copies the saves to `save-backups/` (read only).
- If you have the game installed from Steam with Italian selectable, PatchSmith points you to Steam's menu instead of changing the executables.

Coming with the same framework: resolution, windowed/fullscreen mode and FPS limit (for Kingdom Hearts they are in `config1525.dat`).

## What works today

| Engine | Status |
|---|---|
| Electron / NW.js / HTML5 | **Supported**: JSON data + menus (injector), stories written in ink, Construct 2 and 3. Tested on Sudoku Mansion |
| RPG Maker MV/MZ | **Supported**: dialogs, choices, menus and database in the game's data files, wrapped to the game's windows; **new**: the texts that the plugins show (parameters, command arguments, their JSON files) when it is certain that they are for the player. Names that plugins look up and scripts stay as they are. Tested on the data files of public projects |
| RPG Maker XP, VX, VX Ace | **Supported (new)**: dialogs, choices, menus, database and the script `Vocab`. Encrypted archives (`.rgssad`, `.rgss2a`, `.rgss3a`) are refused. Tested on the data files of public projects of the three versions |
| Unity (Mono, 32/64-bit) | **Supported**: automatically installs and configures BepInEx + XUnity.AutoTranslator, which translate the texts inside the game while you play. Tested on Rubinite (Unity 6) |
| Games with encrypted files (e.g. Electron with GemShell) | **Translated while you play**, if the game has a plain-text `resources/app/preload.js` running in its page (`contextIsolation:false`, `sandbox:false`, as with GemShell). The encrypted file is never opened or touched. At the end of `preload.js` (with a backup) PatchSmith adds a script that translates the page's texts: those already translated from `patchsmith-dizionario.json`, new ones requested from PatchSmith's translator, which starts and closes with the game. Numbers are removed and put back ("{{A}} minutes"); accented letters the fonts lack become e', a'. A screen's new lines are requested together and the local translator does them in parallel (test: 40 lines in about 4 seconds). A pending line stays hidden at most one second, then the original shows until the translation arrives. Without that `preload.js` the game cannot be translated, and PatchSmith explains so without touching anything. Tested on Now That's a Big Dragon (on-screen text test). Steam emulator folders (`steam_settings`…) are never scanned |
| Unity with Unity Localization (also IL2CPP) | **Supported** for IL2CPP games: it translates the English text tables inside their bundles, without mods, even when the catalog checks the bundles' checksums. Also with the binary catalog (`catalog.bin`). In Mono games it adds to XUnity, for animated dialogs. Tested on SWORN; Big Dig with `catalog.bin` |
| Unity IL2CPP (64-bit) without Unity Localization | **Supported**: installs BepInEx 6 and XUnity.AutoTranslator for IL2CPP, which translate the texts inside the game while you play; the first start takes a few minutes longer. Unity 6.5.1 and later included (**new**). 32-bit: not yet |
| Unreal Engine 4 (unencrypted paks) | **Supported**: it translates the `.locres` files and adds them as a patch pak, without touching the original paks. Tested on Dungeon Defenders: Awakened |
| Unreal Engine 4.26+ and 5 (unencrypted paks, also with IoStore and compressed with Oodle) | **Supported**, like Unreal 4 |
| Unreal Engine without `.locres` files | **Supported (new)**: it reads the texts from the game's assets and adds a `.locres` in the patch pak. Tested on the assets of Bloodstained: Ritual of the Night |
| Unreal Engine 3 and older | Detected, not supported: they keep their texts in another way. If the game already has your language, PatchSmith says so |
| Unreal Engine with encrypted paks | Detected, not supported: PatchSmith does not bypass developer protections |
| XNA / FNA / MonoGame with localized .NET resources | **Supported**: adds translated satellites, with characters adapted to the game's fonts. Tested on Rogue Legacy |
| XNA / FNA / MonoGame without localized resources | Detected. The game's text files (JSON, CSV): experimental, with characters adapted to the game's fonts. Texts in the code: not supported yet |
| GameMaker with external localization files | **Supported**: translates the original language's files with a backup, adapting characters to the game's fonts: line files (Dokimon), per-language JSON dictionaries (Forager; also with sections, comments and the code attached to the name, like Another Door) and CSV tables with one column per language (like Megaloot) |
| GameMaker with texts only in the code (data.win) | **Supported** if compiled for the virtual machine (VM): only the texts that surely appear on the screen are translated, with a backup. Compiled with YYC: the same, inside the game's program, if it is 64-bit and you agree to change it |
| Godot 3 and 4 | **Supported** (**new**: Godot 3, and the `.po` and `.mo` files), with Godot's translation tables (`.translation`, `.po`, `.mo`; all the tables of the language, if there are several) or without them (texts in scenes and scripts, see [Godot 3 and 4 games](#godot-3-and-4-games)), with the data pack in a `.pck` or embedded in the executable (also a signed one). It reads the packs of Godot 3.0-3.6 (format 1) and 4.0-4.8 (formats 2, 3 and 4), without touching them, and compares the contents with the MD5 in the pack's list: a pack laid out in another way is refused, never read wrongly. Then it translates and puts next to the executable `override.cfg` (Godot's intended way to change the project's settings) with a small script that, at startup, puts the translation in place of the English tables and adds the Italian language. BBCode color codes (`[color=...]`) protected. Not translated, and the outcome says why: encrypted packs and scripts, games whose developers turned `override.cfg` off (possible from Godot 4.6). Tested on You Know The Drill (Godot 4.4); the reading of the pack also on Digseum (Godot 4.2, without tables) |
| Games with gettext catalogues (`.mo`, `.po`) | **Supported (new)**: adds a catalogue for the new language, and puts it in the place of the original one too, with a backup (see [Gettext catalogues](#gettext-catalogues)). The reading of `.mo` files was compared with Python's on 366 real catalogues of programs |
| Files with a `key=text` on each line (`.lang`, `.txt`, `.ini`, `.loc`) | **Supported (new)**: translates the file of the original language, with a backup (see [Files with a key=text on each line](#files-with-a-keytext-on-each-line)) |
| Stories made with Twine | Not supported: the links between the passages are written inside the texts, and translating them would break them. PatchSmith recognizes them (`detection.twine_page`) and changes nothing |
| Web games packed in one archive (`app.asar`, `package.nw`, NW.js executable) | **Supported (new)** (`archive.py`): JSON data, menus, RPG Maker MV/MZ and TyranoScript inside the archive. Not touched: archive checked by the program, signed program, encrypted or damaged archive |
| TyranoScript / TyranoBuilder / TyranoStudio | **Supported (new)** (`adapter_tyrano.py`): scenario files `data/scenario/**/*.ks` and the engine's messages (`tyrano/lang.js`). Texts in the scripts stay in the original |
| Ren'Py 6.18 or newer | **Supported**: reads dialogues, menus and screens from the scripts (`.rpy`, `.rpyc`, also inside `.rpa` archives) and adds the translation as new files, without touching the game's own. Encrypted scripts and archives in a format of their own: refused. Tested on The Question |
| KiriKiri, Wolf | Detected, not supported yet |
| Console games run on the PC by an emulator or a port (Xbox, PlayStation, Nintendo...) | Recognized, not supported: their texts are in each game's own formats, not in a PC engine's |

**Limits:**
- Machine translation has no context: the quality is machine-translation quality.

## Translators

| Translator | What it needs | How much | Notes |
|---|---|---|---|
| **Local translator** (recommended) | A one-time install: Ollama (1.5 GB) and a Hy-MT3 model by Tencent (Fast: 1.4 GB; Quality: 5.2 GB). Best with a graphics card (see "Graphics cards") | **No limit** | It translates on your PC: no account, no quotas, no blocks; after the install it also works offline |
| **DeepL** | Your own free key: a "DeepL API Free" account on deepl.com/pro-api (it asks for a card for verification, it charges nothing) | 500,000 characters a month (Forager: about 42,000) | Official API, the best quality for Italian. Clear errors: wrong key, monthly characters used up. The **Check** button next to the key tests it right away and says how many characters you used this month. PatchSmith asks it for the informal tone, where DeepL has one for that language (`formality: prefer_less`), and tells it that the text comes from a video game (`context`, which DeepL does not count among the characters). If DeepL refused them (HTTP 400), it asks once more without them and no longer sends them in that session |
| **AI service** | Your own key of one of the services in the list (OpenAI, Anthropic Claude, DeepSeek, Google Gemini, Mistral, OpenRouter), or the address of another OpenAI-compatible service; LM Studio on this PC needs no key | Those of your account; the service charges for the texts | Many lines per request, with the hints the local translator gets too. **List models** asks the service which models it has; **Check** translates two words with the key and the model (it costs a few tokens) |
| **MyMemory** | Nothing (no account); with your email the limit goes up to 50,000 characters a day. The email is not confirmed: it only raises the limit. **Check** verifies that it is written correctly and that MyMemory accepts it | 5,000 characters a day without email, 50,000 with | Official public API. One request per line: it is slower |
| **Free Google** | Nothing | Not stated | **Unofficial**: Google does not intend it for programs (its `robots.txt` excludes it) and since September 2026 it often refuses these requests from the very first one. In the menu it is called "Free Google (unofficial)"; when you choose it a dialog explains the blocks (once per session) |

**AI services.** PatchSmith speaks two protocols, OpenAI's chat (`/chat/completions`) and Anthropic's Messages API. No model name is written in the program: the list comes from the service, and a name can be typed.
- **What is sent:** the texts of the game, numbered, up to 40 lines or 6,000 characters per request (15 lines or 2,000 characters for a program on this PC), four requests at a time; for each line, when there are any: its key in the game's files, the official translations in other languages, the space it has, the letters the font lacks, the terms of your glossary, and whether the main character it speaks to, or the character who says it, is a woman or a man, if you said so (not their name).
- **Checks:** the same as the local translator (codes, numbers, line breaks, language of the answer, names). The lines that fail are asked once more with the reason; then they stay in the original language, and in that session they are not sent again. If the service refuses a content, the request is split until only the refused lines are left out.
- **The cost:** before the first request for a game PatchSmith says how many texts and characters it is going to send, with a rough number of tokens, and waits for your yes. The yes covers that amount plus a margin for the lines asked twice (a quarter more, and 2,000 characters); beyond it, or for another game, service or model, it asks again. It does not know the prices: they are on the service's website. The AI service never starts in place of another translator. From the command line: `--backend ai`, with a question in the console or `--accept-cost`.
- **While you play:** only if you choose it at the end of **Analyze and translate** for that game, up to 500,000 characters each time you play, instructions included; beyond that the next translator in the row is used. The choice is for the service you had then: if you change it, PatchSmith asks again.
- **The key:** it is in `settings.json`, like the DeepL one, one for each service (or in `PATCHSMITH_AI_KEY`, with `PATCHSMITH_AI_SERVICE`, `PATCHSMITH_AI_MODEL` and `PATCHSMITH_AI_ADDRESS`). It is not in logs, game profiles or reports. It travels only over https, or to a program on this PC, and a redirect to another address is not followed.
- **Errors:** wrong key, no credit left, model not found, content refused and service down are explained in plain words. With "too many requests" PatchSmith waits the seconds the service asks for, up to 5 minutes; beyond that the service is paused until then.

**Regional languages.** Besides Portuguese and Spanish, **To** has **Brazilian Portuguese (pt-BR)** and **Latin American Spanish (es-419)**. The game's language (**From**) stays without a region.
- **What each translator receives:** DeepL `PT-BR` and `ES-419` (if it refuses the latter, its `ES`, and the window says so), MyMemory `pt-BR` and `es-419`, the local translator and the AI services the full name of the language (the former TranslateGemma models also a code of their list: `pt-BR`; `es-MX`, because `es-419` is not there). Free Google receives `pt` (its Portuguese is the Brazilian one) and `es` (it has only one Spanish).
- **In the games:** the regional code is used where the game or the program inside it knows it (XUnity's `Translation/pt-BR` folder, the pak of Unreal, `pt_BR` in Godot, `português_brasil.json` in GameMaker) and the language without a region where it is the one that works (.NET satellites, `es` in Godot, which only has regions of two letters). XUnity's own Google does not know these codes: without PatchSmith's translator, the lines met while playing stay untranslated, and the log says so.
- **Memories:** each variety has its own (`memory/<game>.pt-BR.json`, `memory/comune.en-pt-BR.json`). The translations in `pt` and `es` made before stay where they are, and choosing that language again finds them. When a game goes from one variety to the other for the first time, your corrections come along; the rest is translated again.

**Local translator.**
- **What it installs:** Ollama 0.40.4 (official release from GitHub, MIT license, SHA-256 checksum verified) and the chosen model: Hy-MT3, made by Tencent for translating (Apache 2.0 license, 102 languages, all of PatchSmith's among them), from its authors' page on huggingface.co. When the download ends PatchSmith checks that the file is the one it was tested with (SHA-256). Everything goes into `components/ollama`, next to PatchSmith: nothing is installed into Windows. PatchSmith remembers where it is (`%LOCALAPPDATA%\PatchSmith\local-translator.json`): another copy of PatchSmith on the same PC, or the next version extracted into another folder, uses the same one instead of downloading the gigabytes again (a complete installation of the copy's own comes first). The server only starts while translating, only answers this PC (127.0.0.1, its own port) and closes at the end, even if PatchSmith closes badly. It does not use or touch an Ollama that is already installed.
- **The two models**, measured on an RTX 3060 Ti 8 GB with 100 sentences of a game:

  | Model | Time per text | A game of 1,700 texts | Memory of the graphics card |
  |---|---|---|---|
  | **Quality (7B)**, default if downloaded | about 0.2 s; about 1.4 s if only two thirds of it fit in the card | about 6 minutes | 5.8 GB |
  | **Fast (1.8B)** | about 0.1 s; about 1 s with the processor alone | about 3 minutes | 2 GB |

  In a blind test (160 texts of a game in six languages, marks from 1 to 5 given without knowing which model had written what) Quality got 4.3 and Fast 3.9; the models of the versions before 0.8.0, Google's TranslateGemma 12B and 4B, got 4.2 and 3.6. Those still work if you had downloaded them, as "Previous Quality" and "Previous Fast": the first takes 2.5 to 4 s per text, the second 0.25 s.

  Before starting PatchSmith shows the estimated time, and after the first lines it recalculates it on your PC. The speed measured is remembered (`local-translator.json`) and is the one of the next estimates. **Space:** about 8 GB free for the Fast model and 12 GB for the Quality one, since the archive of Ollama is extracted next to itself; what remains is less. While it downloads, the bottom line says how many GB have arrived and how many minutes are left; a download interrupted resumes from where it was. If the model is slow (for example without a graphics card), it says so and recommends the Fast model. Before installing, the interface suggests the model suited to the graphics card's memory (Quality from 8 GB up, otherwise Fast; Quality is also offered from 6 GB, with its longer time); after the install a test sentence says whether the model fits in the graphics card and how fast it is.
- **Graphics cards:** PatchSmith was tested with an NVIDIA card (the times above). AMD and Intel cards should work too, through Vulkan, which is included in Ollama and needs nothing more than the card's driver: nobody has measured their speed with PatchSmith yet. Graphics built into the processor are left out by Ollama, which then uses only the processor (much slower). The log on disk, also inside **Create report**, has the line with the cards Ollama found and the library it uses for each one ("Graphics cards seen by the local translator").
- **What the model receives:** one line at a time, with the request its authors recommend and nothing else. In the tests of December 2026 (305 sentences of three games, compared with their official translations) every hint made the translations of Hy-MT3 worse: a description of the game, the text's key in the file, its official translations into other languages. It only receives what you ask for: the terms of the glossary, whether a sentence is said to, or by, a woman or a man, a shorter text where there is little space, the letters the game's font does not have. An answer that copies a part of the request is discarded.
- **What the former models receive** (TranslateGemma, which translates better with some help): a fixed context ("text of a video game, address the player informally") and, in language files with official translations (e.g. Forager), the text's key without the final number (`configWeather`, `itemName`) and up to 3 of the game's official translations, only to understand the meaning. If the answer is identical to one of them, it retries without references, and keeps it only if it comes back the same: "corona" is fine, "saque" is not.
- **Checks on every translation:** PatchSmith removes what the model adds on its own:
  - quotes and notes in parentheses;
  - several alternative translations for a name ("edificio; costruzione");
  - the final period or the dots where the original has none.

  If the original starts in lowercase, the translation stays in lowercase too. It discards instead answers with surrounding text ("Translation: …"), refusals, the wrong script, changed numbers, repetitions, extra line breaks (or missing ones, in a multi-line text), anomalous lengths and lost placeholders.
  - A discarded answer is retried with different parameters. If it had changed a number, it retries with the instruction to keep them as they were ("200% more" translated "il doppio" becomes "il 200% in più").
  - Small numbers written in words are accepted only with unambiguous words: "1 or more" translated "uno o più" is fine, but "un" and "sei" are not.
  - Codes damaged by the model (`[[4]Spine`, `[0]`, `[[2]〕`) are put back in order. Line breaks the model adds to a one-line text become spaces. If a code is missing, it retries with the instruction to copy them all; there is a third attempt for texts discarded twice.
  - A value with a sign at the start (`-1 Dash Charge`, `+25% damage`) is protected like a code.
  - If only one placeholder is wrong, the pieces between the codes are translated separately.
  - If it still does not work, PatchSmith retries right away in another way (see "Discarded texts and translations to redo").
- **Several lines together:** with the Fast model the graphics card translates 4 lines at a time, about 1.3 times faster (measured on an RTX 3060 Ti: 0.10 s per line against 0.14). The Quality model, which does not fit entirely in the graphics card, goes one line at a time.
- **Do not start the game while translating:** the graphics card is busy. **Stop** interrupts between one line and the next, and the translations made stay saved.

**Discarded texts and translations to redo** (applies to every translator; seeds only to the local one). A text discarded by the checks used to be retried with the same parameters, and the answer was the same: "run it again" did not help. Now:
- **Right away, in the same run**, discarded texts are retried in another way: each sentence and each piece between codes on its own, with new seeds (derived from the text and the attempt number, and slightly higher temperatures: at temperature 0 the seed changes nothing). The model stays the one you chose: PatchSmith does not load the Quality model on its own instead of the Fast one. The texts that remain can be re-translated, if you want, with the Quality model from "Fix translations".
- Those that stay in the original go into `memory/<game>.it.problemi.json`, with the reason (for example "discarded by the checks (different numbers)") and the attempts made. At the next "Analyze and translate" they are retried **with entirely new seeds**. The final dialog says what PatchSmith already tried and lists them with "Show remaining".
- **Translations that cannot be written into the game** (characters the game's fonts lack, a shape different from the original, extra lines): they go into `problemi.json` with the reason. If PatchSmith had written them, with "Analyze and translate" it redoes them **right away** with the right instruction (for example "do not use: →"); if "Reapply", which does not translate, finds them, it redoes them at the next translation. The previous translation stays until a better one arrives. If you had fixed them yourself, they stay in the memory and the final dialog tells you to fix them with "Fix translations".
- **Saved translations checked again:** at every translation the entries written automatically (also by earlier versions or by Google) are checked again with the current checks: letters or words of another language (not counting tags, codes and titles in quotes), numbers, lines, placeholders, a translated game name, a copied official translation of another language. Those that fail are redone, starting from new seeds (with the same ones as the first round the answer would be the same); if redoing them fails, or the new translation still does not pass, it stays noted in `problemi.json` as suspicious, even if it can be written into the game, with the attempts made. Your corrections are never touched. After 6 attempts a translation is left as it is. A copied official translation only counts for sentences: a word identical in two languages ("Oro" in Spanish and Italian) is normal.
- **Unexpected problems:** an unexpected translator error during the new rounds does not stop the work: the translations made are written into the game and the remaining texts go into `problemi.json`.

**Shared memory of all games** (`memory/comune.en-it.json`, applies to every translator). Besides each game's memory, PatchSmith keeps the **short texts** (up to 4 words: "options", "back", "press any key") already translated for other games, and does not translate them again.
- Long sentences do not go there: across different games they are almost never repeated identically, and their meaning depends on the game.
- Only the texts **translated in that run** that pass the current checks enter it (not the old entries of the game's memory) and the corrections made by hand. Next to it, in `comune.en-it.origine.json`, there is where each entry comes from: translator, model, PatchSmith version and game, or "corrected by hand".
- Entries without an origin (put there by earlier versions) are used only if they pass the current checks; otherwise the text is translated again and the entry replaced. An entry that translates a game's name (for example its title) does not apply to that game. The checks look at the form, not the meaning: "Obsidian" translated "Obsidiano" passes, and must be fixed by hand.
- If you fix a short text with "Fix translations", the correction goes into the shared memory right away and the games translated afterwards use it (also a text left untranslated that you translated yourself; an entry already fixed by hand in another game stays that one). A correction identical to the original (for example a name left in English) only applies to that game.
- "On" and "Off" of an option have a fixed translation in 21 languages (`language.switches`: "Sì" and "No" in Italian), if the game is in English and has both words. Alone, a translator takes "on" for the preposition. A correction made by hand stays.
- No single-word dictionaries are used: a sentence translated word by word comes out badly ("light" can be "luce" or "leggero").

**How PatchSmith avoids getting blocked by online services.**
- **A cautious limiter**, shared between the interface and the command line:
  - Google: at most one request every 4–6 seconds, 8 a minute, 60 an hour;
  - before starting it shows how many requests are needed and how long it will take.
- **At the first refusal it stops right away**, without insisting, and remembers until when not to retry:
  - refusal at the first request (access not accepted, not a limit exceeded): 1 day, then 3, then 7, then the service stays disabled until you turn it back on;
  - refusal after successful requests (rate limit): 1 hour, then 6, then 24.

  Insisting during a block can make it longer. PatchSmith does not look for other ways around a Google block: to continue right away you choose another translator, preferably the local one (the block messages recommend it, and before "Analyze and translate" a paused translator proposes "Use the local translator").
- The translations already made always stay saved: work resumes from where it stopped.

## Roadmap

- **Phase 1:** RPG Maker 2000/2003.
- **Phase 2:** the other Japanese visual novel engines, such as KiriKiri.

## Tests

**All the tests together:** `python -I test/run_all.py`. Each test gets its own empty folder, with its own profiles, memory and settings inside (a temporary `PATCHSMITH_DATA` folder just for it). `%LOCALAPPDATA%`, `%APPDATA%`, `%TEMP%` and the user folder are test folders of its own too. So the options, saves and crashes of real games are never touched, and a test does not see what another one left behind.
- Each test's output goes into `logs/<test>.txt`, in the work folder. A test lasting more than 15 minutes is stopped, together with the programs it started.
- At the end it checks that PatchSmith's real data (profiles, memory, settings…) did not change.
- The work folder is deleted if everything passes; `--keep` keeps it, `--work <folder>` chooses it (for example on another disk).
- With names it runs only those tests: `python -I test/run_all.py test_unity test_xna`.
- `test_gui` runs on a fake web game created by the test (`test/fake_web_game.py`): PatchSmith's window opens for a few seconds. It starts with settings already saved, which at the end must still be as they were.
- `test_safety` needs a **copy** of a game: `--safety <copy> <relative file.json>`. Without the copy it is skipped, and says so.

The individual tests:
- `python -I test/test_regressions.py <empty-folder>`: problems already solved on real games, so they do not come back. Covers:
  - Unity 6: BepInEx starts at the first MonoBehaviour, Unity 2022 is not touched, the existing configuration is kept;
  - IMGUI interfaces (also in a game module or in `Assembly-UnityScript`, not in third-party libraries), the game's DLLs and keys written in XUnity's configuration;
  - texts in `UnityEngine.TextMesh`, with DLLs really compiled by Windows' C# compiler: used by the game's code, only by TextMeshPro's demonstration classes, by a third-party library or not at all;
  - a Unity Localization catalog that checks the bundles' checksum (CRC), also with the text at an odd position;
  - numbers with a decimal point ('2.5') in the local translator's check;
  - key names in web games (`<kbd>`, `class="key"`), with node.js also on the real injector;
  - XUnity's test options always off in the configuration;
  - the real logs, trimmed and anonymized, in `test/data/signals/` (see their `README.md`), also Windows crash events and the lines journal.
- `python -I test/test_checks.py <empty-folder>`: the after-play check, with fake games and the trimmed real logs of `test/data/signals/`. `%TEMP%`, the user folder and `%LOCALAPPDATA%` are test folders. Covers:
  - Unity: a startup crash of the right copy (the other copy's, in the same folders, does not count) fixed with BepInEx's entry point; `LogOutput.log` without "startup complete"; Google stopped in `Player-prev.log`; a translator command with a Python that does not exist; changed configuration; a journal with temporary lines (cache lines replaced, the line fixed by hand stays) and lost lines put back in the memory; temporary files; everything read-only without writing anything, with the game open without writing anything, then fixed; a second check that does nothing; a crash even after the fix that proposes "Restore originals" without doing it;
  - a game installed with an old version (like Rubinite): Google paused, stated with the date, PatchSmith's translator put back, version updated, "Install the local translator" if there is no translator;
  - files removed by the antivirus put back once, and to do if they go missing again;
  - web game: files put back to the original by the game (Reapply on its own), updated ("Analyze and translate"), crash in the Windows log ("Restore originals" to confirm; real events 1000 and 1026 read also in the Windows encoding);
  - GameMaker (added language not chosen or removed), Unreal (language and pak not loaded), XNA (satellite removed, game updated);
  - `smith.py check --dry-run` (code 2, nothing written), the outcome dialog, the report and the `<game>.controllo.json` file, which is not a profile and is not deleted;
  - the cases found in the review: logs over 2 MB (a long session is not a startup crash, the errors at the end of `Player.log` count), interrupted install (only "Restore originals"), a profile without a folder, an Unreal log with the project folder, Windows crashes from before the last check, PatchSmith updated, a live translator started without translators, a command line with a damaged profile (the other games are checked, code 1);
  - the check at opening that does not re-translate the journal's lines (they stay to do with "Re-translate", the journal does not advance, lost lines are saved anyway) and then re-translates them with the button; a Unity 6 game with an incomplete `LogOutput.log` and no crash (just for information), with a crash in the Windows log ("does not accept mods" to confirm) and "even after the fix" only if the fix happened;
  - "Fix translations" corrections saved with the Unity game open, written by the check (with the game closed, once; a line changed by hand stays), a different version with the configuration to put back said in a single message, the report with pending corrections and the fonts' letters; "Re-translate" with the local translator not installed (lost lines are saved, the button is "Install the local translator").
- `python -I test/test_preliminary.py <empty-folder>`: the checks before starting and the safe defaults, with simulated running processes, free space, Steam and graphics card. Covers:
  - game open (also for Reapply and Restore), unknown, identical or out-of-list languages, a folder that cannot be written (also inside Program Files; the test file does not remain), little space, Google paused (Install or Use the local translator), local translator not installed (no question before reading the game: it stops before touching it);
  - the same game in another folder: identity from Unity, Steam, executables and name (without the programs many games share, such as `createdump.exe` or DOSBox); a failed copy of the translations does not stop "Analyze and translate"; a copy reusing the original's memory (a correction by hand too), a moved game bringing its profile along, no proposal for another language or an empty memory;
  - local translator as default even when not installed; video memory from `nvidia-smi`, the Windows registry and WMI (at the 4 GB limit it is unknown; `nvidia-smi` and PowerShell never from the current folder) and the suggested model; `smith.py local` with the suggested model and `--install` with the test sentence;
  - the test sentence after the install (graphics card, processor only, sentence left untranslated, server that does not start) and the block messages recommending the local translator.
- `python -I test/test_legacy.py <empty-folder>`: the files written by earlier versions, with Italian keys and codes (`patchsmith/legacy.py`). Old game profiles, settings, check states, journal lines, records, backup information and manifests read with the English names, the maps of files and texts left as they are, the new files unchanged; PatchSmith's readers with old files (game profile found by its folder, backup information, the BepInEx plugin's state and command); `migrate_formats` rewrites profiles, records and settings keeping each original as `.italian-keys`, never the translation memories.
- `python -I test/test_user_data.py <empty-folder>`: the data folder (`PATCHSMITH_DATA`). Checks the paths with and without the variable, `smith auto`/`status`/`restore` on a fake game, the Unity live translator's command, saving the settings and the move from the Italian folder names to the English ones (moved without losing anything, components merged, profile requested with the old path).
- `python -I test/test_github.py <empty-folder>`: the newer version, asked to a fake GitHub on this PC (right and wrong answers, no connection, check turned off, nothing about the user in the request), and README, LEGGIMI and CHANGELOG with the current version and the right link to its zip.
- `python -I test/test_updater.py <empty-folder>`: the **Update** button with fake versions and a fake GitHub on this PC: what is refused (wrong size or SHA-256, names outside the program or among the user's data, incomplete packages, a version that does not start), **Stop**, the replacement of the files with the user's data identical, the return to the previous version with a file in use, an update cut short. The real update of a whole package, which closes and opens again, is in `test_package.py`.
- `python -I test/test_run_all.py <empty-folder>`: the program that runs all the tests. Checks that every test has its own data and folders, that a stuck test stops together with the programs it started, that the real-data check notices every change and that the list of tests without arguments is right.
- `python -I test/web/make_page.py`: generates `test/web/index-inline.html`, the page that tests the injector in the browser (dynamic texts, attributes, `<option>`, buttons also of one word like `PLAY` and `OK`, canvas, HTML entities).
- `python -I test/test_formats.py <empty-folder>`: the language file formats of new games and their engines' limits, with fake games built on the model of real ones (no real game text). Covers:
  - JSON with `//` and `/* */` comments, trailing commas and sections (Another Door style): read, rewritten identical byte for byte except the translated sentences (also BOM, CRLF, numbers such as `1.50`, `\u` escapes), a changed non-string value that is not written, damaged files that stay errors;
  - GameMaker with `localization/stringsEN.json` and the official translations: code attached to the name (`stringsEN`, `stringsBR`, `stringsSC`, `stringsTC`), the `strings{L}.json` family, one-word labels and `[yellow1]…[/c]` tags translated, a Japanese font and `scribble_fallback_font` that do not take `è` and `ò` away, only the English file changed, identical restore; with `stringsIT.json` the official language;
  - CSV tables: Megaloot style (split on commas, `koreana`, `schinese`, `tchinese`, empty Italian column, `,` that becomes `;`) and a real CSV table (BOM, `;`, CRLF, quotes, `""` and line breaks in cells), rewritten changing only the translated cells (also a hand-split table with a cell like `"Hero" rises`, and with empty lines between groups of texts); tables without a key, with a single language or not UTF-8 refused; a GameMaker game with `translations.csv` translated and restored (a translation with an extra line break stays in the original, written in the log); the filled Italian column as official language; the table in a web game and the Godot source skipped (also in the log);
  - GameMaker without recognized language files: experimental translation with the engine in the profile (also in old profiles), single words translated and characters adapted to the font (`è` → `e'`); the same for XNA, with simulated fonts; a list of objects (like the sounds' `PluginInfo.json`), a save and a family of per-language files with a list of objects do not become language files (identifiers are not translated);
  - GameMaker fonts for another script (Japanese with a few accents), fallback fonts and fonts without any letter of the official translations excluded; a font with Cyrillic and a few accented letters (like Another Door's) and a Latin font without accents that still count;
  - the `test/web/index-inline.html` page with the PLAY and OK buttons, and the visible JavaScript strings (`textContent`, `fillText`, `label:`, `add.text`) told apart from identifiers, classes, fonts and comparisons;
  - Unreal without `.locres` and without texts to translate (no profile, the reason), with `.locres` outside the archives (different reason), with an unreadable pak (skipped, profile created) and with a pak mounted in a deeper folder (translated into a patch pak with full paths);
  - the skipped files in the log: invalid or too large `.json`, files with few texts, web files too large;
  - files with a `key=text` on each line: what is a text and what is not, translations that would break the line, the whole game translated and restored, the game that already has `it_IT.lang`; settings and launchers left alone.
- `python -I test/test_godot.py <empty-folder>`: Godot 4 games, with fake packs written like each version of the engine does. Covers:
  - packs of 4.0-4.8 in a `.pck` and embedded in the executable (also signed), read with the right contents; those that can't be read refused with the reason (encrypted list, sparse bundle, Godot 2, unknown format, cut file, contents not where the list says, a damaged file); the game's pack told apart from others' `.pck` files;
  - tables: `Translation` of 4.0-4.5 and of 4.6 and later (contexts, plurals), `OptimizedTranslation` (smaz, and the version after 4.8), compressed resources, several tables for each language, those of add-ons;
  - the whole flow with the fake translator: `override.cfg` (also the game's own), Reapply (also with a profile of version 0.2.3 and after an update of the game), Restore with the folder identical, and what the player reads when it can't be done.
- `python -I test/test_godot_texts.py <empty-folder>`: Godot 4 games without translation tables. Covers:
  - the same texts from a script in text form and compiled (formats 100 and 101), without names of files, nodes and animations; scenes and resources, binary and in text form, with every type of value;
  - texts composed while playing: the parts that change, BBCode and percent signs back in place, translations that lost a code left out;
  - the whole flow with the fake translator: the pack not changed, the texts seen while playing translated by the check and kept by Reapply, removed files and game updates noticed, Restore with the folder identical, a game already in the chosen language.
- `python -I test/test_godot3.py <empty-folder>`: Godot 3 games, and `.po` files in the packs of Godot 3 and 4. Covers:
  - packs of 3.0, 3.2 and 3.6, separate and embedded; `Translation` and `PHashTranslation`; the same texts from a script in text form and compiled (formats 12 and 13); encrypted scripts refused;
  - the two scripts for the game, which may only use what Godot 3.0 has, run by a small imitation of the engine (3.0, 3.3, 3.4, 3.5 and 3.6): tables, texts composed while playing, `RichTextLabel`, texts written one letter at a time, unknown texts noted;
  - the whole flow with the fake translator: Reapply, check after playing, a game that was updated, Restore with the folder identical; `.po` files whose messages are the texts, or names; a damaged one.
- `python -I test/test_gettext.py <empty-folder>`: games with gettext catalogues. Covers `.mo` files (both byte orders, contexts, plurals, damaged ones) and `.po` files, the catalogues of libraries left out, the code and the plural rule of the new language, the whole flow with Reapply, the check, an update of the game, an installation stopped halfway and Restore with the folder identical.
- `python -I test/test_font_length.py <empty-folder>`: letters the fonts lack and labels that are too long, for every engine, with fake games, fonts and logs (`test/fake_unity.py`, `test/data/signals/`; no real game, no network, fake translators in memory). Covers:
  - Unity fonts: a `.ttf`'s cmap table, the TextMeshPro fonts in bundles (with the type tree) and in `resources.assets` (without it, recognized by their shape), a dynamic font with its `.ttf`, no limit when it is unknown, the result kept in `font.json` and read again after a game update;
  - Unity Localization: `è` → `e'` only in the game's table (the memory keeps `è`, the French table does not change), a character that cannot be adapted (`→`) in "Not written to the game", the letters noted by the check valid even if a font has them, no change with a font that has every letter, an unexpected error while reading the fonts that does not stop the writing;
  - XUnity: `WriteUnityLog` turned on at install and put back by the check; the missing characters read from real lines (also `\U0001F41A` and the old format); the game's copy recognized also in IL2CPP games; the check that writes nothing in read-only mode, then adapts the cache lines written by PatchSmith (not the one changed by hand) and notes the letters in the profile; afterwards the cache and the new-lines translator avoid them; Unity Localization with `Player.log`: letter noted and table rewritten, those only in the game's texts ignored; "Reapply" writing adapted a correction made in "Fix translations" (and counting it as written); an unexpected error in the letters check that does not hide the other problems; a `BepInEx.cfg` with non-UTF-8 bytes rewritten unchanged;
  - Unreal: with French the full Latin-1 (also `ì` and `ò`), Japanese that does not count, a character no language uses (`★`) that leaves the original; without hints no limit;
  - labels: the room (with and without official translations), the too long ones requested shorter with the number of characters (also in the local translator's prompt), the shortest valid one kept, the one still too long in `problemi.json` with the original text and in the "Too long" list, only once, corrections by hand left alone, the online translators that only take notes (and the local translator that then requests them shorter, once), "Re-translate" with the room, an unexpected error that does not stop the translation, the outcome.
- `python -I test/test_gui.py <copy-of-a-game>`: automatic test of the graphical interface, with the test translator and the final restore. It also checks that during a job a second one does not start and that the translator's controls are disabled. Then it checks:
  - the end-of-operation dialog's title for every outcome;
  - the log saved in `logs/`, also with an injected unexpected error ("Unexpected error" dialog, traceback in the file) and with an error in a window command (`interfaccia` log also after installing the local translator, dialog without "Try again");
  - that a damaged profile does not leave the buttons disabled and that "Use the local translator" after an error repeats "Analyze and translate" with the same choices;
  - the chosen game's check (end dialog), the check at opening (no dialog, the bottom buttons only when there is something to do, `controllo` log; if you already started something else it starts as soon as that ends), "Details" with "Restore originals" and "Create report" for that game's folder, the warning about PatchSmith updated with the window open (only once);
  - "Restore originals" and "Create report" (the zip goes into `reports-gui-test`, next to the copy, never on the real Desktop; with that folder locked it goes into `logs/`);
  - the first start without a saved translator ("Local translator" to install with "Install…" and the model for the simulated graphics card), the checks before starting (game open and "Try again", protected folder, language, Google paused, local translator to install: the operation does not start), a copy of the game in `copy-gui-test` reusing the translations and the "Re-translate N phrases" button after the check at opening; the install requested before starting (with the test sentence working the operation starts again, otherwise a dialog and no operation) and the check at opening waiting for an open dialog to close;
  - "Fix translations…": a line fixed in the window and saved (valid memory with the new value, "Reapply" on its own changing the game's file) and the "Fix translations" button in the end dialog with texts left;
  - "Installed games…" with a fake list: names, stores and states (which arrive after the list), search (also by store and state), keyboard, double click, the folder in the field as with "Browse…", a disk that has to wake up, no games; and the main window that fits at its minimum size in every language.

  Without `PATCHSMITH_DATA` profile and settings go into `data-gui-test`, next to the copy. The settings that were already in that folder go back to how they were at the end.
- `python -I test/test_web_stories.py <empty-folder>`: web games: the names the game looks up, stories written in ink, Construct, files that are too large, sentences drawn one line at a time.
- `python -I test/test_web.py <empty-folder>`: the web page (`web/`), built as GitHub publishes it: version and download link, links and pictures that exist, the same content in the two languages, engines and tested games as in the README, the scenes of the comparison, nothing loaded from other sites; also the pictures of the two READMEs.
- `python -I test/test_package.py <empty-folder>`: the release package (about 40 seconds): program, `PatchSmith.exe` and portable Python with Tkinter, without any user's data or downloaded components; the zip with only the `PatchSmith` folder; `smith.py` with the portable Python; `PatchSmith.exe` choosing the portable Python even with an installed Python; a package with data inside that is not deleted.
- `python -I test/test_paths.py <empty-folder>`: the complete paths of someone using only the interface, from start to end, with fake games and fake translators (no network, no Ollama, no real game); PatchSmith's window opens for a few seconds, and halfway it closes and reopens. Covers:
  - a new web game: "Analyze and translate", the after-play check, "Fix translations" with the correction written into the game, "Restore originals" (identical files) and "Reapply", "Create report";
  - the game open before starting ("Try again") and during the job (GameMaker: translations ready but not written), Google paused ("Continue anyway", then "Use the local translator"), Google blocking halfway ("Translation interrupted"), the local translator not installed (one dialog after reading the game, with the texts, the two models and their times, then the translation starting again on its own), texts left untranslated ("Fix translations" on the right list);
  - a GameMaker game with a translation the fonts cannot draw (the end dialog and "Fix translations" lead to "Not written to the game");
  - a Unity Mono game: PatchSmith's new-lines translator and Unity's log turned on; a correction saved with the game open; when PatchSmith reopens, the check with the trimmed real logs (Google stopped, letters the font lacks) that fixes on its own, writes the pending correction and proposes "Re-translate"; "Details", "Restore originals", "Reapply" and the report;
  - every dialog shown says the next step in Italian, without technical names.
- `python -I test/test_first_use.py <empty-folder>`: the first use, with the local translator still to be installed, and the long works, with fake games, translators and downloads. Covers a game of each engine without the translator (read, how many texts, untouched) and stopped halfway (Reapply writes what is ready, Restore gives everything back); the models proposed for each graphics card and disk, with space and times; the question after **Stop**; the progress of the download; the speed remembered; the PC kept awake; the components retried and the message with the address; the stories made with Twine, refused.
- `python -I test/test_corrections.py <empty-folder>`: "Fix translations" with fake translators (no network, no Ollama) and fake games; PatchSmith's window opens for a few seconds. Covers:
  - the list and its filters (left untranslated, too long with the room measured in the game or without, not written to the game, numbers and placeholders, another language, suspicious such as "Esportare" instead of "Esporta", fixed by hand), the search and the checks while you type;
  - the window: title, counts, edited line, Esc, Ctrl+Enter and the other keys, an empty translation or one with a wrong placeholder, closing with unsaved corrections, a 750-line list in pages;
  - "Save and apply to the game" on a web game: valid memory, previous machine translations kept, shared memory as a correction by hand, text removed from the untranslated ones, "Reapply" on its own changing the game's file;
  - GameMaker: "Too long" with the room of the game's versions and a correction with a character the fonts lack ("Not written to the game" and the button in the end dialog);
  - Unity: XUnity cache lines in the list (left untranslated, the journal's temporary ones), replaced when saving while all the others stay identical, a correction postponed with the game open, a line changed by hand after the correction that stays, re-translation of a cache line;
  - "Re-translate selected" (new requests also for lines fixed by hand, and new again when pressed again; choice of the model, missing local translator), "Re-translate everything with Quality" and "Start over" (only for the tests: the buttons are gone), a memory from an old version with few noted entries (only real corrections are "Fixed by hand"), "Open the file (advanced)" with Notepad, a damaged translations file, the "Fix translations" button in the end dialogs.
- `python -I test/test_shared_translation.py <empty-folder>`: translations given to someone else, with two PCs in the test folder, fake translators and fake games; PatchSmith's window opens for a few seconds. Covers the file (no original text, path or name of the user), files damaged, huge or made to do harm, translations with codes or links of their own, the use with and without a translator, the corrections that stay, an update of the game, the removal, Restore with the folder identical, XUnity's cache and the texts met while playing, the window and the command line.
- `python -I test/test_outcomes.py <empty-folder>`: the outcome of every operation and its dialogs, with fake games (web, GameMaker, Unity Mono, IL2CPP and Unity Localization) and the test translator. Covers:
  - translated, partly (with the texts left to show), reapplied, restored, already original, nothing to reapply;
  - game open (no file touched), Google paused written in a test translators' state (no request), official language;
  - Unity IL2CPP 64-bit without tables (BepInEx 6 and XUnity for IL2CPP installed) and 32-bit (not supported, nothing touched), Unity Localization with the checksum (CRC) checked (without "needs BepInEx 6");
  - anti-cheat: 11 kinds of game of every engine refused with nothing touched, also with "Translate anyway" and the experimental translation; the official language still comes first;
  - errors turned into outcomes (unexpected ones too) and a dialog with a different title for every outcome;
  - the local translator's buttons ("Use" if it is installed, "Install" if not) and the dialogs of operations that do not touch the game (report, install: no "Try again");
  - "Create report": the expected files are there, the keys (DeepL, AI services) and the email are not (not even inside a log or a web address);
  - who translates new lines while you play (Google, PatchSmith's translator, nobody, with the explanation and "Install the local translator") and a damaged file in `profiles/` (skipped);
  - no text reaching the interface points to `smith.py`; the command line writes the fixing command under the error and in `smith services`;
  - translations the game could not display, discarded when writing: the end dialog and "Fix translations" lead to the "Not written to the game" list.
- `python -I test/test_encrypted.py <empty-folder>`: games whose texts PatchSmith cannot reach, all fake: encrypted files (GemShell), web games packed in an archive that is damaged, checked by the program or in a program whose signature cannot be excluded (also with a launcher next to them), encrypted TyranoScript scenarios, console games. Never "translated", nothing touched, the right reason; the files next to them only on request, with a partial outcome. Steam emulator folders are never scanned.
- `python -I test/test_web_archive.py <empty-folder>`: packed web games, all fake: `app.asar` with and without fingerprints and with files in `app.asar.unpacked`, `package.nw`, the zip after the NW.js program, RPG Maker inside. The archives are read back without PatchSmith's code: only the texts change. Restore byte for byte (also after an interruption), reapply, second translation, updates of the game, full disk, archive in use, protections and damaged archives. Also the pages that are not the game (documentation, parts of a game made with something else).
- `python -I test/test_tyrano.py <empty-folder>`: TyranoScript games, in Japanese and English, with loose files, in `app.asar`, in `package.nw` and in the NW.js program. A small reader written for the test counts the pieces as the engine does and shows what the player reads: names, macros, choices, variables, old versions, damaged lines, encrypted scenes, restore, reapply, updates.
- `python -I test/test_xunity_service.py <empty-folder> [<_Data folder of a Unity Mono game>]`: the new-lines translator for XUnity with test translators (no network, no graphics card). Covers:
  - answers, intact `{{A}}` placeholders, memory, lines journal, port already in use by the same game, closing together with the game's process (503 while closing; port freed right away even with a line being translated, which finishes and is saved), old `.tmp` files removed at startup;
  - translators in a row (one not answering or paused is skipped; 500 only if nobody answers) and which ones the service would use;
  - lines discarded by the checks: never 500, a fallback answer (also in pieces between the `{{A}}`) or the original, and what the journal says about it; the answer's language (Italian sentences with "se", "tu", "su", "no" not mistaken for Spanish; a suggestion left in English is);
  - Google with the cautious limits full (line postponed, no request) and paused; DeepL asking to wait two minutes (a single retry after a few seconds);
  - memory saved together by two programs and by 4 processes (no entry lost, removed entries that do not come back), shared memory, damaged file, lock (also a `.lock` that cannot be opened for a moment);
  - `CustomTranslate` configuration (without anti-spam, 2500 characters), Google, empty Endpoint with Google paused;
  - with the `_Data` folder, also the plugin's compilation, the command and the removal.
- `python -I test/test_unity_loc.py <empty-folder> [<bundle with the text tables>]`: Unity Localization, with fake bundles and IL2CPP games (`test/fake_unity.py`, no real game files). Covers:
  - uncompressed, LZ4 and LZMA bundles, also read in pieces (also an uncompressed block as large as the bundle, and an LZMA shorter than expected); truncated bundles; asset tables are not translated;
  - the language from the name, from the content (`english`, `localization_en`, `chinese(simplified)`) or from the language's name; Italian found this way as official language;
  - the catalog checking the checksum: only the translated bundle's goes to 0 (also with two bundles), catalog backup, Reapply, a new "Analyze and translate" (the catalog stays in the profile even if in the game it already has CRC 0), the catalog and the bundle put back by the game seen by the after-play check and translated again, an update changing only the catalog (the check removes the CRC again on its own), identical Restore; a catalog without checksums (like SWORN's) is not touched;
  - no file changed with `catalog.bin`, with the checksum not found, with the anti-cheat, without the source language (the reason states the game's languages; choosing one of them, it translates) or with Italian already in the game;
  - the game's own text tables (JSON in `TextAsset` objects), loose or in `data.unity3d`: a field, a block or a file for each language; longer and shorter texts, the other objects and files identical, identical restore, Italian already there, tables that are not of languages (`test_unity.py` covers those with a few texts, together with XUnity, and an update of the game);
  - with a real bundle also the identical rewrite, the changed texts read back, the flow with the test translator on a copy and the identical restore.
- `python -I test/test_unity.py <empty-folder>`: the Unity adapter with a fake game and packages, without downloads (install, configuration, the user's mods, antivirus, interruptions, altered manifest, restore). Then who translates new lines with "Analyze and translate" and "Reapply" (with a fake plugin): PatchSmith's translator also when choosing Google and also after "Restore originals", the chosen translator saved in the profile, no translator available, missing C# compiler with Google free or paused. The pre-translation of today's Unity games: a game module with its strings (not third-party libraries), a compressed `data.unity3d` with a text across two blocks (not the images), an LZMA bundle, the English text table (not the other languages), a large file read in pieces, a damaged bundle, the bundles' time limit. Finally the game's names in the profile (from `app.info`; a name removed by hand does not come back) and XUnity's cache: wrong lines written by PatchSmith or by the live translator redone and replaced (also after a change of the glossary), lines changed by hand and names left as they are. Last, a 64-bit IL2CPP game: BepInEx 6 with its .NET (`dotnet/`, subfolders too) and XUnity for IL2CPP, no BepInEx 5 start setting, the plugin compiled with `-define:IL2CPP` against BepInEx 6 and its .NET, the uninstall that leaves the folder as before also with what BepInEx generates at the first start; a `dotnet` folder already in the game and a 32-bit IL2CPP game refused without writing anything.
- `python -I test/test_unreal.py <empty-folder>`: the Unreal adapter with a fake game (v9 pak and `.locres` built by the test). Covers reading, paks of version 12, regional languages (`en` in the `.locmeta`, only `en-US` and `en-GB` in the paks), translation, language change, other people's paks, altered manifest, interrupted install, signed paks, the container of Unreal 5.6 and later, game update and restore.
- `python -I test/test_unity_texts.py <empty-folder>`: the texts of a Unity game and their languages, with fake files that have a real list of objects: which objects are read, also in bundles; the language to translate from; a game that already has the player's language, with and without Steam; the short texts; the files translated by PatchSmith, read from their original; the files read only once.
- `python -I test/test_steam_store.py <empty-folder>`: the languages asked to Steam's store, with a fake store on the PC (no network): the languages of a page, which game it is (same name only, no DLC or demo), the names tried, what is in the request, wrong answers, no connection, the question turned off, and when the page counts more than the game's files.
- `python -I test/test_drop.py <empty-folder>`: a folder dropped on the window, without moving the mouse: Windows' own data object of real files is given to the object that Windows keeps for the window. The folder goes in the field; not while PatchSmith works, nor with a dialog open. Also the shortcuts (`.lnk` written by Windows, `.url` of Steam and of the other stores) and what is refused: documents, damaged shortcuts, programs on the Desktop or among the downloads.
- `python -I test/test_launch.py <empty-folder>`: the **Start the game** button: when it is there and what it opens (nothing is started).
- `python -I test/test_oodle.py`: the reader of the data compressed with Oodle, with the synthetic samples of lztans (every kind of block, damaged and cut data), and the work shared among the processors, also when it is stopped halfway.
- `python -I test/test_unreal_texts.py <empty-folder>`: Unreal games without `.locres`, with fake paks, assets and IoStore containers built by the test. Covers the reading of texts (properties, Blueprint code, string tables, UTF-16), what must stay out (enumerations, images, developers' folders, engine, other languages, identifiers), `.locres` and `.locmeta` written, empty or almost empty `.locres`, the game's settings, plain strings, encrypted and damaged containers, Reapply, Check, an update of the game, interruption and a restore identical byte for byte.
- `python -I test/test_trial.py <empty-folder>`: **Try 20 phrases**: the texts chosen; a fake game of each engine, new and already translated, whose files, profile and translations stay identical, also with a trial in another language, a damaged profile, an old memory, a language added to the game, or PatchSmith closed halfway; what is written in the game's folder is watched, not only what is left there; the translator to install, the one that does not answer, **Stop**; the command line; the window, from the trial to the game translated.
- `python -I test/test_writing.py <empty-folder>`: the translations on the screen of Unity games, that is Arabic, Hebrew and Hindi and the texts too long for their space. It also covers the texts that change many times in a moment: which ones are asked for at once (dialogues by letters and by words, invisible letters, counters, menus), the component that goes back to the short wait, the screen left as it is. The plugin's sources are compiled with Windows' `csc`, as in the games, for Unity Mono and IL2CPP, with stand-ins for BepInEx, Harmony, XUnity and the text components. It covers the forms of the letters, the order, tags, new lines, texts copied or put back by the game; the texts that become smaller and those left as they are (the original not inside either, resized enough by the game, scrolling, a box that grows with the text), the size put back with the next text, or changed by the game in the meantime; the plugin put in for every language and removed by the restore, the games with their own tables, BepInEx that cannot start, the after-play check.
- `python -I test/test_xna.py <empty-folder>`: the XNA/.NET adapter with a fake game, created by the test with Windows' C# compiler, and a fake XNB font. It checks the translations with .NET's real ResourceManager and covers fonts, accents, restore, other people's satellites, altered manifest, interrupted install and game update.
- `python -I test/test_placeholders.py`: protection of game codes, shared by every engine. Covers `{0}`, `%s`, `[Input:12]`, `\n` written as text, RPG Maker codes (`\C[3]`, `\c[\v[1]]`, `\nc<Name>`, `%1`), GameMaker color and font tags (`[yellow1]`, `[/c]`, `[/]`) and Windows paths.
- `python -I test/test_rpgmaker.py <empty-folder>`: RPG Maker MV and MZ, with fake games built by the test. Covers:
  - lines joined into sentences (also Japanese and Korean), wrapping with codes, icons and the font's widths, descriptions that do not fit;
  - the whole flow on MV: every value changed in the data checked one by one, everything else identical, choice labels, names that plugins, scripts and notes look up, second run, letters missing from the font, game open, a file put back by the game, game update, identical restore;
  - a game already translated by the old experimental procedure;
  - MZ: speaker's name, plugin commands, a `.woff` font, files with BOM, `\u` or indentation, a plugin that wraps by itself;
  - refusals without touching anything: encrypted data, a single packed file, an encrypted archive of VX Ace, two games in the folder, Italian already in the game;
  - the folders: the program above the texts (Electron) with the game open, a copy of the game next to it, a game many folders below, the old experimental translation registered with an outer folder.
- `python -I test/test_rpgmaker_plugins.py <empty-folder>`: the texts of the plugins of MV and MZ. Covers the header of a plugin, sentences and labels told from files, keys, settings and code, JSON nested in strings; on a whole MZ game every value of `js/plugins.js`, the arguments of the commands and the plugins' own files checked one by one, values that the code compares, second run, Reapply, Check, game update, identical restore; the two commands of MV; damaged files left as they are.
- `python -I test/test_rgss.py <empty-folder>`: RPG Maker XP, VX and VX Ace, with fake games written by `test/fake_rgss.py` (its own small Marshal writer). Covers bytes written by Ruby that come back identical, about a thousand cut or altered files, refused or read but never a crash; for each version the whole flow compared byte by byte with the files Ruby would write for the translated game, second run, Reapply, Check, game update, identical restore; the script `Vocab`; fonts without some letters or without the alphabet; refusals: encrypted archives (also next to a folder `Data`), no scripts, two games, RPG Maker 2000/2003.
- `python -I test/test_limiter.py <empty-folder>`: the limiter and the online translators with simulated answers (no network, fake clock). Covers:
  - windows and pauses;
  - stop at the first 429 / "Sorry" page / redirect, pause remembered between runs, levels and disabling;
  - misaligned lines without bursts, network errors, Stop during a pause, time estimate;
  - DeepL (key, languages, 403/456/429; tone and context, sent no more after a 400; `ES-419` refused) and MyMemory (email, 500 bytes, daily quota);
  - credentials read from the settings.
- `python -I test/test_local.py <empty-folder>`: the local translator without network and without a graphics card. It uses a simulated in-memory server and a simulated Ollama (`test/fake_ollama.py`) really started on 127.0.0.1. Covers:
  - the prompt's format, one request per line;
  - checks and second attempt (surrounding text, script, refusals, numbers, repetitions, line breaks, untranslated), truncated answers;
  - no false discards: "Ecco…", "Mi dispiace…", Chinese and Japanese, "1.000", wide digits, quotes of another style;
  - cleaning of what the model adds, and text left identical (retried once, then kept as a name);
  - context in the prompt (key and official translations line by line), a key copied by the model discarded, correction on numbers and numbers in words;
  - lost placeholders and re-translation in pieces, also with **Stop** during the fallback;
  - a line too slow stays in the original without stopping the others; a server that went down;
  - understandable errors (missing model, memory);
  - **Stop** halfway with what was done saved, and the graphics card freed;
  - time estimate;
  - the graphics cards and the library read from Ollama's log (NVIDIA, AMD with a second card built into the processor, none);
  - server start and stop, with a clean environment (the user's `OLLAMA_*` variables do not pass through), a server that does not start, **Stop** during startup, a port taken by another program;
  - install: a zip with dangerous paths refused, a damaged folder rebuilt, a download resumed from where it was;
  - the message when it is not installed and the chosen model is not downloaded;
  - discarded texts: with a translator that fails with seeds 42, 7, 11 the text is translated in the same run (also with the simulated Ollama and its log of requests); a text always discarded goes into `problemi.json`, not the memory, the second run uses entirely new seeds and the final message does not say "run it again"; texts the Fast model discards do not make the Quality model load on its own;
  - the game's names: `app.info` with "Cup Dog Games" (translation identical to the original, no request, the old shared memory does not apply), an executable's version information, one-word names that are ordinary words;
  - shared memory: old entries that fail the checks skipped and replaced, only the texts translated now (with their origin), corrections by hand recognized;
  - saved translations redone (wrong numbers, another language) without touching corrections by hand, and left after 6 attempts;
  - translations the game cannot display (a character the font lacks): the automatic one redone right away with the instruction, the one fixed by hand noted and stated in the outcome, also after "Reapply";
  - redone saved translations that still fail (redone identical, or with writing into the game): new seeds at every run, noted as suspicious and left after 6 attempts; an unexpected error in the new rounds does not stop the writing into the game; the shared memory does not take a new translation in another language; "copied reference" only for sentences.
- `python -I test/test_ai_service.py <empty-folder>`: the AI services, with a fake service on this PC and fake answers (no real calls). Both protocols, answers written in odd ways, options a model does not know, checks and second attempt, refused contents, errors in plain words, waits, addresses, the question before spending, the key that is only in the settings, a whole game, the command line.
- `python -I test/test_glossary.py <empty-folder>`: the user's glossary: terms found in a text, tolerant check, which translations are redone and which are not (also at once, after saving), the local translator with a simulated server.
- `python -I test/test_main_character.py <empty-folder>`: the choice of the main character: which sentences are said to someone, the words that change with the gender, the local translator with a simulated server, which translations are redone and which are not; the same for the other characters, chosen one by one. Who says each sentence is read in the tests of each engine (`test_renpy.py`, `test_rpgmaker.py`, `test_tyrano.py`).
- `python -I test/test_symptoms.py <empty-folder>`: "Something wrong?" with fake web and Unity games: each choice, with and without a cause found by the check, and the translations written without some letters and with them again.
- `python -I test/test_terms.py <empty-folder>`: the terms translated in different ways: which ones are listed and which are not (always the same translation, plurals, verbs, numbered copies of an object, terms already in the glossary), names of more words, French and Russian, languages without spaces, 20,000 texts.
- `python -I test/test_gui_translators.py <empty-folder>`: the fields of the AI services, the question before spending, the choice for the translation while playing and the "Glossary" window with its "To check" and "Characters" tabs (PatchSmith's window opens for a few seconds).
- `python -I test/test_gamemaker_json.py <empty-folder>`: JSON localization files (Forager style) and the Stop button. Covers:
  - recognition of languages and conventions (`*` = line break, `U` symbol), without false positives;
  - balanced line breaks, sentences split by `**` translated whole (but not titles and lists), empty `* *` lines, `{with spaces}` placeholders;
  - fonts: ASCII-only ones do not count;
  - only the original language's file is translated, with identical restore;
  - **Stop** during the translation: game not touched, work resumes from where it stopped;
  - the 429 wait interrupted right away and an understandable message.
- `python -I test/test_gamemaker.py <empty-folder>`: the GameMaker adapter with a fake game (line and block files, a second language, a minimal `data.win` with three fonts). Covers the format, the choice of files, fonts and accents, the complete flow with the test translator, identical restore and the case of a game that already has Italian.
- `python -I test/test_gamemaker_native.py <empty-folder>`: the texts inside the program of a game compiled with YYC, with small 64-bit programs made by the test, never started. Covers the reading of the machine code, which texts are translated and the reason of each one left, the refusals (32-bit or damaged programs, no room, something after the end), the program written (read back with a reader of its own: constants, header, checksum, signature), what is not followed to the end (many values that meet, one of two functions, an unknown number of arguments, unknown jumps, functions in pieces, `try`/`catch`) and the complete flow: question, answer no, consent, Smart App Control, files and program together, an update of the game, more programs in the folder, restore.
- `python -I test/test_gamemaker_random.py <empty-folder> [how many] [first]`: hundreds of small programs made at random (texts that go through variables, scripts, indexes, choices, cycles and errors), each also carried out by a simulator that notes which texts reach a key or a comparison: PatchSmith must not translate any of those.
- `python -I test/test_gamemaker_data.py <empty-folder>`: the texts in the code of `data.win`, with small games compiled by the test for bytecode 15, 16 and 17 (before and after GameMaker 2.3). Covers which texts are translated and the reason of each one left (comparisons, keys, names, saves, unknown functions, code never reached or not understood), `#` and the signs the code looks for, more languages in the code, the refusals (YYC, version 14, damaged code), the file written (read back with a reader of its own: nothing else changes) and the complete flow: fonts, outcome, "Reapply", restore, game open, update of the game.
- `python -I test/test_progress.py <empty-folder>`: how much is done and how much time is left, with a simulated clock (texts of every length, the model to load, a PC that slows down) and in `Project` (groups, lines of the local translator, a group skipped, translator blocked, **Stop**, second attempts, the live translator, the command line's lines unchanged). The window's bar is in `test_gui.py`.
- `python -I test/test_regional.py <empty-folder>`: Brazilian Portuguese and Latin American Spanish. Covers the language of Windows, the menus, the code each translator receives, the codes in the games (file names, CSV columns, XUnity, .NET, Godot, Unity Localization, Unreal), the memories with the corrections carried along, a game that has only the other variety and "Translate anyway".
- `python -I test/test_official_language.py <empty-folder>`: official language with a fake Steam (appinfo.vdf built by the test; for Steam's files see also `test_steam`), a fake Unreal game with Italian (setting and restoring GameUserSettings.ini), fake games made with Unreal 3 and older, and a fake Unity game with I2 (preference in the registry, in a test key that is deleted).
- `python -I test/test_steam.py <empty-folder>`: Steam's files, all built by the test with invented games. Covers:
  - the cache in one file and in 256 files: official and selectable languages, only the requested game's file read, both layouts together, a game outside Steam recognized from its executable;
  - a cache damaged or being rewritten while it is read (half a file, a locked file, data that does not match its SHA-1), and nothing written in Steam's folder;
  - the line in the log on disk when the languages are not known;
  - the list of the installed games: several libraries, tools, unfinished downloads, missing folders and damaged files left out.
- `python -I test/test_stores.py <empty-folder>`: the installed games of Epic Games, GOG, Ubisoft Connect, EA app, itch.io and Xbox, with fake manifests, registry and folders: add-ons, engines, tools, unfinished or missing games and damaged data left out, the same folder once, a store that cannot be read.
- `python -I test/test_renpy.py <empty-folder>`: the Ren'Py adapter, with fake games built by the test (`.rpy` only, `.rpyc` only, inside an RPA-3.0 archive; no real game, no Ren'Py). Covers the texts read, the same from the three forms; the added scripts, whose pairs are looked up as the engine does, with the start script run on imitations of its objects; second run, update of the game, Reapply, Restore with the folder identical; the after-play check; official translations, real ones and empty ones; a game that starts in one of its languages, with and without a language menu; pickles that would run a program, archives and scripts in a format of their own, versions too old or unknown: refused, with nothing written; pickles made to fill the memory; what stays in the original language is said.
- `python -I test/test_fonts_added.py <empty-folder>`: the letters that the fonts of a Ren'Py game lack, with fake games, fonts and Windows folder, and a stand-in for the engine's `TextSegment`. Covers the choice of the font, the letters that change font and those that don't, the font missing while playing, the refusals, the Latin languages, Thai, Reapply and Restore originals.
- `python -I test/test_configurator.py <empty-folder> [<Kingdom Hearts folder>]`: the configurator and Kingdom Hearts' game profile on a fake install (PE executables built by the test). Covers:
  - recognition and executables of different versions;
  - consent;
  - refusals: Smart App Control, game open, read-only;
  - failures halfway, with everything put back as it was;
  - game update and identical restore.

  With the real game's folder it repeats the test on **copies** of its executables: the game's folder is not touched.
- `python -I test/test_added_language.py <empty-folder>`: added language and lowercase games (Forager style), with a fake game: a minimal `data.win` (name, strings, an image font's sprite, `local/*.json` mask), also YYC-compiled (mask and map in the executable). Covers:
  - capitalization style, protected icons, lowercase, room for lines;
  - `local/italiano.json` created with English intact, no PatchSmith file the game would load as a language;
  - rerun, without mistaking the added language for an official one;
  - language set in the saved options (hex ds_map) and put back with "Restore originals" to an identical file; with the language in several places nothing is touched;
  - upgrade from an earlier version, which had translated english.json in place.
- `python -I test/test_language_regressions.py <empty-folder>`: the hard cases of the official language. Covers:
  - cautious Steam recognition: installers, generic names, shared executables, ties, junctions, damaged cache;
  - paks mounted in subfolders (v9 and v11);
  - Chinese by script;
  - GameUserSettings with mixed line endings, duplicate keys, damaged UTF-16, read-only and game open;
  - Unity: binary catalog, customized I2, isolated errors;
  - "translate anyway" with GameMaker and Unreal;
  - restore from the command line with the folder.
- `python -I test/test_cjk.py`: recognition of Japanese, Chinese and Korean texts. It also checks that nothing changes for the Latin script.
- `python -I test/test_safety.py <copy-of-a-game> <file.json>`: critical scenarios, to run after `smith auto <copy> --backend fake` (better with `run_all.py --safety`, which does everything; if the profile is missing, the test creates it). Covers the parent folder, the game update, the altered backup and the complete restore. Without `PATCHSMITH_DATA` profile and memory go into `safety-test-data`, next to the copy.

**These tests must only be used on copies, never on a real game.**

## Release package

`python -I smith.py package` builds, next to the program folder, `PatchSmith-rilascio/PatchSmith` and the zip `PatchSmith-<version>-windows.zip`: whoever downloads it extracts it and double-clicks `PatchSmith.exe`, even on a PC without Python.

- **What is inside:** the program (`PatchSmith.pyw`, `smith.py`, `patchsmith/`, the plugins' sources, `data/`, `LEGGIMI.md`, `README.md`, `docs/`, `LICENSE`), `PatchSmith.exe` and in `runtime/` a **portable Python**: only the parts of an installed Python that PatchSmith needs (Tkinter included; without tests, IDLE, pip), about 42 MB, 16 MB in the zip with Python 3.15. The `._pth` file isolates it from environment variables and the registry: another Python installed on the PC does not count.
- **What is not inside:** the data of whoever uses PatchSmith (profiles, memory, logs, settings…), the tests, the downloaded components (BepInEx, XUnity, Ollama: they are downloaded when needed, asking first).
- `PatchSmith.exe` uses the portable Python if present, otherwise the installed one. The translator that starts with the games (Unity, live web games) uses the Python PatchSmith runs with, so the portable one too.
- Before creating the zip PatchSmith tests the portable Python in an environment without Python (only Windows' folders in the PATH): it must start and have the modules it needs, Tkinter included.
- The zip contains a single `PatchSmith` folder: extracted over the previous one it updates it and leaves the data as it is.
- `--python <folder>` uses another Python (recommended for the release: the latest from python.org); `--output <folder>` changes where the package goes. A recent Python without installing it: from the version's `amd64/` folder on python.org (e.g. `https://www.python.org/ftp/python/3.15.1/amd64/`) download `core.msi`, `exe.msi`, `lib.msi` and `tcltk.msi` and extract them with `msiexec /a <file>.msi TARGETDIR=<folder> /qn` (extraction: nothing in "Programs" nor in the registry). The package of the releases is built with Python 3.15.1 (Tcl/Tk 9.0.4); all the tests pass with both 3.15 and 3.11. A package someone already worked in (with data inside) is not deleted.

## Adding an adapter

An adapter must be able to do four things:
1. find the texts;
2. extract them;
3. put them back;
4. verify the result.

Look at `adapter_webjson.py` (data) and `adapter_webui.py` (web menus), and how `project.py` uses them. External libraries with a GPL license must only be used as external programs, to stay under the MIT license.
