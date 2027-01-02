# Changelog

What changes in each version of PatchSmith. To update, press **Update** in PatchSmith (from 0.2.1) or extract the new zip over the old folder: translations, settings and downloaded components stay where they are.

## 0.20.0

**Characters who speak as friends**
- In French, Russian and Turkish, with the local translator, the same character could say "vous" in one sentence and "tu" in the next. Now the characters say "tu" ("ты", "sen"), as the official translations mostly do. In a test on official texts of a game, the sentences that disagreed with the official form went from 25 to 8 out of 73 in French and from 10 to 1 out of 59 in Russian.
- Sentences said to several people or politely ("sir", "Your Majesty"), menus and descriptions stay as they are. It works in games in English made with Ren'Py, RPG Maker and TyranoScript.

**The words of the menus**
- "Back", "Quit", "Volume", "Paused", "Defeat": translated alone they could come out wrong ("Back" as the back of something in German, "Quit" as "stop it" in Polish). Now 90 such words have a ready translation in 17 languages, counting the regional variants, in games in English made with any engine.

**New text files**
- PatchSmith now also translates games that keep their texts in `.properties`, `.cfg` or XML files, one for each language. Only the texts change, and **Restore originals** puts everything back.

In the games already translated, press **Analyze and translate** again: the words of the menus are corrected without asking the translator anything, and only the characters' sentences that change are redone. Your corrections and your glossary stay.

## 0.19.1

**Long translations with the local translator**
- Ollama kept the requests already answered in the PC's memory, up to 8 GB in a long game. Now it doesn't: in a test with 700 texts the memory stays the same, in the same time. Its log on disk, which could pass 1 GB, now stays small.
- After **Stop**, what is ready is again the first part of the game, for all the characters. In 0.19.0 the sentences of the women were left for last.
- If Windows or the antivirus doesn't let the local translator start, PatchSmith says so.

**Letters that the game's font doesn't have**
- In Unreal games the letters of Polish, Turkish, Russian, Japanese and the other languages with letters of their own are now written. Before, the sentences that had them stayed in the original.
- In GameMaker, XNA/MonoGame and some Unity games, a missing letter is replaced with the plain one ("ł" with "l", "ß" with "ss", "ä" with "ae" in German), instead of leaving the whole sentence in the original.
- If none of the game's fonts has the alphabet of your language (for example Russian), PatchSmith says so at once, and not after translating everything.

**The wrong folder**
- If you choose a folder inside the game, PatchSmith finds the game. If you choose one with several games, it asks you for just one.
- If there is no game in the folder, it says what to do: choose the one with the .exe, extract the archive or install the game.

**Fix translations**
- When you correct "Preset 1", the "Preset 2" of a translation shared by someone else follows too, if they all used the same words.

## 0.19.0

**Ren'Py: the sentences put together while you play**
- "You gave the camera to Ben", "3 days left": many games build these sentences while you play, and they stayed in the original language. Now the game notes those it shows, and PatchSmith translates them when you come back, for every name and number. In Death by Midnight 34 such texts stayed in English: after playing once, none did.

**Who speaks: women and men**
- PatchSmith now understands by itself which characters are women, from their names and from what the others say about them, in Ren'Py, RPG Maker and TyranoScript games: "I'm tired" said by her becomes "Sono stanca". In a test on the official texts of three games it recognized 59 characters out of 100, and none was wrong.
- You can see and change them in **Glossary…**, tab **Characters**. Your choice always wins.

**The same words for texts that differ only by a number**
- "Preset 1" and "Preset 2" could be translated with different words. Now the whole series uses the same ones, and it takes fewer requests: in the tests, out of 170 series of real games about 48 used different words before, and 4 now.
- When you correct one of them in **Fix translations**, the others follow.

**Words alone**
- "Bucket" alone could be "Cesto" in the inventory and "secchio" in the sentences. In games in English, with the local translator, a word alone now takes the translation that the game's sentences give it.

In the games already translated, press **Analyze and translate** again: only what changes is redone, and your corrections stay. The sentences of the women found take about half a second each with the local translator; with an AI service that costs money they are not asked again.

## 0.18.0

**Numbers: fewer lines left in the original language**
- PatchSmith discards a translation when a number changes, but it also discarded right ones: "第五章" translated "Chapter 5", "1万円" translated "10,000 yen". In a test with the local translator, 22 lines out of 80 from Japanese and Chinese stayed in the original for this reason; now none does.
- A wrong number that used to pass ("1万円" translated "1 yen") is now refused.

