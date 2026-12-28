# Changelog

What changes in each version of PatchSmith. To update, press **Update** in PatchSmith (from 0.2.1) or extract the new zip over the old folder: translations, settings and downloaded components stay where they are.

## 0.2.3

- The "Did it work?" button is gone, and so is the request to tell how the game went at the end of a translation: PatchSmith does its job without asking you for anything.

## 0.2.2

- Local translator: right translations are no longer thrown away because they write a number in another way. Ordinals ("2nd" → "secondo") and times ("8pm" → "20:00", "8 to 10pm", noon, midnight, "24/7") are now recognized; a number or a time that really changed is still refused.
- For the sentences that stayed in the original language because of this, press **Analyze and translate** again: the other translations stay as they are.

## 0.2.1

- **Update** button, next to the notice of a newer version: PatchSmith downloads it from GitHub, checks that it is the published one (SHA-256) and that it starts on your PC, closes and opens again updated. Translations, settings and downloaded components are not touched; if something goes wrong, the version you have stays.
- The check after playing that was waiting for another operation to finish now really starts.
- To move from 0.2.0 to this version, extract the zip over the old folder one last time: the button is there from now on.

## 0.2.0

Part of this was already in the last zips of 0.1.0, which was updated several times without changing its number. From now on every update has its own number.

**New games**
- Unity games compiled with IL2CPP (64-bit), also without Unity Localization: PatchSmith installs BepInEx 6 and XUnity.AutoTranslator for IL2CPP. Not yet for Unity 6.5.1 and later, which BepInEx 6 cannot read: PatchSmith says so before installing anything.
- Unreal Engine 4.26+ and 5 (unencrypted paks, also with IoStore). Texts compressed with Oodle need an Oodle library taken from a game you own: PatchSmith never downloads it.
- Games made with Construct: the names the game looks up in its project data are no longer translated (its menus showed up empty).
- Console games run by an emulator or a port are recognized, and PatchSmith explains why it cannot translate them.

**New in the window**
- A line at the bottom says when a newer version is out, with a button for its page. PatchSmith asks GitHub once a day, sends nothing about you or your games and downloads nothing on its own; "Don't check again" turns it off.
- "Did it work?", next to "Fix translations…" when the chosen game is translated: it opens a short form on GitHub, already filled in, to tell how the game went.
- "Create report" also lists the game's files (names, sizes and the first bytes that tell their format, no content), which helps with engines that are not supported yet.

**Fixed**
- Downloads and online translators work again on PCs with an older Python where the secure connection failed.
- The windows that were still partly in English when the interface is in Italian.

## 0.1.0

First public version: Unity (Mono), Unity Localization, Unreal Engine 4, GameMaker, XNA/FNA/MonoGame, Godot 4 and web games (Electron, NW.js, HTML5), with a local translator, a backup of every changed file and the check after playing.
