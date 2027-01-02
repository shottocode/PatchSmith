# PatchSmith (v0.19.1)

*In italiano: PatchSmith è un traduttore automatico di videogiochi per Windows, gratuito e open source, che traduce in italiano i giochi senza traduzione italiana, dentro il gioco stesso. **[Leggi tutto in italiano](LEGGIMI.md)**.*

*Web page: [shottocode.github.io/PatchSmith](https://shottocode.github.io/PatchSmith/). All the technical details (engine by engine, checks, command line, tests): [docs/TECHNICAL.md](docs/TECHNICAL.md).*

*A patch smith for video games: native translations today, resolutions and settings tomorrow.*

**[Download PatchSmith 0.19.1 for Windows](https://github.com/shottocode/PatchSmith/releases/download/v0.19.1/PatchSmith-0.19.1-windows.zip)** · [What's new](CHANGELOG.md)

PatchSmith automatically translates a video game's text **inside the game itself**, like an official localization: no overlays, both the game's data and its menus. It is free, it works offline with a translator that runs on your PC, and it always keeps a backup of the original files: one click puts everything back.

![Dokimon Quest before and after PatchSmith: the title screen, the settings and the choice of the character go from English to Italian](docs/img/dokimon.gif)

*[Dokimon Quest](https://store.steampowered.com/app/2019300/) by Yanako RPGs has no Italian version. PatchSmith translated it on a PC with the local translator, then five lines were corrected by hand. **[Watch the trailer](https://youtu.be/jhWttFpXKeY)** (50 seconds).*

What it does:
- recognizes the game's engine;
- finds the text on its own;
- translates it (by default with a local translator on your PC: no account, no limits);
- writes it into the game, with a backup of every file it changes.

Windows only. The interface is in English, Italian, Spanish, Brazilian Portuguese, French, German and Russian (the flag button switches it).

## Download and start

1. Download [`PatchSmith-0.19.1-windows.zip`](https://github.com/shottocode/PatchSmith/releases/download/v0.19.1/PatchSmith-0.19.1-windows.zip) and extract it anywhere (Python is included: nothing to install). The green **Code > Download ZIP** button of this page is not the program: it only has the source code, without `PatchSmith.exe`.
2. Double-click **`PatchSmith.exe`**. The first time, Windows may show **"Windows protected your PC"**: PatchSmith is free and its executable is not signed with a paid certificate, so Windows does not know it yet. Click **More info**, then **Run anyway**. The code is all here on GitHub, and the release page shows the SHA-256 of the zip to check that it is the original one.
3. **Browse…**: choose the game's folder (the one with its executable), or pick the game from the list of those installed by Steam, Epic Games, GOG and other stores with **Installed games…**. You can also drag the game's folder, or its shortcut, onto the window. To translate more games in a row, select them in that list with Ctrl, or drag their folders together.
4. Leave **From** on "Detect automatically" and **To** on your language, then press **Analyze and translate**. To see first how the translator does, **Try 20 phrases** shows a few phrases of the game translated, and how long the whole game takes, without writing anything into it.
5. Start the game (also with the **Start the game** button of the final window).

**Restore originals** puts back the original files, byte for byte; your translations stay saved, so **Analyze and translate** brings them back in a moment. **Fix translations…** lists every translated line, with the ones worth checking (left untranslated, too long, suspicious), and writes your corrections into the game; you can also correct them in Excel (**Excel…**) and bring them back. **Glossary…** is where you write how you want the terms of a game translated (for example "Slime" = "Melma" in Italian), or that they stay as they are; its **To check** tab lists the terms that were translated in different ways, so you can choose the right word and re-translate only those sentences; there you can also say whether the main character is a woman or a man and, in Ren'Py, RPG Maker and TyranoScript games, the same for the other characters. **Something wrong?** asks what you see in the game (still in the original language, squares instead of letters, it closes…) and offers the fix. **Create report** makes a zip to send to whoever helps you (without your keys or your email).

**Shared translation…** puts the translation of a game in one small file for whoever has the same game, or uses a file that someone gave you. The file has no game files and none of the game's original texts: PatchSmith recognizes them from a fingerprint, checks every translation before using it, and translates what the file doesn't have.

**To update**, press **Update** when PatchSmith tells you that a newer version is out: it downloads the zip from this page, checks that it is the published one, closes and opens again updated. Your translations and settings stay, and if something goes wrong the version you have stays. (From 0.2.0 and 0.1.0, extract the new zip over the old folder: the result is the same.) If you extract a new version into another folder, at its first start it takes the translations and settings of the one you used before (if it doesn't find a version older than 0.7.2, extract the zip over the old folder). To know about new versions, once a day PatchSmith asks GitHub for the number of the latest release, without sending anything about you or your games; nothing is downloaded until you press the button. **Don't check again** turns it off.

**To remove PatchSmith**, press **Restore originals** for each game you have translated, then delete PatchSmith's folder: the model it downloaded (several GB) and your translations are in there too. Windows has nothing to uninstall; only a small file saying where that folder was stays in `%LOCALAPPDATA%\PatchSmith` and, if you used the local translator, a small key that Ollama makes for itself in `%USERPROFILE%\.ollama`.

From source: you need **Python 3.10+** with Tkinter (no other libraries). Run `PatchSmith.pyw`, or `python -I smith.py gui`; `python -I smith.py -h` lists the command-line commands (for example `python -I smith.py auto "D:\Games\MyGame"`).

![PatchSmith after translating Lantern Keeper, a small demo game](docs/img/window-en.png)

## Supported games

| Engine | Status |
|---|---|
| Unity (Mono, 32/64-bit) | **Supported**: installs and configures BepInEx + XUnity.AutoTranslator, which translate the text inside the game while you play. Tested on Rubinite (Unity 6) |
| Unity with Unity Localization (also IL2CPP) | **Supported**: translates the string tables inside their bundles, even with a checksummed or binary catalog. Tested on SWORN and Big Dig |
| Unreal Engine 4 (unencrypted paks) | **Supported**: translated `.locres` files in a new patch pak; the game's paks are not touched. Tested on Dungeon Defenders: Awakened |
| GameMaker with external localization files | **Supported**: line files, per-language JSON dictionaries, CSV tables. Tested on Dokimon, Forager, Another Door, Megaloot |
| GameMaker with the texts in its code (`data.win`) | **Supported** if the game is compiled for the virtual machine (VM): only the texts that surely appear on the screen are translated, with a backup of the file. If it is compiled with YYC, the texts are inside its program: PatchSmith changes it only if you agree, and only if it is 64-bit. The others stay in the original language, because the game may use them to work |
| XNA / FNA / MonoGame with localized .NET resources | **Supported**: adds translated satellite assemblies. Tested on Rogue Legacy |
| Godot 3 and 4 | **Supported** (4.0-4.8 and, **new**, 3.0-3.6), data pack in a `.pck` or inside the executable, without touching the game's files (`override.cfg` and a small script). With translation tables (**new**: also `.po` and `.mo` files) or without them: the texts are read from the game's scenes and scripts, and from its dialogues (**new**: Dialogic 2, Dialogue Manager, tables, ink). Tested on You Know The Drill, Digseum (both Godot 4) |
| Electron / NW.js / HTML5 | **Supported**: JSON data and menus, stories written in ink, Construct 2 and 3; **new**: also the sentences put together while you play, with numbers and names inside. Tested on Sudoku Mansion |
| Web games packed in one archive (`app.asar`, `package.nw`, or inside the NW.js program) | **Supported (new)**: like the other web games and RPG Maker MV/MZ, without unpacking them. If the game checks its archive or its program is signed, PatchSmith says so and changes nothing |
| Stories made with Twine | Not supported: the links between the passages are written inside the texts, and translating them would break them. PatchSmith says so and changes nothing |
| Web games with encrypted files (e.g. GemShell) | **Translated while you play**, when the game has a readable `preload.js`. The encrypted file is never opened. Tested on Now That's a Big Dragon |
| RPG Maker MV and MZ | **Supported**: dialogues, choices, menus, items and skills, in the game's data files; **new**: also the texts shown by the plugins, including those written in their code |
| RPG Maker XP, VX and VX Ace | **Supported (new)**: dialogues, choices, menus, items and skills, in the game's data files. Scripts, except the engine's own words for the menus, stay as they are. Games packed in an encrypted archive (`.rgssad`, `.rgss2a`, `.rgss3a`) are not opened |
| TyranoScript / TyranoBuilder / TyranoStudio | **Supported (new)**: sentences, names, choices and buttons of the scenario files (`.ks`). Texts written in the game's scripts are translated when the game shows them whole |
| Ren'Py 6.18 or newer | **Supported**: dialogues, menus and screens, read from the game's scripts (also inside `.rpa` archives); **new**: also the texts the developer did not mark for translation, and those the game puts together while you play (from the second time on). The translation is added as new files, without touching the game's own. If the game's fonts lack the letters of the language (Japanese, Russian, Thai...), they are drawn with the engine's own font or one of Windows; no font is copied. Tested on The Question |
| Games with gettext catalogues (`.mo`, `.po`) | **Supported (new)**: PatchSmith adds a catalogue for the new language and also puts it in the place of the original one, with a backup |
| Unity IL2CPP with its own text tables (JSON files inside the game's data, at least two languages) | **Supported**: translates them inside the game's data, without mods, also in 32-bit games. Tested on ForgeTax |
| Unity IL2CPP (64-bit) without text tables | **Supported**: installs BepInEx 6 + XUnity.AutoTranslator for IL2CPP. The first start of the game takes a few minutes longer (BepInEx prepares itself once, with the internet). **New**: also with Unity 6.5.1 and later |
| Unreal Engine 4.26+ and 5 (unencrypted paks, also with IoStore and compressed with Oodle) | **Supported**, like Unreal 4 |
| Unreal Engine without `.locres` files | **Supported (new)**: PatchSmith reads the texts from the game's data and adds the translation in a new patch pak. Those that Unreal itself cannot translate stay in the original language |
| Games with language files that have a `key=text` on each line (`.lang`; also `.txt`, `.ini` and `.loc`, when there is one for each language) | **Supported (new)**: PatchSmith translates the original language's file, with a backup. If your language is already there, it says so |
| Unity IL2CPP 32-bit without text tables, encrypted Unreal paks, Unreal Engine 3 and older, 32-bit GameMaker compiled with YYC without text files, RPG Maker 2000 and 2003, KiriKiri, Wolf | Detected, not supported yet |
| Console games run on the PC by an emulator or a port (Xbox, PlayStation, Nintendo...) | Recognized, not supported: their texts are in each game's own formats, not in a PC engine's |

Machine translation has no context: expect machine-translation quality.

## Translators

| Translator | What it needs | Limit |
|---|---|---|
| **Local translator** (default, recommended) | A one-time install, on your confirmation: Ollama and a Hy-MT3 model by Tencent, made for translating (Fast: 2.9 GB in all, Quality: 6.7 GB). PatchSmith reads the game first, then says how long each model takes. Best with a graphics card: tested with NVIDIA; AMD and Intel cards should work too, but have not been tested yet. It runs on your PC and works offline | **None** |
| **DeepL** | Your free "DeepL API Free" key (deepl.com/pro-api); **Check** tests it right away | 500,000 characters a month |
| **AI service** | Your key of OpenAI, Anthropic Claude, Google Gemini, DeepSeek, Mistral, OpenRouter or another OpenAI-compatible service; no key for LM Studio on your PC. Choose the model with **List models**; **Check** tests it | **It is not free:** the service charges your account. PatchSmith tells you how much it is going to send and starts only after your yes |
| **MyMemory** | Nothing; your email (optional) raises the limit | 5,000 characters a day, 50,000 with an email |
| **Google free (unofficial)** | Nothing | Not stated: Google often blocks these requests. PatchSmith then pauses, keeps what it has translated and resumes from there with another translator |

## Safety

- Every file PatchSmith changes is backed up first (of a web game's packed archive, only the part that will change); **Restore originals** puts back identical files and removes everything it added (files you edited by hand are kept). Where it can, PatchSmith only *adds* files and leaves the game's own files untouched.
- Before starting it checks that the game is closed, that the folder is writable, that there is enough disk space and that the translator is ready.
- When neither the game's files nor Steam on your PC say that a game has your language, PatchSmith asks Steam's public store page, so it doesn't translate a game that already has it. It sends only the game's name or its Steam number, nothing about you, and the log shows what it sends. To turn it off, close PatchSmith and set `"ask_steam": false` in `settings.json`.
- After you play, it looks at what happened (crashes, files restored by a game update, letters the game's fonts cannot draw) and fixes what it can fix safely.
- Letters the game's fonts lack are replaced with the closest ones, and labels that would not fit are asked shorter from the local translator. In Unity games with TextMesh Pro, a translation too long for its space is also drawn smaller.

## Also

- **Arabic, Hebrew and Hindi in Unity games**: Unity doesn't know how to write them by itself, so PatchSmith prepares the texts inside the game: from right to left, with the Arabic letters joined, and the Hindi vowels in their place.
- **Translation while you play** (Unity and live web games, optional): new lines are translated as they appear; a button stops it.
- Light or dark theme (following Windows until you choose), optional 8-bit sounds and background music (off by default).

## Building the release

The zip of each release is built by GitHub Actions ([.github/workflows/release.yml](.github/workflows/release.yml)) from the code of the repository, when a version tag is pushed. Anyone can check that a downloaded zip comes from there: `gh attestation verify PatchSmith-<version>-windows.zip -R shottocode/PatchSmith`.

`python -I smith.py package` builds `PatchSmith-rilascio/PatchSmith` and `PatchSmith-<version>-windows.zip` next to the program folder: the program, `PatchSmith.exe` and a portable Python (with Tkinter) isolated from the rest of the PC. `--python <folder>` uses another Python (the latest one from python.org is recommended). The tests: `python -I test/run_all.py` (they use fake games and translators, never your real data).

## Contact

- **Problems or suggestions:** open an [issue](https://github.com/shottocode/PatchSmith/issues), in English or Italian. Attach the **Create report** zip: it does not contain your keys (DeepL, AI services) or your email.
- **Questions and ideas:** [Discussions](https://github.com/shottocode/PatchSmith/discussions).
- **Security problems:** privately, with [Report a vulnerability](https://github.com/shottocode/PatchSmith/security/advisories/new).
- **Contributing:** see [CONTRIBUTING.md](CONTRIBUTING.md). The code and the saved data are in English.

## Legal notes

- Do not publish the game's files or PatchSmith's translation memory (`memory/*.json`): next to each translation it holds the game's original text, so sharing it needs the permission of whoever owns the game. The files made with **Shared translation…** do not hold those texts.
- Do not use it on online games or games with anti-cheat.
- The free Google endpoint is not an official service.

## License and credits

PatchSmith is released under the [MIT License](LICENSE). Third-party components keep their own licenses:
- engine detection rules: [SteamDB FileDetectionRuleSets](https://github.com/SteamDatabase/FileDetectionRuleSets) (MIT, license in `data/`);
- reader of the Unreal data compressed with Oodle: rewritten in Python from [lztans](https://github.com/patodois/lztans) (MIT, license in `patchsmith/oodle_reader.py`);
- Unity games: [BepInEx](https://github.com/BepInEx/BepInEx) (LGPL-2.1) and [XUnity.AutoTranslator](https://github.com/bbepis/XUnity.AutoTranslator) (MIT), downloaded when needed;
- local translator: [Ollama](https://github.com/ollama/ollama) (MIT) and [Hy-MT3](https://huggingface.co/tencent/Hy-MT3-7B-GGUF) by Tencent (Apache 2.0), downloaded when needed;
- the release includes a portable [Python](https://www.python.org) (PSF License, in `runtime/LICENSE.txt`).
