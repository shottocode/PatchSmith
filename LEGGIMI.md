# PatchSmith (v0.19.0)

*Pagina web: [shottocode.github.io/PatchSmith/it](https://shottocode.github.io/PatchSmith/it/). English: [README.md](README.md). Tutti i dettagli tecnici (motore per motore, controlli, riga di comando, prove): [docs/TECNICO.md](docs/TECNICO.md) (in inglese: [docs/TECHNICAL.md](docs/TECHNICAL.md)).*

*Il fabbro delle patch per i videogiochi: oggi traduzioni native, domani risoluzioni e configurazioni.*

**[Scarica PatchSmith 0.19.0 per Windows](https://github.com/shottocode/PatchSmith/releases/download/v0.19.0/PatchSmith-0.19.0-windows.zip)** · [Novità](CHANGELOG.md) (in inglese)

PatchSmith traduce automaticamente i testi di un videogioco **dentro il gioco stesso**, come una localizzazione ufficiale: niente overlay, sia i dati del gioco sia i menu. È gratuito, funziona anche senza internet con un traduttore che gira sul tuo PC e fa sempre una copia di sicurezza dei file originali: con un clic torna tutto com'era.

![Dokimon Quest prima e dopo PatchSmith: la schermata iniziale, le impostazioni e la scelta del personaggio passano dall'inglese all'italiano](docs/img/dokimon.gif)

*[Dokimon Quest](https://store.steampowered.com/app/2019300/), di Yanako RPGs, non ha una versione italiana. L'ha tradotto PatchSmith su un PC con il traduttore locale, poi cinque frasi sono state corrette a mano. **[Guarda il trailer](https://youtu.be/jhWttFpXKeY)** (50 secondi).*

Cosa fa:
- riconosce il motore del gioco;
- trova da solo dove sono i testi;
- li traduce (di default con il traduttore locale sul tuo PC: niente account, nessun limite);
- li scrive nel gioco, con la copia di sicurezza di ogni file che cambia.

Solo per Windows. L'interfaccia è in italiano, inglese, spagnolo, portoghese brasiliano, francese, tedesco e russo (si cambia con la bandierina).

## Scarica e avvia

1. Scarica [`PatchSmith-0.19.0-windows.zip`](https://github.com/shottocode/PatchSmith/releases/download/v0.19.0/PatchSmith-0.19.0-windows.zip) ed estrailo dove vuoi (Python è incluso: niente da installare). Il pulsante verde **Code > Download ZIP** di questa pagina non è il programma: contiene solo il codice sorgente, senza `PatchSmith.exe`.
2. Fai doppio clic su **`PatchSmith.exe`**. La prima volta Windows può mostrare **"PC protetto da Windows"**: PatchSmith è gratuito e il suo eseguibile non è firmato con un certificato a pagamento, quindi Windows non lo conosce ancora. Clicca **Ulteriori informazioni**, poi **Esegui comunque**. Il codice è tutto qui su GitHub, e la pagina della release mostra l'impronta SHA-256 dello zip per verificare che sia quello originale.
3. **Sfoglia…**: scegli la cartella del gioco (quella con il suo eseguibile), oppure scegli il gioco dall'elenco di quelli installati da Steam, Epic Games, GOG e altri negozi con **Giochi installati…**. Puoi anche trascinare sulla finestra la cartella del gioco, o il suo collegamento. Per tradurre più giochi in fila, selezionali in quell'elenco con Ctrl, oppure trascina insieme le loro cartelle.
4. Lascia **Da** su "Rileva automaticamente" e **A** sulla tua lingua, poi premi **Analizza e traduci**. Per vedere prima come se la cava il traduttore, **Prova 20 frasi** mostra alcune frasi del gioco tradotte e quanto ci vuole per il gioco intero, senza scriverci nulla.
5. Avvia il gioco (anche con il pulsante **Avvia il gioco** della finestra finale).

**Ripristina originali** rimette i file originali, identici byte per byte; le traduzioni restano salvate, quindi **Analizza e traduci** le rimette in un attimo. **Correggi traduzioni…** elenca tutte le righe tradotte, con quelle da guardare (rimaste in originale, troppo lunghe, sospette), e scrive le tue correzioni nel gioco; puoi anche correggerle in Excel (**Excel…**) e riportarle qui. **Glossario…** è dove scrivi come vuoi tradurre i termini di un gioco ("Slime" = "Melma"), o che devono restare come sono; la scheda **Da controllare** elenca i termini tradotti in modi diversi, così scegli la parola giusta e si ritraducono solo quelle frasi; lì puoi anche dire se il personaggio principale è una donna o un uomo e, nei giochi Ren'Py, RPG Maker e TyranoScript, lo stesso per gli altri personaggi. **Qualcosa non va?** chiede cosa vedi nel gioco (ancora nella lingua originale, quadratini al posto delle lettere, si chiude…) e propone il rimedio. **Crea rapporto** prepara uno zip da inviare a chi ti aiuta (senza le tue chiavi né l'email).

**Traduzione condivisa…** mette la traduzione di un gioco in un piccolo file per chi ha lo stesso gioco, oppure usa un file che ti ha dato qualcuno. Nel file non ci sono i file del gioco né i suoi testi originali: PatchSmith li riconosce da un'impronta, controlla ogni traduzione prima di usarla e traduce ciò che nel file non c'è.

**Per aggiornare**, premi **Aggiorna** quando PatchSmith ti dice che è uscita una versione nuova: scarica lo zip da questa pagina, controlla che sia quello pubblicato, si chiude e si riapre aggiornato. Traduzioni e impostazioni restano, e se qualcosa va storto resta la versione che hai. (Dalla 0.2.0 e dalla 0.1.0 estrai il nuovo zip sopra la vecchia cartella: il risultato è lo stesso.) Se estrai una versione nuova in un'altra cartella, al primo avvio prende le traduzioni e le impostazioni di quella che usavi prima (se non trova una versione precedente alla 0.7.2, estrai lo zip sopra la vecchia cartella). Per sapere delle versioni nuove, una volta al giorno PatchSmith chiede a GitHub il numero dell'ultima release, senza inviare nulla su di te o sui tuoi giochi; niente si scarica finché non premi il pulsante. **Non controllare più** lo spegne.

**Per togliere PatchSmith**, premi **Ripristina originali** per ogni gioco che hai tradotto, poi cancella la cartella di PatchSmith: dentro ci sono anche il modello che ha scaricato (diversi GB) e le tue traduzioni. In Windows non c'è niente da disinstallare; resta solo un piccolo file che dice dov'era quella cartella, in `%LOCALAPPDATA%\PatchSmith`, e, se hai usato il traduttore locale, una piccola chiave che Ollama si crea in `%USERPROFILE%\.ollama`.

Dal sorgente serve **Python 3.10+** con Tkinter (nessun'altra libreria): avvia `PatchSmith.pyw`, oppure `python -I smith.py gui`; `python -I smith.py -h` elenca i comandi della riga di comando (per esempio `python -I smith.py auto "D:\giochi\MioGioco"`).

![PatchSmith dopo aver tradotto Lantern Keeper, un piccolo gioco dimostrativo](docs/img/window-it.png)

## Giochi supportati

| Motore | Stato |
|---|---|
| Unity (Mono, 32/64 bit) | **Supportato**: installa e configura BepInEx + XUnity.AutoTranslator, che traducono i testi dentro il gioco mentre giochi. Provato su Rubinite (Unity 6) |
| Unity con Unity Localization (anche IL2CPP) | **Supportato**: traduce le tabelle dei testi dentro i loro bundle, anche con il catalogo che controlla le impronte o binario. Provato su SWORN e Big Dig |
| Unreal Engine 4 (pak non cifrati) | **Supportato**: i `.locres` tradotti in un nuovo pak di patch; i pak del gioco non si toccano. Provato su Dungeon Defenders: Awakened |
| GameMaker con file di localizzazione esterni | **Supportato**: file a righe, dizionari JSON per lingua, tabelle CSV. Provato su Dokimon, Forager, Another Door, Megaloot |
| GameMaker con i testi nel codice (`data.win`) | **Supportato** se il gioco è compilato per la macchina virtuale (VM): si traducono solo i testi che appaiono di sicuro sullo schermo, con una copia del file originale. Se è compilato con YYC, i testi sono dentro il suo programma: PatchSmith lo modifica solo se accetti, e solo se è a 64 bit. Gli altri restano nella lingua originale, perché il gioco potrebbe usarli per funzionare |
| XNA / FNA / MonoGame con risorse .NET localizzate | **Supportato**: aggiunge i file di lingua .NET tradotti. Provato su Rogue Legacy |
| Godot 3 e 4 | **Supportato** (4.0-4.8 e, **nuovo**, 3.0-3.6), pacchetto dei dati in un `.pck` o dentro l'eseguibile, senza toccare i file del gioco (`override.cfg` e un piccolo script). Con le tabelle delle traduzioni (**nuovo**: anche file `.po` e `.mo`) o senza: i testi si leggono dalle scene e dagli script del gioco, e dai suoi dialoghi (**nuovo**: Dialogic 2, Dialogue Manager, tabelle, ink). Provato su You Know The Drill, Digseum (entrambi Godot 4) |
| Electron / NW.js / HTML5 | **Supportato**: dati JSON e menu, storie scritte in ink, Construct 2 e 3; **novità**: anche le frasi composte mentre si gioca, con numeri e nomi dentro. Provato su Sudoku Mansion |
| Giochi web chiusi in un unico archivio (`app.asar`, `package.nw`, o dentro il programma di NW.js) | **Supportati (nuovo)**: come gli altri giochi web e RPG Maker MV/MZ, senza spacchettarli. Se il gioco controlla il suo archivio o il programma è firmato, PatchSmith lo dice e non cambia niente |
| Storie fatte con Twine | Non supportate: i collegamenti fra i passaggi sono scritti dentro i testi, e traducendoli si romperebbero. PatchSmith lo dice e non cambia niente |
| Giochi web con i file cifrati (es. GemShell) | **Tradotti mentre giochi**, se il gioco ha un `preload.js` leggibile. Il file cifrato non si apre mai. Provato su Now That's a Big Dragon |
| RPG Maker MV e MZ | **Supportato**: dialoghi, scelte, menu, oggetti e abilità, nei file dei dati del gioco; **nuovo**: anche i testi mostrati dai plugin, compresi quelli scritti nel loro codice |
| RPG Maker XP, VX e VX Ace | **Supportato (nuovo)**: dialoghi, scelte, menu, oggetti e abilità, nei file dei dati del gioco. Gli script, tranne le parole dei menu del motore, restano come sono. I giochi chiusi in un archivio cifrato (`.rgssad`, `.rgss2a`, `.rgss3a`) non vengono aperti |
| TyranoScript / TyranoBuilder / TyranoStudio | **Supportati (nuovo)**: frasi, nomi, scelte e pulsanti dei file di scenario (`.ks`). I testi scritti negli script del gioco si traducono quando il gioco li mostra interi |
| Ren'Py 6.18 o più recente | **Supportato**: dialoghi, menu e schermate, letti dagli script del gioco (anche dentro gli archivi `.rpa`); **nuovo**: anche i testi che lo sviluppatore non ha segnato per la traduzione, e quelli che il gioco compone mentre giochi (dalla seconda volta). La traduzione si aggiunge come file nuovi, senza toccare quelli del gioco. Se ai font del gioco mancano le lettere della lingua (giapponese, russo, thai...), si disegnano con il font del motore o con uno di Windows; nessun font viene copiato. Provato su The Question |
| Giochi con cataloghi gettext (`.mo`, `.po`) | **Supportato (nuovo)**: PatchSmith aggiunge un catalogo per la lingua nuova e lo mette anche al posto di quello originale, con una copia di sicurezza |
| Unity IL2CPP con tabelle dei testi sue (file JSON dentro i dati del gioco, almeno due lingue) | **Supportato**: le traduce dentro i dati del gioco, senza mod, anche nei giochi a 32 bit. Provato su ForgeTax |
| Unity IL2CPP (64 bit) senza tabelle dei testi | **Supportato**: installa BepInEx 6 + XUnity.AutoTranslator per IL2CPP. Il primo avvio del gioco richiede qualche minuto in più (BepInEx si prepara una volta, con internet). **Nuovo**: anche con Unity 6.5.1 e successivi |
| Unreal Engine 4.26+ e 5 (pak non cifrati, anche con IoStore e compressi con Oodle) | **Supportato**, come Unreal 4 |
| Unreal Engine senza file `.locres` | **Supportato (nuovo)**: PatchSmith legge i testi dai dati del gioco e aggiunge la traduzione in un nuovo pak di patch. Quelli che Unreal stesso non può tradurre restano nella lingua originale |
| Giochi con file di lingua che hanno `chiave=testo` su ogni riga (`.lang`; anche `.txt`, `.ini` e `.loc`, quando ce n'è uno per ogni lingua) | **Supportati (nuovo)**: PatchSmith traduce il file della lingua originale, con una copia di sicurezza. Se la tua lingua c'è già, te lo dice |
| Unity IL2CPP a 32 bit senza tabelle dei testi, pak Unreal cifrati, Unreal Engine 3 e precedenti, GameMaker a 32 bit compilato con YYC senza file di testo, RPG Maker 2000 e 2003, KiriKiri, Wolf | Riconosciuti, non ancora supportati |
| Giochi per console fatti girare sul PC da un emulatore o da un port (Xbox, PlayStation, Nintendo...) | Riconosciuti, non supportati: i loro testi sono nei formati propri di ogni gioco, non in quelli di un motore per PC |

La traduzione automatica non ha contesto: la qualità è quella di una traduzione automatica.

## Traduttori

| Traduttore | Cosa serve | Limite |
|---|---|---|
| **Traduttore locale** (predefinito, consigliato) | Un'installazione una tantum, dopo il tuo sì: Ollama e un modello Hy-MT3 di Tencent, fatto apposta per tradurre (Veloce: 2,9 GB in tutto; Qualità: 6,7 GB). PatchSmith prima legge il gioco, poi dice quanto ci mette ogni modello. Meglio con una scheda video: provato con NVIDIA; dovrebbero funzionare anche le schede AMD e Intel, ma non sono ancora state provate. Gira sul tuo PC e funziona anche senza internet | **Nessuno** |
| **DeepL** | La tua chiave gratuita "DeepL API Free" (deepl.com/pro-api); **Verifica** la prova subito | 500.000 caratteri al mese |
| **Servizio IA** | La tua chiave di OpenAI, Anthropic Claude, Google Gemini, DeepSeek, Mistral, OpenRouter o di un altro servizio compatibile con OpenAI; nessuna chiave per LM Studio sul tuo PC. Scegli il modello con **Elenca modelli**; **Verifica** lo prova | **Non è gratis:** il servizio si paga sul tuo account. PatchSmith ti dice quanto sta per mandare e parte solo dopo il tuo sì |
| **MyMemory** | Niente; la tua email (facoltativa) alza il limite | 5.000 caratteri al giorno, 50.000 con l'email |
| **Google gratuito (non ufficiale)** | Niente | Non dichiarato: Google blocca spesso queste richieste. PatchSmith allora si mette in pausa, tiene quello che ha tradotto e riparte da lì con un altro traduttore |

## Sicurezza

- Ogni file che PatchSmith cambia viene prima copiato (dell'archivio di un gioco web, solo la parte che cambia); **Ripristina originali** rimette file identici e toglie tutto quello che ha aggiunto (i file che hai modificato a mano restano). Dove può, PatchSmith *aggiunge* soltanto file e lascia intatti quelli del gioco.
- Prima di partire controlla che il gioco sia chiuso, che nella cartella si possa scrivere, che ci sia spazio sul disco e che il traduttore sia pronto.
- Quando né i file del gioco né Steam sul tuo PC dicono che un gioco ha la tua lingua, PatchSmith lo chiede alla pagina pubblica del negozio di Steam, così non traduce un gioco che ce l'ha già. Invia solo il nome del gioco o il suo numero di Steam, niente su di te, e il log mostra cosa invia. Per spegnerlo, chiudi PatchSmith e scrivi `"ask_steam": false` in `settings.json`.
- Dopo che hai giocato guarda cosa è successo (crash, file rimessi da un aggiornamento del gioco, lettere che i font del gioco non sanno disegnare) e corregge da solo quello che si può correggere in sicurezza.
- Le lettere che i font del gioco non hanno diventano le più simili, e le etichette che non ci starebbero si chiedono più corte al traduttore locale. Nei giochi Unity con TextMesh Pro, una traduzione troppo lunga per il suo spazio viene anche scritta più piccola.

## Inoltre

- **Arabo, ebraico e hindi nei giochi Unity**: Unity da solo non li sa scrivere, quindi PatchSmith prepara i testi dentro il gioco: da destra a sinistra, con le lettere arabe unite, e le vocali dell'hindi al loro posto.
- **Traduzione mentre giochi** (giochi Unity e giochi web dal vivo, a scelta): le frasi nuove si traducono quando compaiono; un pulsante la ferma.
- Tema chiaro o scuro (come Windows finché non scegli tu), suoni e musica di sottofondo in stile 8 bit, a scelta (spenti di default).

## Pacchetto da pubblicare

Lo zip di ogni release lo costruisce GitHub Actions ([.github/workflows/release.yml](.github/workflows/release.yml)) dal codice del repository, quando si pubblica il tag di una versione. Chiunque può verificare che uno zip scaricato venga da lì: `gh attestation verify PatchSmith-<versione>-windows.zip -R shottocode/PatchSmith`.

`python -I smith.py package` prepara `PatchSmith-rilascio/PatchSmith` e `PatchSmith-<versione>-windows.zip` accanto alla cartella del programma: il programma, `PatchSmith.exe` e un Python portatile (con Tkinter) isolato dal resto del PC. `--python <cartella>` usa un altro Python (consigliato il più recente da python.org). Le prove: `python -I test/run_all.py` (usano giochi e traduttori finti, mai i tuoi dati veri). Dettagli in [docs/TECNICO.md](docs/TECNICO.md).

## Contatti

- **Problemi o proposte:** apri una segnalazione nelle [Issues](https://github.com/shottocode/PatchSmith/issues), anche in italiano. Allega lo zip di **Crea rapporto**: non contiene le tue chiavi (DeepL, servizi IA) né l'email.
- **Domande e idee:** [Discussions](https://github.com/shottocode/PatchSmith/discussions).
- **Problemi di sicurezza:** in privato, con [Report a vulnerability](https://github.com/shottocode/PatchSmith/security/advisories/new).
- **Contribuire:** vedi [CONTRIBUTING.md](CONTRIBUTING.md) (in inglese).

## Note legali

- Non pubblicare i file del gioco né la memoria delle traduzioni di PatchSmith (`memory/*.json`): accanto a ogni traduzione contiene il testo originale del gioco, quindi per condividerla serve il permesso di chi ne ha i diritti. I file fatti con **Traduzione condivisa…** non contengono quei testi.
- Non usarlo su giochi online o con anti-cheat.
- L'endpoint gratuito di Google non è un servizio ufficiale.

## Licenza e crediti

PatchSmith è distribuito con la [licenza MIT](LICENSE). I componenti di altri mantengono le loro licenze:
- regole di rilevamento dei motori: [SteamDB FileDetectionRuleSets](https://github.com/SteamDatabase/FileDetectionRuleSets) (MIT, licenza in `data/`);
- lettore dei dati Unreal compressi con Oodle: riscritto in Python da [lztans](https://github.com/patodois/lztans) (MIT, licenza in `patchsmith/oodle_reader.py`);
- giochi Unity: [BepInEx](https://github.com/BepInEx/BepInEx) (LGPL-2.1) e [XUnity.AutoTranslator](https://github.com/bbepis/XUnity.AutoTranslator) (MIT), scaricati quando servono;
- traduttore locale: [Ollama](https://github.com/ollama/ollama) (MIT) e [Hy-MT3](https://huggingface.co/tencent/Hy-MT3-7B-GGUF) di Tencent (Apache 2.0), scaricati quando servono;
- il pacchetto pubblicato contiene un [Python](https://www.python.org) portatile (licenza PSF, in `runtime/LICENSE.txt`).
