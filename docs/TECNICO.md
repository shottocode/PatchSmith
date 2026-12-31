# PatchSmith: dettagli tecnici

*Come funziona PatchSmith motore per motore, tutti i controlli, la riga di comando, le prove e come aggiungere un adapter. Per usarlo basta il [LEGGIMI](../LEGGIMI.md) (in inglese: [README](../README.md)). Questo documento in inglese: [TECHNICAL.md](TECHNICAL.md).*

## Lingua dell'interfaccia

I testi del programma sono scritti in inglese nel codice; ogni altra lingua è un file `patchsmith/ui_language/<codice>.json`, per esempio l'italiano:

```json
{"name": "Italiano", "flag": {"vertical": ["#009246", "#ffffff", "#ce2b37"]}, "texts": {"Create report": "Crea rapporto", "Engine: %s": "Motore: %s"}}
```

- La traduzione avviene quando la finestra mostra un testo: pulsanti, etichette, titoli, menu, finestre di dialogo e righe del registro. Una voce con `%s`, `%d`... vale per tutte le righe di quella forma (`"Translated %d of %d"` traduce "Translated 400 of 1654"), e i pezzi di testo dentro si traducono a loro volta. Quello che non è nel file resta in inglese; il registro salvato su disco è in inglese.
- **Aggiungere una lingua** (es. polacco): `python -I smith.py interface --create pl --name Polski --flag "{\"horizontal\": [\"#ffffff\", \"#dc143c\"]}"`. PatchSmith estrae dal codice tutti i testi per chi lo usa e li traduce con il traduttore locale (i segnaposto `%s`, `%d` sono protetti; le voci già nel file restano, quindi le correzioni a mano non si perdono). Poi conviene rivedere a mano i testi della finestra: la traduzione automatica sbaglia soprattutto le parole isolate dei pulsanti. `test_ui_language.py` controlla ogni file: nessun testo mancante, i segnaposto nello stesso ordine e i pulsanti chiamati nelle frasi come sui pulsanti.
- La bandiera è a strisce (`{"vertical": [colori]}` o `{"horizontal": [colori]}`), oppure un'immagine PNG 24x16 accanto al file (`{"file": "pt.png"}`).
- Al primo avvio la lingua è quella di Windows se PatchSmith ce l'ha (oggi italiano, spagnolo, portoghese, francese, tedesco e russo), altrimenti l'inglese. La lingua scelta con la bandierina viene salvata e usata da lì in poi.

## Il modo più semplice: l'interfaccia grafica

Fai doppio clic su **`PatchSmith.exe`** (oppure su `PatchSmith.pyw`, o lancia `python -I smith.py gui`). `PatchSmith.exe` è un piccolo avvio con l'icona del programma: apre PatchSmith con il Python installato (il più recente dal 3.10 in su) e, se Python manca, spiega cosa installare. Lo compila PatchSmith stesso con il compilatore C# che c'è in ogni Windows (sorgente: `patchsmith/launcher.cs`), senza scaricare nulla: se manca, compare alla prima apertura di `PatchSmith.pyw`. Si può fissare a Start o copiare sul Desktop come collegamento.

L'icona della finestra (un martello sopra una cartella, quella del gioco) è disegnata da `patchsmith/icon.py`, senza file scaricati: `python -I patchsmith/icon.py` rifà le immagini in `patchsmith/icon/` (PNG di ogni lato e `PatchSmith.ico`) e `PatchSmith.exe`.