**Web games**
- Sentences made of pieces, as in games written with React ("You have 5 coins"), are translated whole, with the right plural. Before, a game could show a mix of two languages.
- The texts of files that the game keeps inside its code, the single words of more buttons and menus, and the texts of more lines are now translated. In one real game, 620 more texts.
- Games in old encodings (Shift-JIS, GBK, windows-1251...) are read correctly.
- If a game draws its texts with pictures of the letters, or only its title can be read, PatchSmith says so instead of "done".

**Games translated only in part**
- If someone translated only a part of a game (RPG Maker, TyranoScript, Ren'Py, games with text files), PatchSmith now translates the rest. Before, it stopped saying that the game was already in your language.

**Unity**
- If you played but the translation didn't load at all, PatchSmith tells you when you come back, and what to try.
- Games with a big text table and many other texts outside it: now the other texts are translated too, while you play.
- When one file holds the tables of several languages, the official translations are no longer touched. In the games already translated, **Analyze and translate** puts them back.

**Names and menus**
- The names that are roles ("Mutter", "Marchande", "Guardia") are translated in games written in German, French, Spanish, Portuguese, Italian, Polish and Turkish too, not only in English.
- GameMaker: more texts of the games in Japanese, Chinese, Korean and Ukrainian.

**Clearer messages**
- After a game update that adds texts to a file already translated, the new texts are translated too.
- If a translated game was moved or copied without its original files, PatchSmith stops and explains how to get them back, instead of translating the translation.
- Before translating into Arabic, Hebrew or Hindi a game whose engine can't write them properly (RPG Maker up to MV, Godot 3), it tells you.
- Full disk and Godot files that are read only: a clear message, and **Restore originals** works.

In the games already translated, press **Analyze and translate** again: only what is missing or wrong is translated, and your corrections stay.

## 0.17.0

**Web games: the sentences put together while you play**
- "You bought the Iron Sword", "Coins: 150", "Level 5 of 20": many games build these sentences piece by piece, and they stayed in the original language or came out half translated. Now they are translated whole, with the numbers and the names in the right place.
- The texts that a game writes in its code as part of the page are translated too.
- If the game already has your language in its own language menu, PatchSmith says so.

**JSON files: all the languages in one file, and many small files**
- When one file has all the languages of the game, only the original language is translated: before, the official translations were translated again too. In the games already translated, **Analyze and translate** puts them back.
- Games with one small file for each room or dialogue are now translated.

**Passwords and riddles**
- Some Ren'Py and RPG Maker games ask you to type a word, and only accept it in the original language. Now that word stays as it is in the clues, and at the end PatchSmith tells you that the game can ask for one.

**Names the game needs to work**
- RPG Maker MV and MZ and web games: a name that a recipe, a quest or a picture of the game looks for stays as it is in the files and is translated on the screen. Before, the game could fail to find it.

**GameMaker, Ren'Py and TyranoScript**
- GameMaker: menus written in lowercase ("continue", "quit") are translated. If a part of the story is in a file that PatchSmith doesn't translate, it says so.
- Ren'Py: the lines said by characters without a name of their own ("???") are translated in all the games.
- TyranoScript: more texts of the menus are translated, and one damaged scene no longer stops the whole translation.

In the games already translated, press **Analyze and translate** again: only what is missing or wrong is translated, and your corrections stay.

## 0.16.0

**Ren'Py: the texts that stayed in English**
- Many games show messages, notices, titles of quests and questions without marking them for translation, and they stayed in the original language. Now PatchSmith finds them in the game's code, without running it.
- The names of the characters are translated when they are ordinary words ("Old Man") or in another alphabet; "Eileen" stays Eileen.

**Godot: dialogues, tables and stories**
- Games with the dialogues in Dialogic 2, Dialogue Manager, `.csv` tables or ink: what the characters say is now translated before you play, without their names and effects mixed in.
- Games whose menus are in the translation tables and whose story is elsewhere: now the story is translated too. If some sentences may stay in the original language, PatchSmith says how many.
- In some games a text already translated was translated a second time.

**RPG Maker: the name above the message**
- The names written in the message itself (`\n<Old Man>`) are translated, in MV, MZ, XP, VX and VX Ace.

**Plurals**
- In games made with Unity and Unreal a text can have more forms ("an apple", "5 apples"). Sometimes the translator also changed the word with which the game chooses between them, and the text was wrong or missing. Now that part cannot change, and the texts already broken are redone.

In the games already translated, press **Analyze and translate** again: only what is missing or broken is translated, and your corrections stay.

## 0.15.0

**The same name everywhere**
- The translator gets one text at a time, so an item could be "Chiave maestra" in the inventory and "chiave principale" in a message. Now, with the local translator, PatchSmith finds the sentences that say a name of the game differently and redoes only those. If a new sentence is worse, the previous one stays.
- In the games already translated with the **Fast** model, press **Analyze and translate** again: only those sentences change, and your corrections stay.

**A correction holds in the sentences too**
- When you correct a name in **Fix translations**, PatchSmith tells you how many sentences say it differently and can redo them at once.

## 0.14.0

**RPG Maker: the words of the menus**
- Nearly every RPG Maker game in English has the same menus, battle messages and types of weapons. Their translation is now ready, for Italian, German, Spanish, French, Portuguese and Russian: before, the translator got some of them wrong, because a word alone says too little ("Clear", "Bow", "%1's Party").
- It works for MV, MZ, XP, VX and VX Ace. In the games already translated, press **Analyze and translate** again: only those words change, and your corrections and your glossary stay.

**Vulgar words made up by the translator**
- The local translator, above all with the **Fast** model, sometimes wrote a vulgar word that the original doesn't have. Now PatchSmith notices it, asks for the sentence again, and redoes those already saved. Characters who are rude in the original stay rude.

**Fixes**
- A word of your glossary equal to "On", "Off" or the name of a language in the menu was used only every other time.

## 0.13.0

**Which games are not in your language**
- **Installed games…** now says which Steam games are already in your language and which are not. It reads it from the data that Steam keeps on your PC, without internet.
- **Hide those already in…** leaves only the games still to translate: with Ctrl+A you select them all, and PatchSmith translates them one after the other.

**The translation of before**
- Did a new translation come out worse? In **Fix translations…**, the button **Previous translation…** puts back the one of before: for the lines you choose, or for all those changed last time. It works after **Re-translate selected…**, **Redo with Quality**, a file from Excel or your corrections, from this version on.

**Fixes**
- Unity games whose font lacks accented letters: **Redo with Quality** and a change in the glossary redid the sentences with accents, but the game kept the old ones. Now the new ones appear.
- RPG Maker MV and MZ: in some games the last letter of the longest lines was cut at the edge of the message window.

## 0.12.0

**RPG Maker MV and MZ: menus and texts of the plugins**
- The texts written in the code of the plugins, such as a menu made again by the author, are now translated too. The code stays as it was: PatchSmith translates them when the game shows them on the screen.
- The names that the plugins look up (an item, a skill) also appear translated on the screen. Before, they stayed in the original language.
- If the game has a menu to choose the language, the entry of the original language now has the name of yours ("Italiano" instead of "English"), because that is the one that shows the translation.
- In TyranoScript games the same goes for the texts written in the scripts, when the game shows them whole.

**Correct the translations in Excel**
- **Fix translations…** has a new button, **Excel…**: export the lines of the list, correct them in Excel, LibreOffice or Google Sheets, and import the file back. You see what changed, first the lines with something to check, before saving.

**More games in a row**
- In **Installed games…** you can select more than one game (with Ctrl or Shift) and translate them one after the other, for example at night. You can also drag their folders onto the window together.
- A game that needs an answer from you, or that is open, doesn't stop the others. At the end a list says how each one went.

## 0.11.0

**GameMaker games with the texts inside the program**
- Some GameMaker games (those compiled with "YYC") keep their texts inside the game's `.exe`. PatchSmith can now translate them, if the program is 64-bit. Before changing it, it asks for your consent: it makes a backup, and **Restore originals** puts the program back exactly as it was. If you say no, only the game's text files are translated, if it has them.
- As in the other GameMaker games, only the texts that surely appear on the screen are translated: the others stay in the original language, because the game may use them to work. Reading the program takes one or two minutes.
- If Windows' Smart App Control is on, PatchSmith doesn't change the program, because Windows would block it.

**Fixes**
- In GameMaker games with many texts in their files and many others in the code, the ones in the code are now translated too. Before, with 300 texts or more in the files, they stayed in the original language without a word.
- In GameMaker games, a common word that the code looks for ("it", for example) no longer has to stay as it is in every sentence: only in the texts where the game looks for it.
- When an update of the game adds texts to its language files, **Analyze and translate** now translates them at once. Before, they stayed in the original language until you pressed it a second time.
- A text file that you corrected by hand after the translation no longer replaces the original when you then translate the game into another language: **Restore originals** still puts back the file of the game.

## 0.10.0

**Who is speaking?**
- In Ren'Py, RPG Maker and TyranoScript games, **Glossary…** has a new **Characters** tab with who speaks in the game. Say who is a woman and who is a man, and the sentences they say use the right words: "Sono stanca" instead of "Sono stanco". PatchSmith doesn't guess it from the names.
- One of them can be the main character: then the choice you made for them also counts for what they say.
- In a game already translated, only those sentences are redone, and never the ones you corrected. It works with the local translator and the AI services, in the same languages as the choice for the main character.

**The main character**
- More sentences become feminine if the main character is a woman, also with "da solo" ("da sola") or "sei pigro" ("sei pigra"), which stayed masculine. If you made the choice in 0.9.0, the sentences already redone stay as they are: to redo them, choose them in **Fix translations…**.
- Only the words for your character change. Before, a sentence could also change other words: in our tests even a name of the game was replaced with another word.
- In a game already translated, the local translator starts from the translation you have, instead of translating those sentences from scratch: it is faster, and the rest of each sentence stays as you know it.

**Fixes**
- For a game zipped on a Mac, the hidden files that the Mac adds are no longer taken for pages of the game.
- When PatchSmith asks Steam's store about a game, it leaves out the version and the system written in the folder's name ("-win32-ia32", "-2.20-pc"), so it finds more games.

## 0.9.0

**A woman or a man?**
- In **Glossary…** you can say whether the main character is a woman or a man: the sentences said to them then use the right words, "Sei stanca?" instead of "Sei stanco?". It works with the local translator and the AI services, in Italian, Spanish, French, Portuguese, Romanian, Russian, Ukrainian, Polish, Czech, Greek, Hebrew, Arabic and Hindi.
- In a game already translated, only those sentences are redone, and never the ones you corrected. The sentences that the main character says ("I'm tired") stay as they are.

**Something wrong?**
- The new **Something wrong?** button asks what you see in the game: still in its original language, phrases not translated or wrong, letters missing or shown as squares, a game that closes. PatchSmith looks for the cause, fixes what it can and offers the rest with a button.
- If the game shows squares instead of some letters, you can now ask for the translations without them ("è" becomes "e'"), whatever the engine, and have them back later. Before, it happened only when PatchSmith found out by itself which letters the game lacks. For alphabets without common letters, such as Russian or Greek, it isn't possible.

**Fixes**
- If the PC was turned off during an update and a file is still in use at the next start, PatchSmith keeps trying for ten seconds before giving up.
- In a question with more buttons, Enter now presses the one you chose with Tab, not always the first.

## 0.8.4

**Games that already have your language**
- When Steam on your PC doesn't know a game (one from Epic Games or GOG, for example) and its files don't show your language, PatchSmith now asks Steam's public store page. If your language is there, it tells you to choose it in the game, instead of translating it again or saying that the game is not supported: this happened with Dragon Quest I & II HD-2D Remake, Pragmata and Soulstone Survivors. The message shows the name and the year of the page, so you can see that it is your game.
- It sends only the game's name or its Steam number, nothing about you, and the log shows what it sends. To turn it off, close PatchSmith and set `"ask_steam": false` in `settings.json`.

## 0.8.3

**Choosing the game**
- You can drag the game's folder onto the window. A shortcut on the Desktop works too, also Steam's, and so does the game's executable: PatchSmith finds the folder.

**More games**
- Language files that have a `key=text` on each line, such as `en_US.lang`, are now translated, with a backup. Colors, icons and values inside the texts stay as they are.
- If the game already has your language in files like these, as Minecraft for Windows does, PatchSmith tells you to choose it in the game. Before, it didn't see them.
- Games made with Unreal Engine 3 or older, such as Dishonored: PatchSmith says whether the game already has your language and, if it doesn't, that this version of Unreal is not supported. Before, it said that it couldn't find files that these games don't have.

## 0.8.2

**Unity games**
- A game that already has your language: when Steam doesn't know it (a game from another store, for example), PatchSmith now sees it from the sentences in the game's files, and tells you to choose the language in the game instead of translating it again.
- Games with many languages: **Detect automatically** could take the wrong one (a game in twelve languages was translated from Polish, another from Spanish). Now it starts from English when the game has it, and the short texts of the other languages ("Einstellungen", "Ajustes") are no longer translated.
- Names of animations, objects and effects, which nobody sees in the game, are no longer translated: in some games they were more than half of the texts. The translation takes less time.
- The compressed files are read faster, so more texts are ready before you play. In the games made in Japanese, Chinese or Korean, also the sentences with a number in them.

**After the translation**
- The final window has the **Start the game** button: it starts the game with Steam, if it comes from there, or with its executable. If PatchSmith isn't sure which one it is, the button is not there.

**Fixed**
- The check of the games already translated could say that a fix had failed when you had turned off the translation while playing.

## 0.8.1

**Try 20 phrases**
- A new button next to **Analyze and translate**: it translates a few phrases of the game with the translator you have chosen and shows them under the originals, with how many texts the whole game has and how long they take. Nothing is written into the game and no translation is saved, so you can try another translator, or another model, on the same phrases. From the command line: `auto <folder> --try`.

**Unity games**
- Dialogues that appear one letter at a time: PatchSmith asked for a translation at almost every letter ("T", "Th", "The"…), which made the new sentences wait and filled the translations with pieces. In some games this also stopped the translation until the game was started again. Now PatchSmith waits for the sentence to be complete. The same for the counters that run. The games you have already translated get this by themselves the first time you open the new version, with the game closed.

## 0.8.0

**A new local translator**
- The two models are now **Hy-MT3** by Tencent, made for translating. **Quality** translates as well as before, or a little better, and is much faster: about 0.2 seconds per text instead of 2.5 to 4, because it fits in a graphics card with 8 GB. A game with 1,700 texts goes from more than an hour to about 6 minutes. **Fast** makes fewer mistakes than before, is a download of 1.4 GB instead of 3.3, and needs 2 GB of the graphics card instead of 4.
- If you already have the previous models they keep working, as "Previous Fast" and "Previous Quality" in the menu. To use the new ones choose **Quality (7B)** or **Fast (1.8B)** and press **Install…**. The translations already made stay as they are. If some were made with Fast (from version 0.7.2 on), **Analyze and translate** with Quality offers to redo them, and leaves your corrections.
- With a graphics card of 6 GB, Quality is offered too, with the time it takes there.
- An answer in which the model repeats a piece of the request is discarded.

**Unreal games**
- Many games made with Unreal 4.27 and 5 compress their texts with **Oodle**, and PatchSmith could not read them without a library taken from another game. Now it reads them by itself, without any extra file. What you may have put in `components/oodle/` is no longer needed.
- Games made with Unreal 5.6 or later refuse an added file that comes without its container. Now PatchSmith writes the container too, and "Restore originals" removes both.
- Games that keep the texts inside their data are read much faster: the work is shared among the processors.

## 0.7.2

**Web games**
- Some games stopped working after the translation, because PatchSmith also translated names that the game looks for in its own data (rooms, items, characters). Now those stay the same in the files and are translated only on the screen. If a web game translated with an earlier version stops or behaves oddly, press **Analyze and translate** once: the translations stay.
- Stories written in **ink**, and games made with **Construct** 2 and 3, are now translated.
- Large games with everything in one file are read too.

**"Translated" only when it is true**
- When some files of the game cannot be written, PatchSmith says which ones and why (in use by another program, protected, disk full) and keeps the translations ready for **Reapply**. Before, it only said that some texts were left to translate.
- Games whose files are marked as read-only are translated, and restored, like the others.
- Games that keep only a small part of their texts in language files (a menu, some tips) and the rest elsewhere: PatchSmith translated the small part and said that the game was translated. Now it translates both in **Godot** and **GameMaker** games, and in **Unity** games made with IL2CPP; when many texts still stay in the original language, it says so. (Not in the GameMaker games compiled with YYC: their code can't be read, so PatchSmith can't tell.)
- GameMaker games with the texts in their code: a file that had nothing to do with them could make PatchSmith say that the game was not supported.
- RPG Maker and TyranoScript: PatchSmith says when many sentences stay in the original language because they are in the game's scripts or in files that only a plugin reads.
- Web games that draw their long sentences one line at a time (Phaser, PixiJS, Construct): PatchSmith says that those stay in the original language.
- Unreal games: PatchSmith says when many texts stay in the original language, and why. A game made with Unreal 5.6 or later may ignore the translation: it tells you before starting.
- Unreal games made in another language (a Japanese game, for example): it is the English version that gives way to the translation, because it is the one in which these games start. The final window says which language to select in the game. The games you have already translated stay as they are.

**New**
- From the Fast model (4B) to Quality (12B): if a game was translated with Fast, at the end of **Analyze and translate** PatchSmith says how many texts there are, how long Quality takes to redo them, and offers to do it. Your corrections stay. It works for the texts translated from this version on.
- A new version extracted into another folder takes the translations and settings of the one you used before, if that one had the local translator or is in a folder next to the new one. From this version on, wherever it is.

**Fixed**
- **Installed games…** no longer lists the games you have uninstalled.
- **Fix translations…**: when a text is not found, it says why (it may be in an image, or in a part of the game that PatchSmith can't read).
- Closing the window during a translation said that the work was left half-done: the texts translated so far are saved, and now it says so.

## 0.7.1

**First use**
- PatchSmith reads the game before proposing the download of the local translator. If the game is not supported, or already has your language, nothing is downloaded.
- The window that proposes it says how many texts the game has and, for both models, how much is downloaded, how much free space is needed and how long the translation takes.
- While it downloads, PatchSmith shows how many GB have arrived and how many minutes are left.

**Long translations**
- The PC no longer goes to sleep while PatchSmith is translating or downloading.
- After **Stop**, PatchSmith asks whether to put in the game the texts already translated.
- The first estimate of the time uses the speed measured on your PC in the previous translations.

**Fixed**
- Ren'Py games that start in a language chosen by the author (another one, or their own called by name, like "english"): PatchSmith said that the game was translated, but the translation was not seen. For a game already translated, press **Analyze and translate** once: the translations stay.
- Stories made with Twine were taken for ordinary web games, and their links could stop working. Now PatchSmith says that they are not supported and changes nothing.
- Unity games: if the download of BepInEx or of another component fails, PatchSmith tries again, and then says which file to download by hand and where to put it.
- Closing the window during an installation warned about a translation in progress, and a slow Fast model (4B) was advised to switch to itself.

## 0.7.0

**New**
- PatchSmith's window is now also in **Spanish**, **Brazilian Portuguese**, **French**, **German** and **Russian**. At the first start it takes the language of Windows; the flag button changes it at any time.
- Unity games translated with XUnity.AutoTranslator: a translation too long for its space is drawn smaller (down to 60% of the game's size) instead of coming out of its box or being cut. It works with TextMesh Pro, which most Unity games use, and only where the original text was inside its space.

**Fixed**
- Messages made of several pieces (an operation stopped halfway, unsaved corrections, a disk almost full, a translator on pause...) stayed partly in English in the Italian interface.

For a Unity game already translated, the after-play check adds the plugin for the long texts by itself, or press **Analyze and translate** once: the translations stay.

## 0.6.1

**Fixed**
- Unity games translated into **Arabic** and **Hebrew**: the texts were written backwards, from left to right, and the Arabic letters were not joined. Now they are written as they are read, also with numbers, names and colored words in the middle, and long sentences go to a new line the right way.
- Unity games translated into **Hindi**: some vowels ended up after their consonant instead of before it. The consonants of a group are still written separately, because Unity doesn't know how to join them.
- Unity IL2CPP games that PatchSmith translates in their own text tables, without mods: for these three languages it also installs BepInEx and XUnity.AutoTranslator, which are needed to write them. Where they can't start, PatchSmith says before translating how the texts will look.
- Unity games with Unity Localization that also use XUnity.AutoTranslator: the text tables are translated also when the game's fonts lack the letters of the language, since a font of Windows draws them.

For a game already translated into one of these languages, press **Analyze and translate** once: the translations stay.

## 0.6.0

**New**
- **Glossary…** has a new tab, **To check**: the terms of the game that the translations call in different ways ("relic" that is now "reliquia", now "oggetto"), with the words used and a sentence for each. Click the right word, or write another one, and it goes into your glossary. PatchSmith never fills it in by itself.
- When you save the glossary, PatchSmith can re-translate at once only the translations that don't respect it, and write them into the game. What you fixed by hand is not touched.

## 0.5.2

**New**
- **Installed games…** says which games are translated, which ones were updated after the translation and which ones lost it (for example because they were installed again). The translated games whose folder you chose with **Browse…** are in the list too.
- Unity games translated with XUnity.AutoTranslator: if the game's fonts lack letters that can't be replaced with similar ones (Russian, Japanese, Chinese, Korean, Greek, Thai, the Polish `ł`, the German `ß`...), they are drawn with a font of Windows instead of little squares. For a game already translated, press **Analyze and translate** once.
- XUnity.AutoTranslator is now version 5.6.4. **Analyze and translate** also replaces the one in the games already translated; the translations stay.

**Fixed**
- Games that only carry a web page, such as a manual or the documentation for mods (The Binding of Isaac: Rebirth), were taken for web games: PatchSmith translated that page and said the game was translated.

## 0.5.1

**New games**
- Unity IL2CPP games that keep their texts in tables of their own, inside the game's data: PatchSmith translates them there, without mods. This works also when the game draws its texts in a way that XUnity.AutoTranslator cannot translate (IMGUI), and in 32-bit games. If a game was already translated with BepInEx, **Analyze and translate** removes it, and the translations stay.

**Fixed**
- Unity IL2CPP games that show their texts with the old `TextMesh` component stayed in the original language: its translation is now turned on, as in the other Unity games.
- Unity games made with Unity 6000.5: the texts in their files are read completely.
- If a Unity game already has your language in tables of its own, PatchSmith says so before translating.

## 0.5.0

**New games**
- Unity IL2CPP games made with Unity 6.5.1 and later. Before they were refused: BepInEx 6 is now build 794, which can read them.
- Unreal games without text files (`.locres`), or with empty ones: PatchSmith reads the texts from the game's data (Unreal 4 and 5, also with IoStore) and adds the translation in a patch pak, without touching the game's files. If a game keeps its texts in a way that Unreal can't translate, PatchSmith says so and changes nothing.
- Unreal 5: the newest archives (pak version 12) are read.
- RPG Maker XP, VX and VX Ace: PatchSmith translates dialogues, choices, menus, items, skills and the words of the shops and battles, and wraps the messages to fit the windows of each version. Games packed in an encrypted archive (`Game.rgssad`, `.rgss2a`, `.rgss3a`) are not opened: PatchSmith says so and changes nothing.
- RPG Maker MV and MZ: the texts that the plugins show are translated too (menu labels, messages, quests, the plugins' own files), when it is certain that they are for the player. Names of files, keys and words that the plugins' code uses stay as they are.
- Godot 3 (3.0-3.6): games with translation tables and games without them, as already for Godot 4. The game's files stay as they are; letters that the game's fonts lack are drawn with a font of Windows. Encrypted scripts are not opened.
- Godot games (3 and 4) that keep their translations in `.po` or `.mo` files are translated too.
- Web games packed in one archive (`app.asar`, `package.nw`, or the NW.js program itself) are translated like the ones with loose files, RPG Maker MV and MZ included. PatchSmith changes only the texts inside the archive, and "Restore originals" gives back exactly the original one. A game that checks its archive, or whose program is signed, is left alone, and PatchSmith says why.
- TyranoScript, TyranoBuilder and TyranoStudio visual novels: PatchSmith translates the sentences, the names of the characters, the choices and the buttons. Your saved games stay valid. Texts written in the game's scripts stay in the original language.
- Games with gettext catalogues (`locale/<language>/LC_MESSAGES/*.mo` and similar): PatchSmith adds a catalogue for your language, and also puts it in the place of the original language, because the game's menu may not list the new one. "Restore originals" brings everything back.

**New translators and glossary**
- AI services with your own key: OpenAI, Anthropic Claude, Google Gemini, DeepSeek, Mistral, OpenRouter, any other OpenAI-compatible service, and LM Studio on your PC (no key). The service charges your account, so PatchSmith first tells you how much it is going to send and starts only after your yes; what is already translated is not sent again.
- **Glossary…**, next to **Fix translations…**: write how you want the terms of a game translated, or that they stay as they are. The machine translations that don't respect it are redone at the next **Analyze and translate**; your own corrections are not touched.

**New in the window**
- **Shared translation…**: puts the translation of a game (with your corrections) in one small file for whoever has the same game, or uses a file someone gave you. The file has none of the game's original texts, and every translation is checked before it goes into the game. It also works without a translator installed: what the file doesn't have stays in the original language. "Fix translations" lists the texts that came from a file and can take them out again.
- **Installed games…** replaces "Steam games…": the list now also has the games of Epic Games, GOG, Ubisoft Connect, EA app, itch.io and Xbox, each with its store.

**Fixed**
- Unreal games that only have regional versions of their language (`en-US` and `en-GB`, but no `en`) were refused as if they had no texts.
- Unity IL2CPP: an older BepInEx 6 that never managed to start in a game is replaced by **Analyze and translate**, and the translations stay.
- Unity 6 IL2CPP games: **Check** no longer says at every run that the translation settings are incorrect.
- Godot 4 games with translation tables: a translated game no longer ends with an error when it is closed.
- Games with one language file per language: the sentences added by an update are translated too, instead of staying in the original language.

## 0.4.0

**New games**
- Godot 4 games without translation tables: PatchSmith reads the texts from the game's scenes and scripts, also those put together while playing ("Level 3", "Cost: 20 gold"), and adds the translation next to the program without touching the game's files. A text it had not foreseen is noted while you play: **Check** or **Analyze and translate** translates it for the next time.
- GameMaker games with their texts in `data.win`, if compiled for the virtual machine (VM): PatchSmith follows each text through the game's code and translates only those that appear on the screen; the others stay as they are. The original file is saved, and "Restore originals" puts it back.

**Fonts**
- Ren'Py: languages whose letters the game's fonts lack (Japanese, Chinese, Korean, Russian, Thai...) are no longer refused. The missing letters are drawn with another font already on the PC; no font is copied or downloaded.
- RPG Maker MV and MZ: when a letter has no replacement (Polish "ł", German "ß"), all the texts keep their real letters, which the game draws with a Windows font.

**Fixed**
- Ren'Py 8.5 or newer: a game that uses the engine's own font was accepted for Japanese and similar languages, and would have shown squares.
- "On" and "Off" of an option have a fixed translation in 21 languages, when the game has both: alone, a translator took "on" for "on the table".
- **Check** now works for Godot games: it notices a translation removed by an update, or a game that changed after the translation.

## 0.3.0

**New games**
- RPG Maker MV and MZ, no longer experimental: PatchSmith translates dialogues, choices, menus, items, skills and enemies, joins the lines of a message into whole sentences and wraps them again to fit the game's windows. Scripts, plugin commands and the names that plugins look up stay as they are. A game translated with the old experimental procedure goes back to the original first, and its translations are kept. In a saved game the characters keep the names they had when saving.
- Ren'Py (visual novels), version 6.18 or newer: PatchSmith reads dialogues, menus and screens from the game's scripts and adds the translation as new files; the game's own files never change. In the game, keep the original language selected. Encrypted scripts and archives in the developer's own format are not opened.
- Godot 4: the data packs of every version from 4.0 to 4.8 are read. Before, only those that Godot 4.3 and 4.4 put inside the executable were read correctly. If a game has several translation tables, all of them are translated. When a Godot game can't be translated, PatchSmith says why.

**New in the window**
- **Steam games…**, next to **Browse…**: the list of the games installed by Steam, with a search field.
- While translating, the bar shows how much is done and about how much time is left, worked out from the speed of your PC.
- Brazilian Portuguese and Latin American Spanish can be chosen as the language to translate into. Translations already made in Portuguese or Spanish stay where they are; if you switch a game to the other variety, your own corrections come along.

**Safer and clearer**
- Games with an anti-cheat system are refused whatever their engine: before, web games and the experimental translation did not check. If an update adds an anti-cheat to a game you had already translated, PatchSmith proposes to restore the originals.
- TyranoScript games and web games packed in one archive (`app.asar`, `package.nw`) are no longer called "translated" when only a menu was: PatchSmith says that it cannot read their texts and changes nothing.
- The translation memory (`memory/*.json`) contains the game's original texts: the README now says that it must not be published without permission.

**Fixed**
- Recent versions of Steam keep their data on the games in a new way, which PatchSmith could not read: it did not notice from Steam that a game already had your language.
- Unity Mono: texts placed in the game world with the old TextMesh component are translated too.
- Godot: "Restore originals" also cleans up after an installation that was interrupted, and an `override.cfg` that comes with an update of the game is no longer lost.
- DeepL is asked for an informal tone, where it has one, and is told that the text comes from a video game.
- Local translator: the messages no longer assume an NVIDIA card, and the report says which graphics cards were found.
- Games in Indonesian, Vietnamese, Danish, Norwegian, Finnish, Czech, Hungarian and Romanian are recognized: before, "Detect automatically" took them for English or another language.
- Local translator: when a line of dialogue between quotes is split into two sentences, the quotes stay where they were.
- The messages in Italian are written with accents again ("è", "già", "più") instead of apostrophes.
- Codes such as `%1` and `\c[\v[1]]` are protected during the translation.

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