1. **Sfoglia…**: scegli la cartella del gioco (quella che contiene l'eseguibile). Oppure **Giochi installati…**: una piccola finestra con i giochi installati dai negozi, in ordine alfabetico, ognuno con il suo negozio, e una casella di ricerca (trova anche il negozio e lo stato: "gog", "tradotto"); doppio clic, Invio o **Scegli** mette la cartella del gioco nella casella. La terza colonna dice quali giochi sono tradotti (**Tradotto**), quali hanno ricevuto file nuovi dopo la traduzione (**Gioco aggiornato**) e quali l'hanno persa perché il gioco ha rimesso i suoi file o è stato reinstallato (**Traduzione persa**): negli ultimi due casi premi **Analizza e traduci**. Si legge dai risultati del controllo dopo aver giocato, senza scrivere niente; ci sono anche i giochi tradotti che nessun negozio elenca ("Altra cartella"), e non quelli disinstallati (il loro programma non c'è più, restano solo i file di PatchSmith). Oppure trascina la cartella del gioco sulla finestra (`patchsmith/drop.py`); un collegamento sul Desktop, anche quello di Steam, o l'eseguibile del gioco valgono per la sua cartella. La casella si riempie solo in questi modi: non si può scrivere a mano, quindi niente percorsi sbagliati.
   - L'elenco (`patchsmith/gui_games.py`, `patchsmith/stores.py`) viene da ciò che i negozi scrivono sul PC, in sola lettura e senza rete:

     | Negozio | Dove si legge |
     |---|---|
     | Steam | `appmanifest_<appid>.acf` in tutte le sue librerie (`steam.installed_games`) |
     | Epic Games | `ProgramData\Epic\EpicGamesLauncher\Data\Manifests\*.item` |
     | GOG | registro `GOG.com\Games`, e i file `goggame-<id>.info` nella libreria di GOG Galaxy e in `GOG Games` |
     | Ubisoft Connect | registro `Ubisoft\Launcher\Installs`; i nomi dall'elenco dei programmi installati |
     | EA app | registro `EA Games`, e i programmi che l'installer di EA ha messo nell'elenco dei programmi installati |
     | itch.io | le ricevute della sua app in `%APPDATA%\itch\apps` (solo la cartella predefinita) |
     | Xbox | `<disco>\XboxGames`, o la cartella scritta in `<disco>\.GamingRoot`; solo i giochi con un `MicrosoftGame.config` in una cartella modificabile |

   - Restano fuori: contenuti aggiuntivi (DLC), motori e strumenti, giochi non installati del tutto, cartelle che non ci sono più e ciò che sta in `WindowsApps`. La stessa cartella appare una volta sola (i dati di Steam vengono prima). Un negozio con dati mancanti o rovinati non nasconde gli altri.
   - Se non ci sono giochi, la finestra lo dice: **Sfoglia…** va bene per qualunque gioco.
2. Le lingue di solito non vanno toccate:
   - **Da** è "Rileva automaticamente": il programma riconosce la lingua del gioco dai suoi testi, senza rete. Guarda l'alfabeto (giapponese, cinese, coreano, cirillico…) e, per le lingue con alfabeto latino, le parole più frequenti. In un gioco Unity con più lingue parte dall'inglese, se c'è.
   - **A** parte dalla lingua di Windows (per te: Italiano; portoghese brasiliano per un Windows del Brasile, spagnolo latinoamericano per uno del Messico, dell'Argentina e degli altri: vedi "Traduttori", lingue regionali).

   I menu mostrano i nomi, per esempio "Inglese (en)", e si sceglie solo dall'elenco. Una lingua salvata che non c'è più nell'elenco torna a quella predefinita.
3. **Traduttore:** scegli quale usare (vedi "Traduttori" più sotto). Il predefinito è il **traduttore locale**, anche su un PC dove non è ancora installato: accanto c'è "da installare" con il pulsante **Installa…**, che per ogni modello dice quanto scarica, quanto spazio libero serve e quanto ci mette, e parte solo dopo che ne hai scelto uno. Non serve installarlo prima: **Analizza e traduci** legge il gioco e lo propone solo se c'è qualcosa da tradurre. Accanto scegli il modello: "Veloce (1.8B)" o "Qualità (7B)"; chi ha già scaricato i modelli delle versioni prima della 0.8.0 trova anche "Veloce di prima (4B)" e "Qualità di prima (12B, più lento)". Senza una scheda video adatta (grafica integrata nel processore, schede vecchie o con meno di 2 GB di memoria) il traduttore locale funziona lo stesso ma usa il processore, anche 10-20 volte più lento: la finestra di installazione lo dice prima di scaricare (e avvisa anche con meno di 8 GB di RAM), proponendo DeepL come alternativa. Se non ne hai ancora scaricato nessuno, PatchSmith propone quello adatto alla tua scheda video: Qualità con almeno 8 GB di memoria video, altrimenti Veloce (la memoria si legge con `nvidia-smi` del driver NVIDIA, dal registro di Windows o da WMI; non si scarica nulla). Dopo l'installazione traduce una frase di prova ("Start game") e la riga in basso dice se funziona, se usa la scheda video e quanto ci mette (se la prova non riesce, una finestra lo spiega); se usa solo il processore, accanto al traduttore compare "lento: senza scheda video" (installato e veloce: nessuna scritta). Google gratuito è indicato come "non ufficiale" e, quando lo scegli, una finestra spiega i blocchi. Per DeepL incolla la tua chiave; per MyMemory puoi indicare la tua email; per il servizio IA scegli quale, incolla la sua chiave e scegli il modello (**Elenca modelli** chiede al servizio quali ha, **Verifica** prova chiave e modello). Accanto compare se il servizio è in pausa dopo un blocco.
4. Premi **Analizza e traduci**. Prima di cominciare PatchSmith fa dei controlli veloci (vedi "Prima di partire") e il pulsante **Ferma** interrompe al primo punto sicuro: le traduzioni fatte restano salvate.
5. Avvia il gioco.

Gli altri pulsanti:

| Pulsante | A cosa serve |
|---|---|
| **Prova 20 frasi** | Traduce alcune frasi del gioco con il traduttore scelto e le mostra sotto gli originali, prima di decidere se tradurre tutto. Nel gioco non viene scritto nulla (vedi "Prova 20 frasi" più sotto) |
| **Correggi traduzioni…** | Apre la finestra con tutte le traduzioni del gioco, la ricerca e gli elenchi dei testi da guardare (rimasti in originale, troppo lunghi, sospetti…). Correggi una riga e premi "Salva e applica al gioco": PatchSmith la scrive nel gioco da solo (vedi "Correggere le traduzioni") |
| **Glossario…** | I termini che vuoi tradotti a modo tuo in questo gioco (vedi "Il glossario" più sotto) |
| **Traduzione condivisa…** | Mette la traduzione del gioco in un piccolo file per chi ha lo stesso gioco, o usa un file che ti ha dato qualcuno (vedi "Dare una traduzione a qualcun altro" più sotto) |
| **Ripristina originali** | Rimette i file originali, identici byte per byte. Le traduzioni restano salvate: "Analizza e traduci" le rimette subito, senza tradurle di nuovo (traduce solo i testi nuovi, se un aggiornamento del gioco ne ha aggiunti) |
| **Qualcosa non va?** (in basso a destra) | Dici cosa vedi nel gioco, PatchSmith cerca la causa e propone il rimedio (vedi "Qualcosa non va?" più sotto) |
| **Crea rapporto** (in basso a destra) | Crea sul Desktop uno zip da inviare a chi ti aiuta, senza le tue chiavi (DeepL, servizi IA) e senza l'email (vedi sotto) |

**Una versione nuova.** All'apertura, al massimo una volta al giorno, PatchSmith chiede a GitHub il numero dell'ultima release (`patchsmith/github.py`: una richiesta a `api.github.com`, senza nulla sull'utente, sul PC o sui giochi). Se è più nuova, una riga in basso lo dice, con il pulsante **Aggiorna** (vedi sotto) e **Novità**, che apre la release nel browser; **Non controllare più** spegne il controllo (`"updates": false` in `settings.json`; lo stesso pulsante, o rimetterlo a `true`, lo riaccende). Niente si scarica o si installa da solo; senza connessione non dice nulla. Lo spegne anche la variabile d'ambiente `PATCHSMITH_UPDATES=0` (la usano le prove), e la riga di comando non chiede mai.

**Aggiorna** (`patchsmith/updater.py`, `patchsmith/update_swap.py`) parte solo quando lo premi:

1. Scarica lo zip dell'ultima release in `patchsmith-update/`, accanto al programma. Indirizzo, dimensione e SHA-256 sono quelli che GitHub pubblica per quella release: un file diverso si scarta. L'impronta protegge dai download rovinati o sostituiti, non da chi riuscisse a pubblicare release al posto del progetto.
2. Lo estrae lì (uno zip con file inattesi, per esempio tra i tuoi dati, si rifiuta) e prova che la versione nuova parta su questo PC con il suo Python portatile. Fin qui non è cambiato niente: **Ferma** o un errore cancellano soltanto quella cartella.
3. PatchSmith si chiude. Un piccolo programma a parte sposta via i file vecchi e mette al loro posto i nuovi rinominandoli (stesso disco: è un attimo), poi riapre PatchSmith. Se un file è in uso torna tutto com'era e si riapre la versione di prima, che dice il perché. Se il PC si spegne a metà, la sostituzione si completa alla prossima apertura di PatchSmith; se in quel momento un file è ancora in uso, PatchSmith.exe riprova per dieci secondi.
4. PatchSmith dice com'è andata e cancella `patchsmith-update/`.

Si sostituiscono solo i file del programma: profili, traduzioni, impostazioni, registri, componenti scaricati, plugin compilati e i file aggiunti da te in `docs/`, `data/` e tra le lingue dell'interfaccia non si toccano. Non parte con un gioco aperto e il traduttore di PatchSmith acceso, né con un'altra finestra di PatchSmith aperta: usano gli stessi file. Chi avvia PatchSmith dal sorgente, o in una cartella dove non si può scrivere, vede **Apri la pagina per scaricarla**.

**Mentre traduce** la barra si riempie, e accanto c'è quanto è fatto e quanto manca ("45% tradotto, mancano circa 25 minuti"). Il tempo viene dalla velocità vista su questo PC negli ultimi minuti, senza contare il caricamento del modello, e si sposta verso una stima nuova un po' alla volta, quindi non salta a ogni gruppo di testi (`patchsmith/progress.py`). Nelle fasi senza un conteggio (riconoscimento del motore, nuovi tentativi per i testi scartati, scrittura nel gioco) e dopo **Ferma** la barra va avanti e indietro, come prima. Il registro e la riga di comando tengono la loro riga ogni 10%.

**Alla fine di ogni operazione** una finestra dice com'è andata, con i pulsanti per il passo successivo:

| Esito | Cosa dice la finestra | Pulsanti |
|---|---|---|
| Tradotto | Come vedere la traduzione nel gioco (per Unity: ALT+T e chi traduce le frasi nuove mentre giochi; se adesso non c'è nessun traduttore lo spiega), quanti testi sono tradotti | OK, Avvia il gioco (`patchsmith/launch.py`: con Steam se il gioco viene da lì, altrimenti con il suo eseguibile; solo quando è chiaro qual è), Installa il traduttore locale (se le frasi nuove resterebbero in originale) |
| Tradotto in parte | Quanti testi sono rimasti in originale e perché; cosa ha già riprovato PatchSmith da solo (vedi "Testi scartati e traduzioni da rifare") e le correzioni a mano che il gioco non sa mostrare | Avvia il gioco, Mostra i rimasti, Correggi traduzioni (con l'elenco giusto già scelto), Usa/Installa il traduttore locale |
| Traduzione interrotta | Il traduttore si è fermato (per esempio Google in pausa dopo un blocco): le traduzioni fatte restano | Usa/Installa il traduttore locale, Mostra i rimasti |
| Il gioco è aperto | Niente è stato toccato, oppure le traduzioni sono pronte ma non ancora scritte | Riprova, Riapplica |
| Alcuni file non si possono scrivere | Quali file e perché (in uso da un altro programma, protetti, disco pieno): le traduzioni sono salvate, manca solo la scrittura. Un file in sola lettura si scrive lo stesso, e resta in sola lettura | Riapplica |
| Gioco non ancora supportato | Il motivo in parole semplici (per esempio un gioco Unity IL2CPP a 32 bit senza tabelle dei testi, tabelle senza la lingua di partenza, un catalogo binario o un'impronta dei file che non si sa togliere) e che non è stato modificato nulla | Crea rapporto |
| Lingua ufficiale | Il gioco ha già l'italiano: sceglilo nel suo menu | Traduci comunque (dove si può) |
| Anti-cheat, traduttore non pronto, file bloccati, cartella sbagliata, niente da fare, già originale | Il motivo e cosa fare | Installa il traduttore locale, Riprova, Crea rapporto (dove servono) |
| Errore imprevisto | Il tipo di errore; i dettagli tecnici sono nel registro salvato | Crea rapporto |

**Riprova** ripete l'ultima operazione sul gioco con le stesse scelte; dopo l'installazione del traduttore locale, un rapporto o un errore in un comando della finestra non c'è (non c'entrano con il gioco). **Usa il traduttore locale** compare se è già installato e non è quello scelto: lo sceglie e ripete "Analizza e traduci" con le stesse scelte (anche dopo "Traduci comunque"); se non è installato, il pulsante è **Installa il traduttore locale**.

Se il motore non è ancora supportato ma ci sono file con testo, propone una traduzione **sperimentale**.

### Prima di partire: i controlli veloci

Prima di "Analizza e traduci", "Ripristina originali" e "Riapplica" (che propongono le finestre di fine e il controllo dopo aver giocato: riscrive le traduzioni salvate senza rete e senza tradurre testi nuovi) PatchSmith controlla in un attimo quello che altrimenti scopriresti solo dopo minuti (o ore) di lavoro. Per ogni problema trovato una finestra spiega cosa succede, e l'operazione parte solo se scegli di continuare:

| Cosa controlla | Quando | La finestra | Pulsanti |
|---|---|---|---|
| Il gioco è aperto | sempre | Chiudilo e premi "Riprova" | Riprova (di nuovo i controlli), Annulla |
| Le lingue Da/A | Analizza e traduci | Lingua non riconosciuta, o Da e A uguali: scegli dall'elenco. Un codice fuori elenco si può usare | OK, oppure Continua comunque / Annulla |
| Si può scrivere nella cartella del gioco (un file di prova, tolto subito) | sempre | Windows nega l'accesso: con il gioco in "Programmi" spiega come spostarlo (Steam: Sposta la cartella di installazione) o di riaprire PatchSmith come amministratore; altrimenti l'"Accesso controllato alle cartelle" o l'antivirus. Non tocca nulla | OK |
| Spazio libero: almeno 500 MB sul disco del gioco (per un gioco web impacchettato, il posto per una copia del suo archivio) e 100 MB su quello dei dati di PatchSmith | Analizza e traduci, Riapplica | Con il disco pieno l'operazione si fermerebbe a metà | Annulla, Continua comunque |
| Un gioco Unreal che potrebbe ignorare la traduzione (5.6 o successivo con IoStore) | Analizza e traduci, la prima volta | I testi potrebbero restare nella lingua originale; i file del gioco non cambiano | Annulla, Continua comunque |
| Il traduttore online scelto è in pausa dopo un blocco | Analizza e traduci | Fino a quando, e che il traduttore locale non ha blocchi | Usa il traduttore locale (o Installa il traduttore locale), Continua comunque (solo le traduzioni già salvate), Annulla |
| Lo stesso gioco è già tradotto in un'altra cartella (vedi sotto) | Analizza e traduci, cartella senza traduzioni | Di quale gioco si tratta e quanti testi ha salvati | Sì, riusale; No, traduci da capo; Annulla |

"Usa il traduttore locale" lo sceglie e riparte; "Installa" lo installa (con la frase di prova) e poi riparte da solo, se la frase di prova riesce (se no una finestra dice perché). Mentre una di queste finestre è aperta il controllo dopo aver giocato all'apertura aspetta: l'operazione che scegli parte comunque.

**Il traduttore locale ancora da installare** (`patchsmith/gui_install.py`). Non è una domanda prima di partire: prima si legge il gioco. Se non è supportato, o ha già la tua lingua, non si scarica niente. Altrimenti PatchSmith si ferma prima di modificare il gioco (in Unity anche prima di installare BepInEx) e una finestra dice quanti testi ci sono e, per ogni modello, quanto si scarica, quanto spazio libero serve e il tempo per questo gioco: "Installa Qualità (7B)", "Installa Veloce (1.8B)", Annulla. Il primo è quello adatto alla scheda video; il modello Qualità non si propone a una scheda con meno di 6 GB, né un modello che non sta sul disco. Dopo l'installazione la traduzione parte da sola.

**Prova 20 frasi** (`patchsmith/trial.py`, `patchsmith/gui_trial.py`) legge il gioco come "Analizza e traduci" e si ferma al primo testo da tradurre. Lì prende 20 testi, sparsi dall'inizio alla fine del gioco: 16 frasi e 4 testi corti (menu, nomi), senza numeri, codici, testi oltre i 200 caratteri, né lo stesso testo con un altro numero. Per lo stesso gioco sono sempre gli stessi, così puoi confrontare due traduttori o due modelli. Una finestra mostra ogni originale con la traduzione sotto, quanti testi restano da tradurre nel gioco intero e quanto ci vuole, alla velocità appena misurata; da lì parte **Traduci tutto il gioco**.
- Nel gioco non viene scritto nulla: durante una prova le funzioni che lo farebbero si rifiutano. Non si salva nessuna traduzione: i profili e la memoria si leggono e si scrivono in una copia temporanea, buttata alla fine, quindi restano com'erano anche se chiudi PatchSmith a metà. (Resta ciò che PatchSmith ha letto nei dati di un gioco Unreal senza file di lingua, perché leggerli richiede minuti.) Il glossario e le tue correzioni si usano come in una traduzione vera.
- Prima di partire si controllano solo il gioco aperto e le lingue. Se il gioco ha già la tua lingua, la finestra lo dice senza attivarla.
- Con un servizio IA la spesa chiesta prima di partire è quella delle 20 frasi.
- In un gioco web con i testi cifrati non c'è niente da provare: PatchSmith li vede solo mentre giochi. In un gioco Unity le frasi sono quelle trovate nei suoi file.
- Dalla riga di comando: `python -I smith.py auto <cartella> --try`.

**Dopo Ferma.** Se ci sono testi già tradotti, una finestra dice quanti e chiede se metterli subito nel gioco ("Mettili nel gioco", "Non ora"). Gli altri restano nella lingua originale, e "Analizza e traduci" riprende da lì. Durante traduzioni, installazioni e controlli il PC non va in sospensione (`system.stay_awake`; lo schermo può spegnersi).

**Lo stesso gioco in un'altra cartella.** Se copi, sposti o reinstalli un gioco già tradotto, la cartella nuova non ha traduzioni: PatchSmith riconosce lo stesso gioco (stesso prodotto di Unity, stesso gioco di Steam, un eseguibile con lo stesso nome, o in mancanza lo stesso nome di cartella) e propone di **riusare le sue traduzioni**, nella stessa lingua. Se la cartella di prima c'è ancora (una copia), il profilo nuovo parte con una copia della memoria (anche le tue correzioni), del glossario, della traduzione condivisa che hai ricevuto e dei nomi da non tradurre: si traducono solo i testi che mancano. Se non c'è più (gioco spostato), il profilo di prima passa alla cartella nuova. Per riconoscere un gioco spostato il profilo ricorda i suoi dati (`identity`); i profili delle versioni precedenti si riconoscono dalla loro cartella, se c'è ancora, o dal nome.

### Correggere le traduzioni

**Correggi traduzioni…** apre una finestra con tutte le traduzioni del gioco scelto: a sinistra il testo originale, poi la traduzione e il problema trovato; per i giochi che fanno conoscere lo spazio dei loro testi (GameMaker con gli a capo) anche la colonna "Limite": riga più lunga della traduzione / caratteri che ci stanno nel gioco. Per Unity la traduzione è quella che il gioco mostra davvero (la cache di XUnity), comprese le frasi tradotte mentre giocavi.

- **Cerca** trova un testo nell'originale o nella traduzione (senza badare alle maiuscole).
- **Mostra** sceglie l'elenco, con quanti testi ha:

  | Elenco | Cosa contiene |
  |---|---|
  | Rimasti in originale | testi senza traduzione (anche quelli che il traduttore ha scartato) e traduzioni rimaste uguali all'inglese; per Unity le righe della cache come `Open the door=Open the door` |
  | Troppo lunghi | testi che escono dal loro spazio: nei giochi che lo fanno conoscere (GameMaker con i file di lingua) la riga più lunga delle versioni del gioco, misurata come la scrive il gioco; negli altri le etichette corte (fino a 3 parole) diventate lunghe almeno il doppio dell'originale; e le etichette che PatchSmith ha già chiesto più corte senza riuscirci (vedi "Lettere che i font non hanno ed etichette troppo lunghe") |
  | Non scritte nel gioco | traduzioni che il gioco non saprebbe mostrare (caratteri che i suoi font non hanno, forma diversa dall'originale), con il motivo |
  | Con numeri o segnaposto | i testi con numeri o codici come `{0}`: prima quelli in cui non tornano |
  | In un'altra lingua | traduzioni in un'altra lingua, o copiate da una traduzione ufficiale di un'altra lingua |
  | Sospetti | traduzioni salvate che non passano i controlli, frasi tradotte mentre giocavi senza tutti i controlli, una parola diventata una frase, un pulsante con il verbo all'infinito ("Esportare" invece di "Esporta") |
  | Corrette a mano | le tue correzioni |
  | Da una traduzione condivisa | le traduzioni venute da un file che ti ha dato qualcuno, con il pulsante per toglierle (vedi "Dare una traduzione a qualcun altro") |

- Scegli una riga e correggi la traduzione nella casella sotto. Mentre scrivi PatchSmith dice la lunghezza (e quanto spazio c'è nel gioco) e avvisa se manca un segnaposto, se ce n'è uno in più, se i numeri o le righe non sono quelli dell'originale. Sotto c'è anche il problema della riga per intero.
- **Salva e applica al gioco** salva le correzioni (tutte insieme) e chiude la finestra; poi PatchSmith le scrive nel gioco da solo, come "Riapplica" (prima i controlli: se il gioco è aperto, chiudilo e premi "Riprova"). Una traduzione vuota non si salva; con un segnaposto che non torna PatchSmith chiede se salvare lo stesso. Chiudendo la finestra con correzioni non salvate, chiede se salvarle.
- Le correzioni vanno nella memoria del gioco con lo stesso lucchetto del traduttore dal vivo (il file resta sempre valido), in `.automatiche.json` resta la traduzione automatica (così si riconoscono e PatchSmith non le tocca più; per un testo che lì non c'era, quella di prima, o una voce vuota se era rimasto in originale), escono dall'elenco dei rimasti, e i testi brevi passano nella memoria comune di tutti i giochi. Per Unity la riga della cache di XUnity si sostituisce solo a gioco chiuso: finché non è scritta resta in `memory/<gioco>.<lingua>.da_scrivere.json`, e la scrive "Riprova" (a gioco chiuso), la prossima "Riapplica" o "Analizza e traduci" oppure, se non hai premuto niente, il controllo dopo aver giocato alla prossima apertura di PatchSmith. Se nel frattempo quella riga è stata cambiata a mano nel file, resta com'è.
- **Ritraduci selezionati…** ritraduce le righe scelte (Maiusc o Ctrl per sceglierne più di una) con domande nuove ogni volta che lo premi, così la traduzione può venire diversa, anche per le righe corrette a mano. Con il traduttore locale scegli il modello (Veloce o Qualità, tra quelli scaricati). Se la nuova traduzione non passa i controlli resta quella di prima. Poi le scrive nel gioco.
- **Apri il file (avanzato)** apre il file delle traduzioni come prima; se Windows non ha un programma per quel tipo di file, con il Blocco note. Se il file delle traduzioni è rovinato (per esempio modificato a mano con un errore), la finestra non si apre e lo dice, proponendo di aprire il file.
- **Tastiera:** Ctrl+F cerca; Invio (o F2) dall'elenco porta alla traduzione; Ctrl+Invio conferma e passa alla riga dopo; Esc annulla la modifica della riga (dall'elenco chiude la finestra); Ctrl+S salva; Alt+frecce (o Ctrl+PagGiù/PagSu) cambiano pagina; Ctrl+A sceglie tutte le righe della pagina. L'elenco mostra 300 righe per pagina, così resta veloce anche con decine di migliaia di testi.

Nelle finestre di fine operazione, con testi rimasti in originale, traduzioni che il gioco non sa mostrare o etichette troppo lunghe, c'è il pulsante **Correggi traduzioni**, che apre la finestra già sull'elenco giusto; c'è anche in "Mostra i rimasti".

### Il glossario

**Glossario…** apre i termini del gioco nella cartella scelta, per la sua lingua: "Slime" = "Melma", oppure un termine che resta com'è. Lo riempi solo tu. Si salva in `memory/<gioco>.<lingua>.glossary.json`, e segue il gioco se lo copi o lo sposti. Il gioco deve essere già stato tradotto una volta.

- Un testo che è solo il termine riceve subito la tua traduzione, con qualsiasi traduttore, con le maiuscole del testo.
- Un termine che resta com'è, è protetto anche nelle frasi, con qualsiasi traduttore, come i nomi del gioco.
- Dentro le frasi gli altri termini arrivano al traduttore locale e ai servizi IA come istruzione. Se la risposta non ha il termine (plurali, articoli e accenti non contano) la riga viene chiesta ancora una volta; poi la traduzione si tiene, e "Correggi traduzioni" la mostra con il motivo. Google, DeepL e MyMemory non prendono istruzioni: con loro le frasi non cambiano.
- Quando salvi una modifica, PatchSmith dice quante traduzioni automatiche non rispettano il glossario e può rifare subito solo quelle (**Ritraduci adesso**); altrimenti lo fa la prossima **Analizza e traduci**, una volta per ogni versione del termine. Quello che hai corretto a mano non si tocca mai. Per i giochi Unity sono comprese le frasi incontrate mentre giochi.
- Un termine con la maiuscola ("Hope") viene cercato solo con la maiuscola; uno in minuscolo in qualsiasi modo. Solo parole intere, tranne in cinese, giapponese e coreano.
- Le traduzioni che dipendono dal tuo glossario non vanno nella memoria comune dei giochi.

**Il personaggio principale** è una scelta nella stessa finestra: una donna, un uomo, o non indicato (come prima). In inglese "You look tired" è uguale per tutti, in italiano è "Sembri stanca" o "Sembri stanco". C'è per le lingue in cui le parole cambiano: italiano, spagnolo, francese, portoghese, rumeno, russo, ucraino, polacco, ceco, greco, ebraico, arabo e hindi.

- Contano solo le frasi rivolte a qualcuno ("you", un ordine, un saluto). Quelle che dice il protagonista ("I'm tired") restano come sono, perché i file del gioco non dicono chi parla.
- Al traduttore locale ognuna di queste frasi si chiede altre due volte, come detta a una donna e come detta a un uomo; della risposta entrano nella traduzione normale solo le parole che cambiano con il genere (`main_character.py`). Se le due risposte sono diverse anche in altre parole, si prende intera quella per il tuo personaggio, così la frase resta corretta; nel dubbio resta la traduzione normale. I servizi IA ricevono la scelta come istruzione. Google, DeepL e MyMemory non prendono istruzioni.
- Con il modello Veloce, su 36 frasi scritte per la prova ne sono venute giuste 32 per una donna (7 senza la scelta) e 31 per un uomo. Può sbagliare: "Correggi traduzioni" le corregge.
- Dopo un cambio si rifanno solo le traduzioni automatiche di queste frasi, subito o alla prossima **Analizza e traduci**; quello che hai corretto a mano non si tocca mai. Non vanno nella memoria comune dei giochi. La scelta è in `memory/<gioco>.<lingua>.character.json` e segue il gioco se lo copi o lo sposti.

**Da controllare** è la scheda con i termini che le traduzioni di questo gioco chiamano in modi diversi, per esempio "relic" tradotto "reliquia" in 20 testi e "oggetto" in 10. Scegline uno per vedere una frase per ogni parola usata; premi una parola (o scrivine un'altra), correggila se serve, e **Aggiungi o cambia** la mette tra i tuoi termini. Nel glossario non entra nulla senza di te: nelle nostre prove un glossario compilato dal programma ripeteva dappertutto anche le parole sbagliate.

- `terms.py` confronta gli originali con le traduzioni già salvate, senza chiedere nulla a nessun traduttore. I termini sono i nomi e le etichette del gioco che compaiono anche dentro altri testi, le parole con la maiuscola dentro una frase e, in inglese, i sostantivi che tornano spesso. Quale parola di una traduzione sta per un termine si impara da tutti i testi del gioco insieme (allineamento statistico delle parole, modello IBM 1). Plurali e desinenze contano come la stessa parola.
- Un termine è in elenco se compare in almeno quattro testi diversi e nessuna parola ne copre più dell'85%. I primi sono quelli con più testi da cambiare; se ne mostrano al massimo 60. Ci mette circa un secondo per un gioco con 20.000 testi brevi, in sottofondo.
- È un elenco da guardare, non un elenco di errori: "light" può essere giustamente "luce" in un punto e "leggero" in un altro. Se una parola ha due significati, lasciala fuori dal glossario.
- Non c'è quando l'originale o la traduzione è in una lingua scritta senza spazi (giapponese, cinese, thai).

### Dare una traduzione a qualcun altro

**Traduzione condivisa…** ha due scelte.

**Esporta traduzione…** scrive `<gioco>.<lingua>.patchsmith` dalle traduzioni salvate del gioco (comprese le correzioni; per Unity anche le righe della cache di XUnity). Il file è un gzip di righe JSON: una sul file (formato, versione di PatchSmith, nome, motore e appid Steam del gioco, lingue, numero di testi, sale), poi una per ogni testo.
- Al posto dell'originale c'è un'**impronta**: 128 bit dello SHA-256 del testo (accenti in una sola forma, a capo e spazi esterni uniformati) con un sale diverso in ogni file. Riconosce un testo in una copia del gioco e non lo restituisce. Chi conosce già un testo può verificare se è nel file.
- Un testo che resta com'è (un nome) ha solo l'impronta.
- Restano fuori, e la finestra di fine li conta: le traduzioni che chi le riceve non potrebbe usare (vedi i controlli sotto) e quelle con un indirizzo e-mail, un percorso o uno dei nomi dell'utente (account di Windows, PC, account Steam). I nomi che sono nei file del gioco restano, tranne nei motori in cui i testi si raccolgono anche mentre si gioca (Unity, Godot, giochi web tradotti dal vivo), dove possono essere quelli del giocatore: lì restano fuori tutti i testi con quel nome.
- Il file si scrive con un nome provvisorio, si rilegge, e solo allora prende il suo nome.

**Usa una traduzione condivisa…** legge la prima riga, rifiuta un'altra lingua, chiede una conferma in più se il gioco sembra un altro (appid Steam diverso, o nessun nome simile), poi avvia **Analizza e traduci** con il file.
- Le traduzioni ricevute vanno in `memory/<gioco>.<lingua>.received.json`. Prendono il posto delle traduzioni automatiche già salvate; le correzioni fatte a mano restano. Restano anche quelle salvate da versioni molto vecchie, che non annotavano quali erano corrette.
- Poi ogni motore guarda prima lì (`Project.translate_texts`), prima della memoria di tutti i giochi e del traduttore. L'esito dice quanti testi del gioco ha il file e quanti sono stati rifiutati. Il tuo glossario viene prima: una riga del file che non lo rispetta si ritraduce, con i traduttori che accettano istruzioni.
- Senza un traduttore pronto (quello locale non installato, o senza chiave) i testi del file vanno nel gioco e gli altri restano nella lingua originale. Lo stesso se dici di no al costo di un servizio IA.
- I testi non ancora incontrati restano in `received.json`: si trovano dopo un aggiornamento del gioco, e li trova il traduttore avviato dal gioco (Unity, giochi web dal vivo), che guarda lì prima di chiedere a un traduttore.
- Contano come traduzioni automatiche di questo gioco (così "Corrette a mano" resta vero) e non entrano mai nella memoria di tutti i giochi. `memory/<gioco>.<lingua>.from-shared.json` le annota con ciò che c'era prima: **Correggi traduzioni** ha l'elenco "Da una traduzione condivisa" e il pulsante **Togli la traduzione condivisa…**, che rimette le traduzioni di prima (o le toglie, anche dalla cache di XUnity) e riscrive il gioco. "Ritraduci tutto" non le tocca; "Ricomincia da zero" le mette da parte con il resto.

Il file viene da sconosciuti, quindi niente di ciò che contiene viene eseguito o usato come percorso (`patchsmith/shared_translation.py`):
- limiti sul file (32 MB), sul contenuto estratto (128 MB, controllato mentre si estrae), sui testi (500.000) e su ogni riga e traduzione; tipi, lingue e conteggi controllati; un file tagliato, rovinato o di un formato più nuovo si rifiuta per intero;
- una traduzione si usa solo se supera i controlli delle traduzioni salvate (lunghezza, numeri, a capo, lingua) **e** ha esattamente i codici dell'originale: un tag, un segnaposto, un comando, un link o un indirizzo che l'originale non ha si rifiuta. In Ren'Py vale per ogni parentesi quadra;
- PatchSmith non distingue una traduzione brutta od offensiva da una buona: la finestra lo dice prima di partire.

Limiti: un testo cambiato anche di una lettera in un'altra versione del gioco non si riconosce; due testi che differiscono solo per gli spazi esterni hanno una traduzione sola; per i giochi web tradotti dal vivo l'esito non dice quanti testi copre il file (si conoscono solo giocando).

### Lettere che i font non hanno ed etichette troppo lunghe

Due cose che prima si vedevano solo giocando, adesso PatchSmith le controlla da solo, per tutti i motori.

**Lettere che i font del gioco non sanno disegnare.** Al loro posto il gioco mostrerebbe un quadratino (o niente, o in XNA si chiuderebbe). PatchSmith non blocca la traduzione: sostituisce solo quelle lettere con la più simile che il font ha (`è` diventa `e'`, `ò` diventa `ó` se il font ce l'ha, altrimenti `o'`; virgolette e trattini tipografici diventano quelli semplici). Una traduzione che non si può sistemare così (per esempio con un'emoji) resta in originale, va nell'elenco "Non scritte nel gioco" e, se l'ha scritta PatchSmith, alla prossima traduzione la rifà senza quei caratteri. In memoria la traduzione resta quella vera: l'adattamento vale solo per quel gioco.

| Motore | Come sa quali lettere hanno i font |
|---|---|
| GameMaker, XNA/MonoGame | legge i font del gioco (come prima) |
| Unity Localization (tabelle dei testi) | legge i font TextMeshPro del gioco, nei bundle e nei file di `_Data`. Una lettera va bene se almeno un font la sa disegnare (TextMeshPro cerca quelle che mancano negli altri font); un font "dinamico" vale con tutte le lettere del suo file `.ttf`. Se non si capisce (nessun font TextMeshPro, font dinamici senza il loro `.ttf`, font di Windows) non limita nulla. La prima volta su un gioco grande può richiedere fino a qualche minuto (SWORN: 8 secondi); poi il risultato resta in `memory/<gioco>.unity/font.json` finché i file del gioco non cambiano |
| Unity con XUnity | durante il gioco: PatchSmith accende nel registro di BepInEx (`BepInEx.cfg`, `[Logging.Disk] WriteUnityLog = true`) i messaggi di Unity, dove TextMeshPro scrive ogni lettera che non trova (*"The character with Unicode value è was not found in the [...] font asset"*). Il controllo dopo aver giocato le legge (anche dal `Player.log`) e le sistema (vedi la tabella sotto) |
| Unreal | le lettere delle traduzioni ufficiali del gioco in lingue latine (francese, tedesco, spagnolo...): se le usano, il font ha tutte le lettere accentate comuni (anche `ì` e `ò`). Senza traduzioni ufficiali con lettere accentate non limita nulla |
| Web | nessun limite: il browser usa i font di Windows |

**Etichette troppo lunghe.** Dopo la traduzione PatchSmith guarda le etichette corte (fino a 3 parole: pulsanti, voci dei menu) che ha tradotto in automatico. Una è troppo lunga se supera lo spazio che ha di solito:
- se il gioco ha traduzioni ufficiali di quel testo (o, in GameMaker, la larghezza delle sue righe): più di 1,3 volte l'originale più 2 caratteri e più della traduzione ufficiale più lunga;
- se no: almeno il doppio dell'originale e 7 caratteri in più (`Credits` → `Ringraziamenti`, `Slider` → `Dispositivo di scorrimento`). Sulle memorie dei giochi già tradotti sono il 3-8% delle etichette; la sola regola dell'1,3 ne prendeva il 15-30%, anche le normali `Statistiche` e `Combattimento`.

Con il **traduttore locale** le etichette troppo lunghe si chiedono di nuovo, una volta sola, dicendo il numero massimo di caratteri: resta la traduzione più corta che passa i controlli (`Credits` → `Crediti`). Quelle che restano troppo lunghe, e con gli altri traduttori tutte, vanno nell'elenco **"Troppo lunghi"** di "Correggi traduzioni", con il testo originale, e la finestra di fine lo dice. (Un servizio IA riceve fin dall'inizio lo spazio di ogni etichetta; DeepL, MyMemory e Google non sanno di uno spazio massimo.) Le etichette annotate con un traduttore online si chiedono più corte (una volta) alla prima traduzione con il traduttore locale; con il traduttore locale anche "Ritraduci" su una voce dell'elenco "Troppo lunghi" la chiede con il suo spazio. Le tue correzioni a mano non si toccano mai.

### Dopo aver giocato: il controllo automatico

Dopo una partita il gioco lascia tracce su disco: i registri di Unity e di BepInEx, le cartelle dei crash, il diario del traduttore delle frasi nuove, i file che un aggiornamento ha rimesso originali. **Quando apri PatchSmith** il programma guarda (solo le date dei file, in un attimo) quali giochi tradotti hanno tracce nuove dall'ultimo controllo e li controlla da solo, in background: il risultato compare nel registro della finestra. Solo se c'è qualcosa da fare, in fondo alla finestra (a sinistra di "Crea rapporto") compaiono i pulsanti **Dettagli ultima partita** e **Ritraduci N frasi**. Il controllo all'apertura fa da solo solo le cose veloci (crash, configurazione, traduttore delle frasi nuove, file rimessi dal gioco); le frasi del diario da ritradurre le lascia al pulsante **Ritraduci N frasi** (o a "Ritraduci le frasi" nei Dettagli): ritradurle vorrebbe dire caricare il traduttore locale o aspettare le pause di Google con i pulsanti fermi. Se nel frattempo hai già avviato un'altra operazione, il controllo parte da solo appena quella finisce (il registro lo dice). Dalle finestre dei **Dettagli** i pulsanti ("Ripristina originali", "Riapplica", "Crea rapporto"...) valgono per il gioco di quella finestra: la cartella scelta diventa la sua. Dalla riga di comando: `python -I smith.py check <cartella>` (senza cartella: tutti i giochi); con `--dry-run` dice cosa farebbe senza toccare nulla.

Contano solo le tracce arrivate **dopo l'ultima volta che PatchSmith ha scritto nel gioco** (installazione, Riapplica, una correzione): un crash di prima della correzione non conta più. Le cartelle dei registri e dei crash di Unity sono le stesse per tutte le copie di un gioco: un registro conta solo se è della copia giusta (il percorso del gioco scritto dentro: `Mono path[0]`, o `Discovering subsystems at path` nei giochi IL2CPP). Dei registri molto grandi (oltre 2 MB) si leggono l'inizio e la fine. Dopo un aggiornamento di PatchSmith i giochi Unity si ricontrollano una volta all'apertura, per portarli alla configurazione della versione nuova.

| Cosa trova | Cosa fa da solo |
|---|---|
| Unity: il gioco si chiude all'avvio mentre parte BepInEx (crash dentro `Application:.cctor`, oppure `LogOutput.log` senza "startup complete") | BepInEx parte più tardi, al primo MonoBehaviour, con qualsiasi versione di Unity. Se il gioco si chiude **anche dopo**, con un crash vero (una cartella dei crash di Unity con BepInEx nella pila, o un crash nel registro di Windows), propone "Ripristina originali" (non lo fa da solo): probabilmente il gioco non accetta mod. Un `LogOutput.log` incompleto senza un crash (per esempio il gioco chiuso mentre caricava, con BepInEx che parte già al primo MonoBehaviour come nei giochi Unity 6) è solo da sapere |
| Unity IL2CPP: BepInEx 6 non è riuscito a prepararsi per il gioco, che parte senza la traduzione | Se questa versione di PatchSmith ha un BepInEx 6 più nuovo che sa leggere il gioco, e nella cartella non ci sono altre mod, propone "Analizza e traduci", che lo sostituisce e tiene le traduzioni. Altrimenti propone "Ripristina originali" e un rapporto |
| Unity: il traduttore delle frasi nuove si è fermato (XUnity con Google che dà errori, "Failed:", controllo anti-spam, troppi errori di fila) | Rimette il traduttore di PatchSmith nel gioco. Se era già quello di PatchSmith, le frasi rimaste si ritraducono dal diario; senza traduttori disponibili propone "Installa il traduttore locale" |
| Unity: le frasi nuove le chiede XUnity a Google (o nessuno), per esempio in un gioco tradotto con una versione vecchia; Google magari è in pausa | Le passa al traduttore di PatchSmith. Se adesso non c'è nessun traduttore disponibile, propone "Installa il traduttore locale" |
| Unity: installato con una versione precedente di PatchSmith, configurazione di XUnity o di BepInEx cambiata (per esempio un'opzione di prova di XUnity accesa, o i messaggi di Unity non scritti nel registro di BepInEx) | Rimette la configurazione di questa versione e scrive la versione nel manifesto |
| Unity: il traduttore di PatchSmith non può partire (Python o PatchSmith spostati, il plugin scrive che è mancato qualcosa) | Rifà il plugin e il suo comando |
| Unity in arabo, ebraico o hindi: manca il plugin che li scrive (per esempio in un gioco tradotto prima della 0.6.1) | Lo aggiunge. Se c'è ma non è partito nell'ultima partita, lo dice e propone un rapporto |
| Unity: l'installazione della traduzione si è interrotta a metà | Niente da solo: propone "Ripristina originali" e poi "Analizza e traduci" |
| Unity: mancano file installati (per esempio tolti dall'antivirus) | Li rimette dai componenti già scaricati; se tornano a mancare propone "Riapplica" e un rapporto |
| Unity (anche Unity Localization, dal `Player.log`): lettere delle traduzioni che i font del gioco non sanno disegnare (avvisi di TextMeshPro) | Le annota nel profilo del gioco (`missing_chars`): da allora ogni traduzione scritta nel gioco, anche dal traduttore delle frasi nuove, le sostituisce (`è` → `e'`, solo con lettere semplici). Sistema subito quelle già scritte: con XUnity le righe della cache scritte da PatchSmith (quelle cambiate a mano restano, e te lo dice), con Unity Localization con "Riapplica". Le lettere che ci sono solo nei testi del gioco, non nelle traduzioni, non contano |
| Unity: frasi del diario rimaste in originale o tradotte senza tutti i controlli mentre giocavi, frasi tradotte ma non salvate | Le frasi perse tornano subito nella memoria. Le altre all'apertura restano da fare, con il pulsante **Ritraduci N frasi**; con quel pulsante o dalla riga di comando le ritraduce con il traduttore scelto e le mette nella cache di XUnity (una riga provvisoria si sostituisce solo se è ancora quella del diario: le tue correzioni restano). Le riprova anche la prossima "Analizza e traduci". Se il traduttore scelto è quello locale e non è installato, la finestra propone "Installa il traduttore locale" |
| Unity: correzioni fatte in "Correggi traduzioni" con il gioco aperto e non ancora scritte (non hai premuto "Riprova") | Le scrive nella cache di XUnity, senza reinstallare nulla. Una riga cambiata a mano nel file dopo la correzione resta com'è |
| File temporanei rimasti nella memoria da un salvataggio interrotto | Li toglie |
| Giochi con file tradotti: il gioco ha rimesso i suoi file originali (aggiornamento, verifica dei file di Steam), o ha tolto la lingua aggiunta; Unity Localization: un aggiornamento ha rimesso il controllo dell'impronta nel catalogo dei bundle | "Riapplica" da solo (per GameMaker rimette anche la lingua aggiunta nelle opzioni: l'aveva cambiata il gioco) |
| Unreal, XNA, Godot, Ren'Py, cataloghi gettext: i file aggiunti da PatchSmith non sono più nel gioco (per esempio dopo un aggiornamento) | "Riapplica" da solo |
| Giochi con file tradotti, Unreal, XNA, Godot, Ren'Py, cataloghi gettext: il gioco è stato aggiornato con testi nuovi | Propone "Analizza e traduci" |
| GameMaker: nelle opzioni del gioco è scelta un'altra lingua | Te lo dice e basta: potrebbe essere una tua scelta |
| Ren'Py: il gioco ha lasciato una pagina di errore (`traceback.txt`, `errors.txt`) dopo l'aggiunta della traduzione | Propone "Ripristina originali", e dice se l'errore è nei file della traduzione |
| Unreal: il registro del gioco dice che il pak della traduzione non è stato caricato, o che è scelta un'altra lingua | Te lo dice, con il rapporto o la lingua da scegliere |
| Altri motori: il gioco si è chiuso all'improvviso (registro Applicazione di Windows, eventi 1000 e 1026) | Propone "Ripristina originali", che chiede conferma |

Le regole delle correzioni automatiche:
- **solo a gioco chiuso**: se il gioco è aperto non si tocca nulla e non si scrive nulla, nemmeno il risultato; si riprova al prossimo controllo;
- **una volta sola per traccia**: ogni tentativo resta in `profiles/<gioco>.controllo.json` con la data e com'è andato; se il problema torna, resta "da fare" con il pulsante giusto e il rapporto;
- **reversibili**: toccano solo i file di PatchSmith nel gioco (configurazione di BepInEx e XUnity, plugin, cache delle traduzioni) e la memoria, o rimettono le traduzioni salvate; "Ripristina originali" toglie tutto come sempre;
- **mai i salvataggi del gioco**;
- tutto finisce nel registro (`logs/...-controllo.log` per il controllo all'apertura) e nella finestra **Dettagli**.

Se PatchSmith viene aggiornato mentre la sua finestra è aperta, alla prossima operazione un avviso dice di chiuderla e riaprirla (altrimenti si userebbe ancora il codice di prima).

### Qualcosa non va?

**Qualcosa non va?** chiede cosa vedi nel gioco della cartella scelta. A gioco chiuso, PatchSmith fa prima il controllo qui sopra; se quello spiega ciò che vedi, la finestra dice cosa ha trovato e corretto. Altrimenti (`symptoms.py`):

| Cosa vedi | Cosa fa PatchSmith |
|---|---|
| Il gioco è ancora nella lingua originale | Rimette la traduzione ("Riapplica") e dice come vederla, con la lingua da scegliere nel gioco se serve; nei giochi GameMaker con una lingua aggiunta la sceglie nelle opzioni. Per i giochi Unity dice se il gioco non è stato avviato da questa cartella dopo la traduzione. Se la traduzione è in un'altra copia del gioco, dice dove |
| Alcune frasi non sono tradotte | Dice quante sono rimaste, che cosa non sa leggere in questo gioco e se la traduzione mentre giochi è spenta; propone "Analizza e traduci" e "Correggi traduzioni" |
| Alcune frasi sono sbagliate, o troppo lunghe | Apre "Correggi traduzioni" |
| Un nome, o il genere del protagonista, è sbagliato (solo il nome, per le lingue in cui le parole non cambiano) | Apre il "Glossario" |
| Alcune lettere mancano, o sono quadratini | Propone di scrivere le traduzioni senza le lettere che i testi del gioco non hanno (`è` → `e'`, `ß` → `ss`), con ogni motore e anche in seguito (`missing_chars` nel profilo); le traduzioni salvate restano come sono, e la stessa finestra rimette le lettere. Per una lingua senza lettere comuni, come il russo in un gioco che non le ha, lo dice |
| Il gioco non parte, o si chiude da solo | Cerca il crash nei registri di Unity e di Windows, e propone "Ripristina originali": se il gioco si chiude ancora, non è la traduzione |

**Registri e rapporto.** Il registro di ogni operazione si salva anche su disco, in `logs/` (un file per operazione, `AAAAMMGG-HHMMSS-<gioco>.log`; restano gli ultimi 30), con i dettagli tecnici degli errori imprevisti che nella finestra non compaiono. **Crea rapporto** mette in uno zip sul Desktop:
- i registri delle ultime 5 operazioni sul gioco e l'ultimo di ognuno dei registri generali (errori della finestra, installazione del traduttore locale, controllo all'apertura, aggiornamento di PatchSmith), il profilo, le impostazioni **senza le tue chiavi (DeepL, servizi IA) e senza l'email**, lo stato dei traduttori;
- il riconoscimento del motore, i manifesti di PatchSmith nel gioco, l'elenco dei file del gioco modificati e la versione di PatchSmith;
- i file della cartella del gioco in breve (`files.txt`): quanti e quanto grandi per estensione e per cartella (due livelli), e i 20 file più grandi con i primi 16 byte, la firma del formato (`UnityFS`, `PK`, `GDPC`...). Solo nomi, dimensioni e firme: è quello che serve per riconoscere un motore che PatchSmith non conosce ancora;
- l'elenco dei testi rimasti in originale con il motivo (`memory/<gioco>.<lingua>.problemi.json`), le correzioni non ancora scritte nel gioco (Unity: `<gioco>.<lingua>.da_scrivere.json`) e le lettere che i font del gioco sanno disegnare (Unity Localization: `font.json`);
- il risultato del controllo dopo aver giocato (`profiles/<gioco>.controllo.json`: tracce viste, correzioni provate e com'è andata);
- per Unity: `BepInEx/LogOutput.log`, la configurazione di XUnity e di BepInEx, lo stato dell'avvio del traduttore (`BepInEx/patchsmith-servizio-stato.txt`), la fine del registro e del diario delle frasi del traduttore dal vivo, `Player.log`, `Player-prev.log` e il `Player.log` dell'ultimo crash.
- per Unreal: il registro del gioco (`%LOCALAPPDATA%\<progetto>\Saved\Logs\<progetto>.log`), da cui il controllo dopo aver giocato capisce se il pak della traduzione è stato caricato e quale lingua è scelta.

Niente file del gioco e niente salvataggi. Se una chiave o l'email fossero finite in un registro (anche dentro un indirizzo web), nel rapporto diventano `<removed>`; la cartella del tuo utente di Windows diventa `%USERPROFILE%`. Se sul Desktop non si può scrivere (per esempio con l'"Accesso controllato alle cartelle" di Windows), il rapporto va nella cartella `logs/` e la finestra dice dove.

## Da riga di comando

```bash
python -I smith.py auto "D:\giochi\MioGioco"
```

Questo comando fa tutto in automatico: rileva il motore, trova i testi, traduce e applica. Funzionano ancora anche i nomi italiani di prima di comandi e opzioni (`traduci`, `--forza`...).

| Comando | A cosa serve |
|---|---|
| `python -I smith.py detect <cartella>` | Riconosce il motore e la strada consigliata |
| `python -I smith.py auto <cartella> --try` | Traduce solo 20 frasi e le mostra, senza scrivere nel gioco |
| `python -I smith.py auto <cartella> --shared <file.patchsmith>` | Usa una traduzione del gioco fatta da qualcun altro, poi traduce il resto |
| `python -I smith.py export <cartella> <file.patchsmith>` | Mette la traduzione del gioco in un file per chi ha lo stesso gioco (senza i testi originali del gioco) |
| `python -I smith.py scan <cartella> --name mio-gioco` | Crea il profilo da controllare a mano (per RPG Maker, TyranoScript e i giochi web impacchettati usa `auto`) |
| `python -I smith.py translate mio-gioco` | Traduce i testi mancanti e li applica |
| `python -I smith.py apply mio-gioco` | Riapplica dalla memoria, senza rete |
| `python -I smith.py restore mio-gioco` | Rimette gli originali; accetta anche la cartella del gioco, e rimette pure la lingua impostata da PatchSmith |
| `python -I smith.py status mio-gioco` | Quanti testi sono tradotti, con esempi |
| `python -I smith.py package` | Prepara il pacchetto da pubblicare (vedi "Pacchetto da pubblicare") |
| `python -I smith.py check <cartella>` | Controllo dopo aver giocato (vedi sopra); senza cartella tutti i giochi, `--dry-run` non corregge nulla. Esce con 0 se non resta niente da fare, 2 se resta qualcosa (anche una correzione rimandata perché il gioco è aperto, o che con `--dry-run` non è stata fatta), 1 per un errore |

Opzioni utili:
- `--from` e `--to`: le lingue. `--from` è predefinito su `auto` (lingua rilevata dai testi), `--to` sulla lingua di Windows. Accettano codici (`en`) o nomi (`inglese`);
- `--backend locale` / `deepl` / `mymemory` / `google` / `ai`: traduttore da usare. Se non lo indichi: quello locale; se non è installato, l'errore dice il comando per installarlo. La chiave DeepL, l'email per MyMemory e il modello locale si leggono da `settings.json` (le salva l'interfaccia) o dalle variabili `PATCHSMITH_DEEPL` / `PATCHSMITH_EMAIL` / `PATCHSMITH_MODEL` (`1.8b` o `7b`). Lo stesso per il servizio IA (`ai`): `PATCHSMITH_AI_SERVICE`, `PATCHSMITH_AI_KEY`, `PATCHSMITH_AI_MODEL`, `PATCHSMITH_AI_ADDRESS`;
- `--accept-cost` (per `auto`, `translate` e `check`): con `--backend ai`, accetta quello che il servizio farà pagare, senza la domanda nella console. Quanto sta per essere mandato viene scritto comunque;
- `python -I smith.py local`: stato del traduttore locale e, se non è installato, il modello consigliato per la tua scheda video; `--install 7b` (oppure `1.8b`, o entrambi) lo scarica e installa, poi traduce una frase di prova (esce con 2 se la prova non riesce);
- `python -I smith.py services`: stato dei traduttori (pause dopo un blocco); `--reset google` lo riattiva (per un traduttore disattivato lo ricorda anche l'elenco);
- `--backend fake`: prova tecnica senza rete, antepone `[it]` ai testi. Disponibile solo da riga di comando, non nell'interfaccia grafica;
- `--force` (per `auto`): prova anche con i motori non supportati;
- `--regenerate`: ricrea il profilo da zero.

I messaggi parlano dei pulsanti dell'interfaccia; quando c'è un comando per rimediare (per esempio installare il traduttore locale), la riga di comando lo scrive sotto l'errore. I codici di uscita restano quelli di sempre: 0 fatto (anche quando il gioco ha già la lingua ufficiale), 2 fatto in parte, niente da fare o non possibile, 1 errore.

**Dove stanno i tuoi dati.** Profili (`profiles/`), memorie delle traduzioni (`memory/`, con le traduzioni automatiche, i testi con problemi, la provenienza della memoria comune, le correzioni da scrivere nella cache di XUnity, i tuoi glossari, le traduzioni condivise che hai ricevuto e, in `memory/unreal/`, i testi trovati nei dati dei giochi Unreal), impostazioni (`settings.json`), stato dei traduttori (`services.json`), lingue impostate (`languages/`, `configurations/`), copie dei salvataggi (`save-backups/`), registri delle operazioni fatte dall'interfaccia (`logs/`) e il risultato del controllo dopo aver giocato (`profiles/<gioco>.controllo.json`) stanno accanto al programma. Con la variabile d'ambiente `PATCHSMITH_DATA` vanno in un'altra cartella; il programma e i componenti scaricati (`components/`) restano dove sono. Le prove automatiche la usano per non toccare mai i dati veri. **Una versione nuova estratta in un'altra cartella** parte senza dati: al primo avvio ci copia quelli della copia usata per ultima, registri esclusi, e lo dice nella finestra (`patchsmith/other_copy.py`). Nell'altra cartella non cambia niente. Ogni copia con delle traduzioni segna la sua cartella in `%LOCALAPPDATA%\PatchSmith\local-translator.json`; le versioni prima della 0.7.2 si trovano dal loro traduttore locale, la cui cartella è segnata lì, oppure nelle cartelle accanto a quella nuova il cui nome comincia con "PatchSmith". La copia usata per ultima è quella con i profili o le memorie delle traduzioni scritti per ultimi. Il traduttore dal vivo dei giochi Unity lo avvia il gioco, che di norma non ha la variabile: usa i dati accanto al programma. Le versioni di sviluppo prima della 0.1.0 usavano nomi italiani (`profili`, `memoria`, `registri`, `salvataggi`, `configurazioni`, `lingue`, `componenti`, `impostazioni.json`, `stato_servizi.json`): all'avvio PatchSmith li sposta da solo sui nomi nuovi, senza copiare né cancellare nulla (una cartella in uso resta dov'è e si usa finché non si può spostare), e un gioco tradotto prima che chiede il profilo con il percorso vecchio lo ritrova.

## Come funziona

1. **Rilevamento.** Usa le regole di SteamDB sui nomi dei file (circa 125 motori, licenza MIT), controlla i primi byte dei file (`.pck` Godot, `data.win` GameMaker, `.xp3` KiriKiri, `.rpa` Ren'Py, `UnityFS`...) e riconosce i framework web dentro Electron/NW.js. Ogni motore riceve un punteggio con le evidenze. Segnala anche gli anti-cheat: un gioco che ne ha uno viene rifiutato una volta per tutte, qualunque sia il motore, prima che un adapter guardi i suoi file (prima viene solo la lingua ufficiale del gioco, perché è una semplice impostazione; neanche quella per Kingdom Hearts, dove cambierebbe gli eseguibili). Riconosce i **giochi fatti per una console** e fatti girare sul PC da un emulatore o da un port (Xbox `.xbe`, Xbox 360 `.xex`, PlayStation `SYSTEM.CNF` e il codice del disco come `SLES_531.92`, PSP `EBOOT.PBP`, PS3/PS4/Vita `PARAM.SFO`, GameCube/Wii `.dol`, Wii U `.rpx`, Switch `main.npdm`/`.nsp`, 3DS, DS, Game Boy, N64, NES/SNES): se non trova un motore per PC lo dice e si ferma prima di cercare i testi, perché i file leggibili sarebbero quelli dell'emulatore o del port, e i testi del gioco sono nei suoi formati propri. Un gioco per PC con dentro giochi per console (per esempio una raccolta fatta con Unity) resta un gioco per PC. Apre i **giochi web chiusi in un unico archivio** (`resources/app.asar` di Electron, `package.nw` di NW.js o lo zip in coda al suo eseguibile; vedi "Giochi web impacchettati"). Se l'archivio è protetto o danneggiato, o se i file `.ks` di un gioco TyranoScript sono cifrati, l'esito è "non supportato" con quel motivo, anche quando accanto ci sono altri file leggibili (un programma di avvio, un manuale): quelli si traducono solo se chiedi la traduzione sperimentale, e allora l'esito è "tradotto in parte". Se ci sono sia `resources/app.asar` sia la cartella `resources/app`, guarda quale dei due avvia quell'Electron (l'archivio dalla versione 15); un archivio con il solo programma che apre la finestra, con le pagine fuori, non conta.
2. **Testi nei dati (adapter `web-json`).** Cerca i file JSON con testo leggibile e sceglie quali campi tradurre. Esclude automaticamente:
   - chiavi tecniche come `id`, `url`, `path`, `author`, `...Id`, `...Type`;
   - valori che non sono testo: nomi di file, colori, identificatori come `room_12` o `UnlockFirstNewRule`, righe di codice, valori di 1–2 caratteri;
   - i **dati del progetto di Construct** (`data.json` dell'esportazione, `{"project": [...]}`): le sue stringhe sono i nomi di scene, oggetti, animazioni, suoni e variabili che il gioco cerca, e tradotte il gioco non li trova più (pulsanti vuoti). Non si traducono mai; se una versione precedente li ha tradotti, "Analizza e traduci" rimette l'originale. Le tabelle dei testi del gioco accanto (es. un `Database.json` con un campo per lingua) si traducono come sempre.

   In più:
   - **JSON con commenti** (`//` e `/* */`) e con la virgola prima di `}` o `]`: molti giochi li accettano, e PatchSmith li legge. Li riscrive cambiando solo le frasi tradotte: commenti, spazi, a capo e numeri restano identici byte per byte;
   - **file di lingua** `{chiave: testo}`, anche divisi in sezioni (`"menu": {"_play": "Play"}`): un file così, o un file presente in più lingue (`lang/en.json`, `lang/fr.json`, `stringsEN.json`, `stringsFR.json`), si traduce tutto, **anche le parole sole** (`wood`, `PLAY`, `quit`). Restano fuori gli identificativi (`icons/wood.png`, `menu_title_2`). Non sono file di lingua quelli con un elenco di oggetti (`[{"id": "sword", "name": "Sword"}]`: sono dati del gioco, come `PluginInfo.json` dei suoni, e lì si traducono solo le frasi con le regole di sempre) né, per i file senza la lingua nel nome, i salvataggi e i file di opzioni;
   - **tabelle CSV con una colonna per lingua** (`translations.csv` con `id,english,french,...`): si traduce la colonna della lingua originale (vedi "Giochi GameMaker"). Se la colonna italiana è già piena, è la traduzione ufficiale;
   - nei giochi **GameMaker** e **XNA/MonoGame** che arrivano qui (nessun file di lingua riconosciuto: traduzione sperimentale), il profilo ricorda il motore e le traduzioni si adattano ai caratteri che i font del gioco sanno disegnare, come negli altri casi;
   - nel registro: i file saltati, con quanti sono (`.json` non validi o troppo grandi, file con pochi testi lasciati fuori, file del gioco web troppo grandi per i menu).
3. **Menu dei giochi web (adapter `web-ui`).** I testi dei menu sono dentro il codice JavaScript. **Il codice del gioco non viene modificato.** Lo strumento invece:
   - estrae le stringhe con un piccolo lettore di JavaScript;
   - le traduce;
   - genera `patchsmith-traduzione.js` (il dizionario più l'iniettore) e aggiunge una riga `<script>` a `index.html`.

   Mentre giochi, l'iniettore sostituisce solo i testi **visualizzati** che corrispondono esattamente a una voce del dizionario: testi a schermo, tooltip, segnaposto, titolo della finestra, testo disegnato su canvas. Una stringa estratta per errore non fa danni, perché non appare mai a schermo.

   Anche i **pulsanti di una parola sola** (`PLAY`, `OK`, `quit`) entrano nel dizionario, quando di sicuro si vedono: il testo e gli attributi visibili dell'HTML e, nel JavaScript, le stringhe date a `textContent`, `innerText`, `title`…, disegnate con `fillText` o `add.text`, o scritte come `label:` o `text:`. Restano fuori codice, CSS, nomi in camelCase o con il trattino basso, tasti e font.

   **I nomi che il gioco cerca** (`patchsmith/web_names.py`). Un valore dei dati JSON che è anche la chiave di un oggetto, il valore di una chiave tecnica (`id`, `type`…) o una stringa nel codice del gioco resta in originale nel file: tradotto, il gioco non troverebbe più la sua stanza o il suo oggetto. Va nel dizionario (`keep` e `names` nel profilo) e si traduce dove viene mostrato. I file di lingua non c'entrano.

   **Le storie scritte in ink** (`patchsmith/adapter_ink.py`): `{"inkVersion": …, "root": […]}` in un file `.json` o dentro il JavaScript. Si traducono le righe e le scelte; etichette, variabili, confronti e ordini per il gioco restano come sono, e così il nome di chi parla. Il `^` davanti a ogni testo non arriva mai al traduttore.

   **Construct 2 e 3.** `data.json` non si cambia mai: i testi degli oggetti e degli eventi vanno nel dizionario. L'iniettore nasconde `OffscreenCanvas`, così il gioco gira nella pagina e non in un worker che l'iniettore non può raggiungere.

   **Cosa resta nella lingua originale** si dice alla fine (`auto.LEFT_IN`): un file JavaScript ancora sopra i 10 MB senza le immagini e i suoni scritti dentro (`large`), i testi disegnati con immagini delle lettere, come lo Sprite Font di Construct (`letters`), e le frasi lunghe dei giochi che le disegnano una riga alla volta, come quelli fatti con Phaser, PixiJS o Construct (`drawn`).
4. **Lingua del gioco.** Con "Da" automatico viene riconosciuta dai testi estratti:
   - prima dall'alfabeto: kana → giapponese, hangul → coreano, ideogrammi → cinese, poi cirillico, greco, arabo e altri;
   - per l'alfabeto latino, dalle parole più frequenti (inglese, italiano, francese, tedesco, spagnolo, portoghese, olandese, polacco, turco, svedese; e, quando le loro parole sono nettamente di più, indonesiano, vietnamita, danese, norvegese, finlandese, ceco, ungherese, romeno).

   Se il gioco è già nella lingua di arrivo, il programma non lo traduce.
5. **Traduzione.** Usa il traduttore scelto (il predefinito è il traduttore locale, sul tuo PC; vedi "Traduttori"):
   - con i traduttori online le richieste sono a blocchi (con Google di circa 4.500 caratteri), con pause e nuovi tentativi;
   - gli a capo vengono conservati;
   - segnaposto e codici (`{nome}`, `%d`, `<b>`, `\C[3]`, `**`, i tag di colore e font come `[yellow1]…[/c]`) vengono protetti.
6. **Memoria di traduzione.** Il file `memory/<gioco>.it.json` contiene `{"originale": "traduzione"}`. È modificabile a mano, e le frasi già tradotte non vengono più inviate. Accanto ci sono:
   - `<gioco>.it.automatiche.json`: le traduzioni come le ha scritte PatchSmith. Una voce della memoria diversa da questa è una tua correzione, e PatchSmith non la tocca mai; una voce che qui non c'è (tradotta da una versione che non teneva questo file) conta come automatica;
   - `<gioco>.it.problemi.json`: i testi con un problema, con il motivo (vedi "Testi scartati e traduzioni da rifare"), anche le etichette troppo lunghe per il loro spazio;
   - `<gioco>.it.fast.json`: i testi tradotti dal modello Veloce del traduttore locale. Quando si preme "Analizza e traduci" con Qualità scelto, la finestra finale dice quanti sono e in quanto tempo Qualità può rifarli (**Rifai con Qualità**); quelli corretti da te non ci sono. Le traduzioni delle versioni prima della 0.7.2 non sono segnate;
   - `<gioco>.it.da_scrivere.json` (solo Unity): le righe della cache di XUnity da cambiare con le correzioni fatte in "Correggi traduzioni", finché il gioco non è chiuso;
   - `<gioco>.unity/font.json` (Unity Localization): le lettere che i font del gioco sanno disegnare, finché i file del gioco non cambiano. Le lettere che il gioco ha detto di non avere stanno invece nel profilo (`"missing_chars"`): togliendole da lì PatchSmith le torna a scrivere;
   - `<gioco>.it.glossary.json`: i termini del tuo glossario (vedi "Il glossario");
   - `<gioco>.it.character.json`: se il personaggio principale è una donna o un uomo, e quali traduzioni sono state fatte per questo (vedi "Il glossario");
   - `<gioco>.it.received.json` e `<gioco>.it.from-shared.json`: le traduzioni di un file che ti ha dato qualcuno, e quali di queste sono in uso, con ciò che c'era prima (vedi "Dare una traduzione a qualcun altro");
   - `unreal/`: i testi trovati nei dati dei giochi Unreal senza `.locres`, per non leggerli di nuovo.

   Per correggere una traduzione usa "Correggi traduzioni" (vedi "Correggere le traduzioni"): la finestra salva la memoria senza mai rovinarla e scrive le correzioni nel gioco.
   - **Nomi del gioco:** lo studio e il titolo restano come sono ("Cup Dog Games" non diventa "Giochi di cani da coppa"). PatchSmith li legge, senza modificare nulla, da `app.info` dei giochi Unity, dalle informazioni sulla versione degli eseguibili (Proprietà > Dettagli: azienda e prodotto) e dal nome del gioco in Steam; li scrive nel profilo (`"do_not_translate"`, dove puoi aggiungerne altri a mano, o toglierne uno se per esempio vuoi il titolo tradotto: un nome tolto non torna, perché quelli già trovati restano in `"found_names"`) e li protegge come i codici del gioco. Un nome di una sola parola che nei testi compare anche in minuscolo (per esempio "Control") è una parola normale, e si traduce.
7. **Scrittura sicura.**
   - L'originale viene salvato accanto come `*.patchsmith-originale`. La copia viene prima verificata e poi rinominata, quindi non può mai restare un backup a metà.
   - Accanto al backup c'è `*.patchsmith-info`, con l'impronta dell'originale, le impronte di tutto ciò che il programma ha scritto e i file che ha creato. Sta dentro la cartella del gioco, quindi vale per qualsiasi profilo e anche se sposti lo strumento.
   - L'impronta di ciò che sta per scrivere viene registrata **prima** di scrivere.
   - Se un backup risulta alterato, il programma si ferma e non tocca nulla.
   - Prima di scrivere un JSON si controlla che la struttura sia **identica**: cambiano solo le stringhe scelte, e niente `NaN` o `Infinity`. Un JSON con commenti si riscrive sostituendo solo le frasi tradotte, e si rilegge per controllo; lo stesso per le tabelle CSV.
   - Lo script generato viene controllato con Node.js, se è installato.
8. **Aggiornamenti del gioco.** Se un file è stato cambiato da altri (un aggiornamento), il nuovo file diventa l'originale, il precedente viene conservato con un numero di versione e vengono tradotte solo le frasi nuove. Il ripristino non sovrascrive mai un file aggiornato dal gioco.
9. **Ripristino.** Riporta all'originale **tutti** i file modificati nella cartella del gioco, anche senza profilo. Poi elimina backup, informazioni e script.
10. **Prove.** Il traduttore di test (`fake`) usa una memoria separata (`*.prova.json`), quindi non rovina quella vera.

Il programma riconosce lo stesso gioco anche se scegli una cartella superiore o inferiore, e riusa lo stesso profilo.

**Giapponese, cinese e coreano.** I testi in queste lingue hanno regole proprie:
- sono ammesse voci di 1–2 caratteri (設定, はい, 시작);
- sono ammesse frasi lunghe senza spazi e testi con cifre;
- percorsi di file (`img/背景`), nomi di file e codice restano esclusi.

Anche l'iniettore dei menu riconosce le voci di 1–2 caratteri.

## Giochi Unity

**Giochi con Unity Localization (anche IL2CPP).** Molti giochi Unity recenti tengono i testi di ogni lingua in tabelle dentro i bundle di Addressables, per esempio `StreamingAssets/aa/StandaloneWindows64/localization-string-tables-english(en)_assets_all.bundle`. Per i giochi IL2CPP, senza nessuna mod, PatchSmith:
- legge i bundle (UnityFS, compressione LZ4 o LZMA) e i file serializzati al loro interno, seguendo l'albero dei campi;
- traduce i testi della tabella inglese (il campo `m_Localized` di ogni voce), proteggendo codici come `{action.HeavyAttack}` e i tag `<b>`, `<color>`;
- riscrive il bundle senza compressione, che Unity legge lo stesso. Cambia solo quei testi, e lo rilegge per controllare che tutto torni;
- tiene il backup verificato dell'originale e lo rimette con "Ripristina originali".

La lingua di ogni bundle si riconosce anche quando il nome non ha il codice tra parentesi: dal contenuto (il codice della lingua scritto nelle tabelle, per esempio `localization-string-tables-english_assets_all.bundle`, `localization_en_assets_all.bundle` o `chinese(simplified)`) e, se il bundle non si legge, dal nome della lingua. Le tabelle degli asset (immagini e suoni) non si toccano. Se la lingua di partenza ha più bundle, si traducono tutti. Senza le tabelle nella lingua di partenza PatchSmith lo dice, con le lingue che il gioco ha: sceglierne una in "Da:" e riprovare traduce quella.

Con meno di 300 testi le tabelle possono essere solo una parte del gioco (il menu, per esempio): si traducono le tabelle, e per il resto si installano BepInEx e XUnity. Se nel gioco non possono partire, e i suoi file hanno chiaramente più testi delle tabelle, l'esito è "Traduzione installata in parte" e lo dice.

**Impronta (CRC).** Alcuni giochi scrivono nel loro catalogo (`StreamingAssets/aa/catalog.json`) l'impronta di ogni bundle e rifiutano un bundle cambiato. Allora PatchSmith, prima di riscrivere il bundle, mette 0 all'impronta **solo di quel bundle** nel catalogo: il file resta lungo uguale e il resto è identico. Il catalogo ha il suo backup come gli altri file: "Ripristina originali" lo rimette, e se il gioco lo rimette da solo (aggiornamento, verifica dei file di Steam) il controllo dopo aver giocato riapplica la traduzione. PatchSmith non modifica nulla e lo spiega quando:
- il catalogo è binario (`catalog.bin`, dei giochi Unity più recenti) e il record del bundle non si trova con certezza. Di solito si trova: ogni bundle ha un record con impronta, nome, CRC e dimensione, e si azzerano solo i 4 byte del CRC;
- il catalogo controlla l'impronta ma non nomina il bundle da tradurre.

Prima di tutto controlla l'anti-cheat, anche per questi giochi: con un anti-cheat non modifica nessun file.

Nel gioco si lascia selezionato English. Se il gioco ha già la lingua di arrivo tra le sue tabelle (anche riconosciuta dal contenuto), PatchSmith dice di sceglierla nel menu, anche per i giochi Mono.

**Font.** Prima di riscrivere una tabella PatchSmith guarda quali lettere sanno disegnare i font TextMeshPro del gioco (vedi "Lettere che i font non hanno ed etichette troppo lunghe"): una lettera che nessun font ha diventa la più simile (`è` → `e'`) solo nella tabella del gioco. I font "dinamici" disegnano tutte le lettere del loro file `.ttf`. Su SWORN, Megabonk, Rogue Blight, LumenTale, LEGO Party, MOUSE P.I. e Vampire Crawlers i font hanno tutte le lettere italiane: non cambia nulla. Se dopo una partita il `Player.log` dice che manca una lettera, il controllo dopo aver giocato la annota e riscrive le tabelle senza.

**Giochi Unity Mono.**

Per i giochi Unity (Mono) PatchSmith **non modifica i file del gioco**. Scarica, una sola volta e dalle release ufficiali su GitHub, BepInEx 5 e XUnity.AutoTranslator. Le versioni sono fisse e l'impronta SHA-256 viene verificata; i file restano in `components/` e servono per tutti i giochi.

Poi li installa nella cartella del gioco scelto: `BepInEx/`, `winhttp.dll`, `doorstop_config.ini`, `.doorstop_version`.

**Giochi Unity IL2CPP con tabelle dei testi sue.** Molti giochi piccoli tengono i testi in file JSON che la compilazione mette come oggetti `TextAsset` in `resources.assets` o `sharedassetsN.assets`, sciolti o dentro `data.unity3d`. PatchSmith (`adapter_unity_assets.py`) li riconosce dal contenuto, quando ci sono almeno due lingue:
- un campo per lingua: `{"key": "use", "ko": "사용", "en": "Use"}`, anche `descriptionKo` / `descriptionEn`;
- un blocco per lingua: `{"languages": [{"code": "ko", ...}, {"code": "en", ...}]}` oppure `{"en": {...}, "ko": {...}}`;
- un file per lingua: `texts_en` e `texts_ko`, o con il codice dentro. Qui, e nei blocchi, una stringa uguale in tutte le altre lingue è un identificatore e resta com'è.

Scrive la traduzione al posto della lingua di partenza: nel gioco lascia selezionata quella lingua. Il resto dipende da quanti testi diversi hanno le tabelle:
- 300 o più: sono i testi di tutto il gioco, e non serve nessuna mod. Se la lingua di arrivo c'è già, per almeno metà dei testi, PatchSmith lo dice e non cambia nulla;
- da 50 a 299: potrebbero essere solo una parte del gioco (per esempio quelli di un servizio online), quindi installa anche BepInEx e XUnity. Se nel gioco non possono partire (32 bit, metadati sconosciuti) traduce solo le tabelle;
- di meno: fanno tutto BepInEx e XUnity, e quei testi entrano nella pre-traduzione.

Nel file:
- cambiano solo le stringhe tradotte. Se il JSON si allunga, prima si tolgono gli spazi tra i suoi elementi; se non basta, l'oggetto va in fondo al suo file e cambia solo la sua posizione nella tabella degli oggetti;
- in `data.unity3d` si riscrivono solo i blocchi toccati, senza compressione; gli altri si copiano come sono. Un archivio cifrato dagli sviluppatori non viene aperto;
- il file nuovo viene riletto prima di sostituire l'originale, che ha il suo backup verificato.

**Gli altri giochi Unity IL2CPP (64 bit)** funzionano allo stesso modo, con **BepInEx 6** e XUnity.AutoTranslator per IL2CPP. BepInEx 6 esiste solo come build del suo server ufficiale (`builds.bepinex.dev`): PatchSmith usa la build 794, con l'impronta SHA-256 fissata. Quel server a volte è lento o fermo: PatchSmith prova tre volte e poi dà l'indirizzo, il nome del file e la cartella in cui metterlo a mano (lo stesso per ogni componente; l'impronta si controlla comunque). Il suo pacchetto porta anche il .NET su cui gira (`dotnet/`): è nell'elenco dei file installati e se ne va con "Ripristina originali", insieme a quello che BepInEx genera al primo avvio (`BepInEx/interop/`, `BepInEx/unity-libs/`). Il **primo avvio richiede qualche minuto in più**: BepInEx scarica una volta le librerie di Unity per quella versione (da `unity.bepinex.dev`, quindi serve internet) e prepara i suoi file. Il plugin del traduttore di PatchSmith si compila contro BepInEx 6 e il suo .NET (`-define:IL2CPP`). La pre-traduzione legge i file del gioco come per Mono, ma non il codice: i metadati (`global-metadata.dat`) mescolano le stringhe del gioco con migliaia di messaggi tecnici del motore e delle librerie, quindi le frasi scritte nel codice si traducono mentre giochi. I giochi IL2CPP a 32 bit non sono ancora supportati. BepInEx 6 si prepara leggendo i metadati IL2CPP del gioco (`global-metadata.dat`) con Cpp2IL: la build 794 legge le versioni 23–108 (scritte in `components.py` accanto alla build), compreso Unity 6.5.1 e successivi (versione 107); la build 785, usata fino a PatchSmith 0.4.0, si fermava alla 106. Con metadati più nuovi o cifrati non potrebbe partire nel gioco. PatchSmith legge la versione prima di installare e, se non è tra quelle, lo dice senza installare nulla (e propone "Ripristina originali" se una versione precedente l'aveva già installato). Un BepInEx 6 più vecchio, installato da un PatchSmith precedente e mai riuscito a prepararsi (niente `BepInEx/interop/`), o che ha perso dei file, viene sostituito da "Analizza e traduci" e le traduzioni restano; uno che funziona resta com'è, e così una cartella con altre mod. Se BepInEx 6 fallisce comunque all'avvio, il controllo dopo la partita lo legge nel suo registro ("Unable to execute IL2CPP chainloader") e dice che la traduzione non è attiva.

- **Pre-traduzione:** prima che tu giochi, PatchSmith legge i testi direttamente dai file del gioco (in sola lettura), li traduce a blocchi e li mette nella cache di XUnity. Così le frasi compaiono **in italiano già dalla prima volta**. Legge, in quest'ordine:
  - le tabelle dei testi di Unity Localization nella lingua del gioco, se ci sono (quelle delle altre lingue no);
  - i file in `<gioco>_Data`, a pezzi (anche quelli da più GB, senza riempire la memoria). Di ogni file legge l'elenco dei suoi oggetti, e poi solo quelli che possono avere testi (`patchsmith/unity_objects.py`): i componenti e i dati del gioco, i file di testo e i vecchi componenti di testo, non i nomi di animazioni, oggetti e shader;
  - il codice del gioco: `Assembly-CSharp` e anche gli altri moduli del gioco (per esempio `SunHaven.Core.dll`, `Mouse.dll`, e `Assembly-UnityScript` dei giochi più vecchi), non le librerie del motore, di .NET e di terzi;
  - i file compressi: `data.unity3d` e i bundle in `StreamingAssets`, senza immagini e suoni, prima quelli che di solito hanno testi. Al massimo 400 MB e un minuto: il registro dice quanti ne ha letti, e i testi rimasti fuori si traducono mentre giochi.
  - Filtri automatici: niente nomi di oggetti (`Paper (17)`), nomi interni (`Level_Grass_0`) o testi in altre lingue già presenti nel gioco. Un testo troppo corto per riconoscerlo ("Settings", "Ajustes") ha la lingua dell'oggetto in cui si trova, se è tutto in una lingua, o quella del suo posto tra le traduzioni di un testo (`patchsmith/unity_texts.py`).
  - Al massimo 20.000 testi (600.000 caratteri): gli altri si traducono mentre giochi.
- **Interfacce IMGUI:** XUnity di solito non traduce i testi disegnati con IMGUI (`OnGUI`). Se il codice del gioco li usa, in `Assembly-CSharp` o in un altro suo modulo (non nelle librerie di terzi), PatchSmith accende la loro traduzione. Per i giochi già installati lo fa il controllo dopo aver giocato, che rimette a posto la configurazione. Nei giochi IL2CPP XUnity non sa leggere l'IMGUI: quei testi si traducono solo nelle tabelle del gioco.
- **Testi messi nel mondo di gioco (`TextMesh`):** XUnity lascia spento anche il vecchio componente `UnityEngine.TextMesh`, perché da acceso cerca questi testi in ogni oggetto che il gioco attiva. PatchSmith lo accende solo se il codice del gioco usa quel componente (letto dai metadati .NET degli stessi moduli; le classi dimostrative di TextMeshPro, `TMPro.Examples`, non contano). Questi testi non vanno a capo da soli: una traduzione più lunga può sporgere. Nei giochi IL2CPP decide il nome del componente in `global-metadata.dat` (la compilazione tiene solo le classi usate), a meno che ci siano anche quelle classi dimostrative.
  - I nomi delle lingue nei menu (English, Español, 日本語…) restano invariati.
  - Le traduzioni già presenti nella cache, comprese le tue correzioni, non vengono sovrascritte. L'eccezione sono le righe sbagliate **scritte da PatchSmith**: a ogni "Analizza e traduci" (e "Riapplica") PatchSmith controlla la cache e segnala le righe rimaste uguali all'originale (con almeno due parole frequenti: "Xbox" o "Codec" sono nomi e restano), in un'altra lingua, con righe in più o in meno dell'originale, con un `{{A}}` perso o con un nome del gioco tradotto; in più le risposte provvisorie del traduttore dal vivo (nel diario: `relaxed`, `rejected`, `deferred`). Rifà solo quelle la cui traduzione è proprio quella della memoria, delle traduzioni automatiche o del diario, e le sostituisce solo con una traduzione nuova che non ha lo stesso problema. Una riga cambiata a mano (o scritta da altri, per esempio da XUnity con Google prima di PatchSmith) resta com'è, anche se sembra sbagliata.
- **Traduzione dal vivo:** le frasi non trovate nei file, per esempio quelle composte al momento come "Previous save was 3 mins ago", vengono tradotte mentre giochi. La prima volta compaiono in originale per un attimo, poi tradotte. L'invio a blocchi di XUnity è disattivato perché con Google sbagliava e raddoppiava l'attesa. Nel gioco: **ALT+T** alterna originale e traduzione, **ALT+R** ricarica le traduzioni dopo una correzione.
- **Le frasi nuove le traduce sempre PatchSmith**, qualunque traduttore tu abbia scelto: XUnity le manda al traduttore di PatchSmith sul tuo PC, che usa la memoria del gioco e quella comune, controlla le traduzioni e rispetta le pause dei traduttori online.
  - Esempi: le frasi con i numeri dei giochi con interfaccia IMGUI, come "Hold RMB 0.65s to leap up to 25 m". XUnity toglie i numeri (`{{A}}`) e li rimette dopo; PatchSmith li protegge insieme all'unità attaccata, come `{{A}}s`.
  - **Traduttori in fila:** prima il traduttore locale, se è installato (con il modello Veloce, se c'è: la scheda video serve anche al gioco); poi il traduttore online che hai scelto (DeepL con la tua chiave, MyMemory); poi Google gratuito, se non è in pausa. Se hai scelto il servizio IA anche per le frasi incontrate mentre giochi (viene chiesto per ogni gioco), prende il posto dei primi due. Se uno non risponde o è in pausa si passa al successivo. Google passa dagli stessi limiti prudenti della traduzione: se dovrebbe aspettare più di un minuto, la frase resta per ora in originale. Dopo un errore di rete (o se DeepL chiede di aspettare) si riprova una volta sola dopo pochi secondi, poi si passa al traduttore successivo: XUnity non aspetta una risposta per minuti.
  - **Mai un errore per una frase difficile:** XUnity smette di chiedere traduzioni dopo 5 errori di fila. Se tutti i traduttori scartano una frase (per esempio perché la traduzione perde un `{{A}}` o è troppo lunga), PatchSmith riprova una volta i pezzi tra i numeri e risponde con la traduzione migliore, purché abbia tutti i `{{A}}` e sia in italiano; altrimenti risponde con l'originale. Queste risposte di ripiego non vanno nella memoria. L'errore arriva a XUnity solo se nessun traduttore è raggiungibile; mentre il gioco si chiude il traduttore non traduce più nulla.
  - **Diario delle frasi:** ogni frase chiesta mentre giochi finisce in `memory/<gioco>.richieste.jsonl`, una riga per frase con testo, esito (`ok`, `relaxed` = risposta di ripiego, `rejected` = lasciata in originale, `deferred`, `error`, `interrupted`), traduttore e motivo. Le frasi non `ok` sono quelle da ritradurre a gioco chiuso. Oltre i 2 MB il diario diventa `.richieste.jsonl.1`.
  - Come funziona: un piccolo plugin (`BepInEx/plugins/Patchsmith/Patchsmith.Servizio.dll`) avvia, all'apertura del gioco e senza finestre, `smith.py xunity-service` (i giochi preparati dalle versioni precedenti lo chiamano con il nome italiano, `servizio-xunity`, che funziona ancora).
    - Il servizio risponde solo su `127.0.0.1`, su una porta fissa per ogni gioco, ed è collegato a XUnity con `Endpoint=CustomTranslate`, senza il controllo anti-spam di XUnity (che spegnerebbe la traduzione quando compaiono molte frasi nuove insieme) e con testi fino a 2500 caratteri.
    - Il plugin viene compilato con `csc` di Windows usando le librerie del gioco stesso; il sorgente è `components/plugin/PatchsmithServizio.cs`.
    - Il comando è scritto in `BepInEx/config/patchsmith-servizio.cfg`. Se il Python indicato non c'è più (spostato o aggiornato), il plugin prova il Python di Windows (`py -3`). Com'è andato l'avvio lo scrive in `BepInEx/patchsmith-servizio-stato.txt`.
  - Avvia Ollama e carica il modello subito, così la prima frase non aspetta.
  - **Si chiude da solo** quando chiudi il gioco e libera la scheda video. Smette subito di ricevere frasi (così, se riapri il gioco, parte il traduttore nuovo); una frase che stava traducendo finisce e si salva prima della chiusura.
  - Registro: `components/ollama/servizio-xunity.log`.
  - La scelta resta nel profilo del gioco (`"live": "service"`): anche "Riapplica" rimette il traduttore di PatchSmith. Scrivendo a mano `"live": "google"` le frasi nuove le chiede XUnity da solo a Google.
  - Se il plugin non si può preparare (per esempio manca il compilatore C# di Windows), le frasi nuove le chiede XUnity da solo a Google, ma **mai mentre Google è in pausa**: allora restano in originale e la finestra finale lo dice.
- **Memoria condivisa:** la memoria del gioco, le traduzioni automatiche e la memoria comune le scrivono sia l'interfaccia sia il traduttore avviato dal gioco. Chi salva prende un lucchetto (`<file>.lock`), rilegge il file e aggiunge solo le sue modifiche: nessuno cancella le frasi dell'altro. Se il `.lock` per un attimo non si apre (un altro programma lo sta togliendo), si riprova invece di salvare senza lucchetto. Valgono le stesse regole per i testi con problemi (`problemi.json`) e per la provenienza della memoria comune. Un file rovinato a mano viene conservato in `<file>.illeggibile` prima di essere riscritto; i file `.tmp` lasciati da un salvataggio interrotto li toglie il traduttore all'avvio.
- **Traduzioni salvate:** `BepInEx/Translation/<lingua>/Text/_AutoGeneratedTranslations.txt` contiene righe `originale=traduzione`. "Correggi traduzioni" mostra queste righe insieme alla memoria del gioco e, salvando, sostituisce quelle corrette (a gioco chiuso); "Apri il file (avanzato)" apre questo file.
- **Lettere che i font non hanno:** PatchSmith accende in `BepInEx.cfg` la scrittura dei messaggi di Unity nel registro di BepInEx (`[Logging.Disk] WriteUnityLog = true`; nei giochi già installati lo fa il controllo dopo aver giocato). Lì TextMeshPro scrive ogni lettera che i font del gioco non hanno: dopo la partita PatchSmith la annota nel profilo e la sostituisce nelle righe della cache scritte da lui, e da allora la evitano anche la pre-traduzione e il traduttore delle frasi nuove (in memoria resta la traduzione vera).
- **Lettere senza una simile:** per russo, ucraino, greco, giapponese, cinese, coreano, thailandese, hindi, ebraico, arabo, vietnamita, turco, e per polacco, tedesco, francese, danese e norvegese (`ł`, `ß`, `œ`, `ø`), PatchSmith indica a XUnity un font di Windows (`FallbackFontTextMeshPro`: Segoe UI, Yu Gothic, Microsoft YaHei...), che TextMeshPro usa solo per le lettere che mancano nei font del gioco. Nel gioco non si copia niente. Nelle altre lingue gli accenti si sostituiscono come prima, così il testo resta tutto uguale. Un font scelto da te a mano resta. Serve un TextMeshPro capace di creare font durante il gioco: dove non lo è, XUnity lo scrive nel registro e le lettere si gestiscono come sopra. Per arabo, ebraico e hindi le lettere non bastano: vedi il punto seguente.
- **Traduzioni troppo lunghe per il loro spazio:** PatchSmith mette nel gioco un secondo plugin (`BepInEx/plugins/Patchsmith/Patchsmith.Writing.dll`, compilato come l'altro da `components/plugin/PatchsmithWriting.cs`, `PatchsmithTyping.cs` e `PatchsmithShaping.cs`), che vede ogni traduzione nel momento in cui XUnity la dà al componente di testo (patch Harmony sul metodo `SetTranslatedText` di XUnity). XUnity rimpicciolisce da solo un testo soltanto con il vecchio `UnityEngine.UI.Text`; con TextMesh Pro lo fa il plugin.
  - Un fotogramma dopo che il componente ha ricevuto la traduzione, misura l'originale e la traduzione con la funzione del componente stesso (`GetPreferredValues`), alla dimensione scelta dal gioco: a quel punto il gioco ha già deciso la dimensione delle lettere e ha allargato il suo riquadro, se segue il testo. Un componente ancora senza dimensioni si riguarda nei fotogrammi dopo (120 al massimo). Se l'originale stava nel suo rettangolo e la traduzione no, accende il ridimensionamento di TextMesh Pro (`enableAutoSizing`), dalla dimensione del gioco fino al 60%: il testo si rimpicciolisce solo di quanto serve.
  - Dove il gioco ridimensiona già il testo da solo ma si ferma troppo presto per la traduzione (visto in Megabonk), cambia solo il suo limite più basso, al 60% della dimensione più grande.
  - Quando il componente riceve un altro testo, prima torna la dimensione del gioco (o quella nuova, se nel frattempo il gioco ne ha scelta un'altra) e poi si misura di nuovo.
  - Mentre XUnity mostra i testi originali (ALT+T) non si misura niente.
  - Restano come sono: i testi che scorrono o divisi in pagine, e i rettangoli dove non stava nemmeno l'originale (molti giochi ne usano uno piccolissimo e lasciano uscire il testo).
  - Se il plugin non si può compilare il gioco viene tradotto lo stesso: lo dicono i dettagli del registro.
- **Dialoghi scritti una lettera alla volta:** molti giochi danno al componente di testo una lettera in più ogni pochi centesimi di secondo. XUnity chiede la traduzione di un testo che non cambia da un momento, e con il traduttore di PatchSmith quel momento è breve (0,1 secondi, `EnableShortDelay`), così i testi nuovi si traducono presto: un dialogo scritto più lentamente faceva tradurre "T", "Th", "The"… uno per uno. Lo stesso plugin (`PatchsmithTyping.cs`, una patch su `WaitForTextStablization` di XUnity) riconosce i componenti il cui testo cambia molte volte in un momento, e solo quelli aspettano 0,9 secondi, come fa XUnity da solo.
  - Un componente è uno di questi dopo due cambi a meno di 0,9 secondi l'uno dall'altro (un dialogo, per lettere o per parole; un contatore che scorre), e non lo è più dopo tre cambi più lenti. Dal primo dialogo in poi aspetta anche un testo che comincia con 3 lettere al massimo in un componente nuovo, e così un testo con lettere di un colore che non si vede (`<color=#00000000>`): alcuni giochi scrivono in questo modo.
  - I punti aggiunti alla fine ("Loading.", "Loading..") non contano: sono pochi testi, presto tutti tradotti.
  - Cambia solo l'attesa: ciò che è sullo schermo resta a XUnity. Una frase già tradotta compare nella tua lingua con la sua ultima lettera.
  - Se il plugin non è nel gioco, `EnableShortDelay` è spento: ogni testo aspetta 0,9 secondi.
- **Arabo, ebraico e hindi:** i componenti di testo di Unity disegnano i caratteri uno per uno, da sinistra a destra. Per queste lingue lo stesso plugin, compilato con una parte in più (`-define:SHAPING`), prepara anche ogni traduzione (patch pure su `SetText` e `TranslateOrQueueWebJob` di XUnity). La cache di XUnity e la memoria tengono i testi come si leggono, quindi "Correggi traduzioni" e i controlli non cambiano.
  - **Arabo:** ogni lettera prende la forma che ha in quel punto della parola (le forme di presentazione di Unicode, che Segoe UI e Arial hanno), e lam + alef diventano una lettera sola. I segni delle vocali si tolgono, come nella maggior parte dei testi.
  - **Ordine (arabo ed ebraico):** una versione breve dell'algoritmo bidirezionale di Unicode. I numeri con il loro segno o la loro unità (`+10%`, `12:30`, `10-20`) e le parole in lettere latine tengono la loro direzione, le parentesi si specchiano, i tag come `<color=red>` continuano a coprire le stesse lettere.
  - **TextMesh Pro** sa disegnare da destra a sinistra (`isRightToLeftText`), quindi anche le frasi lunghe vanno a capo nel verso giusto; l'impostazione torna com'era quando il gioco mostra un testo in un altro alfabeto. In quei componenti la crenatura si spegne (`enableKerning`): le lettere arabe di Segoe UI hanno coppie che spostano anche la lettera, e TextMesh Pro usa quel valore senza portarlo alla dimensione del font, quindi `ر`, `ز` e `و` finivano in mezzo a un'altra parola. Per il vecchio `UnityEngine.UI.Text` le righe le divide il plugin, con la larghezza del componente; per gli altri componenti (`TextMesh`, IMGUI) il testo si mette soltanto nell'ordine in cui viene disegnato.
  - **Hindi:** il segno della vocale `ि` va prima della sua consonante. I gruppi di consonanti restano separati, con il segno che li unisce (virama) in vista: per unirli servono le regole del font, che Unity non legge.
  - Un testo che il gioco mostra già nella lingua (dalle sue tabelle, o copiato da un altro componente) si prepara lo stesso, senza chiederne la traduzione.
  - I giochi IL2CPP tradotti nelle loro tabelle ricevono anche BepInEx e XUnity, solo per queste lingue; ritraducendo in un'altra lingua si tolgono. Nei giochi a 32 bit, o dove BepInEx 6 non può partire, si traducono solo le tabelle: PatchSmith lo dice prima di tradurre e nella finestra finale.
  - Il plugin scrive `Patchsmith writing: ready` nel registro di BepInEx: il controllo dopo aver giocato lo cerca.
- **XUnity più recente:** se nel gioco c'è quello di un PatchSmith precedente, "Analizza e traduci" ci mette quello di oggi (tutto o niente). Resta com'è se qualcuno ha cambiato i suoi file, o senza internet.
- **Controllo dopo aver giocato:** lo fa PatchSmith da solo all'apertura (vedi "Dopo aver giocato"). `python -I smith.py status <gioco>` legge `BepInEx/LogOutput.log` e dice se BepInEx e XUnity sono partiti (solo con "Chainloader startup complete": "Chainloader started" c'è anche quando il gioco si chiude subito dopo) e quante frasi sono state tradotte.
- **Versione:** il manifesto `patchsmith-unity.json` ricorda con quale versione di PatchSmith è stata scritta la configurazione (`patchsmith_version`, anche nei manifesti di Unreal e XNA e nelle informazioni dei file tradotti); il controllo dopo aver giocato aggiorna i giochi installati con una versione precedente. Le opzioni di prova di XUnity (`EnableTextPathLogging`, `EnableTranslationHelper`, `CopyToClipboard`) restano sempre spente.
- **Ripristino:**
  - toglie solo i file messi da PatchSmith e quelli creati da BepInEx/XUnity;
  - eventuali mod aggiunte da te restano al loro posto;
  - prima di togliere tutto salva le traduzioni nella memoria (`memory/<gioco>.unity/`), che tornano con "Analizza e traduci".
- **Sicurezza:**
  - non installa se il gioco è aperto, se c'è già un altro loader di mod o se c'è un anti-cheat;
  - tutto ciò che aggiunge è elencato, con le impronte, in `patchsmith-unity.json`;
  - se l'installazione si interrompe, viene annullata.

## Giochi Unreal Engine 4

Per i giochi Unreal (UE4, archivi `.pak` classici) PatchSmith **non modifica i file del gioco** e non scarica nulla.

- **Testi:** legge in sola lettura i `.pak` del gioco e trova i file di localizzazione `.locres` della lingua originale. La lingua viene dal file `.locmeta` (anche se sta in un altro pak), per esempio `DDS/Content/Localization/Game/en/Game.locres`. Valgono anche i pak piccoli "montati" in una cartella più profonda (in Remnant `pakchunk1` parte da `Remnant/Content/`): il pak di patch usa sempre i percorsi completi.
- **Lingue regionali:** se il `.locmeta` dice `en` e nei pak ci sono solo `en-US` e `en-GB`, PatchSmith traduce `en-US` (poi `en-GB`, poi le altre; lo stesso per le altre lingue: `fr-FR` prima di `fr-CA`). Le altre regioni con le stesse chiavi ricevono la stessa traduzione, perché quale viene caricata dipende dal PC; una regione con chiavi diverse resta com'è. Se la lingua nativa nei pak non c'è proprio, si traduce il `.locres` inglese.
- **Quale lingua si sostituisce:** quella scelta in "Da", se il gioco ce l'ha. Con "Rileva automaticamente", in un gioco la cui lingua nativa non è l'inglese: l'inglese, se i suoi `.locres` hanno almeno il 90% dei testi nativi (e non ne sono per lo più una copia), altrimenti la lingua nativa. Unreal avvia un gioco in inglese quando non ha la lingua del PC. La finestra finale dice quale lingua scegliere; la scelta resta nel profilo (`replaced_language`) e in `patchsmith-unreal.json` (`culture`).
- **Traduzione:** traduce le frasi con il traduttore scelto, proteggendo:
  - segnaposto come `{count}`;
  - tag di stile come `<Bold>…</>`;
  - separatori come `;-;`.
- **Font:** le lettere che le traduzioni ufficiali del gioco in lingue latine usano, il font le sa disegnare; se ne usano di accentate, il font ha tutte le lettere accentate comuni (anche `ì` e `ò`). Un carattere che nessuna lingua del gioco usa diventa il più simile (`—` → `-`); se non si può (per esempio `★`) la frase resta in originale, va nell'elenco "Non scritte nel gioco" e alla prossima traduzione PatchSmith la rifà senza. Senza traduzioni ufficiali con lettere accentate non c'è nessun limite. Su Dungeon Defenders: Awakened (francese, tedesco, spagnolo, portoghese) non cambia nulla.
- **Pak di patch:** scrive un pak nuovo, `Content/Paks/zz_Patchsmith_<lingua>_999_P.pak`, con i `.locres` tradotti **allo stesso percorso** degli originali. Il suffisso `_P` e il numero alto fanno sì che Unreal lo carichi con priorità più alta di tutti gli altri, comprese le patch ufficiali. Il gioco mostra quindi la traduzione al posto dell'inglese.
  - Come Unreal, PatchSmith dà alle patch (`_P`) la precedenza sugli altri pak e le ordina per numero: `_10_P` vince su `_2_P`.
  - **Nel gioco deve essere selezionata la lingua sostituita**, di solito English.
- **Verifiche:**
  - il `.locres` tradotto viene riletto e deve avere chiavi e intestazione identiche all'originale;
  - il pak scritto viene riletto e deve contenere esattamente i file previsti.
  - Il pak viene scritto prima con un nome temporaneo e messo al suo posto solo alla fine, quindi un'interruzione si annulla sempre con "Ripristina originali".
- **Ripristino:** toglie solo il pak aggiunto, se la sua impronta corrisponde a quella elencata in `patchsmith-unreal.json`. I pak originali non sono mai stati toccati.
- **Gioco senza `.locres`** (o con quelli vuoti o quasi: meno di 500 testi): ogni testo di Unreal ha uno spazio dei nomi e una chiave, e durante il gioco il motore cerca la traduzione nei `.locres` delle cartelle elencate nelle impostazioni del gioco (`LocalizationPaths`; Unreal stesso elenca `<Progetto>/Content/Localization/Game`), anche quando il gioco quella cartella non l'ha mai creata. Quindi PatchSmith:
  - legge gli asset dei pak e dei contenitori IoStore, senza mai modificarli, e raccoglie spazio dei nomi, chiave e testo originale da widget, tabelle di dati, tabelle di stringhe e codice dei Blueprint (`unreal_assets.py`, `unreal_iostore.py`);
  - mette nel pak di patch un `.locres` con le traduzioni e il `.locmeta` che al gioco manca (`unreal_texts.py`). La lingua da tenere nel gioco resta quella originale.
  - Restano nella lingua originale: i testi senza chiave o fissati dallo sviluppatore (Unreal non li cerca mai; PatchSmith li conta), i nomi delle enumerazioni (un Blueprint può confrontarli), quello che sembra un identificativo o una nota degli sviluppatori, i testi del motore, quelli scritti nel programma del gioco (`.exe`).
  - Se l'unica cartella delle impostazioni del gioco ha già un `.locres` con pochi testi, il pak di patch ha lo stesso file con le sue voci (e le loro impronte) più i testi degli asset. Se gli altri testi non si possono tradurre, o alcuni archivi non si leggono, l'esito è "installata in parte", con il motivo.
  - Rifiutati con il motivo: un gioco che tiene i testi come semplici stringhe in un formato suo (The Devil in Me), uno senza `.locres` le cui impostazioni non prevedono cartelle per le traduzioni, uno quasi senza testi, i contenitori cifrati.
  - Con un gioco grande la lettura va da pochi secondi a qualche minuto; mostra a che punto è e si può interrompere. Quello che trova è salvato in `memory/unreal/` e riusato finché gli archivi del gioco restano gli stessi (si confrontano dimensioni e indici).
  - Se i `.locres` ci sono ma fuori dagli archivi, o se alcuni archivi non si leggono, PatchSmith lo dice. Un pak che non si riesce a leggere si salta, senza fermare la ricerca negli altri.
- **Aggiornamenti:** `status` segnala se il gioco è stato aggiornato. In quel caso premi "Analizza e traduci": vengono tradotte solo le frasi nuove.
- **Sicurezza:** non installa se il gioco è aperto, se c'è un anti-cheat o se i pak sono firmati (`.sig`), perché un pak aggiunto verrebbe rifiutato.
- **Unreal 4.26+ e 5:** si leggono i pak versione 10–12 (voci codificate e indice delle cartelle), e il pak di patch si scrive nella stessa versione del pak del gioco. La versione 12 (versioni recenti di Unreal 5) è come la 11, ma i nomi dei file nell'indice delle cartelle sono in UTF-8 e senza terminatore. Nei giochi UE5 con IoStore (`.utoc`/`.ucas`) i `.locres` restano nel `.pak`, quindi si traducono allo stesso modo.
- **Unreal 5.6+ con IoStore:** queste versioni rifiutano un `.pak` senza il suo contenitore (`.utoc` e `.ucas`), anche quando il pak ha solo file che in un contenitore non vanno mai, come i `.locres`. PatchSmith le riconosce dal testo `utoc not found` nel programma del gioco, insieme ai file `.utoc`, e accanto al suo pak scrive un **contenitore vuoto** con lo stesso nome, nella stessa versione di quelli del gioco (per saperla legge il più piccolo). Il contenitore ha solo l'elenco dei suoi pacchetti, senza nessun pacchetto, quindi non cambia altro nel gioco. "Ripristina originali" toglie i tre file. Se i contenitori del gioco hanno una versione che PatchSmith non conosce, o sono firmati, scrive solo il pak e prima di partire dice che il gioco potrebbe ignorarlo. I giochi compilati a moduli (il motore in DLL separate) non vengono riconosciuti.
- **Oodle:** molti di questi giochi comprimono i file con Oodle (Kraken, Mermaid, Selkie, Leviathan). PatchSmith li legge da solo: `oodle_reader.py` è una riscrittura in Python di [lztans](https://github.com/patodois/lztans) (licenza MIT), scritto dal suo autore a partire da una descrizione del formato. Non serve la libreria Oodle, che è proprietaria: PatchSmith non la cerca e non la scarica. Un `.locres` richiede meno di un secondo; per leggere tutti gli asset di un gioco grande (gigabyte) il lavoro è diviso fra al massimo 8 processori, e ci vogliono un minuto o due. Il pak scritto non è compresso.
- **Limiti:**
  - pak versione 3–12 (Unreal 4.x e 5) non cifrati, con file non compressi, zlib o Oodle;
  - i pak cifrati non sono gestiti;
  - le scritte disegnate nelle texture e i testi che Unreal non cerca mai (vedi "Gioco senza `.locres`") restano in originale.

## Giochi XNA / FNA / MonoGame (.NET)

Molti giochi .NET tengono i testi in **risorse .NET**. La versione originale sta dentro l'eseguibile (per esempio `RogueCastle.Resources.LocStrings.resources` in `RogueLegacy.exe`). Accanto c'è un "assembly satellite" per ogni lingua: `de/RogueLegacy.resources.dll`, `fr/...` e così via. Quando il gioco chiede una lingua, .NET cerca prima il suo satellite.

PatchSmith **non modifica i file del gioco** e non scarica nulla:
1. **Lettura:** legge in sola lettura le risorse dall'eseguibile. Il lettore .NET e il lettore dei font XNB sono scritti in Python.
2. **Traduzione:** traduce i testi proteggendo segnaposto e codici come `{0}`, `[x]`, `[Input:12]`, `[Button:LeftStick]` e `\n`.
3. **Font:** in XNA un carattere che manca nel font **fa andare in crash il gioco**. PatchSmith legge i font del gioco (`Content/**/*.xnb`) e usa solo i caratteri che tutti i font di testo sanno disegnare.
   - Se mancano le lettere accentate, l'accento diventa un apostrofo: `è` diventa `e'`, `perché` diventa `perche'`.
   - Virgolette e puntini "tipografici" diventano quelli semplici.
   - Le frasi impossibili da adattare restano in originale.
4. **Satelliti:** crea **nuovi** satelliti, per esempio `en/RogueLegacy.resources.dll` e `it/RogueLegacy.resources.dll`. Li compila con il compilatore C# che c'è in ogni Windows, quello di .NET Framework, e li verifica rileggendoli.
   - Il satellite della lingua originale (`en`) serve ai giochi che scelgono la lingua dal menu.
   - Quello della lingua di arrivo (`it`) serve ai giochi che seguono la lingua di Windows. Per il portoghese brasiliano e lo spagnolo latinoamericano è `pt` ed `es`, dove .NET cerca per ogni regione che non ha un satellite suo; se il gioco lo ha già, quello regionale (`pt-BR`, `es-419`).
5. **Ripristino:** toglie solo i satelliti **creati da PatchSmith**, che riconosce da un marcatore interno. Funziona anche se il manifesto `patchsmith-xna.json` si è perso, e i file del gioco non vengono mai toccati.
   - Se il gioco ha già la lingua di arrivo (una traduzione ufficiale), PatchSmith non traduce e dice di sceglierla nel menu del gioco.
   - Se un font `.xnb` non si riesce a leggere (per esempio è compresso), per sicurezza usa solo caratteri ASCII.
6. **Aggiornamenti:** `status` segnala se il gioco è stato aggiornato.

**Nel gioco deve essere selezionata la lingua originale**, di solito English.

**Limiti:**
- serve un gioco con risorse .NET localizzate (con almeno un satellite). Senza, PatchSmith cerca i file di testo del gioco (JSON, tabelle CSV) e propone la traduzione sperimentale: anche lì le traduzioni si adattano ai font XNB del gioco, perché un carattere mancante lo farebbe chiudere;
- i testi scritti direttamente nel codice e i testi in formati di dati propri del gioco restano in originale;
- gli assembly firmati con nome sicuro non sono ancora gestiti.

## Giochi GameMaker

Molti giochi GameMaker leggono i testi da **file di localizzazione** accanto all'eseguibile, uno per lingua. Per esempio, in Dokimon ci sono `Localization/english_ui.txt` e `Localization/french/ui.txt`.

PatchSmith:
1. **Trova i file** della lingua originale. La lingua la riconosce dal percorso (`english_`, `french/`, `en/`…). I file delle altre lingue non vengono toccati.
2. **Legge il formato "a righe con id"** e riconosce da solo i due tipi di file:
   - **a righe:** `0 Fight`, `5  do next?`. Lo spazio dopo il numero fa parte del testo: serve per attaccarlo a un nome;
   - **a blocchi:** una riga con il solo numero, poi una riga per riquadro di dialogo, chiusa da una riga con `.`. Una voce può avere più sezioni, per esempio prima e dopo una lotta.

   I commenti `//`, i numeri, le righe vuote, i `.` e gli a capo (CRLF o LF) restano **identici byte per byte**. Le righe anomale dei file originali non si toccano.
3. **Traduzione:** traduce proteggendo codici come `/name/` (il nome del giocatore), `/n/` (a capo) e `/region/`. I dialoghi su più righe mantengono lo stesso numero di riquadri.
4. **Font:** in GameMaker un carattere che il font non ha **compare come un quadratino** (▯). PatchSmith legge i font dentro `data.win`, in sola lettura, e adatta i caratteri. Per l'italiano: se il font ha l'accento acuto ma non il grave, `ì` diventa `í`, `ò` diventa `ó` e `ù` diventa `ú` (così, può, più → cosí, puó, piú); altrimenti diventano apostrofi. Non contano i font usati solo per altre lingue, cioè quelli con soprattutto un'altra scrittura (un font coreano, o uno giapponese con qualche lettera come `ç ê ñ`: più di 10 volte i caratteri dell'altra scrittura rispetto alle lettere accentate), né i font di ripiego delle librerie (`scribble_fallback_font`, solo ASCII), né quelli che non hanno nessuna delle lettere accentate delle traduzioni ufficiali del gioco (per esempio il font della chat). Un font con qualche lettera accentata invece conta: può essere proprio quello dei testi inglesi (in Another Door un font ha solo le `Á ç é ô` che usa il file inglese), quindi lì `è` diventa `e'`. Se un font non si riesce a leggere, PatchSmith usa solo caratteri ASCII.
   - **Controlli sulle singole traduzioni**, secondo come questi giochi leggono i file:
     - una `/` in più verrebbe presa per l'inizio di un codice e cancellerebbe il resto della riga, quindi diventa `-` (Attiva/disattiva → Attiva-disattiva);
     - i codici devono essere gli stessi dell'originale, e un codice che finisce la riga viene chiuso con uno spazio;
     - una riga di dialogo non può cominciare con un numero diverso dall'originale, perché il gioco la scambierebbe per un'altra voce;
     - una riga non può diventare vuota né trasformarsi nel `.` di chiusura.

     Una traduzione che non supera i controlli resta in originale, senza bloccare le altre.
5. **Scrittura sicura:** come per i giochi web, l'originale va accanto come `*.patchsmith-originale` con le impronte. Dopo la scrittura il file viene riletto e la struttura deve essere identica. "Ripristina originali" rimette tutto byte per byte.

**Nel gioco resta selezionata la lingua originale**, di solito English, tranne quando la traduzione diventa una lingua nuova (vedi sotto). Se il gioco ha già la lingua di arrivo, PatchSmith non traduce e dice di sceglierla nel menu.

Se modifichi a mano un file già tradotto, PatchSmith se ne accorge: non lo scambia per un aggiornamento del gioco, quindi l'originale inglese non si perde. Per correggere una traduzione usa "Correggi traduzioni".

**File di localizzazione JSON.** Alcuni giochi, per esempio Forager, usano un dizionario per lingua (`local/english.json`, `local/french.json`…). Altri hanno il codice della lingua attaccato al nome (Another Door: `localization/stringsEN.json`, `stringsIT.json`, `stringsJP.json`, `stringsBR.json`), i testi divisi in sezioni (`"menu": {"_play": "Play"}`), commenti `//` e la virgola dopo l'ultima voce: PatchSmith li riconosce tutti, e riscrive il file cambiando solo le frasi tradotte (commenti e impaginazione restano identici byte per byte). PatchSmith:
- **Traduce solo il file della lingua originale.** Gli altri sono le traduzioni ufficiali del gioco e restano intatti. Un file di lingua che non si riesce a leggere viene scritto nel registro.
- **Ogni valore è un testo dell'interfaccia,** anche una parola sola ("wood"). Restano fuori solo gli identificativi rimasti al posto di un testo mancante (`Structure.NuclearFurnace`).
- **Riconosce le convenzioni del gioco** confrontando le traduzioni ufficiali, e le rispetta:
  - **a capo scritti con un segno** (in Forager `*`: `iron*ore`): si traduce la frase intera, poi gli a capo vengono rimessi in punti bilanciati tra le parole, nello stesso numero o meno (`minerale di*ferro`);
  - **paragrafi** (`**`) e **simbolo a inizio paragrafo** (in Forager la `U `): restano al loro posto;
  - **frasi spezzate da un paragrafo** (`U items discarded from your**inventory are instantly**sold instead`): un pezzo senza simbolo, che comincia in minuscolo dopo un pezzo senza punteggiatura finale, continua la frase (se il pezzo prima è una voce d'elenco o ha almeno tre parole: un titolo come `Controls**move with WASD` resta a sé). Si traduce la frase intera e poi la si rimette sulle stesse righe. In Forager sono 42 casi, e le traduzioni ufficiali li riuniscono quasi tutti allo stesso modo;
  - **segnaposto** come `{game mode}`: protetti.
- **Font:** per decidere quali caratteri si possono usare, guarda i font che le traduzioni ufficiali usano davvero. Quelli solo ASCII, come la chat o i numeri, non contano.
- **Lingua nuova invece di sostituire l'originale.** Se il gioco carica da solo tutti i file della cartella delle lingue (PatchSmith cerca la maschera, es. `local/*.json`, tra le stringhe del gioco o nell'eseguibile), la traduzione diventa un file in più, `local/italiano.json`, e l'inglese resta intatto. Serve davvero: in Forager, con la lingua English, i pulsanti del menu principale sono immagini con la scritta inglese già disegnata, e il testo tradotto si vede solo con un'altra lingua.
  - Se il gioco ha già salvato le sue opzioni (Forager: `%LOCALAPPDATA%\Forager\config.txt`), PatchSmith imposta lì la lingua nuova, così il gioco parte già tradotto. Lo fa solo a gioco chiuso, solo se la lingua compare in un unico punto, con una copia di sicurezza in `save-backups/` e toccando solo quel valore. Altrimenti nel gioco si sceglie "italiano" in Opzioni > Lingua.
  - Anche "Riapplica" imposta la lingua aggiunta. Se nel frattempo nel gioco hai scelto un'altra lingua, PatchSmith la lascia.
  - "Ripristina originali" rimette nelle opzioni la lingua di prima, poi toglie la lingua aggiunta. Lo fa solo se è stato PatchSmith a impostarla per quella cartella: le opzioni stanno in `%LOCALAPPDATA%` con il nome del gioco, quindi una copia del gioco le condivide con quello vero.
  - Un file con lo stesso nome che non è di PatchSmith, per esempio una traduzione amatoriale o un `italiano.json` ufficiale arrivato con un aggiornamento, non viene mai sovrascritto né cancellato.
  - Una lingua aggiunta corretta a mano, prima di essere riscritta o tolta, viene messa da parte come `<file>.patchsmith-modificato`, che il gioco non carica. Per correggere una traduzione conviene comunque usare "Correggi traduzioni".
- **Giochi scritti in minuscolo, con le maiuscole come icone.** Forager disegna il testo con un **font a immagini** (una lettera per fotogramma di uno sprite). Le minuscole sembrano maiuscole a blocchi, e le poche maiuscole del font sono icone: `H` il cuore, `EP` la "XP" gialla, `U` il punto elenco, `C` la moneta. PatchSmith:
  - trova la mappa dei caratteri del font a immagini (nel gioco o nell'eseguibile, quando è compilato YYC);
  - riconosce lo stile dai testi: quasi nessuna parola con maiuscole e minuscole insieme;
  - protegge le icone dell'originale (`EP`, `H`) come i segnaposto;
  - scrive la traduzione tutta in minuscolo, tranne le icone e i segnaposto (prima `mostra*FPS:` si vedeva "MOSTRA / P" con la P gialla);
  - adatta i caratteri che il font non ha: `ì` diventa `í`, `ò` diventa `ó`, `"` diventa `'`, `;` diventa `,`.

  I testi con le maiuscole normali, per esempio i messaggi di sistema, restano come li scrive il traduttore e usano i caratteri dei font normali del gioco: il gioco li disegna con quelli, non con il font a immagini.
- **Spazio delle righe.** Per ogni testo PatchSmith guarda la riga più lunga e il numero di righe dell'originale e delle traduzioni ufficiali con lo stesso font. Se una riga tradotta esce da quello spazio, gli a capo si ridistribuiscono tra le parole, aggiungendo righe solo fin dove le versioni del gioco ne hanno (`vsync:` diventa `sincronizzazione*verticale:`, come il francese `synchro*verticale :`).
  - Un'etichetta corta che non ci sta resta com'è se almeno due traduzioni ufficiali la lasciano uguale all'originale (`vsync:`, `extras`).
  - Le etichette di una riga più lunghe di tutte le versioni del gioco, con il traduttore locale, si chiedono più corte una volta, con quel numero di caratteri (vedi "Lettere che i font non hanno ed etichette troppo lunghe").
  - I testi che restano troppo lunghi vengono elencati nel registro (con il testo inglese), da accorciare con "Correggi traduzioni": sono nell'elenco "Troppo lunghi", e mentre scrivi la finestra dice quanto spazio c'è.

**Tabelle CSV con una colonna per lingua.** Alcuni giochi tengono tutti i testi in una tabella (Megaloot: `translations.csv`, con `id,english,french,german,...,koreana,schinese,tchinese`). PatchSmith:
- riconosce le colonne dal nome della lingua o dal codice (`english`, `en`, `English (US)`, `koreana`, `schinese`, `textEN`…) e vuole una colonna che non è una lingua, la chiave (per esempio `id`): senza, il gioco potrebbe cercare i testi proprio con il loro valore inglese, e la tabella non si tocca;
- traduce la colonna della lingua originale al suo posto: nel gioco resta selezionata quella lingua. Una colonna italiana già piena è la traduzione ufficiale (una colonna vuota no: è una lingua prevista ma non tradotta);
- riscrive solo le celle tradotte: separatore (`,` `;` o tab), virgolette, BOM e a capo restano come li ha scritti il gioco, e il file si rilegge per controllo. Molti giochi leggono la tabella dividendo le righe sulle virgole (in Megaloot nessun testo inglese ha una virgola, al suo posto c'è `;`): se la tabella non usa le virgolette alla maniera dei CSV, nelle traduzioni `,` diventa `;` e `"` diventa `'`, come fanno i testi del gioco. Una traduzione con un a capo in più resta in originale;
- si salta un `.csv` con accanto il suo `.csv.import` (sorgente di Godot: il gioco usa il file compilato).

**Testi nel codice (`data.win`).** Se il gioco non ha file di testo, i suoi testi sono scritti nel codice. Nei giochi compilati per la macchina virtuale di GameMaker (VM) sono nel blocco `STRG` di `data.win`, insieme ai nomi di variabili e risorse, alle chiavi dei salvataggi e ai nomi dei file: cambiare uno di quelli rompe il gioco. PatchSmith (`gamemaker_code.py`):
1. **Legge il codice** (`CODE`, versioni 15, 16 e 17 del bytecode: GameMaker Studio 1.4 e GameMaker 2, fino alle versioni del 2024) e controlla quello che legge: le istruzioni devono riempire esattamente ogni pezzo di codice, e la catena degli usi di ogni variabile e funzione deve finire con il suo nome. Se qualcosa non torna, il gioco non si tocca.
2. **Segue ogni testo** istruzione per istruzione, simulando la pila: attraverso variabili, parametri e risultati degli script, liste, mappe, funzioni tenute in una variabile e funzioni che uniscono o tagliano i testi, fino a dove finisce.
3. **Sceglie:** un testo si traduce se arriva a una funzione che lo disegna o lo mostra (`draw_text…`, `show_message…`, `scribble`), o se è chiaramente una frase e non gli succede altro. Resta com'è se in un punto qualsiasi del gioco è confrontato con un altro, usato come chiave, cercato dentro altri testi, dato a una funzione che non si sa innocua (file, salvataggi, Steam, rete…), se è anche il nome di qualcosa nel gioco, o se il codice intorno non si è potuto seguire. Lo stesso testo scritto in due punti conta come uno solo. Nel dubbio resta in originale: meglio una riga non tradotta che un gioco rotto.
4. **Scrive** le traduzioni alla fine del file, dentro l'ultimo blocco, e cambia solo il loro posto nell'elenco di `STRG` (il codice indica un testo con la sua posizione lì, i nomi puntano direttamente alla stringa): nient'altro si sposta. Poi il file viene riletto: ogni altro byte deve essere uguale a prima.

Le parole che il codice sostituisce nei testi (`@name@`) sono protette come i segnaposto, i segni che cerca (per esempio `|`) devono esserci tante volte quante nell'originale, e `#` vale come a capo dove lo fa il gioco (GameMaker Studio 1, `string_hash_to_newline`). Font, backup, "Ripristina originali", "Riapplica" e aggiornamenti del gioco funzionano come per i file di testo. Se alcuni testi che il giocatore potrebbe vedere restano nella lingua originale, l'esito è "Traduzione installata in parte" e lo dice; nel registro c'è quanti sono, e perché.

Non si traducono: i giochi compilati con **YYC** (i testi sono nell'eseguibile) e le versioni del codice che non superano i controlli. Non ci sono a capo da adattare: una traduzione molto più lunga dell'originale può uscire dal suo spazio, e si accorcia con "Correggi traduzioni".

**Senza file di lingua riconosciuti,** se ci sono altri file con del testo, PatchSmith propone la loro traduzione sperimentale (vedi "Come funziona"): il profilo ricorda che il gioco è GameMaker, quindi anche lì le traduzioni si adattano ai font del gioco e le etichette di una parola dei file `{chiave: testo}` si traducono.

**Limiti:**
- l'italiano è più lungo dell'inglese: alcuni testi possono uscire un po' dal loro spazio (il registro li elenca);
- se i file di testo hanno meno di 300 testi, e il codice (`data.win`) ne ha almeno altri 50 e non meno dei file, si traducono tutti e due. Con più testi nei file, i pochi nel codice restano in originale, come tutti i testi nel codice di un gioco compilato con YYC;
- altri formati di localizzazione (INI, file JSON in UTF-16) non sono ancora gestiti.

## Giochi Ren'Py

`patchsmith/adapter_renpy.py`. Per le visual novel fatte con **Ren'Py 6.18 o più recente** (2014). La traduzione è fatta **solo di file nuovi**: PatchSmith non modifica, non sostituisce e non sposta nessun file del gioco.

**Che cosa legge:**
- gli script `.rpy` e `.rpyc`, sciolti in `game/` o dentro gli archivi `.rpa` (RPA-3.0 e RPA-2.0). Come nel motore, i file sciolti contano più degli archivi. Se ci sono sia un `.rpyc` sia il suo `.rpy`, controlla con l'impronta scritta nel `.rpyc` che uno sia stato fatto dall'altro (dalla 8.4 il motore ci aggiunge un segno suo, che si legge da `renpy/script.py`): se è così legge il `.rpyc`, che è quello che il gioco esegue, altrimenti il `.rpy`;
- un `.rpyc` contiene oggetti Python (*pickle*), un formato che aperto nel modo normale può eseguire qualsiasi programma. PatchSmith lo legge con un lettore suo che non esegue mai nulla: le classi del motore diventano contenitori vuoti, e qualsiasi altro nome (`os.system`, `eval`...) ferma la lettura. Prima guarda le operazioni scritte nel file, senza eseguirle: bastano dieci byte per chiedere 32 GB di memoria, e un file così si rifiuta subito. Lo stesso per l'indice degli archivi;
- la versione del motore, da `renpy/vc_version.py` o `renpy/__init__.py`. Se non la capisce, o è più vecchia della 6.18, non aggiunge nulla.

**Quali testi:** dialoghi, scelte e domande dei menu, testi segnati dallo sviluppatore (`_("...")`, `__("...")`, `_p("""...""")`), testi, pulsanti, etichette e suggerimenti delle schermate, nomi dei personaggi solo se segnati, e i menu propri di Ren'Py ("Are you sure you want to quit?"). Restano fuori il codice, i nomi dei file (anche quelli segnati per le immagini e le voci di ogni lingua), gli indirizzi web, il titolo del gioco e i nomi delle lingue. I nomi di giorni e mesi nelle date dei salvataggi (`{#weekday_short}Sun`, `{#month}March`) li dà Windows, non il traduttore: da soli sono anche il sole e una marcia. Nella schermata d'aiuto che Ren'Py mette in ogni gioco, Enter, Esc e Tab restano come sono scritti sulla tastiera, e al traduttore locale si dice che cosa sono le altre etichette (un tasto, il mouse, il salvataggio rapido); queste parole non vanno nella memoria condivisa tra i giochi.

**Che cosa scrive** in `game/patchsmith/` (accanto agli script del gioco):
- `patchsmith_texts_01.rpy`, `_02`... con le coppie nel formato proprio di Ren'Py, `translate patchsmith_it strings:` con `old` e `new`. Ogni testo compare una volta sola, perché Ren'Py si ferma con un errore se ne trova uno ripetuto;
- `patchsmith_start.rpy`, che all'avvio del gioco mette quelle coppie al posto della lingua originale. La lingua scelta dal giocatore non cambia, e le altre lingue del gioco restano come sono nel suo menu, dove quella di PatchSmith non compare: **la lingua da scegliere è quella originale**. Se il gioco ha un menu della lingua, alla fine PatchSmith la nomina. Alcuni giochi sono scritti in una lingua e partono in un'altra (`config.default_language`, `config.language` o la lingua di Windows): anche quella lascia il posto, testi e dialoghi, così la traduzione si vede senza cambiare niente. Lo stesso quando l'autore ha chiamato per nome la lingua del gioco (`"english"` senza una cartella di traduzioni), perché il motore allora non cerca più tra i testi dell'originale. In un gioco senza menu della lingua lasciano il posto tutte le sue lingue. La preferenza del giocatore non si scrive mai;
- `patchsmith-renpy.json`, nella cartella del gioco, con l'elenco dei file aggiunti e le loro impronte.

I testi si scrivono come li cerca il motore: `%%` diventa `%`, `extend` ripete la battuta di prima (anche quando sta in una delle strade di un `if`), più domande di un menu diventano un testo solo.

Se qualcosa resta nella lingua originale (script che non si riescono a leggere, archivi lasciati chiusi, dialoghi con le vecchie variabili) l'esito è "Traduzione installata in parte", con il motivo.

**Sicurezza:** una traduzione che ha perso, aggiunto o spostato una `[variabile]`, un `{codice}` o un `%d` dell'originale resta fuori e quel testo rimane nella lingua originale: in Ren'Py un codice sbagliato ferma il gioco. Prima di scrivere, i file si rileggono con il lettore di PatchSmith e si confrontano con le traduzioni; se qualcosa non torna, non si scrive nulla. Un font senza la maggior parte delle lettere dei testi del gioco (icone, simboli) non conta.

**Lettere che mancano nei font del gioco.** Una lettera accentata si sostituisce come negli altri motori (`è` → `e'`, `ą` → `a`), così il testo mantiene un solo aspetto. Se una lettera della traduzione non ha un sostituto (cirillico, greco, giapponese, cinese, coreano, thai, hindi, ebraico, arabo, ma anche la `ł` polacca o la `ß` tedesca), PatchSmith tiene le lettere vere in tutto il gioco e fa disegnare quelle che mancano con un altro font:
- prima quello del motore (`DejaVuSans`, già dentro ogni gioco: latino, cirillico, greco, ebraico, arabo), altrimenti un font di Windows (Yu Gothic, Meiryo, MS Gothic, YaHei, JhengHei, Malgun, Leelawadee, Nirmala, Segoe UI...). La scelta si fa leggendo quali caratteri ha davvero ogni file. Da Ren'Py 8.5 in poi `DejaVuSans` è compresso come `.woff2`, che Python non sa leggere: i suoi caratteri sono scritti in PatchSmith;
- **nessun font si copia o si scarica.** `patchsmith_start.rpy` dà al motore il file dalla cartella di Windows, con il punto previsto dal motore per aprire i file (`config.file_open_callback`; quello del gioco, se c'è, continua a funzionare);
- la scelta è lettera per lettera. Il motore divide ogni testo in pezzi con un solo font (`TextSegment.subsegment`, che usa anche per i suoi gruppi di font): lo stesso script li divide ancora, e cambiano font solo le lettere che a quel font mancano. La tabella di ciò che manca a ogni font del gioco si prepara quando si aggiunge la traduzione. I font fuori dalla tabella e quelli fatti di immagini non si toccano;
- se il font non c'è sul PC dove si gioca, o il motore è fatto in un altro modo, lo script non cambia nulla: il gioco parte nella lingua originale;
- il thai non ha spazi fra le parole e il motore non le divide: prima delle vocali che aprono sempre una sillaba si aggiunge uno spazio di larghezza zero, così una frase lunga resta nel suo riquadro.

Se nessun font ha le lettere, o nei file del motore del gioco non si vedono quei due punti, PatchSmith dice che i font non hanno le lettere e non aggiunge nulla. È stato visto in Ren'Py 8.6.2 su The Question con un font di sole lettere latine, in giapponese, cinese semplificato, coreano, russo, thai, hindi, arabo, ebraico, polacco e vietnamita. Limiti: le lettere aggiunte possono sembrare più spesse o più sottili di quelle del gioco; nei motori più vecchi le forme di hindi e arabo dipendono da ciò che sa fare quella versione.

**Traduzione già nel gioco:** una lingua in `tl/` conta come ufficiale solo se almeno un quarto dei dialoghi è davvero tradotto. Il launcher di Ren'Py crea anche cartelle vuote, o con i soli menu del motore.

**Ripristina originali** toglie i file aggiunti, anche i `.rpyc` che Ren'Py ne ricava al primo avvio, e la cartella. Uno script cambiato a mano resta. Se l'elenco dei file aggiunti è perso o rovinato, si riconoscono dal nome e dalla prima riga. Tradurre di nuovo li sostituisce tutti, anche quelli cambiati a mano: un testo in due file fermerebbe il gioco.

**Limiti:**
- gli script cifrati e gli archivi in un formato proprio dello sviluppatore si rifiutano: PatchSmith non aggira le protezioni;
- i dialoghi con le vecchie variabili `%(nome)s` e i testi composti dal codice mentre si gioca restano nella lingua originale, e così i testi disegnati nelle immagini;
- la copia per macOS (`*.app`) non si tocca;
- il formato viene dal codice sorgente del motore (dalla 6.18.3 alla 8.6.2). È stato provato nel motore stesso con i due giochi compresi nel kit di Ren'Py 8.6.2, The Question e il tutorial (con i sorgenti, solo compilati e chiusi in un `.rpa`): il controllo di Ren'Py (`lint`) e le prove che percorrono quei giochi danno gli stessi risultati di prima della traduzione, ogni testo disegnato a schermo è tradotto tranne i titoli e i nomi delle lingue, e le altre lingue del menu funzionano come prima. `lint` aggiunge una nota sulla priorità di avvio di `patchsmith_start.rpy` (1999): è voluta, per venire dopo gli script del gioco, e la guarda solo quel rapporto.

## Giochi RPG Maker MV e MZ

Questi giochi girano in una finestra del browser e tengono tutto in file JSON: `www/data/` in MV, `data/` in MZ. Accanto ai dialoghi però ci sono i nomi di immagini e suoni, gli script e i comandi dei plugin: cambiarne uno può bloccare il gioco. Perciò PatchSmith (`patchsmith/adapter_rpgmaker.py`) non tira a indovinare: traduce solo i campi e i comandi degli eventi che sa essere testo per il giocatore.

| Tradotti | Mai toccati |
|---|---|
| Messaggi (comando 101 con le sue righe 401), testi che scorrono (105 con le sue righe 405) | Script (355, 655), gli altri comandi dei plugin (356, 357, 657), commenti (108, 408) |
| Scelte (102) e l'etichetta dei loro rami (402), sempre identiche fra loro: il motore va per posizione | Etichette (118, 119), condizioni (111), percorsi, immagini, suoni |
| Il nome di chi parla in MZ, i cambi di nome, soprannome e profilo (320, 324, 325) | Nomi di eventi, eventi comuni, gruppi di nemici, interruttori e variabili |
| Oggetti, armi, armature, abilità, stati, classi, nemici: nomi, descrizioni, messaggi di battaglia | Note (`<Tag: valore>`), formule dei danni, il codice dei plugin (`js/plugins/`) |
| Il nome della mappa mostrato entrando, le parole dei menu, la valuta, gli elementi e i tipi in `System.json` | Il titolo del gioco, i nomi dei file, animazioni, tileset |
| Ciò che i plugin mostrano: i loro parametri in `js/plugins.js`, gli argomenti dei loro comandi, i loro file JSON (vedi sotto) | Ogni valore di un plugin che potrebbe essere un file, una chiave o un'impostazione |

Come funziona:
1. **Nomi che il gioco cerca.** Molti plugin cercano un oggetto o un'abilità dal nome (`<Weapon Unleash Fire: 20%>`). Un nome del database, una scelta o chi parla che compare anche fra virgolette in `js/plugins.js`, nei plugin o negli script degli eventi, in un comando di un plugin, nel tag di una nota o nelle righe fra due tag (`<Ingredients>` ... `</Ingredients>`), anche nei commenti degli eventi, resta in originale, e il registro dice quanti sono. Le risposte semplici ("Yes", "No", "Cancel") si traducono lo stesso: il motore va per posizione.
2. **Testi dei plugin** (`patchsmith/rpgmaker_plugins.py`). I parametri in `js/plugins.js` mescolano voci di menu e messaggi con nomi di file, interruttori, tasti e codice. PatchSmith legge l'intestazione che l'autore del plugin ha scritto per l'editor (`@param`, `@command`, `@arg`, `@type`, `@text`, `@desc`, `/*~struct~Nome:`) e guarda solo i testi liberi: numeri, file, interruttori e scelte di un elenco non sono mai testi. Di questi prende solo due cose: le frasi intere, e le etichette il cui parametro dice che lo sono ("Menu Label", "Message Text", "Quest Title"). Il JSON che l'editor mette dentro le stringhe (strutture, elenchi, note) viene aperto e riscritto con gli stessi livelli. Un valore che compare anche tra virgolette nel codice di un plugin, in uno script o in una nota, o che è uguale a un valore scartato (un file, una chiave), resta nell'originale; così anche un plugin spento o senza intestazione.
   - **Comandi dei plugin**: in MZ (357) gli argomenti, con le stesse regole; in MV (356), dove un comando è una riga senza tipi, solo `D_TEXT` e `GabText`, che scrivono sullo schermo proprio quello che li segue.
   - **I file dei plugin**: i file JSON in `data/` o in una cartella loro (missioni, libri, scenari, i testi di una lingua). Si traducono le frasi intere e i titoli accanto a loro; un file che è un elenco di comandi di evento è trattato come un evento. Chiavi e struttura non cambiano mai.

   Il registro dice quanti sono questi testi.
3. **Personaggi.** I nomi dei personaggi restano come sono, anche dentro le frasi: entrano fra i nomi del gioco da non tradurre (vedi "Come funziona"). Un nome fatto di parole comuni del gioco ("Knight", "Old Harold") si traduce. In un gioco giapponese o cinese si traducono anche i nomi, altrimenti nessuno li leggerebbe.
4. **Frasi intere.** Nell'editor ogni riga di un messaggio è un comando, e l'autore spezza le frasi a mano. PatchSmith le riunisce e le traduce intere; il nome di chi parla, gli elenchi, le righe vuote e le frasi chiuse apposta restano sulla loro riga. Le righe giapponesi e cinesi si uniscono senza spazi.
5. **A capo.** Il motore non manda a capo i messaggi, quindi la traduzione viene divisa di nuovo in righe:
   - non più lunghe della riga più lunga che il gioco stesso usa per quel tipo di messaggio (con o senza volto, testo che scorre, descrizione), misurata con le larghezze del font del gioco; i codici come `\C[2]`, `\V[1]`, `\!`, `\FS[20]`, `<br>` non si spezzano mai e non occupano spazio, le icone il loro;
   - un messaggio può aver bisogno di più righe di prima. Oltre le quattro, PatchSmith usa prima le poche lettere che restano fino al bordo della finestra e rinuncia agli a capo fra le frasi; se sono ancora troppe il motore apre da solo una pagina nuova, con lo stesso volto, e aspetta un tasto;
   - le descrizioni mostrano solo due righe (o quante ne usa il gioco): una traduzione che non ci sta viene chiesta più corta, e se non ci sta ancora resta in originale. In un gioco giapponese o cinese viene accorciata con "…";
   - se un plugin manda a capo i messaggi da solo (il Message Core di Yanfly o di VisuStella, o il tag `<WordWrap>`) la traduzione è una riga sola, con i `<br>` del plugin. Questi plugin vanno a capo solo agli spazi: in giapponese, cinese e thailandese PatchSmith aggiunge da sé i `<br>`;
   - una parola più larga dell'intera riga viene divisa, altrimenti la fine non si vedrebbe: il thailandese non ha spazi fra le parole.
6. **Font.** PatchSmith legge i caratteri del font del gioco (`fonts/gamefont.css` in MV, `System.json` in MZ; `.ttf`, `.otf` e `.woff`) e adatta le lettere che mancano (`è` → `e'`). Se una lettera non ha un sostituto (cirillico, giapponese, la `ł` polacca...) tutte le traduzioni tengono le lettere vere: il motore è un browser, che disegna ogni lettera mancante con un font di Windows. È stato controllato con una pagina apposta in Chromium, con un font di solo ASCII su un canvas come fa MV, in 13 lingue.
7. **Scrittura sicura.** Nel file si sostituiscono solo i testi tradotti: un record per riga, rientri, BOM e codici `\u` restano com'erano. Prima di scrivere, il file nuovo viene riletto e confrontato con l'originale: tutto ciò che non è testo per il giocatore deve essere identico. Backup, "Ripristina originali", "Correggi traduzioni" e il controllo dopo il gioco funzionano come per gli altri giochi; con il gioco aperto non si scrive niente.

I giochi tradotti con il metodo sperimentale di prima tornano prima all'originale; le traduzioni già fatte restano.

La cartella del gioco è quella con il suo programma, anche quando i testi sono qualche cartella più in basso (`www/`, o `resources/app/` con Electron): è così che PatchSmith si accorge che il gioco è aperto. Una copia del gioco dentro la sua stessa cartella (es. `www - Copia`) resta com'è.

Se le frasi sono in un file per ogni lingua o in una tabella CSV (alcuni plugin fanno così), PatchSmith traduce quello della lingua originale insieme al resto, e se la tua lingua c'è già lo dice.

**Limiti:**
- i nomi scritti con un codice di un plugin dentro il messaggio (`\n<Nome>`) restano nell'originale; così anche i testi dei plugin di cui PatchSmith non è sicuro (senza intestazione, parametro poco chiaro, una parola che anche il codice usa), i comandi dei plugin di MV diversi dai due qui sopra e i file dei plugin che non sono JSON (`.txt`, `.csv`, `.yaml`). Con almeno 20 frasi nei file `.csv`, `.tsv` e `.txt` che leggono i plugin, l'esito è "Traduzione installata in parte" e lo dice;
- **i salvataggi** tengono nomi, soprannomi e profili dei personaggi com'erano al momento di salvare: appaiono tradotti in una partita nuova. Il resto viene dai file del gioco, quindi è tradotto anche nei vecchi salvataggi;
- i giochi con i dati cifrati non si traducono: PatchSmith lo dice senza toccare niente. Quelli chiusi in `package.nw`, `app.asar` o nel programma di NW.js si traducono dentro l'archivio (vedi "Giochi web impacchettati"); non quelli impacchettati da altri programmi (Enigma Virtual Box);
- i giochi fatti con RPG Maker 2000 e 2003 tengono i testi in un altro formato e non sono supportati. Per XP, VX e VX Ace vedi la sezione seguente.

## Giochi RPG Maker XP, VX e VX Ace

Questi giochi tengono le stesse cose di MV e MZ (eventi, database, parole dei menu), in file che Ruby scrive con `Marshal`: `Data/*.rxdata` (XP), `*.rvdata` (VX), `*.rvdata2` (VX Ace). `patchsmith/ruby_marshal.py` legge e scrive quel formato (versione 4.8, dalla documentazione pubblica): niente di ciò che sta nel file viene eseguito, si conserva tutto (rimandi tra gli oggetti, codifiche, le tabelle binarie delle mappe), e un file che senza modifiche non tornerebbe identico byte per byte viene lasciato stare. `patchsmith/adapter_rgss.py` usa poi lo stesso procedimento di MV e MZ: stessa scelta dei testi, frasi unite e divise di nuovo in righe, nomi cercati dagli script lasciati nell'originale, file riletto e confrontato prima di prendere il posto dell'originale, copia di sicurezza e "Ripristina originali".

Che cosa cambia:
- **Messaggi.** XP tiene la prima riga nel comando 101 e mostra quattro righe: una traduzione più lunga prosegue in un altro messaggio. VX e VX Ace aprono da soli una pagina nuova.
- **Finestre.** Le larghezze sono quelle del motore (messaggi 440 pixel in XP, 512 in VX, 520 in VX Ace, meno con un volto), più larghe se uno script cambia lo schermo con `Graphics.resize_screen`. In questi giochi la misura di un font è la sua altezza intera, non quella delle lettere: PatchSmith la ricava dal font. Le descrizioni hanno una riga in XP e VX, che il motore stringe un po' quando è lunga, due in VX Ace; quella che non entra resta nell'originale.
- **Font.** Le lettere le disegna Windows con il font scritto negli script (`Font.default_name`), preso dalla cartella `Fonts` o installato sul PC. Le lettere che mancano vengono adattate (`è` → `e'`); un testo con una lettera che non si può sostituire resta nell'originale, e una lingua di cui il font non ha l'alfabeto (per esempio il giapponese con Verdana) viene rifiutata: questi giochi mostrerebbero quadratini vuoti.
- **Parole dei menu.** Sono in `System` e, in VX e VX Ace, anche nello script `Vocab` ("Buy", "%s levelled up!"). Di quello script PatchSmith cambia solo le costanti del modulo che sono una semplice stringa su una riga, con gli stessi `%s` e `%d` nello stesso ordine. Tutti gli altri script conservano i loro byte.

**Archivi cifrati.** Con l'opzione del motore che cifra i dati il gioco ha un solo `Game.rgssad`, `.rgss2a` o `.rgss3a`. PatchSmith non lo apre: lo dice e non cambia niente, anche quando accanto c'è una cartella `Data`.

**Limiti:**
- i testi scritti dentro gli altri script (menu fatti dall'autore, messaggi di un sistema di battaglia proprio) restano nell'originale: con almeno 20 frasi, l'esito è "Traduzione installata in parte" e lo dice;
- i testi di XP e VX che non sono in UTF-8 (scritti da altri strumenti) restano come sono;
- le **partite salvate** conservano la mappa in cui si è salvato e i nomi dei personaggi: i dialoghi di quella mappa appaiono tradotti quando ne esci e ci torni, i nomi in una partita nuova;
- le larghezze vengono dal motore e dalle righe del gioco; una finestra dei messaggi ridisegnata da uno script con altre misure si conosce solo attraverso quelle righe.

## Giochi web impacchettati

Molti giochi web sono chiusi in un unico archivio: `resources/app.asar` di Electron, `package.nw` di NW.js, o lo zip in fondo al programma di NW.js. PatchSmith li traduce dentro l'archivio (`patchsmith/archive.py`), senza spacchettare il gioco.

Il resto di PatchSmith vede dei file: i testi dell'archivio si estraggono in una cartella temporanea e nel profilo del gioco hanno percorsi come `resources/app.asar!/data/Map001.json`. Lì si traducono come i file di qualunque gioco web, e alla fine quelli cambiati entrano nell'archivio, una volta sola.

- L'archivio tiene tutti i suoi byte dove sono: i file cambiati si aggiungono in fondo e si riscrive solo l'indice (in un asar è all'inizio; se si allunga, anche i pochi file che coprirebbe si copiano in fondo). Electron prende la posizione di ogni file dall'indice, quindi l'ordine non conta e i byte non più usati vengono ignorati, in ogni versione. Le impronte dei singoli file (`integrity`) si ricalcolano quando l'archivio le ha; i file tenuti fuori (`app.asar.unpacked`) si traducono dove sono.
- Il backup (`app.asar.patchsmith-originale`) è solo il vecchio indice, da pochi KB a qualche MB anche per un archivio di centinaia di MB; per uno zip è vuoto. "Ripristina originali" lo rimette, taglia ciò che era stato aggiunto e controlla l'impronta del file intero. Mentre si scrive serve posto per una copia dell'archivio sul disco del gioco: si controlla prima.
- Il nuovo archivio si scrive accanto al vecchio, si rilegge e si confronta, e solo allora ne prende il posto. Se l'archivio è in uso non cambia niente.
- Non si toccano mai: un archivio controllato da Electron (interruttore `EmbeddedAsarIntegrityValidation` acceso nel programma) o da NW.js (`verified_contents.json`), un programma con firma digitale e il gioco al suo interno, i file cifrati, un indice che non torna. "Riapplica" lo ricontrolla, nel caso la protezione sia arrivata con un aggiornamento.
- Limiti: archivi zip oltre 4 GB; i singoli file oltre 64 MB dentro l'archivio non si leggono; le librerie (`node_modules`) restano come sono.

## Giochi TyranoScript

Le visual novel fatte con TyranoScript, o con TyranoBuilder e TyranoStudio, che lo scrivono (`patchsmith/adapter_tyrano.py`). La storia è nei file di scenario `data/scenario/**/*.ks`, anche dentro un gioco impacchettato.

Si traducono le frasi, i nomi mostrati con esse (`#nome`, `jname` di `chara_new`) e i testi dei tag che ne mostrano uno (`ptext`, `mtext`, `glink`, suggerimento di `button`, `dialog`, segnaposto di `edit`...), anche quando arrivano al tag attraverso una macro del gioco. Etichette, commenti, `[iscript]`, condizioni, variabili e nomi di file restano come sono.

- I salvataggi contengono una posizione nel file: il numero del pezzo (tag, testo, etichetta) fra quelli che il motore trova. Perciò ogni riga tiene lo stesso numero di pezzi. Un pezzo che non serve più diventa `[r cond="false"]`, che non fa niente; una parola che non ha un pezzo suo entra nel tag della variabile accanto (`[emb exp="'Ciao, '+(f.name)"]`). Il file si rilegge, e una traduzione che il motore leggerebbe in modo diverso non si scrive.
- I tag dentro una frase sono segnaposto numerati per il traduttore. Una frase che l'autore ha diviso su più righe si traduce intera.
- Un nome che gli script del gioco confrontano resta in originale ovunque, così gli script continuano a funzionare.
- A capo: il motore non spezza le parole, tranne con gli effetti che muovono le lettere una per una; in un gioco giapponese tradotto in una lingua con gli spazi quegli effetti di `font` e `deffont` diventano `fadeIn`. Se le impostazioni del gioco (`WordBreak`, `defaultChEffect`) spezzano comunque le parole, il registro lo dice.
- Le versioni precedenti al 2022 cancellano gli spazi nei valori dei tag: al loro posto si scrivono tabulazioni.
- Font: le lettere che mancano al font del gioco (`tyrano/css/font.css`) sono elencate nel registro; il motore, che è un browser, le disegna con un altro font.
- Restano in originale: i testi scritti negli script, o dati a una macro il cui script li usa (l'esito è allora "in parte" e lo dice), i testi nelle immagini, il titolo della finestra, gli scenari cifrati. I giochi della versione 6 che hanno già la traduzione degli autori nella lingua scelta non si toccano.

## Giochi Godot 3 e 4

PatchSmith legge soltanto il pacchetto dei dati del gioco (`.pck`, anche dentro l'eseguibile) e non lo cambia mai. Accanto all'eseguibile mette `override.cfg` (il modo previsto da Godot per cambiare le impostazioni del progetto), un piccolo script che Godot avvia insieme al gioco e le traduzioni. I casi sono tre.

**Il gioco ha le tabelle delle traduzioni** (`.translation`, o file gettext `.po` e `.mo`): lo script sostituisce le tabelle della lingua originale con un ponte verso la traduzione. Nei file gettext i messaggi sono spesso i testi inglesi stessi, senza una tabella inglese: in quel caso lo script ne aggiunge una. Se i messaggi sono nomi (`MENU_START`) e manca una tabella nella lingua originale, PatchSmith lo dice e non cambia nulla. Un file `.po` di Godot 3 con le forme plurali viene ignorato dal motore stesso, fino alla 3.6.

**Il gioco non ha tabelle**: i testi sono negli script e nelle scene (`patchsmith/godot_texts.py`). Anche in questo caso Godot cerca nelle tabelle ogni testo di un'etichetta o di un pulsante prima di mostrarlo, quindi lo script può rispondere in quel momento.

- **Trovare i testi.** Si leggono gli script in forma di testo (Godot 4.0-4.2) e compilati (`.gdc`, formati 100 e 101, dalla 4.3 in poi), le scene e le risorse in entrambe le forme, e i file `.json`, `.csv` e `.txt` del pacchetto. Nomi di file e di nodi, animazioni, messaggi per gli sviluppatori e simili restano fuori. Gli script dicono anche quali variabili finiscono sullo schermo (`label.text = option_name`, `menu.add_item(choice)`): i valori che le scene danno loro sono testi anche quando sembrano parole del codice ("fullscreen", "on"). Una parola presa per errore non fa danni: si cerca solo ciò che viene mostrato, e il codice del gioco continua a vedere i suoi testi.
- **Testi composti durante il gioco.** `"Pay %s to dig at %s?"` diventa `Pay {0} to dig at {1}?` per il traduttore, e per lo script un'espressione che riconosce la frase finita. Si traduce anche ciò che riempie gli spazi, se è un testo del gioco ("Mud Pit"). BBCode, numeri e maiuscole non contano nel confronto.
- **Testi scritti una lettera alla volta.** Se il gioco si ferma alla lunghezza del suo testo, lo script mostra anche il resto di una traduzione più lunga.
- **I testi che nessuno aveva previsto** restano nella lingua originale e vengono annotati in `patchsmith-visti.json`, accanto all'eseguibile. Li traduce il controllo dopo aver giocato, e anche il successivo "Analizza e traduci". "Ripristina originali" toglie quel file insieme agli altri.

**Il gioco ha tabelle piccole accanto ai suoi testi** (spesso quelle di un menu fatto da altri): con meno di 300 testi nelle tabelle, e almeno altri 50 nelle scene e negli script, non meno di quelli delle tabelle, si traducono tutti e due. Lo script risponde anche per le chiavi delle tabelle. Una lingua che hanno solo le tabelle piccole non conta come traduzione del gioco.

**Godot 3** (3.0-3.6, `patchsmith/godot3.py`) funziona allo stesso modo, con queste differenze:

- **Il pacchetto** ha il formato 1: niente flag, e posizioni contate dall'inizio del file su disco anche dentro un eseguibile. Gli script compilati (`.gdc`) hanno i formati 12 (3.0) e 13, con altri numeri per le parole del linguaggio e le sue funzioni. Gli script cifrati (`.gde`) non si aprono mai: un gioco senza tabelle che li ha viene rifiutato, uno con le tabelle si traduce da quelle.
- **Giochi con le tabelle.** Lo script cambia le tabelle in memoria mentre il gioco parte. Una `PHashTranslation` conosce le sue chiavi solo come hash, quindi PatchSmith ne prepara prima i testi, negli stessi posti; se un aggiornamento del gioco ha cambiato quella tabella, resta com'è fino al prossimo "Analizza e traduci".
- **Giochi senza tabelle.** Dalla 3.4 il motore chiede allo script ogni testo, come in Godot 4. Fino alla 3.3 non può: i testi conosciuti entrano nelle tabelle del motore all'avvio, e quelli composti durante il gioco ci entrano quando un'etichetta o un pulsante li mostra. `RichTextLabel`, che in Godot 3 non cerca mai una traduzione, viene tradotto dallo script, tranne quando l'etichetta contiene qualcosa che il suo testo non dice (parti aggiunte con `append_bbcode`, link): andrebbero perse, quindi restano nella lingua originale.
- **Lettere.** Godot 3 non cerca nei font di Windows le lettere che mancano. Lo script ne aggiunge uno di riserva a quelli del gioco (Segoe UI, o quello adatto a giapponese, cinese, coreano, thailandese...). I font bitmap non possono avere una riserva.

In Godot 3 restano fuori, oltre a quanto elencato sotto, `ItemList` e `Tree`, che non cercano una traduzione.

Restano fuori: i testi disegnati senza un'etichetta (`draw_string`) o aggiunti a un `RichTextLabel` con `append_text` e `add_text`, i controlli con la traduzione automatica disattivata e i testi dentro le immagini.

## Cataloghi gettext

Molti giochi fatti con Python, Lua o C++ hanno un catalogo per ogni lingua: `locale/fr/LC_MESSAGES/game.mo`, `po/fr.po`, `lang/game_fr.mo` (`patchsmith/adapter_gettext.py`; i file li legge e li scrive `patchsmith/gettext_files.py`, senza altri programmi).

- **Trovarli.** I cataloghi con lo stesso percorso e un'altra lingua formano un gruppo. Restano fuori quelli dei pacchetti Python, di GTK, Qt, wxWidgets, dei launcher e dei programmi di installazione, e anche un gioco con meno di 10 testi.
- **I testi originali** sono i messaggi stessi o, se questi sono nomi (`menu.start`), i testi del catalogo inglese. Il traduttore riceve anche le traduzioni che il gioco ha già in altre lingue (al massimo tre), per capire meglio il senso.
- **Che cosa si scrive.** Un catalogo per la lingua nuova, con il codice scritto come il gioco scrive gli altri (`it`, `it_IT`, `ita`, `Italian`), il suo set di caratteri e la regola dei plurali della lingua. Lo stesso catalogo prende anche il posto della lingua originale, perché PatchSmith non può sapere se il menu del gioco elenca solo lingue fisse. Se il gioco non ha un file per la lingua originale, se ne aggiunge uno; se ce l'ha, viene sostituito dopo un backup. La finestra finale dice quale lingua scegliere. I cataloghi delle altre lingue non si toccano.
- **Sicurezza.** Ogni catalogo viene riletto prima di prendere il suo posto. "Ripristina originali" toglie i file e le cartelle aggiunti e rimette quelli sostituiti, byte per byte. Il controllo dopo aver giocato nota i cataloghi tolti o cambiati da un aggiornamento.
- **Una traduzione che il gioco ha lasciato a metà** viene completata: i suoi testi restano. Se almeno metà dei testi è già nella tua lingua, PatchSmith ti dice invece di sceglierla nel gioco.

Limiti: nelle lingue con tre o più forme plurali (russo, polacco...) tutte le forme dopo la prima hanno lo stesso plurale tradotto; i font di questi giochi non vengono controllati; i giochi fatti con tecnologie web che usano cataloghi non sono coperti.

## File con chiave=testo su ogni riga

Alcuni giochi hanno un file per ogni lingua, con una riga per ogni testo: `texts/en_US.lang`, `lang/english.txt`, `it.ini` (`patchsmith/adapter_lines.py`; la ricerca è in `patchsmith/scan.py`).

- **Trovarli.** La lingua deve essere nel percorso. Un file `.lang` basta da solo; i file `.txt`, `.ini` e `.loc`, che possono essere qualunque cosa, contano solo se il gioco ha lo stesso file in almeno due lingue. Almeno il 95% delle righe, senza commenti e `[sezioni]`, deve essere `chiave=testo`, e negli ultimi tre tipi almeno il 40% dei valori deve sembrare un testo (non i tasti e i font di ogni lingua). Restano fuori le impostazioni e i file dei launcher e dei programmi di installazione.
- **Che cosa si traduce.** Solo il testo: la chiave, gli spazi, le virgolette intorno, un `;` o una `,` dopo di loro e un commento dopo una tabulazione restano come sono, e così i nomi per il gioco (`mob.pig.say`), gli indirizzi, i file, i colori e i numeri. I colori di Minecraft (`§e`) e le icone (`:horse_ride:`) sono protetti come gli altri segnaposti.
- **Dove si scrive.** Nel file della lingua originale, con backup. Se la tua lingua è già fra i file, PatchSmith ti dice di sceglierla nel gioco. Se il motore del gioco non è riconosciuto prima chiede, come per gli altri file.

## Lingua ufficiale: se l'italiano c'è già

Prima di tradurre, PatchSmith controlla se il gioco ha **già la traduzione ufficiale** nella lingua di arrivo. Se c'è, non fa una traduzione automatica, che sarebbe peggiore: usa quella ufficiale.

**Come lo capisce:**
- **Steam:** per un gioco installato da Steam legge, offline, la cache di Steam con le lingue ufficiali. Riconosce l'installazione anche attraverso junction e collegamenti. `patchsmith/steam.py` conosce le due forme della cache:
  - un file solo, `appcache/appinfo.vdf` (fino all'autunno 2026);
  - 256 file, `appcache/appinfo/appinfo_00.vdf` … `appinfo_ff.vdf` (versioni di Steam successive): l'appid dice in quale sta il gioco, e si legge solo quello. Il formato è descritto nel README di [SteamAppInfo](https://github.com/SteamDatabase/SteamAppInfo).

  Se ci sono entrambe, conta prima `appinfo.vdf`: lo Steam nuovo ne sposta il contenuto nei 256 file e lo cancella. Nella cartella di Steam non si scrive mai nulla. Le somme di controllo dei 256 file vengono verificate: un file che non torna (Steam potrebbe riscriverlo in quel momento) si rilegge qualche volta e poi si lascia stare. Quando le lingue non sono note, il log su disco dice perché (dati di Steam non trovati, nessun dato su quel gioco, nessun elenco di lingue).
- **Cartella che non è un'installazione Steam:** il gioco si può riconoscere confrontando gli eseguibili della cartella con i percorsi di avvio dei giochi nella cache di Steam. Il riconoscimento è prudente:
  - non contano gli installatori (vcredist, DirectX, .NET...) né i nomi generici (`start_protected_game.exe`, `game.exe`, `launcher.exe`...);
  - non conta un eseguibile avviato da più giochi;
  - a pari merito non vince nessuno.

  Anche così vale solo se i file del gioco non dicono nulla **e** il nome della cartella somiglia a quello del gioco; altrimenti è solo una nota, che non blocca la traduzione.
- **Negozio di Steam** (`patchsmith/steam_store.py`), solo quando i dati di Steam sul PC non conoscono le lingue del gioco e i suoi file non hanno la tua: di solito due richieste a `store.steampowered.com` (una ricerca e la pagina del gioco), circa un secondo in tutto, con dentro solo il nome del gioco o il suo numero di Steam. Tutto quello che invia è nel log.
  - Cosa prova, in ordine: il numero in `steam_appid.txt` accanto al programma del gioco, se la sua pagina ha un nome simile a quello del gioco (una mod può tenere il numero dell'originale); il nome dato dal negozio che l'ha installato; `app.info` di Unity; le informazioni di versione del programma principale; il nome della cartella in cui sta il programma, se non dice altro rispetto ai nomi precedenti.
  - Non si chiede nulla per un disco, per le cartelle dell'utente (Desktop, Documenti, Download, OneDrive...) e per una cartella con più giochi dentro, e il nome di una cartella che contiene il nome dell'utente di Windows non viene mai inviato.
  - Il nome deve essere esattamente quello della pagina, a parte maiuscole, spazi, punteggiatura e segni di marchio. DLC e demo non contano; con più giochi dello stesso nome, solo le lingue che hanno tutti; una pagina più nuova del programma di almeno sei anni è un rifacimento e non conta (non si controlla per i giochi Unity, il cui programma è quello del motore). Il messaggio mostra il nome e l'anno della pagina.
  - Se i file elencano due o più lingue senza quella scelta, vincono loro, e la pagina è solo una nota nel log (per un gioco installato da Steam vince la pagina: la lingua può essere ancora da scaricare). Se la pagina ha la lingua, le frasi di un gioco Unity non si leggono. Per un gioco fatto per una console non si chiede mai.
  - Senza connessione, con una risposta strana o dopo circa 12 secondi in tutto, va avanti come prima. Per spegnerlo: `"ask_steam": false` in `settings.json` (con PatchSmith chiuso), oppure la variabile d'ambiente `PATCHSMITH_ASK_STEAM=0` (la usano i test).
- **File del gioco**, motore per motore:
  - Unreal: `.locres` per lingua nei pak, compresi quelli di UE 4.26+/UE5 se non sono cifrati; contano solo i testi del gioco, non quelli del motore o dei plugin. Anche le lingue che hanno una loro versione degli asset con i testi (`Content/L10N/<lingua>/`, nei pak e nei contenitori IoStore). Unreal 3 e precedenti: i file dei testi che finiscono con il nome della loro lingua (`Localization/ITA/*.ita`, `System/*.itt`; non i messaggi del motore), per le lingue con almeno metà dei file di quella che ne ha di più;
  - Unity: lingue attive di I2 Localization e Unity Localization. Se non dicono nulla e Steam non conosce il gioco, la lingua di ogni frase nei suoi file: la lingua c'è con almeno 150 frasi diverse, un quinto di quelle della traduzione più grande e un ventesimo di quelle inglesi. Un gioco in una lingua sola non ha traduzioni;
  - XNA/.NET: satelliti di lingua;
  - GameMaker: file per lingua (anche JSON con commenti e il codice attaccato al nome, come `stringsIT.json`) e colonne piene delle tabelle CSV.

Le varianti contano: per il cinese la scrittura (zh-TW e zh-CN sono lingue diverse e non si scambiano mai); per le altre lingue si preferisce il codice esatto, poi la lingua senza regione.

Il portoghese e lo spagnolo hanno due varianti ciascuno. Quella che hai scelto viene prima; se il gioco ha solo l'altra (per esempio solo il portoghese del Portogallo e tu vuoi quello brasiliano), PatchSmith dice lo stesso che c'è una traduzione ufficiale, con il nome di quella che c'è: "Il gioco ha già la traduzione ufficiale in Portoghese (pt) (tu hai scelto Portoghese brasiliano (pt-BR))". Puoi scegliere quella, oppure tradurre comunque. Un codice senza regione nei file del gioco (`pt`) non dice quale variante è: se Steam elenca quella brasiliana, vale quella.

**Cosa fa:**
- **Unreal:** imposta la lingua in `GameUserSettings.ini` dell'utente, sezione `[Internationalization]`. Cambia solo le chiavi `Language`/`Locale`/`Culture` già presenti, altrimenti aggiunge `Culture`. Usa il nome esatto della cartella della lingua, per esempio `it-IT`. Cerca il file in `%LOCALAPPDATA%\<Progetto>`, nella cartella del gioco e in `Documenti\My Games\<Progetto>`. Lo fa solo a gioco chiuso, e non scrive se il gioco ha una sua impostazione della lingua: in quel caso dà le istruzioni. Ogni riga mantiene il suo "a capo", anche se nel file sono misti.
- **Unity con I2 Localization:** imposta la preferenza "I2 Language", nel registro di Windows, al nome esatto della lingua (per esempio "Italiano"). Tocca solo quel valore, a gioco chiuso, e solo se il gioco è già stato avviato una volta. Se il gioco ha modificato I2 per salvare la lingua a modo suo (per esempio `LastSelectedLanguage`), non tocca nulla e dà le istruzioni. Anche quando la imposta, è un tentativo: se il gioco parte in un'altra lingua, va scelta nel suo menu.
- **Steam:** dice dove sceglierla. Il menu "Proprietà > Generali > Lingua" compare solo se la lingua è selezionabile da Steam; altrimenti va scelta nelle opzioni del gioco. PatchSmith non modifica i file di Steam.
- **Negli altri casi:** spiega esattamente come attivarla.

Ogni impostazione cambiata viene registrata in `languages/`. "Ripristina originali" la rimette com'era, riga per riga, ma solo dove nel frattempo non l'hanno cambiata il gioco o l'utente. Lo fa per ultima: se non ci riesce (gioco aperto, file di sola lettura), il resto del ripristino va avanti e il registro resta per riprovare.

Se non trova le impostazioni del gioco, la prima volta chiede di avviarlo una volta. Le volte successive dice di scegliere la lingua nel menu.

Se è ancora installata una traduzione automatica di PatchSmith, il messaggio lo dice.

Per tradurre comunque: `--translate-anyway` da riga di comando, oppure "Sì" nella domanda dell'interfaccia. In questo caso il controllo della lingua ufficiale non viene fatto, e una lingua impostata prima da PatchSmith torna com'era, così la traduzione installata si vede. `smith auto` esce con 0 anche quando ha gestito la lingua ufficiale.

PatchSmith **non modifica** componenti non ufficiali, come i file che sostituiscono Steam nelle copie non originali.

## Configuratore: impostazioni del gioco cambiate da fuori

Alcuni giochi hanno l'italiano dentro di sé, ma non hanno un'impostazione per sceglierlo. Il configuratore cambia quello che serve **nei file del gioco stesso**, sempre in modo reversibile:
- **backup verificato** accanto a ogni file toccato (`.patchsmith-originale` + `.patchsmith-info`, come per le traduzioni): "Ripristina originali" rimette tutto, anche senza registro;
- **registro** in `configurations/`: cosa è stato cambiato, quando, e i consensi dati;
- **tutto o niente**: se un file non si può scrivere, quelli già scritti tornano com'erano;
- **a gioco chiuso**, con controllo dello spazio libero e dei file di sola lettura;
- se un aggiornamento del gioco sostituisce un file, il nuovo file diventa l'originale (il vecchio backup resta conservato) e la modifica si riapplica.

**Modifiche agli eseguibili.** Si fanno solo con il tuo consenso: PatchSmith lo chiede la prima volta per ogni gioco, poi lo ricorda (per esempio per riapplicare dopo un aggiornamento). Dalla riga di comando: `smith auto <cartella> --modify-executables`. La firma digitale degli eseguibili modificati non è più valida: se Smart App Control di Windows è attivo, PatchSmith non li modifica, perché Windows li bloccherebbe. Qualche antivirus potrebbe segnalarli.

Le conoscenze sui singoli giochi stanno nelle **schede** (`patchsmith/games.py`). Ogni scheda trova le modifiche per **schema di byte** verificato, mai per indirizzo fisso: una versione diversa del gioco viene rifiutata senza toccare nulla.

### Scheda: KINGDOM HEARTS HD 1.5+2.5 ReMIX
- **Come sceglie la lingua:** ognuno dei 6 programmi (KH1, Re:CoM, KH2, BBS, menu di avvio, Theater) chiede la lingua alla piattaforma (Steam/Epic) e la converte in un codice (inglese 1, tedesco 3, francese 4, spagnolo 5, italiano 6). Per qualsiasi altra risposta usa un valore predefinito: l'inglese. Non ha altre impostazioni della lingua. I testi di tutte queste lingue sono già installati.
- **Cosa fa PatchSmith:** cambia il valore predefinito, 1 byte in ciascuno dei 6 eseguibili. Così la risposta "inglese" porta all'italiano, mentre francese, tedesco e spagnolo scelti dalla piattaforma restano rispettati. Il gioco funziona come con l'italiano scelto da Steam: testi, menu, font e immagini con le scritte italiani; le voci restano quelle originali.
- **Cosa non tocca:** il programma di avvio con la protezione (`ReMIX.exe`) e i componenti di Steam.
- Prima della prima modifica copia i salvataggi in `save-backups/` (solo letti).
- Se hai il gioco installato da Steam con l'italiano selezionabile, PatchSmith ti indica il menu di Steam invece di modificare gli eseguibili.

In arrivo con lo stesso impianto: risoluzione, modalità finestra/schermo intero e limite FPS (per Kingdom Hearts stanno in `config1525.dat`).

## Cosa funziona oggi

| Motore | Stato |
|---|---|
| Electron / NW.js / HTML5 | **Supportato**: dati JSON + menu (iniettore), storie scritte in ink, Construct 2 e 3. Provato su Sudoku Mansion |
| RPG Maker MV/MZ | **Supportato**: dialoghi, scelte, menu e database nei file dei dati del gioco, divisi in righe secondo le finestre del gioco; **nuovo**: i testi mostrati dai plugin (parametri, argomenti dei comandi, i loro file JSON) quando è certo che sono per il giocatore. I nomi che i plugin cercano e gli script restano come sono. Provato sui file dei dati di progetti pubblici |
| RPG Maker XP, VX, VX Ace | **Supportato (nuovo)**: dialoghi, scelte, menu, database e lo script `Vocab`. Gli archivi cifrati (`.rgssad`, `.rgss2a`, `.rgss3a`) sono rifiutati. Provato sui file dei dati di progetti pubblici delle tre versioni |
| Unity (Mono, 32/64 bit) | **Supportato**: installa e configura in automatico BepInEx + XUnity.AutoTranslator, che traducono i testi dentro il gioco mentre giochi. Provato su Rubinite (Unity 6) |
| Giochi con i file cifrati (es. Electron con GemShell) | **Tradotti mentre giochi**, se il gioco ha `resources/app/preload.js` in chiaro che gira nella sua pagina (`contextIsolation:false`, `sandbox:false`, come con GemShell). Il file cifrato non si apre e non si tocca. In fondo a `preload.js` (con backup) PatchSmith aggiunge uno script che traduce i testi della pagina: quelli già tradotti da `patchsmith-dizionario.json`, quelli nuovi chiesti al traduttore di PatchSmith, che parte e si chiude con il gioco. I numeri si tolgono e si rimettono ("{{A}} minutes"); le lettere accentate che i font non hanno diventano e', a'. Le frasi nuove di una schermata si chiedono insieme e il traduttore locale le fa in parallelo (prova: 40 frasi in circa 4 secondi). Una frase in attesa resta nascosta al massimo un secondo, poi si vede l'originale finché non arriva la traduzione. Senza quel `preload.js` il gioco non è traducibile, e PatchSmith lo spiega senza toccare nulla. Provato su Now That's a Big Dragon (prova dei testi a schermo). Le cartelle degli emulatori di Steam (`steam_settings`…) non si scansionano mai |
| Unity con Unity Localization (anche IL2CPP) | **Supportato** per i giochi IL2CPP: traduce le tabelle dei testi inglesi dentro i loro bundle, senza mod, anche quando il catalogo controlla l'impronta dei bundle. Anche con il catalogo binario (`catalog.bin`). Nei giochi Mono si aggiunge a XUnity, per i dialoghi animati. Provato su SWORN; Big Dig con `catalog.bin` |
| Unity IL2CPP (64 bit) senza Unity Localization | **Supportato**: installa BepInEx 6 e XUnity.AutoTranslator per IL2CPP, che traducono i testi dentro il gioco mentre giochi; il primo avvio richiede qualche minuto in più. Compresi Unity 6.5.1 e successivi (**nuovo**). 32 bit: non ancora |
| Unreal Engine 4 (pak non cifrati) | **Supportato**: traduce i `.locres` e li aggiunge come pak di patch, senza toccare i pak originali. Provato su Dungeon Defenders: Awakened |
| Unreal Engine 4.26+ e 5 (pak non cifrati, anche con IoStore e compressi con Oodle) | **Supportato**, come Unreal 4 |
| Unreal Engine senza file `.locres` | **Supportato (nuovo)**: legge i testi dagli asset del gioco e aggiunge un `.locres` nel pak di patch. Provato sugli asset di Bloodstained: Ritual of the Night |
| Unreal Engine 3 e precedenti | Rilevati, non supportati: tengono i testi in un altro modo. Se il gioco ha già la tua lingua, PatchSmith te lo dice |
| Unreal Engine con i pak cifrati | Rilevati, non supportati: PatchSmith non forza le protezioni degli sviluppatori |
| XNA / FNA / MonoGame con risorse .NET localizzate | **Supportato**: aggiunge satelliti tradotti, con i caratteri adattati ai font del gioco. Provato su Rogue Legacy |
| XNA / FNA / MonoGame senza risorse localizzate | Rilevati. File di testo del gioco (JSON, CSV): sperimentale, con i caratteri adattati ai font del gioco. Testi nel codice: non ancora supportati |
| GameMaker con file di localizzazione esterni | **Supportato**: traduce i file della lingua originale con backup, adattando i caratteri ai font del gioco: file a righe (Dokimon), dizionari JSON per lingua (Forager; anche con sezioni, commenti e il codice attaccato al nome, come Another Door) e tabelle CSV con una colonna per lingua (come Megaloot) |
| GameMaker con testi solo nel codice (data.win) | **Supportato** se compilato per la macchina virtuale (VM): si traducono solo i testi che appaiono di sicuro sullo schermo, con backup. Compilato con YYC: rilevato, non supportato |
| Godot 3 e 4 | **Supportato** (**nuovo**: Godot 3, e i file `.po` e `.mo`), con le tabelle delle traduzioni di Godot (`.translation`, `.po`, `.mo`; tutte le tabelle della lingua, se sono più di una) o senza (testi nelle scene e negli script, vedi [Giochi Godot 3 e 4](#giochi-godot-3-e-4)), con il pacchetto dei dati in un `.pck` o incorporato nell'eseguibile (anche firmato). Legge i pacchetti di Godot 3.0-3.6 (formato 1) e 4.0-4.8 (formati 2, 3 e 4), senza toccarli, e confronta i contenuti con gli MD5 dell'elenco del pacchetto: un pacchetto fatto in un altro modo si rifiuta, non si legge mai sbagliato. Poi traduce e mette accanto all'eseguibile `override.cfg` (il modo previsto da Godot per cambiare le impostazioni del progetto) con un piccolo script, che all'avvio mette la traduzione al posto delle tabelle inglesi e aggiunge la lingua italiana. Codici di colore BBCode (`[color=...]`) protetti. Non si traducono, e l'esito dice perché: pacchetti e script cifrati, giochi in cui gli sviluppatori hanno disattivato `override.cfg` (possibile da Godot 4.6). Provato su You Know The Drill (Godot 4.4); la lettura del pacchetto anche su Digseum (Godot 4.2, senza tabelle) |
| Giochi con cataloghi gettext (`.mo`, `.po`) | **Supportato (nuovo)**: aggiunge un catalogo per la lingua nuova, e lo mette anche al posto di quello originale, con backup (vedi [Cataloghi gettext](#cataloghi-gettext)). La lettura dei file `.mo` è stata confrontata con quella di Python su 366 cataloghi veri di programmi |
| File con `chiave=testo` su ogni riga (`.lang`, `.txt`, `.ini`, `.loc`) | **Supportati (nuovo)**: traduce il file della lingua originale, con backup (vedi [File con chiave=testo su ogni riga](#file-con-chiavetesto-su-ogni-riga)) |
| Storie fatte con Twine | Non supportate: i collegamenti fra i passaggi sono scritti dentro i testi, e traducendoli si romperebbero. PatchSmith le riconosce (`detection.twine_page`) e non cambia niente |
| Giochi web chiusi in un unico archivio (`app.asar`, `package.nw`, eseguibile di NW.js) | **Supportati (nuovo)** (`archive.py`): dati JSON, menu, RPG Maker MV/MZ e TyranoScript dentro l'archivio. Non si toccano: archivio controllato dal programma, programma firmato, archivio cifrato o danneggiato |
| TyranoScript / TyranoBuilder / TyranoStudio | **Supportati (nuovo)** (`adapter_tyrano.py`): file di scenario `data/scenario/**/*.ks` e messaggi del motore (`tyrano/lang.js`). I testi negli script restano in originale |
| Ren'Py 6.18 o più recente | **Supportato**: legge dialoghi, menu e schermate dagli script (`.rpy`, `.rpyc`, anche dentro gli archivi `.rpa`) e aggiunge la traduzione come file nuovi, senza toccare quelli del gioco. Script cifrati e archivi in un formato proprio: rifiutati. Provato su The Question |
| KiriKiri, Wolf | Rilevati, non ancora supportati |
| Giochi per console fatti girare sul PC da un emulatore o da un port (Xbox, PlayStation, Nintendo...) | Riconosciuti, non supportati: i loro testi sono nei formati propri di ogni gioco, non in quelli di un motore per PC |

**Limiti:**
- La traduzione automatica non ha contesto: la qualità è da traduzione automatica.

## Traduttori

| Traduttore | Cosa serve | Quanto | Note |
|---|---|---|---|
| **Traduttore locale** (consigliato) | Un'installazione una tantum: Ollama (1,5 GB) e un modello Hy-MT3 di Tencent (Veloce: 1,4 GB; Qualità: 5,2 GB). Meglio con una scheda video (vedi "Schede video") | **Nessun limite** | Traduce sul tuo PC: niente account, niente quote, niente blocchi; dopo l'installazione funziona anche senza internet |
| **DeepL** | Una tua chiave gratuita: account "DeepL API Free" su deepl.com/pro-api (chiede una carta per la verifica, non addebita nulla) | 500.000 caratteri al mese (Forager: circa 42.000) | API ufficiale, qualità migliore per l'italiano. Errori chiari: chiave sbagliata, caratteri del mese finiti. Il pulsante **Verifica** accanto alla chiave la prova subito e dice quanti caratteri hai usato questo mese. PatchSmith gli chiede il tono informale, dove DeepL ce l'ha per quella lingua (`formality: prefer_less`), e gli dice che il testo viene da un videogioco (`context`, che DeepL non conta tra i caratteri). Se DeepL li rifiutasse (HTTP 400), lo richiede una volta senza e in quella sessione non li manda più |
| **Servizio IA** | Una tua chiave di uno dei servizi dell'elenco (OpenAI, Anthropic Claude, DeepSeek, Google Gemini, Mistral, OpenRouter), oppure l'indirizzo di un altro servizio compatibile con OpenAI; LM Studio su questo PC non vuole chiavi | Quelli del tuo account; il servizio fa pagare i testi | Molte righe per richiesta, con gli stessi suggerimenti che riceve il traduttore locale. **Elenca modelli** chiede al servizio quali modelli ha; **Verifica** traduce due parole con la chiave e il modello (costa qualche token) |
| **MyMemory** | Niente (nessun account); con la tua email si arriva a 50.000 caratteri al giorno. L'email non si conferma: serve solo ad alzare il limite. **Verifica** controlla che sia scritta bene e che MyMemory la accetti | 5.000 caratteri al giorno senza email, 50.000 con | API pubblica ufficiale. Una richiesta per riga: è più lento |
| **Google gratuito** | Niente | Non dichiarato | **Non ufficiale**: Google non lo prevede per i programmi (il suo `robots.txt` lo esclude) e da settembre 2026 rifiuta spesso queste richieste fin dalla prima. Nel menu si chiama "Google gratuito (non ufficiale)"; quando lo scegli una finestra spiega i blocchi (una volta per sessione) |

**Servizi IA.** PatchSmith parla due protocolli, la chat di OpenAI (`/chat/completions`) e la Messages API di Anthropic. Nel programma non c'è scritto nessun nome di modello: l'elenco viene dal servizio, e un nome si può scrivere.
- **Cosa viene mandato:** i testi del gioco, numerati, fino a 40 righe o 6.000 caratteri per richiesta (15 righe o 2.000 caratteri per un programma su questo PC), quattro richieste alla volta; per ogni riga, quando ci sono: la sua chiave nei file del gioco, le traduzioni ufficiali in altre lingue, lo spazio che ha, le lettere che mancano al font, i termini del tuo glossario, e se il protagonista a cui si parla è una donna o un uomo, se l'hai detto.
- **Controlli:** gli stessi del traduttore locale (codici, numeri, a capo, lingua della risposta, nomi). Le righe che non li superano vengono chieste ancora una volta con il motivo; poi restano in originale, e in quella sessione non vengono più mandate. Se il servizio rifiuta un contenuto, la richiesta viene divisa finché restano fuori solo le righe rifiutate.
- **Il costo:** prima della prima richiesta per un gioco PatchSmith dice quanti testi e caratteri sta per mandare, con un numero indicativo di token, e aspetta il tuo sì. Il sì vale per quella quantità più un margine per le righe chieste due volte (un quarto in più, e 2.000 caratteri); oltre, o per un altro gioco, servizio o modello, lo chiede di nuovo. Non conosce i prezzi: sono sul sito del servizio. Il servizio IA non parte mai al posto di un altro traduttore. Dalla riga di comando: `--backend ai`, con una domanda nella console oppure `--accept-cost`.
- **Mentre giochi:** solo se lo scegli alla fine di **Analizza e traduci** per quel gioco, fino a 500.000 caratteri ogni volta che giochi, comprese le istruzioni; oltre si passa al traduttore successivo. La scelta vale per il servizio che avevi in quel momento: se lo cambi, PatchSmith te lo chiede di nuovo.
- **La chiave:** è in `settings.json`, come quella di DeepL, una per servizio (oppure in `PATCHSMITH_AI_KEY`, con `PATCHSMITH_AI_SERVICE`, `PATCHSMITH_AI_MODEL` e `PATCHSMITH_AI_ADDRESS`). Non è nei registri, nei profili dei giochi o nei rapporti. Viaggia solo con https, o verso un programma su questo PC, e un rinvio a un altro indirizzo non viene seguito.
- **Errori:** chiave sbagliata, credito finito, modello che non c'è, contenuto rifiutato e servizio fermo sono spiegati in parole semplici. Con "troppe richieste" PatchSmith aspetta i secondi che il servizio chiede, fino a 5 minuti; oltre, il servizio resta in pausa fino a quel momento.

**Lingue regionali.** Oltre a portoghese e spagnolo, **A** ha **Portoghese brasiliano (pt-BR)** e **Spagnolo latinoamericano (es-419)**. La lingua del gioco (**Da**) resta senza regione.
- **Cosa riceve ogni traduttore:** DeepL `PT-BR` ed `ES-419` (se rifiuta il secondo, il suo `ES`, e la finestra lo dice), MyMemory `pt-BR` ed `es-419`, il traduttore locale e i servizi IA il nome per esteso della lingua (i modelli TranslateGemma di prima anche un codice del loro elenco: `pt-BR`; `es-MX`, perché `es-419` non c'è). Google gratuito riceve `pt` (il suo portoghese è quello brasiliano) ed `es` (ha un solo spagnolo).
- **Nei giochi:** si usa il codice regionale dove il gioco, o il programma al suo interno, lo conosce (la cartella `Translation/pt-BR` di XUnity, il pak di Unreal, `pt_BR` in Godot, `português_brasil.json` in GameMaker) e la lingua senza regione dove è quella che funziona (i satelliti .NET, `es` in Godot, che ha solo regioni di due lettere). Il Google di XUnity non conosce questi codici: senza il traduttore di PatchSmith, le frasi incontrate giocando restano in originale, e il registro lo dice.
- **Memorie:** ogni variante ha la sua (`memory/<gioco>.pt-BR.json`, `memory/comune.en-pt-BR.json`). Le traduzioni in `pt` e in `es` fatte prima restano dove sono, e scegliendo di nuovo quella lingua si ritrovano. Quando un gioco passa per la prima volta da una variante all'altra, le tue correzioni vengono con lui; il resto si traduce di nuovo.

**Traduttore locale.**
- **Cosa installa:** Ollama 0.40.4 (release ufficiale da GitHub, licenza MIT, impronta SHA-256 controllata) e il modello scelto: Hy-MT3, fatto da Tencent apposta per tradurre (licenza Apache 2.0, 102 lingue, comprese tutte quelle di PatchSmith), dalla pagina dei suoi autori su huggingface.co. Alla fine dello scaricamento PatchSmith controlla che il file sia quello con cui è stato provato (SHA-256). Tutto va in `components/ollama`, accanto a PatchSmith: niente installazioni in Windows. PatchSmith ricorda dove si trova (`%LOCALAPPDATA%\PatchSmith\local-translator.json`): un'altra copia di PatchSmith sullo stesso PC, o la versione successiva estratta in un'altra cartella, usa lo stesso invece di riscaricare i gigabyte (prima viene un'installazione completa della copia stessa). Il server parte solo durante la traduzione, risponde solo a questo PC (127.0.0.1, porta propria) e si chiude alla fine, anche se PatchSmith si chiude male. Non usa e non tocca un Ollama già installato.
- **I due modelli**, misurati con una RTX 3060 Ti 8 GB su 100 frasi di un gioco:

  | Modello | Tempo per testo | Un gioco da 1.700 testi | Memoria della scheda video |
  |---|---|---|---|
  | **Qualità (7B)**, predefinito se scaricato | circa 0,2 s; circa 1,4 s se nella scheda ne stanno solo due terzi | circa 6 minuti | 5,8 GB |
  | **Veloce (1.8B)** | circa 0,1 s; circa 1 s con il solo processore | circa 3 minuti | 2 GB |

  In una prova alla cieca (160 testi di un gioco in sei lingue, con voti da 1 a 5 dati senza sapere quale modello avesse scritto che cosa) Qualità ha preso 4,3 e Veloce 3,9; i modelli delle versioni prima della 0.8.0, TranslateGemma 12B e 4B di Google, hanno preso 4,2 e 3,6. Questi funzionano ancora, se li avevi scaricati, come "Qualità di prima" e "Veloce di prima": il primo impiega da 2,5 a 4 s per testo, il secondo 0,25 s.

  Prima di cominciare PatchSmith mostra il tempo stimato, e dopo le prime righe lo ricalcola sul tuo PC. La velocità misurata viene ricordata (`local-translator.json`) ed è quella delle stime successive. **Spazio:** circa 8 GB liberi per il modello Veloce e 12 GB per quello Qualità, perché l'archivio di Ollama si estrae accanto a sé stesso; quello che resta è meno. Mentre scarica, la riga in basso dice quanti GB sono arrivati e quanti minuti mancano; uno scaricamento interrotto riprende da dove era. Se il modello è lento (per esempio senza scheda video), lo dice e consiglia il modello Veloce. Prima di installare, l'interfaccia propone il modello adatto alla memoria della scheda video (Qualità da 8 GB in su, altrimenti Veloce; Qualità si propone anche da 6 GB, con il suo tempo più lungo); dopo l'installazione una frase di prova dice se il modello sta nella scheda video e quanto è veloce.
- **Schede video:** PatchSmith è stato provato con una scheda NVIDIA (i tempi qui sopra). Dovrebbero funzionare anche le schede AMD e Intel, con Vulkan, che è incluso in Ollama e chiede soltanto il driver della scheda: la loro velocità con PatchSmith non l'ha ancora misurata nessuno. La grafica integrata nel processore viene lasciata fuori da Ollama, che in quel caso usa solo il processore (molto più lento). Il registro su disco, anche dentro **Crea rapporto**, ha la riga con le schede trovate da Ollama e la libreria che usa per ognuna ("Graphics cards seen by the local translator").
- **Che cosa riceve il modello:** una riga per volta, con la richiesta consigliata dai suoi autori e nient'altro. Nelle prove di dicembre 2026 (305 frasi di tre giochi, confrontate con le traduzioni ufficiali) ogni indizio peggiorava le traduzioni di Hy-MT3: una descrizione del gioco, la chiave del testo nel file, le traduzioni ufficiali in altre lingue. Riceve solo quello che chiedi tu: i termini del glossario, se una frase è rivolta a una donna o a un uomo, un testo più corto dove c'è poco spazio, le lettere che il carattere del gioco non ha. Una risposta che ricopia un pezzo della richiesta viene scartata.
- **Che cosa ricevono i modelli di prima** (TranslateGemma, che traduce meglio con un po' di aiuto): un contesto fisso ("testo di un videogioco, dai del tu al giocatore") e, nei file di lingua con traduzioni ufficiali (es. Forager), la chiave del testo senza il numero finale (`configWeather`, `itemName`) e fino a 3 traduzioni ufficiali del gioco, solo per capire il senso. Se la risposta è identica a una di queste, si riprova senza riferimenti, e la si tiene solo se torna uguale: "corona" va bene, "saque" no.
- **Controlli su ogni traduzione:** PatchSmith toglie quello che il modello aggiunge di suo:
  - virgolette e note tra parentesi;
  - più traduzioni alternative per un nome ("edificio; costruzione");
  - il punto finale o i puntini dove l'originale non li ha.

  Se l'originale comincia in minuscolo, anche la traduzione resta in minuscolo. Scarta invece le risposte con testo di contorno ("Translation: …"), i rifiuti, l'alfabeto sbagliato, i numeri cambiati, le ripetizioni, gli a capo in più (o in meno, in un testo di più righe), le lunghezze anomale e i segnaposto persi.
  - Una risposta scartata si riprova con parametri diversi. Se aveva cambiato un numero, si riprova con l'istruzione di tenerli com'erano ("200% more" tradotto "il doppio" diventa "il 200% in più").
  - I numeri piccoli scritti in lettere sono accettati solo con parole non ambigue: "1 or more" tradotto "uno o più" va bene, ma "un" e "sei" no.
  - Codici rovinati dal modello (`[[4]Spine`, `[0]`, `[[2]〕`) vengono rimessi a posto. Gli a capo che il modello aggiunge a un testo di una riga diventano spazi. Se un codice manca, si riprova con l'istruzione di copiarli tutti; c'è un terzo tentativo per i testi scartati due volte.
  - Un valore con il segno all'inizio (`-1 Dash Charge`, `+25% damage`) è protetto come un codice.
  - Se è sbagliato solo un segnaposto, si traducono a parte i pezzi tra i codici.
  - Se non va ancora, PatchSmith riprova subito in un altro modo (vedi "Testi scartati e traduzioni da rifare").
- **Più righe insieme:** con il modello Veloce la scheda video traduce 4 righe alla volta, circa 1,3 volte più veloce (misurato su una RTX 3060 Ti: 0,10 s a riga contro 0,14). Il modello Qualità, che non sta tutto nella scheda video, va una riga alla volta.
- **Durante la traduzione non avviare il gioco:** la scheda video è occupata. **Ferma** si interrompe tra una riga e l'altra, e le traduzioni fatte restano salvate.

**Testi scartati e traduzioni da rifare** (vale con ogni traduttore; i semi solo con quello locale). Prima un testo scartato dai controlli si riprovava con gli stessi parametri, e la risposta era la stessa: "rilancia" non serviva. Ora:
- **Subito, nello stesso avvio**, i testi scartati si riprovano in un altro modo: ogni frase e ogni pezzo tra i codici da solo, con semi nuovi (ricavati dal testo e dal numero del tentativo, e temperature un po' più alte: a temperatura 0 il seme non cambia nulla). Il modello resta quello che hai scelto: PatchSmith non carica da solo il Qualità al posto del Veloce. I testi che restano si ritraducono, se vuoi, con il Qualità da "Correggi traduzioni".
- Quelli che restano in originale vanno in `memory/<gioco>.it.problemi.json`, con il motivo (per esempio "scartata dai controlli (numeri diversi)") e i tentativi fatti. Alla prossima "Analizza e traduci" si riprovano **con semi tutti nuovi**. La finestra finale dice cosa ha già provato PatchSmith e li elenca con "Mostra i rimasti".
- **Traduzioni che non si possono scrivere nel gioco** (caratteri che i font del gioco non hanno, forma diversa dall'originale, righe in più): vanno in `problemi.json` con il motivo. Se le aveva scritte PatchSmith, con "Analizza e traduci" le rifà **subito** con l'istruzione giusta (per esempio "non usare: →"); se le trova "Riapplica", che non traduce, le rifà alla traduzione successiva. La traduzione di prima resta finché non ne arriva una migliore. Se le avevi corrette tu, restano in memoria e la finestra finale ti dice di sistemarle con "Correggi traduzioni".
- **Traduzioni salvate ricontrollate:** a ogni traduzione le voci scritte in automatico (anche da versioni precedenti o da Google) si ricontrollano con i controlli di adesso: lettere o parole di un'altra lingua (senza contare tag, codici e titoli tra virgolette), numeri, righe, segnaposto, un nome del gioco tradotto, una traduzione ufficiale di un'altra lingua copiata. Quelle che non passano si rifanno, partendo da semi nuovi (con gli stessi del primo giro la risposta sarebbe la stessa); se rifarle non riesce, o la nuova traduzione non va ancora, resta annotata in `problemi.json` come sospetta, anche se si può scrivere nel gioco, con i tentativi fatti. Le tue correzioni non si toccano mai. Dopo 6 tentativi una traduzione si lascia com'è. Una traduzione ufficiale copiata conta solo per le frasi: una parola uguale in due lingue ("Oro" in spagnolo e in italiano) è normale.
- **Imprevisti:** un errore inatteso del traduttore durante i nuovi giri non ferma il lavoro: le traduzioni fatte si scrivono nel gioco e i testi rimasti vanno in `problemi.json`.

**Memoria comune di tutti i giochi** (`memory/comune.en-it.json`, vale con ogni traduttore). Oltre alla memoria di ogni gioco, PatchSmith tiene i **testi brevi** (fino a 4 parole: "options", "back", "press any key") già tradotti per gli altri giochi, e non li ritraduce.
- Le frasi lunghe non ci vanno: tra giochi diversi quasi mai si ripetono uguali, e il loro senso dipende dal gioco.
- Ci entrano solo i testi **tradotti in quella traduzione** che passano i controlli di adesso (non le voci vecchie della memoria del gioco) e le correzioni a mano. Accanto, in `comune.en-it.origine.json`, c'è da dove viene ogni voce: traduttore, modello, versione di PatchSmith e gioco, oppure "corretta a mano".
- Le voci senza provenienza (messe dalle versioni precedenti) si usano solo se passano i controlli di adesso; altrimenti il testo si traduce di nuovo e la voce viene sostituita. Una voce che traduce un nome del gioco (per esempio il suo titolo) non vale per quel gioco. I controlli guardano la forma, non il senso: "Obsidian" tradotto "Obsidiano" passa, e va corretto a mano.
- Se correggi un testo breve con "Correggi traduzioni", la correzione passa subito nella memoria comune e la usano i giochi tradotti dopo (anche un testo rimasto in originale che hai tradotto tu; una voce già corretta a mano in un altro gioco resta quella). Una correzione uguale all'originale (per esempio un nome lasciato in inglese) vale solo per quel gioco.
- "On" e "Off" di un'opzione hanno una traduzione fissa in 21 lingue (`language.switches`: in italiano "Sì" e "No"), se il gioco è in inglese e ha tutte e due le parole. Da sola, "on" per un traduttore è la preposizione ("su"). Una correzione fatta a mano resta.
- Non si usano dizionari di singole parole: una frase tradotta parola per parola viene male ("light" può essere "luce" o "leggero").

**Come PatchSmith evita di farsi bloccare dai servizi online.**
- **Limitatore prudente**, condiviso tra interfaccia e riga di comando:
  - Google: al massimo una richiesta ogni 4–6 secondi, 8 al minuto, 60 all'ora;
  - prima di cominciare mostra quante richieste servono e quanto tempo ci vorrà.
- **Al primo rifiuto si ferma subito**, senza insistere, e si ricorda fino a quando non riprovare:
  - rifiuto alla prima richiesta (l'accesso non è accettato, non è un limite superato): 1 giorno, poi 3, poi 7, poi il servizio resta disattivato finché non lo riattivi tu;
  - rifiuto dopo richieste andate a buon fine (limite di ritmo): 1 ora, poi 6, poi 24.

  Insistere durante un blocco può allungarlo. PatchSmith non cerca altre strade per aggirare un blocco di Google: per continuare subito si sceglie un altro traduttore, meglio quello locale (i messaggi di blocco lo consigliano, e prima di "Analizza e traduci" un traduttore in pausa propone "Usa il traduttore locale").
- Le traduzioni già fatte restano sempre salvate: si riparte da dove ci si era fermati.

## Roadmap

- **Fase 1:** RPG Maker 2000/2003.
- **Fase 2:** i testi dei giochi GameMaker compilati con YYC.
- **Fase 3:** gli altri motori delle visual novel giapponesi, come KiriKiri.

## Test

**Tutte le prove insieme:** `python -I test/run_all.py`. Ogni prova riceve una cartella vuota sua, con dentro i suoi profili, la sua memoria e le sue impostazioni (una cartella `PATCHSMITH_DATA` temporanea solo per lei). Anche `%LOCALAPPDATA%`, `%APPDATA%`, `%TEMP%` e la cartella dell'utente sono cartelle di prova sue. Così le opzioni, i salvataggi e i crash dei giochi veri non si toccano, e una prova non vede quello che ha lasciato un'altra.
- L'uscita di ogni prova va in `logs/<prova>.txt`, nella cartella di lavoro. Una prova che dura più di 15 minuti si ferma, insieme ai programmi che ha avviato.
- Alla fine controlla che i dati veri di PatchSmith (profili, memoria, impostazioni…) non siano cambiati.
- La cartella di lavoro si cancella se tutto va bene; `--keep` la conserva, `--work <cartella>` la sceglie (ad esempio su un altro disco).
- Con dei nomi esegue solo quelle prove: `python -I test/run_all.py test_unity test_xna`.
- `test_gui` si fa su un gioco web finto creato dalla prova (`test/fake_web_game.py`): per qualche secondo si apre la finestra di PatchSmith. Parte con delle impostazioni già salvate, che alla fine devono essere ancora com'erano.
- `test_safety` vuole la **copia** di un gioco: `--safety <copia> <file.json relativo>`. Senza la copia viene saltata, e lo dice.

Le singole prove:
- `python -I test/test_regressions.py <cartella-vuota>`: i problemi già risolti sui giochi veri, perché non tornino. Copre:
  - Unity 6: BepInEx parte al primo MonoBehaviour, Unity 2022 non si tocca, la configurazione esistente si conserva;
  - interfacce IMGUI (anche in un modulo del gioco o in `Assembly-UnityScript`, non nelle librerie di terzi), le DLL del gioco e chiavi scritte nella configurazione di XUnity;
  - testi in `UnityEngine.TextMesh`, con DLL compilate davvero dal compilatore C# di Windows: usato dal codice del gioco, solo dalle classi dimostrative di TextMeshPro, da una libreria di terzi o da nessuno;
  - catalogo di Unity Localization che controlla l'impronta (CRC) dei bundle, anche con il testo a una posizione dispari;
  - numeri con la virgola ('2.5') nel controllo del traduttore locale;
  - nomi dei tasti nei giochi web (`<kbd>`, `class="key"`), con node.js anche sull'iniettore vero;
  - le opzioni di prova di XUnity sempre spente nella configurazione;
  - i registri veri, ridotti e anonimi, in `test/data/signals/` (vedi il loro `README.md`), anche gli eventi di crash di Windows e il diario delle frasi.
- `python -I test/test_checks.py <cartella-vuota>`: il controllo dopo aver giocato, con giochi finti e i registri veri ridotti di `test/data/signals/`. `%TEMP%`, la cartella dell'utente e `%LOCALAPPDATA%` sono cartelle di prova. Copre:
  - Unity: crash all'avvio della copia giusta (quello dell'altra copia, nelle stesse cartelle, non conta) corretto con il punto d'ingresso di BepInEx; `LogOutput.log` senza "startup complete"; Google fermo nel `Player-prev.log`; comando del traduttore con un Python che non c'è; configurazione cambiata; diario con frasi provvisorie (righe della cache sostituite, la riga corretta a mano resta) e frasi perse rimesse in memoria; file temporanei; tutto in sola lettura senza scrivere nulla, con il gioco aperto senza scrivere nulla, poi corretto; un secondo controllo che non fa nulla; un crash anche dopo la correzione che propone "Ripristina originali" senza farlo;
  - un gioco installato con una versione vecchia (come Rubinite): Google in pausa detto con la data, traduttore di PatchSmith rimesso, versione aggiornata, "Installa il traduttore locale" se non c'è un traduttore;
  - file tolti dall'antivirus rimessi una volta, e da fare se tornano a mancare;
  - gioco web: file rimessi originali dal gioco (Riapplica da sola), aggiornati ("Analizza e traduci"), crash nel registro di Windows ("Ripristina originali" da confermare; eventi 1000 e 1026 veri letti anche nella codifica di Windows);
  - GameMaker (lingua aggiunta non scelta o tolta), Unreal (lingua e pak non caricato), XNA (satellite tolto, gioco aggiornato);
  - `smith.py check --dry-run` (codice 2, nulla scritto), la finestra dell'esito, il rapporto e il file `<gioco>.controllo.json` che non è un profilo e non viene cancellato;
  - i casi trovati nella verifica: registri oltre 2 MB (una partita lunga non è un crash all'avvio, gli errori in fondo al `Player.log` contano), installazione interrotta (solo "Ripristina originali"), profilo senza cartella, registro di Unreal con la cartella del progetto, crash di Windows di prima dell'ultimo controllo, PatchSmith aggiornato, traduttore dal vivo partito senza traduttori, riga di comando con un profilo rovinato (gli altri giochi si controllano, codice 1);
  - il controllo all'apertura che non ritraduce le frasi del diario (restano da fare con "Ritraduci", il diario non va avanti, le frasi perse si salvano lo stesso) e poi le ritraduce con il pulsante; un gioco Unity 6 con `LogOutput.log` incompleto e nessun crash (solo da sapere), con un crash nel registro di Windows ("non accetta mod" da confermare) e "anche dopo la correzione" solo se la correzione c'è stata.
  - le correzioni di "Correggi traduzioni" salvate con il gioco Unity aperto scritte dal controllo (a gioco chiuso, una volta; una riga cambiata a mano resta), un'altra versione con la configurazione da rimettere detta in un solo messaggio, il rapporto con le correzioni in attesa e le lettere dei font; "Ritraduci" con il traduttore locale non installato (le frasi perse si salvano, il pulsante è "Installa il traduttore locale").
- `python -I test/test_preliminary.py <cartella-vuota>`: i controlli prima di partire e le scelte predefinite sicure, con processi aperti, spazio libero, Steam e scheda video simulati. Copre:
  - gioco aperto (anche per Riapplica e Ripristina), lingue sconosciute, uguali o fuori elenco, cartella in cui non si può scrivere (anche dentro Programmi; il file di prova non resta), poco spazio, Google in pausa (Installa o Usa il traduttore locale), traduttore locale non installato (nessuna domanda prima di leggere il gioco: ci si ferma prima di toccarlo);
  - lo stesso gioco in un'altra cartella: identità da Unity, Steam, eseguibili e nome (senza i programmi che tanti giochi hanno uguali, come `createdump.exe` o DOSBox); una copia delle traduzioni che non riesce non ferma "Analizza e traduci"; una copia che riusa la memoria dell'originale (anche una correzione a mano), un gioco spostato che porta con sé il suo profilo, nessuna proposta per un'altra lingua o una memoria vuota;
  - traduttore predefinito locale anche se non è installato; memoria video da `nvidia-smi`, registro di Windows e WMI (al limite di 4 GB non si sa; `nvidia-smi` e PowerShell mai dalla cartella corrente) e modello consigliato; `smith.py local` con il modello consigliato e `--install` con la frase di prova;
  - la frase di prova dopo l'installazione (scheda video, solo processore, frase rimasta in originale, server che non parte) e i messaggi di blocco che consigliano il traduttore locale.
- `python -I test/test_legacy.py <cartella-vuota>`: i file scritti dalle versioni precedenti, con chiavi e codici italiani (`patchsmith/legacy.py`). Profili, impostazioni, stato dei controlli, righe del diario, registri, informazioni dei backup e manifesti di prima letti con i nomi inglesi, le mappe di file e testi lasciate come sono, i file nuovi invariati; le letture di PatchSmith con i file vecchi (profilo trovato dalla sua cartella, informazioni del backup, stato e comando del plugin di BepInEx); `migrate_formats` riscrive profili, registri e impostazioni tenendo ogni originale come `.italian-keys`, mai le memorie delle traduzioni.
- `python -I test/test_user_data.py <cartella-vuota>`: la cartella dei dati (`PATCHSMITH_DATA`). Controlla i percorsi con e senza la variabile, `smith auto`/`status`/`restore` su un gioco finto, il comando del traduttore dal vivo per Unity, il salvataggio delle impostazioni e il passaggio dai nomi italiani delle cartelle a quelli inglesi (spostamento senza perdere nulla, componenti uniti, profilo chiesto con il percorso di prima).
- `python -I test/test_github.py <cartella-vuota>`: la versione nuova, chiesta a un GitHub finto su questo PC (risposte giuste e sbagliate, nessuna connessione, controllo spento, nulla sull'utente nella richiesta), e README, LEGGIMI e CHANGELOG con la versione attuale e il link giusto al suo zip.
- `python -I test/test_updater.py <cartella-vuota>`: il pulsante **Aggiorna** con versioni finte e un GitHub finto su questo PC: cosa si rifiuta (dimensione o SHA-256 sbagliati, nomi fuori dal programma o tra i dati dell'utente, pacchetti incompleti, una versione che non parte), **Ferma**, la sostituzione dei file con i dati dell'utente identici, il ritorno alla versione di prima con un file in uso, un aggiornamento interrotto a metà. L'aggiornamento vero di un pacchetto intero, che si chiude e si riapre, è in `test_package.py`.
- `python -I test/test_run_all.py <cartella-vuota>`: il programma che esegue tutte le prove. Controlla che ogni prova abbia dati e cartelle sue, che una prova bloccata si fermi insieme ai programmi che ha avviato, che il controllo dei dati veri si accorga di ogni cambiamento e che l'elenco delle prove senza argomenti sia giusto.
- `python -I test/web/make_page.py`: genera `test/web/index-inline.html`, la pagina che collauda l'iniettore nel browser (testi dinamici, attributi, `<option>`, pulsanti anche di una parola come `PLAY` e `OK`, canvas, entità HTML).
- `python -I test/test_formats.py <cartella-vuota>`: i formati dei file di lingua dei giochi nuovi e i limiti dei loro motori, con giochi finti costruiti sul modello di quelli veri (nessun testo dei giochi veri). Copre:
  - JSON con commenti `//` e `/* */`, virgole in fondo e sezioni (stile Another Door): letto, riscritto identico byte per byte tranne le frasi tradotte (anche BOM, CRLF, numeri come `1.50`, escape `\u`), un valore non stringa cambiato che non si scrive, i file rovinati che restano errori;
  - GameMaker con `localization/stringsEN.json` e le traduzioni ufficiali: codice attaccato al nome (`stringsEN`, `stringsBR`, `stringsSC`, `stringsTC`), famiglia `strings{L}.json`, etichette di una parola e tag `[yellow1]…[/c]` tradotti, font giapponese e `scribble_fallback_font` che non tolgono `è` e `ò`, solo il file inglese cambiato, ripristino identico; con `stringsIT.json` la lingua ufficiale;
  - tabelle CSV: stile Megaloot (divisa sulle virgole, `koreana`, `schinese`, `tchinese`, colonna italiana vuota, `,` che diventa `;`) e una tabella CSV vera (BOM, `;`, CRLF, virgolette, `""` e a capo nelle celle), riscritte cambiando solo le celle tradotte (anche una tabella divisa a mano con una cella come `"Hero" rises`, e con righe vuote tra i gruppi di testi); tabelle senza chiave, con una lingua sola o non UTF-8 rifiutate; un gioco GameMaker con `translations.csv` tradotto e ripristinato (una traduzione con un a capo in più resta in originale, scritta nel registro); la colonna italiana piena come lingua ufficiale; la tabella in un gioco web e il sorgente di Godot saltato (anche nel registro);
  - GameMaker senza file di lingua riconosciuti: traduzione sperimentale con il motore nel profilo (anche nei profili vecchi), parole sole tradotte e caratteri adattati al font (`è` → `e'`); lo stesso per XNA, con i font simulati; non diventano file di lingua un elenco di oggetti (come `PluginInfo.json` dei suoni), un salvataggio e una famiglia di file per lingua con un elenco di oggetti (gli identificativi non si traducono);
  - font di GameMaker per un'altra scrittura (giapponese con qualche accento), di ripiego e senza nessuna lettera delle traduzioni ufficiali esclusi; un font con il cirillico e poche lettere accentate (come quello di Another Door) e un font latino senza accenti che contano ancora;
  - pagina `test/web/index-inline.html` con i pulsanti PLAY e OK, e le stringhe del JavaScript che si vedono (`textContent`, `fillText`, `label:`, `add.text`) separate da identificativi, classi, font e confronti;
  - Unreal senza `.locres` e senza testi da tradurre (nessun profilo, il motivo), con i `.locres` fuori dagli archivi (motivo diverso), con un pak illeggibile (saltato, profilo creato) e con un pak montato in una cartella più profonda (tradotto in un pak di patch con i percorsi completi);
  - i file saltati nel registro: `.json` non validi o troppo grandi, file con pochi testi, file web troppo grandi;
  - file con `chiave=testo` su ogni riga: che cosa è un testo e che cosa no, le traduzioni che romperebbero la riga, il gioco intero tradotto e ripristinato, il gioco che ha già `it_IT.lang`; impostazioni e launcher lasciati stare.
- `python -I test/test_godot.py <cartella-vuota>`: i giochi fatti con Godot 4, con pacchetti finti scritti come fa ogni versione del motore. Copre:
  - pacchetti da 4.0 a 4.8 in un `.pck` e incorporati nell'eseguibile (anche firmato), letti con i contenuti giusti; quelli che non si possono leggere rifiutati con il motivo (elenco cifrato, sparse bundle, Godot 2, formato sconosciuto, file tagliato, contenuti non dove dice l'elenco, un file rovinato); il pacchetto del gioco distinto dai `.pck` di altri programmi;
  - tabelle: `Translation` da 4.0 a 4.5 e da 4.6 in poi (contesti, plurali), `OptimizedTranslation` (smaz, e la versione dopo la 4.8), risorse compresse, più tabelle per lingua, quelle dei componenti aggiuntivi;
  - il flusso intero con il traduttore finto: `override.cfg` (anche quello del gioco), Riapplica (anche con un profilo della versione 0.2.3 e dopo un aggiornamento del gioco), Ripristina con la cartella identica, e che cosa legge il giocatore quando non si può fare.
- `python -I test/test_godot_texts.py <cartella-vuota>`: i giochi fatti con Godot 4 senza tabelle delle traduzioni. Copre:
  - gli stessi testi da uno script in forma di testo e compilato (formati 100 e 101), senza nomi di file, nodi e animazioni; scene e risorse, binarie e in forma di testo, con ogni tipo di valore;
  - i testi composti durante il gioco: le parti che cambiano, BBCode e segni di percentuale rimessi al loro posto, le traduzioni che hanno perso un codice lasciate fuori;
  - il flusso intero con il traduttore finto: il pacchetto non cambiato, i testi visti giocando tradotti dal controllo e tenuti da Riapplica, i file tolti e gli aggiornamenti del gioco notati, Ripristina con la cartella identica, un gioco già nella lingua scelta.
- `python -I test/test_godot3.py <cartella-vuota>`: i giochi fatti con Godot 3, e i file `.po` nei pacchetti di Godot 3 e 4. Copre:
  - pacchetti di 3.0, 3.2 e 3.6, separati e incorporati; `Translation` e `PHashTranslation`; gli stessi testi da uno script in forma di testo e compilato (formati 12 e 13); gli script cifrati rifiutati;
  - i due script per il gioco, che possono usare solo ciò che ha Godot 3.0, eseguiti da una piccola imitazione del motore (3.0, 3.3, 3.4, 3.5 e 3.6): tabelle, testi composti durante il gioco, `RichTextLabel`, testi scritti una lettera alla volta, testi sconosciuti annotati;
  - il flusso intero con il traduttore finto: Riapplica, controllo dopo aver giocato, un gioco aggiornato, Ripristina con la cartella identica; file `.po` i cui messaggi sono i testi, o nomi; uno rovinato.
- `python -I test/test_gettext.py <cartella-vuota>`: i giochi con cataloghi gettext. Copre i file `.mo` (nei due ordini dei byte, contesti, plurali, quelli rovinati) e `.po`, i cataloghi delle librerie lasciati fuori, il codice e la regola dei plurali della lingua nuova, il flusso intero con Riapplica, il controllo, un aggiornamento del gioco, un'installazione interrotta a metà e Ripristina con la cartella identica.
- `python -I test/test_font_length.py <cartella-vuota>`: lettere che i font non hanno ed etichette troppo lunghe, per tutti i motori, con giochi, font e registri finti (`test/fake_unity.py`, `test/data/signals/`; nessun gioco vero, nessuna rete, traduttori finti in memoria). Copre:
  - font di Unity: la tabella cmap di un `.ttf`, i font TextMeshPro nei bundle (con l'albero dei campi) e in `resources.assets` (senza, riconosciuti dalla forma), un font dinamico con il suo `.ttf`, nessun limite quando non si sa, il risultato tenuto in `font.json` e riletto dopo un aggiornamento del gioco;
  - Unity Localization: `è` → `e'` solo nella tabella del gioco (in memoria resta `è`, la tabella francese non cambia), un carattere che non si può adattare (`→`) in "Non scritte nel gioco", le lettere annotate dal controllo valide anche se un font le ha, nessun cambiamento con un font che ha tutte le lettere, un errore imprevisto nella lettura dei font che non ferma la scrittura;
  - XUnity: `WriteUnityLog` acceso all'installazione e rimesso dal controllo; i caratteri mancanti letti da righe vere (anche `\U0001F41A` e il formato vecchio); la copia del gioco riconosciuta anche nei giochi IL2CPP; il controllo che in sola lettura non scrive nulla, poi adatta le righe della cache scritte da PatchSmith (non quella cambiata a mano) e annota le lettere nel profilo; dopo, cache e traduttore delle frasi nuove le evitano; Unity Localization con il `Player.log`: lettera annotata e tabella riscritta, quelle dei soli testi del gioco ignorate; "Riapplica" che scrive adattata una correzione fatta in "Correggi traduzioni" (e la conta come scritta); un errore imprevisto nel controllo delle lettere che non nasconde gli altri problemi; un `BepInEx.cfg` con byte non UTF-8 riscritto uguale;
  - Unreal: con il francese il Latino-1 completo (anche `ì` e `ò`), il giapponese che non conta, un carattere che nessuna lingua usa (`★`) che lascia l'originale; senza indizi nessun limite;
  - etichette: lo spazio (con e senza traduzioni ufficiali), le troppo lunghe chieste più corte con il numero di caratteri (anche nel prompt del traduttore locale), la più corta valida tenuta, quella ancora lunga in `problemi.json` con il testo originale e nell'elenco "Troppo lunghi", una volta sola, le correzioni a mano lasciate, i traduttori online che solo annotano (e il traduttore locale che dopo le chiede più corte, una volta), "Ritraduci" con lo spazio, un errore imprevisto che non ferma la traduzione, l'esito.
- `python -I test/test_gui.py <copia-di-un-gioco>`: collaudo automatico dell'interfaccia grafica, con il traduttore di test e il ripristino finale. Controlla anche che durante un lavoro non ne parta un secondo e che i comandi del traduttore siano disattivati. Controlla poi:
  - il titolo della finestra di fine operazione per ogni esito;
  - il registro salvato in `logs/`, anche con un errore imprevisto iniettato (finestra "Errore imprevisto", traceback nel file) e con un errore in un comando della finestra (registro `interfaccia` anche dopo l'installazione del traduttore locale, finestra senza "Riprova");
  - che un profilo rovinato non lasci i pulsanti disattivati e che "Usa il traduttore locale" dopo un errore ripeta "Analizza e traduci" con le stesse scelte;
  - il controllo del gioco scelto (finestra di fine), il controllo all'apertura (nessuna finestra, i pulsanti in fondo solo con qualcosa da fare, registro `controllo`; se hai già avviato altro parte appena finisce), "Dettagli" con "Ripristina originali" e "Crea rapporto" per la cartella di quel gioco, l'avviso di PatchSmith aggiornato con la finestra aperta (una volta sola);
  - "Ripristina originali" e "Crea rapporto" (lo zip va in `reports-gui-test`, accanto alla copia, mai sul Desktop vero; con quella cartella bloccata va in `logs/`);
  - il primo avvio senza traduttore salvato ("Traduttore locale" da installare con "Installa…" e il modello per la scheda video simulata), i controlli prima di partire (gioco aperto e "Riprova", cartella protetta, lingua, Google in pausa, traduttore locale da installare: l'operazione non parte), una copia del gioco in `copy-gui-test` che riusa le traduzioni e il pulsante "Ritraduci N frasi" dopo il controllo all'apertura; l'installazione chiesta prima di partire (con la frase di prova riuscita l'operazione riparte, altrimenti una finestra e niente operazione) e il controllo all'apertura che aspetta la chiusura di una finestra aperta.

  - "Correggi traduzioni…": una riga corretta nella finestra e salvata (memoria valida con il valore nuovo, "Riapplica" da sola che cambia il file del gioco) e il pulsante "Correggi traduzioni" nella finestra di fine con testi rimasti;
  - "Giochi installati…" con un elenco finto: nomi, negozi e stati (che arrivano dopo l'elenco), ricerca (anche per negozio e stato), tastiera, doppio clic, la cartella nella casella come con "Sfoglia…", un disco che si deve svegliare, niente giochi; e la finestra principale che ci sta alla sua dimensione minima in ogni lingua.

  Senza `PATCHSMITH_DATA` profilo e impostazioni vanno in `data-gui-test`, accanto alla copia. Le impostazioni che c'erano già in quella cartella tornano com'erano alla fine.
- `python -I test/test_web_stories.py <cartella-vuota>`: i giochi web: i nomi che il gioco cerca, le storie scritte in ink, Construct, i file troppo grandi, le frasi disegnate una riga alla volta.
- `python -I test/test_web.py <cartella-vuota>`: la pagina web (`web/`), costruita come la pubblica GitHub: versione e link per scaricare, link e immagini che esistono, lo stesso contenuto nelle due lingue, motori e giochi provati come nel README, le scene del confronto, niente caricato da altri siti; anche le immagini dei due README.
- `python -I test/test_package.py <cartella-vuota>`: il pacchetto da pubblicare (circa 40 secondi): programma, `PatchSmith.exe` e Python portatile con Tkinter, senza dati di chi lo usa né componenti scaricati; lo zip con la sola cartella `PatchSmith`; `smith.py` con il Python portatile; `PatchSmith.exe` che sceglie il Python portatile anche con un Python installato; un pacchetto con dei dati dentro che non si cancella.
- `python -I test/test_paths.py <cartella-vuota>`: i percorsi completi di chi usa solo l'interfaccia, dall'inizio alla fine, con giochi finti e traduttori finti (nessuna rete, nessun Ollama, nessun gioco vero); si apre per qualche secondo la finestra di PatchSmith, che a metà si chiude e si riapre. Copre:
  - un gioco web nuovo: "Analizza e traduci", il controllo dopo aver giocato, "Correggi traduzioni" con la correzione scritta nel gioco, "Ripristina originali" (file identici) e "Riapplica", "Crea rapporto";
  - il gioco aperto prima di partire ("Riprova") e durante il lavoro (GameMaker: traduzioni pronte ma non scritte), Google in pausa ("Continua comunque", poi "Usa il traduttore locale"), Google che blocca a metà ("Traduzione interrotta"), il traduttore locale non installato (una sola finestra dopo aver letto il gioco, con i testi, i due modelli e i loro tempi, poi la traduzione che riparte da sola), testi rimasti in originale ("Correggi traduzioni" sull'elenco giusto);
  - un gioco GameMaker con una traduzione che i font non sanno disegnare (la finestra di fine e "Correggi traduzioni" portano a "Non scritte nel gioco");
  - un gioco Unity Mono: il traduttore delle frasi nuove di PatchSmith e il registro di Unity acceso; una correzione salvata con il gioco aperto; alla riapertura di PatchSmith il controllo con i registri veri ridotti (Google fermo, lettere che il font non ha) che corregge da solo, scrive la correzione rimasta in attesa e propone "Ritraduci"; "Dettagli", "Ripristina originali", "Riapplica" e il rapporto;
  - ogni finestra mostrata dice il passo dopo in italiano, senza nomi tecnici.
- `python -I test/test_first_use.py <cartella-vuota>`: il primo uso, con il traduttore locale ancora da installare, e i lavori lunghi, con giochi, traduttori e scaricamenti finti. Copre un gioco di ogni motore senza il traduttore (letto, quanti testi, intatto) e fermato a metà (Riapplica scrive ciò che è pronto, Ripristina rimette tutto); i modelli proposti per ogni scheda video e disco, con spazio e tempi; la domanda dopo **Ferma**; l'avanzamento dello scaricamento; la velocità ricordata; il PC che resta acceso; i componenti riprovati e il messaggio con l'indirizzo; le storie fatte con Twine, rifiutate.
- `python -I test/test_corrections.py <cartella-vuota>`: "Correggi traduzioni" con traduttori finti (nessuna rete, nessun Ollama) e giochi finti; si apre per qualche secondo la finestra di PatchSmith. Copre:
  - l'elenco e i suoi filtri (rimasti, troppo lunghi con lo spazio misurato nel gioco o senza, non scritte nel gioco, numeri e segnaposto, un'altra lingua, sospetti come "Esportare" al posto di "Esporta", corrette a mano), la ricerca e i controlli mentre scrivi;
  - la finestra: titolo, conteggi, riga modificata, Esc, Ctrl+Invio e gli altri tasti, traduzione vuota o con un segnaposto sbagliato, chiusura con correzioni non salvate, un elenco di 750 righe a pagine;
  - "Salva e applica al gioco" su un gioco web: memoria valida, traduzioni automatiche di prima conservate, memoria comune come correzione a mano, testo tolto dai rimasti, "Riapplica" da sola che cambia il file del gioco;
  - GameMaker: "Troppo lunghi" con lo spazio delle versioni del gioco e una correzione con un carattere che i font non hanno ("Non scritte nel gioco" e il pulsante nella finestra di fine);
  - Unity: righe della cache di XUnity nell'elenco (rimaste in originale, provvisorie del diario), sostituite salvando mentre tutte le altre restano identiche, correzione rimandata con il gioco aperto, riga cambiata a mano dopo la correzione che resta, ritraduzione di una riga della cache;
  - "Ritraduci selezionati" (domande nuove anche per le righe corrette a mano, e di nuovo nuove premendolo ancora; scelta del modello, traduttore locale mancante), "Ritraduci tutto con Qualità" e "Ricomincia da zero" (solo per le prove: i pulsanti non ci sono più), una memoria di una versione vecchia con poche voci annotate (solo le correzioni vere sono "Corrette a mano"), "Apri il file (avanzato)" con il Blocco note, un file delle traduzioni rovinato, il pulsante "Correggi traduzioni" nelle finestre di fine.
- `python -I test/test_shared_translation.py <cartella-vuota>`: traduzioni date a qualcun altro, con due PC nella cartella di prova, traduttori finti e giochi finti; si apre per qualche secondo la finestra di PatchSmith. Copre il file (nessun testo originale, percorso o nome dell'utente), file rovinati, enormi o fatti per nuocere, traduzioni con codici o link propri, l'uso con e senza traduttore, le correzioni che restano, un aggiornamento del gioco, la rimozione, Ripristina con la cartella identica, la cache di XUnity e i testi incontrati giocando, la finestra e la riga di comando.
- `python -I test/test_outcomes.py <cartella-vuota>`: l'esito di ogni operazione e le sue finestre, con giochi finti (web, GameMaker, Unity Mono, IL2CPP e Unity Localization) e il traduttore di test. Copre:
  - tradotto, in parte (con i testi rimasti da mostrare), riapplicato, ripristinato, già originale, niente da riapplicare;
  - gioco aperto (nessun file toccato), Google in pausa scritto in uno stato dei traduttori di prova (nessuna richiesta), lingua ufficiale;
  - Unity IL2CPP a 64 bit senza tabelle (BepInEx 6 e XUnity per IL2CPP installati) e a 32 bit (non supportato, niente toccato), Unity Localization con l'impronta (CRC) controllata (senza "serve BepInEx 6");
  - anti-cheat: 11 tipi di gioco di ogni motore rifiutati senza toccare nulla, anche con "Traduci comunque" e con la traduzione sperimentale; la lingua ufficiale viene comunque prima;
  - gli errori trasformati in esiti (anche quelli imprevisti) e una finestra con un titolo diverso per ogni esito;
  - i pulsanti del traduttore locale ("Usa" se è installato, "Installa" se no) e le finestre delle operazioni che non toccano il gioco (rapporto, installazione: niente "Riprova");
  - "Crea rapporto": i file attesi ci sono, le chiavi (DeepL, servizi IA) e l'email no (neanche dentro un registro o in un indirizzo web);
  - chi traduce le frasi nuove mentre giochi (Google, traduttore di PatchSmith, nessuno, con la spiegazione e "Installa il traduttore locale") e un file rovinato in `profiles/` (saltato);
  - nessun testo che arriva all'interfaccia rimanda a `smith.py`; la riga di comando scrive il comando per rimediare sotto l'errore e in `smith services`.
  - le traduzioni che il gioco non saprebbe mostrare, scartate quando si scrivono: la finestra di fine e "Correggi traduzioni" portano all'elenco "Non scritte nel gioco".
- `python -I test/test_encrypted.py <cartella-vuota>`: i giochi di cui PatchSmith non può raggiungere i testi, tutti finti: file cifrati (GemShell), giochi web chiusi in un archivio danneggiato, controllato dal programma o in un programma di cui non si può escludere la firma (anche con un programma di avvio accanto), scenari TyranoScript cifrati, giochi per console. Mai "tradotto", niente toccato, il motivo giusto; i file accanto solo su richiesta, con un esito parziale. Le cartelle degli emulatori di Steam non si scansionano mai.
- `python -I test/test_web_archive.py <cartella-vuota>`: giochi web impacchettati, tutti finti: `app.asar` con e senza impronte e con file in `app.asar.unpacked`, `package.nw`, lo zip in fondo al programma di NW.js, RPG Maker al loro interno. Gli archivi si rileggono senza il codice di PatchSmith: cambiano solo i testi. Ripristino byte per byte (anche dopo un'interruzione), riapplica, seconda traduzione, aggiornamenti del gioco, disco pieno, archivio in uso, protezioni e archivi danneggiati. Anche le pagine che non sono il gioco (documentazione, parti di un gioco fatto con altro).
- `python -I test/test_tyrano.py <cartella-vuota>`: giochi TyranoScript, in giapponese e in inglese, con i file sciolti, in `app.asar`, in `package.nw` e nel programma di NW.js. Un piccolo lettore scritto per il test conta i pezzi come fa il motore e mostra ciò che legge il giocatore: nomi, macro, scelte, variabili, vecchie versioni, righe danneggiate, scene cifrate, ripristino, riapplica, aggiornamenti.
- `python -I test/test_xunity_service.py <cartella-vuota> [<cartella _Data di un gioco Unity Mono>]`: traduttore delle frasi nuove per XUnity con traduttori di prova (nessuna rete, nessuna scheda video). Copre:
  - risposte, segnaposto `{{A}}` intatti, memoria, diario delle frasi, porta già in uso dallo stesso gioco, chiusura insieme al processo del gioco (503 mentre si chiude; porta liberata subito anche con una frase in traduzione, che finisce e si salva), `.tmp` vecchi tolti all'avvio;
  - traduttori in fila (uno che non risponde o in pausa si salta; 500 solo se nessuno risponde) e quali userebbe il servizio;
  - frasi scartate dai controlli: mai 500, risposta di ripiego (anche a pezzi tra i `{{A}}`) o l'originale, e cosa ne dice il diario; la lingua della risposta (frasi italiane con "se", "tu", "su", "no" non scambiate per spagnolo; una proposta rimasta in inglese sì);
  - Google con i limiti prudenti pieni (frase rimandata, nessuna richiesta) e in pausa; DeepL che chiede di aspettare due minuti (un solo nuovo tentativo dopo pochi secondi);
  - memoria salvata insieme da due programmi e da 4 processi (nessuna voce persa, voci tolte che non tornano), memoria comune, file rovinato, lucchetto (anche un `.lock` che per un attimo non si apre);
  - configurazione `CustomTranslate` (senza anti-spam, 2500 caratteri), Google, Endpoint vuoto con Google in pausa.
  - Con la cartella `_Data` anche la compilazione del plugin, il comando e la rimozione.
- `python -I test/test_unity_loc.py <cartella-vuota> [<bundle con le tabelle dei testi>]`: Unity Localization, con bundle e giochi IL2CPP finti (`test/fake_unity.py`, nessun file di giochi veri). Copre:
  - bundle senza compressione, LZ4 e LZMA, anche letti a pezzi (anche un blocco senza compressione grande quanto il bundle, e un LZMA più corto del previsto); bundle troncati; le tabelle degli asset non si traducono;
  - la lingua dal nome, dal contenuto (`english`, `localization_en`, `chinese(simplified)`) o dal nome della lingua; l'italiano trovato così come lingua ufficiale;
  - il catalogo che controlla l'impronta: solo quella del bundle tradotto va a 0 (anche con due bundle), backup del catalogo, Riapplica, una nuova "Analizza e traduci" (il catalogo resta nel profilo anche se nel gioco ha già il CRC 0), il catalogo e il bundle rimessi dal gioco visti dal controllo dopo aver giocato e ritradotti, un aggiornamento che cambia solo il catalogo (il controllo toglie di nuovo il CRC da solo), Ripristina identico; il catalogo senza impronte (come SWORN) non si tocca;
  - nessun file modificato con `catalog.bin`, con l'impronta che non si trova, con l'anti-cheat, senza la lingua di partenza (il motivo dice le lingue del gioco; scelta una di queste, si traduce) o con l'italiano già nel gioco;
  - le tabelle dei testi del gioco (JSON nei `TextAsset`), sciolte o in `data.unity3d`: un campo, un blocco o un file per lingua; testi più lunghi e più corti, gli altri oggetti e file identici, ripristino identico, italiano già presente, tabelle che non sono di lingue (`test_unity.py` copre quelle con pochi testi, insieme a XUnity, e un aggiornamento del gioco);
  - con un bundle vero anche la riscrittura identica, i testi cambiati e riletti, il flusso con il traduttore di prova su una copia e il ripristino identico.
- `python -I test/test_unity.py <cartella-vuota>`: adapter Unity con un gioco e pacchetti finti, senza download (installazione, configurazione, mod dell'utente, antivirus, interruzioni, manifesto alterato, ripristino). Poi chi traduce le frasi nuove con "Analizza e traduci" e "Riapplica" (con un plugin finto): il traduttore di PatchSmith anche scegliendo Google e anche dopo "Ripristina originali", il traduttore scelto salvato nel profilo, nessun traduttore disponibile, compilatore C# mancante con Google libero o in pausa. La pre-traduzione dei giochi Unity di oggi: un modulo del gioco con le sue stringhe (non le librerie di terzi), `data.unity3d` compresso con un testo a cavallo di due blocchi (non le immagini), un bundle LZMA, la tabella dei testi inglese (non le altre lingue), un file grande letto a pezzi, un bundle rovinato, il limite di tempo dei bundle. Infine i nomi del gioco nel profilo (da `app.info`; un nome tolto a mano non torna) e la cache di XUnity: righe sbagliate scritte da PatchSmith o dal traduttore dal vivo rifatte e sostituite (anche dopo un cambio del glossario), righe cambiate a mano e nomi lasciati come sono. Infine un gioco IL2CPP a 64 bit: BepInEx 6 con il suo .NET (`dotnet/`, anche le sottocartelle) e XUnity per IL2CPP, nessuna impostazione di avvio di BepInEx 5, il plugin compilato con `-define:IL2CPP` contro BepInEx 6 e il suo .NET, la disinstallazione che lascia la cartella come prima anche con quello che BepInEx genera al primo avvio; una cartella `dotnet` già nel gioco e un gioco IL2CPP a 32 bit rifiutati senza scrivere nulla.
- `python -I test/test_unreal.py <cartella-vuota>`: adapter Unreal con un gioco finto (pak v9 e `.locres` costruiti dal test). Copre lettura, pak versione 12, lingue regionali (`en` nel `.locmeta`, solo `en-US` e `en-GB` nei pak), traduzione, cambio lingua, pak altrui, manifesto alterato, installazione interrotta, pak firmati, il contenitore di Unreal 5.6 e successivi, aggiornamento del gioco e ripristino.
- `python -I test/test_unity_texts.py <cartella-vuota>`: i testi di un gioco Unity e le loro lingue, con file finti che hanno un vero elenco di oggetti: quali oggetti si leggono, anche nei bundle; la lingua da cui tradurre; un gioco che ha già la lingua del giocatore, con e senza Steam; i testi corti; i file tradotti da PatchSmith, letti dall'originale; i file letti una volta sola.
- `python -I test/test_steam_store.py <cartella-vuota>`: le lingue chieste al negozio di Steam, con un negozio finto sul PC (senza rete): le lingue di una pagina, quale gioco è (solo lo stesso nome, niente DLC né demo), i nomi provati, cosa c'è nella richiesta, risposte sbagliate, nessuna connessione, la richiesta spenta, e quando la pagina conta più dei file del gioco.
- `python -I test/test_drop.py <cartella-vuota>`: una cartella trascinata sulla finestra, senza muovere il mouse: l'oggetto che Windows crea per file veri viene dato a quello che Windows tiene per la finestra. La cartella va nel campo; non mentre PatchSmith lavora, né con una finestra di dialogo aperta. Anche i collegamenti (`.lnk` scritti da Windows, `.url` di Steam e degli altri negozi) e ciò che si rifiuta: documenti, collegamenti rovinati, programmi sul Desktop o fra i download.
- `python -I test/test_launch.py <cartella-vuota>`: il pulsante **Avvia il gioco**: quando c'è e che cosa apre (non si avvia nulla).
- `python -I test/test_oodle.py`: il lettore dei dati compressi con Oodle, con i campioni sintetici di lztans (ogni tipo di blocco, dati rovinati e tagliati), e il lavoro diviso fra i processori, anche quando si ferma a metà.
- `python -I test/test_unreal_texts.py <cartella-vuota>`: i giochi Unreal senza `.locres`, con pak, asset e contenitori IoStore finti costruiti dal test. Copre la lettura dei testi (proprietà, codice dei Blueprint, tabelle di stringhe, UTF-16), quello che deve restare fuori (enumerazioni, immagini, cartelle degli sviluppatori, motore, altre lingue, identificativi), `.locres` e `.locmeta` scritti, `.locres` vuoti o quasi, le impostazioni del gioco, le semplici stringhe, contenitori cifrati e danneggiati, Riapplica, Controlla, un aggiornamento del gioco, l'interruzione e un ripristino identico byte per byte.
- `python -I test/test_trial.py <cartella-vuota>`: **Prova 20 frasi**: i testi scelti; un gioco finto di ogni motore, nuovo e già tradotto, con file, profilo e traduzioni che restano identici, anche con una prova in un'altra lingua, un profilo rovinato, una memoria vecchia, una lingua aggiunta al gioco o PatchSmith chiuso a metà; si guarda che cosa viene scritto nella cartella del gioco, non solo che cosa ci resta; il traduttore da installare, quello che non risponde, **Ferma**; la riga di comando; la finestra, dalla prova al gioco tradotto.
- `python -I test/test_writing.py <cartella-vuota>`: le traduzioni sullo schermo dei giochi Unity, cioè arabo, ebraico e hindi e i testi troppo lunghi per il loro spazio. Copre anche i testi che cambiano molte volte in un momento: quali si chiedono subito (dialoghi per lettere e per parole, lettere invisibili, contatori, menu), il componente che torna all'attesa breve, lo schermo lasciato com'è. I sorgenti del plugin si compilano con `csc` di Windows, come nei giochi, per Unity Mono e IL2CPP, con sostituti di BepInEx, Harmony, XUnity e dei componenti di testo. Copre le forme delle lettere, l'ordine, i tag, gli a capo, i testi copiati o rimessi dal gioco; i testi che si rimpiccioliscono e quelli lasciati come sono (nemmeno l'originale stava dentro, ridimensionati abbastanza dal gioco, che scorrono, un riquadro che cresce con il testo), la dimensione rimessa con il testo dopo, o cambiata nel frattempo dal gioco; il plugin messo per ogni lingua e tolto dal ripristino, i giochi con le loro tabelle, BepInEx che non può partire, il controllo dopo aver giocato.
- `python -I test/test_xna.py <cartella-vuota>`: adapter XNA/.NET con un gioco finto, creato dal test con il compilatore C# di Windows, e un font XNB finto. Controlla le traduzioni con il vero ResourceManager di .NET e copre i font, gli accenti, il ripristino, i satelliti altrui, il manifesto alterato, l'installazione interrotta e l'aggiornamento del gioco.
- `python -I test/test_placeholders.py`: protezione dei codici di gioco, comune a tutti i motori. Copre `{0}`, `%s`, `[Input:12]`, `\n` scritto come testo, i codici RPG Maker (`\C[3]`, `\c[\v[1]]`, `\nc<Nome>`, `%1`), i tag di colore e font di GameMaker (`[yellow1]`, `[/c]`, `[/]`) e i percorsi Windows.
- `python -I test/test_rpgmaker.py <cartella-vuota>`: RPG Maker MV e MZ, con giochi finti costruiti dal test. Copre:
  - righe riunite in frasi (anche giapponesi e coreane), a capo con codici, icone e larghezze del font, descrizioni che non ci stanno;
  - il flusso completo su MV: ogni valore cambiato nei dati controllato uno per uno, tutto il resto identico, etichette delle scelte, nomi che plugin, script e note cercano, seconda esecuzione, lettere che mancano nel font, gioco aperto, un file rimesso dal gioco, aggiornamento del gioco, ripristino identico;
  - un gioco già tradotto con il vecchio metodo sperimentale;
  - MZ: nome di chi parla, comandi dei plugin, un font `.woff`, file con BOM, `\u` o rientri, un plugin che manda a capo da solo;
  - rifiuti senza toccare niente: dati cifrati, un unico file, un archivio cifrato di VX Ace, due giochi nella cartella, italiano già nel gioco;
  - le cartelle: il programma sopra i testi (Electron) con il gioco aperto, una copia del gioco lì accanto, un gioco molte cartelle più in basso, la vecchia traduzione sperimentale registrata con una cartella più esterna.
- `python -I test/test_rpgmaker_plugins.py <cartella-vuota>`: i testi dei plugin di MV e MZ. Copre l'intestazione di un plugin, frasi ed etichette distinte da file, chiavi, impostazioni e codice, il JSON dentro le stringhe; su un gioco MZ intero ogni valore di `js/plugins.js`, gli argomenti dei comandi e i file dei plugin controllati uno per uno, i valori che il codice confronta, seconda esecuzione, Riapplica, Controlla, aggiornamento del gioco, ripristino identico; i due comandi di MV; file danneggiati lasciati come sono.
- `python -I test/test_rgss.py <cartella-vuota>`: RPG Maker XP, VX e VX Ace, con giochi finti scritti da `test/fake_rgss.py` (un suo piccolo scrittore Marshal). Copre byte scritti da Ruby che tornano identici, circa mille file tagliati o alterati, rifiutati o letti ma mai un errore non gestito; per ogni versione il percorso completo confrontato byte per byte con i file che Ruby scriverebbe per il gioco tradotto, seconda esecuzione, Riapplica, Controlla, aggiornamento del gioco, ripristino identico; lo script `Vocab`; font senza alcune lettere o senza l'alfabeto; rifiuti: archivi cifrati (anche accanto a una cartella `Data`), senza script, due giochi, RPG Maker 2000/2003.
- `python -I test/test_limiter.py <cartella-vuota>`: limitatore e traduttori online con risposte simulate (nessuna rete, orologio finto). Copre:
  - finestre e pause;
  - stop al primo 429 / pagina "Sorry" / redirect, pausa ricordata tra un avvio e l'altro, livelli e disattivazione;
  - righe non allineate senza raffiche, errori di rete, Ferma durante una pausa, stima del tempo;
  - DeepL (chiave, lingue, 403/456/429; tono e contesto, non più mandati dopo un 400; `ES-419` rifiutato) e MyMemory (email, 500 byte, quota del giorno);
  - credenziali lette dalle impostazioni.
- `python -I test/test_local.py <cartella-vuota>`: traduttore locale senza rete e senza scheda video. Usa un server simulato in memoria e un Ollama simulato (`test/fake_ollama.py`) avviato davvero su 127.0.0.1. Copre:
  - formato del prompt, una richiesta per riga;
  - controlli e secondo tentativo (testo di contorno, alfabeto, rifiuti, numeri, ripetizioni, a capo, non tradotta), risposte troncate;
  - nessun falso scarto: "Ecco…", "Mi dispiace…", cinese e giapponese, "1.000", cifre larghe, virgolette di altro stile;
  - pulizia di quello che il modello aggiunge, e testo rimasto uguale (riprovato una volta, poi tenuto come nome);
  - contesto nel prompt (chiave e traduzioni ufficiali riga per riga), chiave copiata dal modello scartata, correzione sui numeri e numeri in lettere;
  - segnaposto persi e ritraduzione a pezzi, anche con **Ferma** durante il ripiego;
  - una riga troppo lenta resta in originale senza fermare le altre; server caduto;
  - errori comprensibili (modello mancante, memoria);
  - **Ferma** a metà con il salvataggio di quanto fatto, e la scheda video liberata;
  - stima del tempo;
  - le schede video e la libreria lette dal registro di Ollama (NVIDIA, AMD con una seconda scheda integrata nel processore, nessuna);
  - avvio e chiusura del server, con un ambiente pulito (le variabili `OLLAMA_*` dell'utente non passano), server che non parte, **Ferma** durante l'avvio, porta occupata da un altro programma;
  - installazione: zip con percorsi pericolosi rifiutato, cartella rovinata rifatta, scaricamento ripreso da dove era;
  - messaggio quando non è installato e modello scelto non scaricato;
  - testi scartati: con un traduttore che sbaglia con i semi 42, 7, 11 il testo si traduce nello stesso avvio (anche con l'Ollama simulato e il suo registro delle richieste); un testo sempre scartato va in `problemi.json`, non in memoria, il secondo avvio usa semi tutti nuovi e il messaggio finale non dice "rilancia"; i testi che il Veloce scarta non fanno caricare da soli il Qualità;
  - nomi del gioco: `app.info` con "Cup Dog Games" (traduzione uguale all'originale, nessuna richiesta, la memoria comune vecchia non vale), informazioni di versione di un eseguibile, nomi di una parola che sono parole comuni;
  - memoria comune: voci vecchie che non passano i controlli saltate e sostituite, solo i testi tradotti adesso (con la provenienza), correzioni a mano riconosciute;
  - traduzioni salvate rifatte (numeri sbagliati, un'altra lingua) senza toccare le correzioni a mano, e lasciate dopo 6 tentativi;
  - traduzioni che il gioco non sa mostrare (un carattere che il font non ha): quella automatica rifatta subito con l'istruzione, quella corretta a mano annotata e detta nell'esito, anche dopo "Riapplica";
  - traduzioni salvate rifatte che non vanno ancora (rifatte uguali, o con la scrittura nel gioco): semi nuovi a ogni avvio, annotate come sospette e lasciate dopo 6 tentativi; un errore imprevisto nei nuovi giri non ferma la scrittura nel gioco; la memoria comune non prende una traduzione nuova in un'altra lingua; "riferimento copiato" solo per le frasi.
- `python -I test/test_ai_service.py <cartella-vuota>`: i servizi IA, con un servizio finto su questo PC e risposte finte (nessuna chiamata vera). I due protocolli, risposte scritte in modi strani, opzioni che un modello non conosce, controlli e secondo tentativo, contenuti rifiutati, errori in parole semplici, attese, indirizzi, la domanda prima di spendere, la chiave che sta solo nelle impostazioni, un gioco intero, la riga di comando.
- `python -I test/test_glossary.py <cartella-vuota>`: il glossario dell'utente: termini trovati in un testo, controllo tollerante, quali traduzioni si rifanno e quali no (anche subito, dopo il salvataggio), il traduttore locale con un server simulato.
- `python -I test/test_main_character.py <cartella-vuota>`: la scelta del personaggio principale: quali frasi sono rivolte a qualcuno, le parole che cambiano con il genere, il traduttore locale con un server simulato, quali traduzioni si rifanno e quali no.
- `python -I test/test_symptoms.py <cartella-vuota>`: "Qualcosa non va?" con giochi web e Unity finti: ogni scelta, con e senza una causa trovata dal controllo, e le traduzioni scritte senza alcune lettere e di nuovo con tutte.
- `python -I test/test_terms.py <cartella-vuota>`: i termini tradotti in modi diversi: quali sono in elenco e quali no (sempre la stessa traduzione, plurali, verbi, copie numerate di un oggetto, termini già nel glossario), nomi di più parole, francese e russo, lingue senza spazi, 20.000 testi.
- `python -I test/test_gui_translators.py <cartella-vuota>`: i campi dei servizi IA, la domanda prima di spendere, la scelta per la traduzione mentre giochi e la finestra "Glossario" con la scheda "Da controllare" (la finestra di PatchSmith si apre per qualche secondo).
- `python -I test/test_gamemaker_json.py <cartella-vuota>`: file di localizzazione JSON (stile Forager) e tasto Ferma. Copre:
  - riconoscimento delle lingue e delle convenzioni (`*` = a capo, simbolo `U`), senza falsi positivi;
  - a capo bilanciati, frasi spezzate da `**` tradotte intere (ma non titoli ed elenchi), righe vuote `* *`, segnaposto `{con spazi}`;
  - font: quelli solo ASCII non contano;
  - si traduce solo il file della lingua originale, con ripristino identico;
  - **Ferma** durante la traduzione: gioco non toccato, si riparte da dove ci si era fermati;
  - attesa del 429 interrotta subito e messaggio comprensibile.
- `python -I test/test_gamemaker.py <cartella-vuota>`: adapter GameMaker con un gioco finto (file a righe e a blocchi, una seconda lingua, un `data.win` minimo con tre font). Copre il formato, la scelta dei file, i font e gli accenti, il flusso completo con il traduttore di test, il ripristino identico e il caso del gioco che ha già l'italiano.
- `python -I test/test_gamemaker_data.py <cartella-vuota>`: i testi nel codice di `data.win`, con piccoli giochi compilati dal test per il bytecode 15, 16 e 17 (prima e dopo GameMaker 2.3). Copre quali testi si traducono e il motivo di ognuno lasciato (confronti, chiavi, nomi, salvataggi, funzioni sconosciute, codice mai raggiunto o non capito), `#` e i segni che il codice cerca, più lingue nel codice, i rifiuti (YYC, versione 14, codice rovinato), il file scritto (riletto con un lettore a parte: non cambia nient'altro) e il flusso completo: font, esito, "Riapplica", ripristino, gioco aperto, aggiornamento del gioco.
- `python -I test/test_progress.py <cartella-vuota>`: quanto è fatto e quanto manca, con un orologio simulato (testi di ogni lunghezza, il modello da caricare, un PC che rallenta) e in `Project` (gruppi, righe del traduttore locale, un gruppo saltato, traduttore bloccato, **Ferma**, nuovi tentativi, il traduttore acceso durante il gioco, le righe della riga di comando invariate). La barra della finestra è in `test_gui.py`.
- `python -I test/test_regional.py <cartella-vuota>`: portoghese brasiliano e spagnolo latinoamericano. Copre la lingua di Windows, i menu, il codice che riceve ogni traduttore, i codici nei giochi (nomi dei file, colonne CSV, XUnity, .NET, Godot, Unity Localization, Unreal), le memorie con le correzioni portate dietro, un gioco che ha solo l'altra variante e "Traduci comunque".
- `python -I test/test_official_language.py <cartella-vuota>`: lingua ufficiale con uno Steam finto (appinfo.vdf costruito dal test; per i file di Steam vedi anche `test_steam`), un gioco Unreal finto con l'italiano (impostazione e ripristino di GameUserSettings.ini), giochi finti fatti con Unreal 3 e precedenti, e un gioco Unity finto con I2 (preferenza nel registro, in una chiave di prova che viene cancellata).
- `python -I test/test_steam.py <cartella-vuota>`: i file di Steam, tutti costruiti dal test con giochi inventati. Copre:
  - la cache in un file solo e in 256 file: lingue ufficiali e selezionabili, letto solo il file del gioco richiesto, le due forme insieme, un gioco fuori da Steam riconosciuto dall'eseguibile;
  - una cache danneggiata o riscritta mentre la si legge (mezzo file, un file bloccato, dati che non corrispondono al loro SHA-1), e nulla di scritto nella cartella di Steam;
  - la riga nel log su disco quando le lingue non sono note;
  - l'elenco dei giochi installati: più librerie, senza strumenti, download a metà, cartelle mancanti e file danneggiati.
- `python -I test/test_stores.py <cartella-vuota>`: i giochi installati di Epic Games, GOG, Ubisoft Connect, EA app, itch.io e Xbox, con file, registro e cartelle finti: senza contenuti aggiuntivi, motori, strumenti, giochi incompleti o mancanti e dati rovinati, la stessa cartella una volta sola, un negozio che non si legge.
- `python -I test/test_renpy.py <cartella-vuota>`: l'adapter Ren'Py, con giochi finti costruiti dal test (solo `.rpy`, solo `.rpyc`, dentro un archivio RPA-3.0; nessun gioco vero, niente Ren'Py). Copre i testi letti, gli stessi dalle tre forme; gli script aggiunti, le cui coppie si cercano come fa il motore, con lo script di avvio eseguito su imitazioni dei suoi oggetti; seconda esecuzione, aggiornamento del gioco, Riapplica, Ripristina con la cartella identica; il controllo dopo il gioco; le traduzioni ufficiali, vere e vuote; un gioco che parte in una delle sue lingue, con e senza il menu della lingua; pickle che eseguirebbero un programma, archivi e script in un formato proprio, versioni troppo vecchie o sconosciute: rifiutati, senza scrivere nulla; pickle fatti per riempire la memoria; ciò che resta nella lingua originale viene detto.
- `python -I test/test_fonts_added.py <cartella-vuota>`: le lettere che mancano ai font di un gioco Ren'Py, con giochi, font e cartella di Windows finti e un sostituto del `TextSegment` del motore. Verifica la scelta del font, le lettere che cambiano font e quelle che restano, il font assente mentre si gioca, i rifiuti, le lingue latine, il thai, Riapplica e Ripristina originali.
- `python -I test/test_configurator.py <cartella-vuota> [<cartella di Kingdom Hearts>]`: configuratore e scheda di Kingdom Hearts su un'installazione finta (eseguibili PE costruiti dal test). Copre:
  - riconoscimento ed eseguibili di versioni diverse;
  - consenso;
  - rifiuti: Smart App Control, gioco aperto, sola lettura;
  - guasti a metà, con tutto rimesso com'era;
  - aggiornamento del gioco e ripristino identico.

  Con la cartella del gioco vero ripete la prova su **copie** dei suoi eseguibili: la cartella del gioco non viene toccata.
- `python -I test/test_added_language.py <cartella-vuota>`: lingua aggiunta e giochi in minuscolo (stile Forager), con un gioco finto: `data.win` minimo (nome, stringhe, sprite di un font a immagini, maschera `local/*.json`), anche compilato YYC (maschera e mappa nell'eseguibile). Copre:
  - stile delle maiuscole, icone protette, minuscole, spazio delle righe;
  - `local/italiano.json` creato con l'inglese intatto, nessun file di PatchSmith che il gioco caricherebbe come lingua;
  - rilancio, senza scambiare la lingua aggiunta per una ufficiale;
  - lingua impostata nelle opzioni salvate (ds_map in esadecimale) e rimessa con "Ripristina originali" a file identico; con la lingua in più punti non si tocca nulla;
  - passaggio da una versione precedente, che aveva tradotto english.json al suo posto.
- `python -I test/test_language_regressions.py <cartella-vuota>`: i casi difficili della lingua ufficiale. Copre:
  - riconoscimento Steam prudente: installatori, nomi generici, eseguibili condivisi, pari merito, junction, cache rovinata;
  - pak montati in sottocartelle (v9 e v11);
  - cinese per scrittura;
  - GameUserSettings con "a capo" misti, chiavi doppie, UTF-16 rovinato, sola lettura e gioco aperto;
  - Unity: catalogo binario, I2 personalizzato, errori isolati;
  - "traduci comunque" con GameMaker e Unreal;
  - ripristino dalla riga di comando con la cartella.
- `python -I test/test_cjk.py`: riconoscimento dei testi in giapponese, cinese e coreano. Verifica anche che nulla cambi per l'alfabeto latino.
- `python -I test/test_safety.py <copia-di-un-gioco> <file.json>`: scenari critici, da lanciare dopo `smith auto <copia> --backend fake` (meglio con `run_all.py --safety`, che fa tutto; se il profilo manca, la prova lo crea). Copre la cartella superiore, l'aggiornamento del gioco, il backup alterato e il ripristino completo. Senza `PATCHSMITH_DATA` profilo e memoria vanno in `safety-test-data`, accanto alla copia.

**Questi test vanno usati solo su copie, mai su un gioco vero.**

## Pacchetto da pubblicare

`python -I smith.py package` prepara, accanto alla cartella del programma, `PatchSmith-rilascio/PatchSmith` e lo zip `PatchSmith-<versione>-windows.zip`: chi lo scarica lo estrae e fa doppio clic su `PatchSmith.exe`, anche su un PC senza Python.

- **Cosa c'è dentro:** il programma (`PatchSmith.pyw`, `smith.py`, `patchsmith/`, i sorgenti dei plugin, `data/`, `LEGGIMI.md`, `README.md` in inglese, `docs/`, `LICENSE`), `PatchSmith.exe` e in `runtime/` un **Python portatile**: le sole parti di un Python installato che servono a PatchSmith (Tkinter compresa; senza prove, IDLE, pip), circa 42 MB, 16 MB nello zip con Python 3.15. Il file `._pth` lo isola dalle variabili d'ambiente e dal registro: un altro Python installato sul PC non conta.
- **Cosa non c'è:** i dati di chi usa PatchSmith (profili, memoria, registri, impostazioni…), le prove, i componenti scaricati (BepInEx, XUnity, Ollama: si scaricano quando servono, chiedendo prima).
- `PatchSmith.exe` usa il Python portatile se c'è, se no quello installato. Il traduttore che parte con i giochi (Unity, giochi web dal vivo) usa il Python con cui gira PatchSmith, quindi anche lui quello portatile.
- Prima di creare lo zip PatchSmith prova il Python portatile in un ambiente senza Python (solo le cartelle di Windows nel PATH): deve partire e avere i moduli che servono, Tkinter compresa.
- Nello zip c'è una sola cartella `PatchSmith`: estratta sopra quella di prima la aggiorna e lascia i dati come sono.
- `--python <cartella>` usa un altro Python (consigliato per il rilascio: il più recente da python.org); `--output <cartella>` cambia dove va il pacchetto. Un Python recente senza installarlo: dalla cartella `amd64/` della versione su python.org (es. `https://www.python.org/ftp/python/3.15.1/amd64/`) si scaricano `core.msi`, `exe.msi`, `lib.msi` e `tcltk.msi` e si estraggono con `msiexec /a <file>.msi TARGETDIR=<cartella> /qn` (estrazione: niente in "Programmi" né nel registro). Il pacchetto delle release è fatto con Python 3.15.1 (Tcl/Tk 9.0.4); tutte le prove passano sia con il 3.15 sia con il 3.11. Un pacchetto in cui qualcuno ha già lavorato (con dei dati dentro) non si cancella.

## Aggiungere un adapter

Un adapter deve saper fare quattro cose:
1. trovare i testi;
2. estrarli;
3. reinserirli;
4. verificare il risultato.

Guarda `adapter_webjson.py` (dati) e `adapter_webui.py` (menu web), e come li usa `project.py`. Le librerie esterne con licenza GPL vanno usate solo come programmi esterni, per restare in licenza MIT.
