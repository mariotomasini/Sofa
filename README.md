# mediabox

**mediabox** trasforma un PC in un media server per tutta la casa. Lo installi con un solo comando e poi apri un solo indirizzo nel browser: **http://mediabox.local**. Lì trovi **Cerca**, l'app principale di mediabox; le tessere di tutti i servizi e lo stato del PC stanno nel **Pannello** (`http://mediabox.local:8081`).

Con mediabox puoi:

- **guardare** film, serie, anime e TV in diretta, e **ascoltare musica**, sulla TV, sul telefono o sul PC, con locandine, stagioni, saghe e guida TV (Jellyfin);
- **ascoltare la musica nelle app fatte apposta**, anche offline e in auto: Amperfy su iPhone, Symfonium su Android (Navidrome);
- **cercare qualsiasi film** per titolo e vedere subito:
  - dove guardarlo legalmente in Italia (gratis, in abbonamento, a noleggio);
  - se esiste su Internet Archive, per scaricarlo direttamente;
  - cosa trovano i tuoi indexer di Prowlarr;
- **scaricare** un film e ritrovarlo in Jellyfin già rinominato e con la locandina, senza fare nient'altro;
- **aggiungere un torrent** trovato da te (magnet, link o file `.torrent`), con l'upload ridotto al minimo;
- **ricevere un avviso** quando un film della tua lista diventa gratis su un servizio con pubblicità;
- vedere **i film di tendenza e le nuove uscite** al cinema in Italia;
- avere i **sottotitoli in italiano** (e nelle lingue che scegli) scaricati in automatico;
- scoprire **musica nuova** simile a quella che ascolti, e le tendenze della settimana;
- tenere d'occhio **spazio, processore e temperatura**, con **pulizia dei download abbandonati** quando il disco si riempie;
- ricevere da solo gli **aggiornamenti** di mediabox quando esce una nuova versione;
- usare tutto anche **da fuori casa**, senza aprire porte sul router (Tailscale).

---

## Indice

1. [Cosa serve](#cosa-serve)
2. [Installazione su Linux](#installazione-su-linux)
3. [Installazione su Windows](#installazione-su-windows)
4. [Primi passi](#primi-passi)
5. [Come si usa Cerca](#come-si-usa-cerca)
6. [Serie, anime e musica](#serie-anime-e-musica)
7. [Cambiare le scelte dopo l'installazione](#cambiare-le-scelte-dopo-linstallazione)
8. [Spazio, pulizia e monitoraggio](#spazio-pulizia-e-monitoraggio)
9. [Notifiche sul telefono](#notifiche-sul-telefono)
10. [Aggiornamenti](#aggiornamenti)
11. [TV in diretta](#tv-in-diretta)
12. [Usare mediabox fuori casa](#usare-mediabox-fuori-casa)
   - [Assistente del Pannello](#assistente-del-pannello)
13. [Casa: mediabox come server di casa](#casa-mediabox-come-server-di-casa)
14. [Il comando mediabox](#il-comando-mediabox)
15. [Backup](#backup)
16. [Cambiare PC](#cambiare-pc)
17. [Dove sono i file](#dove-sono-i-file)
18. [Risoluzione dei problemi](#risoluzione-dei-problemi)
19. [Per chi vuole mettere le mani nel codice](#per-chi-vuole-mettere-le-mani-nel-codice)

---

## Cosa serve

- Un PC sempre acceso, collegato alla rete di casa (meglio con il cavo).
  - **Linux** (consigliato): Debian 12 o Ubuntu Server 24.04, 64 bit. Un processore Intel con grafica integrata permette la transcodifica hardware, cioè meno fatica per il PC.
  - **Windows**: Windows 10 (versione 22H2) o Windows 11, 64 bit, con la virtualizzazione attiva nel BIOS. Ci sono alcuni limiti, elencati in [Differenze su Windows](#differenze-su-windows).
- Facoltativi:
  - l'app **ntfy** sul telefono, per le notifiche;
  - un **tuner TV**: HDHomeRun di rete oppure chiavetta USB DVB-T2.

**Non serve nessuna chiave né registrazione.** Senza chiavi Cerca usa fonti gratuite:

| Cosa | Da dove arriva |
|---|---|
| Ricerca e schede dei film, in italiano, con locandine e voti | Radarr (già installato) |
| Righe della home: Top 10, appena usciti, per genere, Kids, *Di tendenza su Netflix / Prime Video / Disney+ / NOW…* (film e serie, in italiano) | [JustWatch](https://www.justwatch.com/it): quello che si guarda adesso sulle piattaforme in Italia |
| Se JustWatch non risponde: film del momento, generi, originali delle piattaforme | la pagina *Scopri* di Radarr e [Wikidata](https://www.wikidata.org) |
| Serie: ricerca e schede | [TVmaze](https://www.tvmaze.com) (titoli e trame in inglese) |
| Trailer delle anteprime | Radarr (solo i film) |

**Chiave TMDB facoltativa.** Se la metti nelle impostazioni (`/impostazioni`, in fondo alla pagina), Cerca usa TMDB: le righe "Su Netflix" mostrano il catalogo italiano vero, le serie hanno titoli e trame in italiano, i trailer arrivano anche per le serie (prima in italiano) e torna il pulsante "Avvisami se diventa gratis". La chiave è gratuita su [themoviedb.org](https://www.themoviedb.org/signup) → *Impostazioni → API*: vanno bene sia la **API Key** corta sia il **Read Access Token** lungo. Se la togli, Cerca torna alle fonti gratuite.

---

## Installazione su Linux

Accedi al PC con il tuo utente normale (non root) e scrivi:

```bash
git clone https://github.com/mariotomasini/Sofa.git mediabox
cd mediabox
./install.sh
```

L'installer non fa domande nel terminale (a parte la password del tuo utente, per `sudo`):

1. controlla il sistema e installa Docker se manca;
2. riconosce la scheda grafica Intel, i tuner USB e un eventuale HDHomeRun in rete;
3. ti scrive l'indirizzo da aprire nel browser, ad esempio **`http://mediabox.local`**. Va bene anche il telefono, se è sulla stessa rete;
4. nel browser una **procedura guidata** ti chiede, un passo alla volta:
   - la **password** di amministrazione;
   - **cosa guardi**: serie TV, anime, musica, sottotitoli, aggiornamenti…;
   - **dove salvare** film e musica, con lo spazio libero di ogni disco e quello consigliato;
   - gli **avvisi sul telefono**, con un pulsante per mandare una notifica di prova;
5. premi **Installa** e segui l'avanzamento: i passi si spuntano uno alla volta e vedi quale programma sta scaricando;
6. alla fine la pagina mostra gli indirizzi, il server da scrivere nell'app Jellyfin della TV e le poche cose da fare a mano.

![Procedura guidata nel browser](docs/configurazione.png)

La prima volta ci vogliono **10-20 minuti**, a seconda della connessione.

mediabox è un server, quindi su Linux l'installer lo tiene **sempre acceso**: il PC non si sospende e non va in ibernazione (nemmeno chiudendo il coperchio o premendo il tasto di sospensione), lo schermo non si spegne, le porte USB del disco dei film e il Wi-Fi non vanno in risparmio energetico. Vale anche con il desktop di Ubuntu.

**Cambi PC?** Se colleghi il disco di film e musica di un mediabox di prima, l'installer trova la sua configurazione e la riprende da solo, senza procedura guidata: vedi [Cambiare PC](#cambiare-pc).

Puoi rilanciare `./install.sh` quando vuoi: non cancella nulla e sistema quello che manca. Se è già configurato, la procedura nel browser non si riapre. mediabox viene installato in `/opt/mediabox`.

---

## Installazione su Windows

1. Scarica mediabox da GitHub (*Code → Download ZIP*) ed estrai la cartella.
2. Fai **doppio clic su `installa.cmd`** e accetta la richiesta di permessi.
3. Se WSL2 non è ancora attivo, l'installer lo attiva e chiede di **riavviare**. Dopo il riavvio e l'accesso, l'installazione riparte da sola.
4. Docker Desktop viene installato da solo. Al primo avvio potrebbe chiederti di accettare le condizioni d'uso: accettale (per uso personale è gratuito).
5. Si apre da solo il browser con la **procedura guidata**, la stessa di Linux. In più c'è il passo **Il PC**, con tre scelte consigliate: chiamare il PC **MEDIABOX** (per l'indirizzo `mediabox.local`, con un riavvio alla fine), impostare la rete di casa come *Privata* e togliere la sospensione quando è collegato alla corrente.

mediabox viene installato in `C:\Mediabox`. I film vanno nel disco con più spazio, ad esempio `D:\Mediabox`, e li vedi anche da Esplora file.

### Accensione automatica su Windows

Docker Desktop parte quando entri in Windows. Perché mediabox riparta da solo anche dopo un'interruzione di corrente, attiva l'**accesso automatico**:

1. premi `Win + R`, scrivi `netplwiz` e premi Invio;
2. togli la spunta *"Per utilizzare questo computer è necessario che l'utente immetta il nome utente e la password"* e conferma con la tua password.

Su Windows 11 l'opzione non compare se è attivo l'accesso senza password: vai in *Impostazioni → Account → Opzioni di accesso*, disattiva *"Per una maggiore sicurezza, consenti l'accesso a Windows Hello..."* e riprova.

Nel BIOS, se c'è, attiva anche *"Restore on AC power loss: Power On"*, così il PC si riaccende da solo.

### Differenze su Windows

| | Linux | Windows |
|---|---|---|
| Transcodifica con la grafica Intel | ✅ | ❌ usa il processore (limite di Docker Desktop) |
| Tuner USB + TVHeadend | ✅ | ❌ non supportato: usa un HDHomeRun di rete |
| `mediabox.local` | ✅ automatico | ✅ se il PC si chiama MEDIABOX |
| Si accende da solo | ✅ | ⚠️ serve l'accesso automatico |

Per guardare film sulla TV di casa la transcodifica di solito non serve, perché la TV riproduce il file così com'è. Serve soprattutto da fuori casa o con più TV contemporaneamente.

---

## Primi passi

Apri **http://mediabox.local** dal browser di un PC o di un telefono collegato alla rete di casa: si apre **Cerca**, la pagina principale di mediabox. Se non si apre, usa l'indirizzo IP mostrato nel riepilogo, ad esempio `http://192.168.1.50`.

![Cerca, la pagina principale di mediabox](docs/cerca-home.png)

| Pagina | Indirizzo | Password? |
|---|---|---|
| Cerca *(la pagina principale)* | `/` | scegli chi guarda (vedi sotto) |
| Pannello *(tessere dei servizi e stato del PC)* | `:8081`, cioè `http://mediabox.local:8081` | sì (solo amministratore) |
| Jellyfin | `/jellyfin` | utente e password di Jellyfin |
| qBittorrent | `/qbit` | sì (amministrazione) |
| Radarr | `/radarr` | sì |
| Prowlarr | `/prowlarr` | sì |
| Sonarr *(serie e anime)* | `/sonarr` | sì |
| Lidarr *(musica)* | `/lidarr` | sì |
| Soulseek *(slskd: musica dagli utenti di Soulseek)* | `/soulseek` | sì |
| Navidrome *(musica nelle app)* | `/navidrome` | il suo accesso: admin e la password di mediabox |
| Bazarr *(sottotitoli)* | `/bazarr` | sì |
| Beszel *(grafici del PC)* | `/beszel` | il suo accesso: admin@mediabox.local |
| TVHeadend *(se c'è un tuner USB)* | `/tv` | sì |
| Foto *(Immich, se acceso)* | `:2283` | il suo accesso |
| AdGuard Home *(se acceso)* | `:3053` (anche `/adguard`) | admin e la password di mediabox |
| Home Assistant *(se acceso)* | `:8123` (anche `/casa`) | il tuo account di Home Assistant |
| evcc *(se acceso)* | `:7070` (anche `/evcc`) | la password scelta in evcc |
| n8n *(se acceso)* | `:5678` (anche `/n8n`) | il tuo account di n8n |
| Speedtest Tracker *(se acceso)* | `:8099` (anche `/speedtest`) | admin@mediabox.local e la password di mediabox |

L'utente è sempre **admin** e la password è quella che hai scelto durante l'installazione. **admin** serve solo per configurare: per guardare, ognuno usa il suo utente di casa.

In Cerca il **Pannello** è una delle ultime voci in alto, solo per l'amministratore (sul telefono: **Altro → Pannello**); nel Pannello la prima tessera, **Torna a Cerca**, ti riporta indietro. I vecchi indirizzi `http://mediabox.local/cerca/...` continuano a funzionare: portano alla stessa pagina di Cerca.

### 1. Aggiungi i tuoi indexer (una volta sola)

Apri **Prowlarr** dal Pannello, vai su *Indexer → Aggiungi indexer* e aggiungi quelli che usi. Prowlarr li passa da solo a Radarr e a Cerca. Senza indexer, Cerca mostra comunque la disponibilità legale e Internet Archive.

### 2. Crea gli utenti di casa

Apri le **impostazioni** (`/impostazioni`) e scrivi in *Utenti di casa* chi guarda, separati da virgole (es. `Mario, Anna, Bimbi`), poi **Salva e applica**. mediabox crea in Jellyfin un utente per ognuno:

- **senza password** e **visibile sulla TV**: nell'app Jellyfin si sceglie la propria faccia, senza scrivere niente;
- **non amministratore**, con tutte le librerie;
- ognuno ha i suoi "già visto", "Continua a guardare" e consigli.

L'utente **admin** sparisce dalla schermata della TV: resta solo per la configurazione (sulla TV si usa *Accesso manuale* se serve). Un utente tolto dall'elenco non viene cancellato da Jellyfin, perché dentro ci sono i suoi "già visto": se vuoi, toglilo da Jellyfin (*Pannello di controllo → Utenti*). Gli utenti di casa sono sempre senza password (se qualcuno ne aveva una, mediabox la toglie): la password ce l'ha solo **admin**.

### 3. Collega la TV

Installa l'app **Jellyfin** sulla TV (Android TV, Fire TV, LG, Samsung...). Come server scrivi:

```
http://mediabox.local/jellyfin
```

Se la TV non lo trova, usa l'IP: `http://192.168.1.50/jellyfin`. Molte TV non riconoscono i nomi `.local`.

---

## Come si usa Cerca

La prima volta Cerca chiede **Chi guarda?**: tocca la tua faccia (gli utenti di casa di Jellyfin). Il PC, il telefono o la TV se lo ricordano; per cambiare tocca il tuo nome in alto (sul telefono **Altro → Cambia utente**). L'**amministratore** entra dal riquadro in basso con la password di mediabox: solo lui vede il **Pannello**, gli altri utenti no.

In alto scegli il **mondo**: **Film**, **Serie TV**, **Kids** o **Musica**. Ogni mondo ha il suo colore, la sua ricerca e le sue novità:

- **Film** e **Serie TV**: una pagina come quella di Netflix (vedi sotto). Nelle Serie TV c'è anche la riga dei nuovi episodi delle serie che segui in Sonarr; scegliendo una serie si apre Sonarr, dove decidi cosa scaricare;
- **Kids**: solo cartoni e film per famiglie, con locandine più grandi e generi adatti ai bambini. In Kids non si scarica nulla e il menu sparisce: si esce solo con **"Esci da Kids"** in alto a destra. Il PC o la TV restano in Kids finché non premi quel pulsante;
- **Musica**: suggerimenti di artisti e tendenze.

Sul telefono il menu è in basso: Home, Download, Spazio e Altro (Aggiungi torrent, Controllo servizi, Kids, Cambia utente e, per l'amministratore, Pannello). Con il telecomando della TV ti sposti con le frecce: l'elemento scelto ha un bordo bianco ben visibile.

### Come è fatta

Cerca ha un aspetto suo, "il salotto la sera": sfondo scuro caldo, un solo colore d'accento (il giallo della lampada) per **Scarica**, l'avanzamento e il N° 1, e le locandine che portano tutto il resto del colore. Il carattere è uno solo, Inter, per titoli, testo e numeri: si legge bene anche dal divano e i titoli grandi restano precisi.

Al posto delle emoji ogni stato ha una **piccola animazione** che spiega cosa succede: la freccia che scende nel vassoio mentre scarica, la clessidra che si gira in coda, la lente che cerca, il quadro che entra in Jellyfin, il segno di spunta che si disegna quando è pronto. Si muovono di continuo solo le cose vive (un download che scarica); conferme ed errori si disegnano una volta. La barra di avanzamento dei download è una **pellicola** che scorre. Se nel telefono o nel PC hai attivato *Riduci movimento*, Cerca resta ferma e mostra subito lo stato finale.

I tasti che tolgono qualcosa (**Annulla** un download, **Libera spazio**, annullare una stagione) si confermano **tenendoli premuti**: il tasto si riempie e, se lasci prima, non succede niente. Funziona anche col telecomando: tieni premuto OK.

### Anteprime dei trailer

Come nelle app di streaming: se ti fermi un attimo su una locandina, col mouse o col telecomando, la scheda si allarga e parte il **trailer senza audio**; spostandoti si ferma. Anche il titolo in evidenza in cima alla home e alle piattaforme fa partire il suo trailer dopo qualche secondo, con un tasto per l'audio. Sul telefono, dove non si "passa sopra", c'è il tasto **Trailer** nella vetrina e nella scheda del film, che apre il trailer grande con l'audio.

I trailer sono video di YouTube (in modalità senza cookie) e partono uno alla volta, solo quando servono. Con la chiave TMDB ci sono per film e serie, prima in italiano; senza chiave li fornisce Radarr, solo per i film. Se un titolo non ha un trailer, la locandina resta com'è.

![Pagina iniziale di Cerca](docs/cerca-home.png)

### La pagina iniziale, come Netflix

Sotto la ricerca c'è la **fila dei generi** (Azione, Commedia, Horror…): toccane uno per vedere i titoli più visti di quel genere.

Poi, riga per riga:

1. **Perché ti piace: …** — due righe di consigli scelti in base ai generi di quello che hai visto (o messo tra i preferiti) in Jellyfin. I titoli che hai già non te li ripropone. Finché non hai visto nulla trovi "Da non perdere: Commedia / Azione" (per le serie: Dramma / Crime);
2. **Top 10 della settimana**, con il posto in un piccolo numero sulla locandina;
3. **Appena usciti**: i 10 titoli più visti usciti negli ultimi due mesi (film nei cinema italiani, serie nuove);
4. **Su Netflix, Su Prime Video, Su Disney+…**: una riga per ogni piattaforma che hai, con i titoli più visti in Italia inclusi nell'abbonamento (o gratis). Le scegli con il pulsante **Scegli le tue piattaforme** in fondo alla home, fino a 6: Netflix, Prime Video, Disney+, NOW, Apple TV+, Crunchyroll, RaiPlay e le altre disponibili in Italia. *Vedi tutti* apre la pagina della piattaforma. Sono titoli da guardare nell'app della piattaforma: mediabox non li scarica. Senza chiave TMDB le righe dei film diventano *Originali Netflix*, *Originali Prime Video*… (i film prodotti o distribuiti dalla piattaforma negli ultimi 3 anni) e quelle delle serie mostrano le serie con episodi usciti in questi giorni;
5. **Continua a guardare**: quello che hai lasciato a metà in Jellyfin, con la barra di quanto hai visto (per le serie anche il prossimo episodio). Toccalo e riparte in Jellyfin.

I consigli, "Continua a guardare" e le piattaforme scelte sono di chi sta guardando: ognuno vede i suoi.

![Scheda di un film](docs/cerca-film.png)

1. Scrivi il titolo e premi **Cerca**.
2. Scegli il film giusto dalle locandine.
3. Nella scheda del film premi **Scarica**: mediabox sceglie da solo la versione migliore (prima in italiano), la scarica e la mette in Jellyfin con i sottotitoli. Il tasto lascia il posto allo stato: cerco, in coda, in download con la pellicola che avanza, pronto. Nella stessa scheda ci sono **Trailer** e, con la chiave TMDB, **Avvisami se diventa gratis**.
4. Segui l'avanzamento nella pagina **Download**: in cima c'è quello che sta scaricando adesso e la velocità di tutti i download insieme, dal vivo; sotto, una locandina per ogni film o serie con il suo stato. Tocca una locandina per vedere i singoli file. A download finito mediabox passa il film a Radarr, che lo rinomina e lo mette nella libreria **Film** di Jellyfin con la locandina. Lo stato diventa **"Pronto in Jellyfin"** e dopo un quarto d'ora la locandina sparisce dalla pagina Download (il film resta in Jellyfin e tra gli ultimi scaricati della home). Il tasto **‹ Indietro** in alto ti riporta alla pagina da cui eri arrivato, e la locandina aperta resta aperta quando torni a Download.

### Cercare direttamente da Jellyfin

Nella ricerca di Jellyfin, sotto i risultati della libreria, compare **"Non è in libreria? Da Cerca"**: i film (e, con Sonarr, le serie) che non hai, ognuno con **Scarica** o **Segui la serie**. Il titolo arriva in Jellyfin da solo, come se l'avessi scaricato da Cerca.

- Serve aver scelto **chi guarda** in Cerca almeno una volta su quel dispositivo (lo stesso indirizzo, lo stesso cookie). Se manca, Jellyfin te lo ricorda con un link.
- Funziona dove Jellyfin usa la sua pagina web: browser, app Jellyfin per iPhone e Android, TV Samsung e LG.
- Non c'è nelle app scritte a parte: Jellyfin per Android TV e Fire TV, Swiftfin, Infuse e simili.
- Nessun plugin: Caddy fa passare la pagina principale di Jellyfin da Cerca, che aggiunge una riga di script. Se Cerca è spento, Jellyfin si apre normalmente, solo senza questa sezione.

### Cerca come app sul telefono

Puoi mettere Cerca nella schermata Home del telefono: si apre a tutto schermo, con la sua icona, come un'app.

- **iPhone (Safari)**: apri `http://mediabox.local`, premi **Condividi** (il quadrato con la freccia) e poi **Aggiungi alla schermata Home**.
- **Android (Chrome)**: apri lo stesso indirizzo, premi **⋮** e poi **Aggiungi a schermata Home** (oppure **Installa app**).

Se `mediabox.local` sul telefono non funziona, usa l'indirizzo IP (es. `http://192.168.1.50`), oppure quello di Tailscale per usarla anche fuori casa.

Su Android, con un indirizzo `http://` la scorciatoia si apre nel browser. Si apre a tutto schermo solo con un indirizzo `https://`, per esempio quello HTTPS di Tailscale. Su iPhone si apre a tutto schermo in entrambi i casi.

### Avvisami se diventa gratis

Serve la chiave TMDB facoltativa: senza, il pulsante non compare.

Nella scheda di un film premi **"Avvisami se diventa gratis"** (la campanella suona). Ogni giorno mediabox controlla se il film è comparso tra i servizi gratuiti con pubblicità, come Pluto TV o Rakuten TV:

- appena succede, lo trovi in evidenza nella pagina di Cerca;
- se hai configurato ntfy, ricevi anche una notifica sul telefono.

Per le notifiche installa l'app **ntfy** e iscriviti all'argomento che hai scelto durante l'installazione. Se l'hai saltato, scrivilo in `NTFY_TOPIC` nel file `.env` e poi esegui `mediabox configura`.

### Aggiungere un torrent trovato da te

Pagina **Aggiungi torrent**:

1. incolla un link magnet o l'indirizzo di un file `.torrent`, oppure carica il file;
2. facoltativo, cerca il film a cui si riferisce: a fine download verrà rinominato e messo in Jellyfin;
3. se non lo indichi, mediabox prova a capirlo dal nome. Se non ci riesce, nella pagina Download compare **"Scegli il film"**.

Puoi anche aggiungere i torrent direttamente da **qBittorrent** con la categoria `manuale`: mediabox li trova da solo e li gestisce allo stesso modo.

Per proteggerti da torrent falsi, qBittorrent **non scarica mai programmi** (`.exe`, `.bat`, `.scr`...).

### Priorità dei download

Nella pagina **Download** tocca una copertina: in alto scegli la priorità di quel film, di quella musica o di tutta la serie (anche le puntate che arriveranno dopo). Si sceglie finché c'è qualcosa non ancora pronto, anche se il film aspetta ancora una fonte o ha avuto un problema.

- **Urgentissimo**: scavalca tutto, torrent e altre fonti. Il torrent va in cima alla coda di qBittorrent e parte appena si libera un posto (senza superare il numero di download insieme); un download diretto non aspetta il suo turno sul sito; la musica da Soulseek, YouTube o SoundCloud fa rallentare anche torrent e download diretti. Tutto il resto scende al minimo finché non finisce. Se il film o la serie aspetta ancora che Radarr o Sonarr trovino una fonte, la ricerca parte subito, senza aspettare la notte;
- **Urgente**: passa davanti ai medi e ai bassi;
- **Medio**: com'è sempre stato, tutti insieme. È la priorità di partenza di ogni download;
- **Basso**: va al minimo finché c'è qualcosa di più importante da scaricare.

Quelli rallentati non si fermano: restano collegati alle fonti e ripartono a tutta velocità appena il più urgente finisce. Un download urgente che per ora nessuno condivide non rallenta gli altri, e se l'urgente va piano (poche fonti) gli altri si dividono la banda che lascia libera invece di restare al minimo: la linea non resta mezza vuota. Vale per i torrent (anche quelli di Radarr e Sonarr) e per i download diretti; nelle code dei siti degli anime passa avanti il più urgente. Sulle copertine un'etichetta mostra le priorità diverse da *Medio*.

### Upload ridotto al minimo

qBittorrent è impostato in modo fisso così:

- upload limitato a **100 KiB/s**;
- **8 download insieme**, gli altri aspettano in coda. I torrent lenti o senza fonti non tengono il posto, e gli *Urgentissimi* sono i primi della coda. Se per 5 minuti la velocità totale resta sotto i **4 MB/s** (`DOWNLOAD_VELOCITA_OBIETTIVO` nel file `.env`) e ci sono torrent in coda, Cerca ne fa partire 2 in più alla volta, fino a 24; se i posti in più non alzano la velocità (la linea è già piena) torna indietro e non riprova per mezz'ora, e quando va ben oltre l'obiettivo torna piano piano a 8;
- rapporto massimo **0**: appena finito il download, il torrent si **ferma**;
- **UPnP e NAT-PMP spenti**: nessuna porta viene aperta sul router;
- **niente programmi nei download**: i file `.exe`, `.msi`, `.bat`, `.scr`, `.lnk` e simili non vengono nemmeno scaricati. Un film non contiene mai programmi: sono quasi sempre torrent finti con un virus.

### Release compresse e versioni scadenti

- **Unpackerr** (acceso di base, `WITH_UNPACKERR`) estrae da solo le release in `.rar`, `.zip` o `.7z`, così Radarr, Sonarr e Lidarr le importano; dopo l'importazione toglie i file estratti.
- Radarr e Sonarr mettono in fondo, a parità di lingua, le versioni **ingrandite** ("upscaled", "AI enhanced": sembrano 1080p ma non lo sono) e quelle dei **gruppi noti per release scadenti o finte** (dall'elenco delle guide TRaSH). Si scaricano solo se non c'è altro nella stessa lingua: la lingua dell'audio resta la cosa più importante.

### VPN per i torrent

Se hai un abbonamento a una VPN, puoi far passare **solo qBittorrent** dalla VPN con **Gluetun**. Se la VPN cade, qBittorrent resta senza rete invece di scaricare con il tuo indirizzo. Il resto di mediabox (Jellyfin, Cerca, Soulseek…) non passa dalla VPN. Nel file `.env`:

```
WITH_VPN=si
VPN_FORNITORE=mullvad          # come lo scrive Gluetun: mullvad, protonvpn, airvpn, nordvpn, surfshark…
VPN_TIPO=wireguard             # oppure openvpn
VPN_WIREGUARD_CHIAVE=…         # PrivateKey dal file WireGuard del fornitore
VPN_WIREGUARD_INDIRIZZI=…      # Address dallo stesso file (es. 10.64.222.21/32)
VPN_PAESI=Switzerland          # facoltativo
```

Con OpenVPN servono invece `VPN_UTENTE` e `VPN_PASSWORD` (le credenziali OpenVPN, di solito diverse da quelle del sito). Poi esegui `mediabox configura`. I fornitori supportati sono elencati nella [wiki di Gluetun](https://github.com/qdm12/gluetun-wiki). Il port forwarding della VPN non viene impostato: i download funzionano lo stesso, perché le connessioni partono da te.

---


### Le piattaforme (Netflix, Prime Video, Disney+, NOW…)

Sotto la ricerca trovi una fila con le piattaforme, ognuna col suo logo. Toccane una: un cerchio del suo colore si apre dal tasto e Cerca **prende i colori di quella piattaforma** (il nero e rosso di Netflix, il blu di Prime Video, di Disney+ e di RaiPlay…): cambiano solo i colori e il logo, il resto resta Cerca. Si apre la sua "home", con in alto il titolo più visto di oggi su tutta la larghezza, la **Top 10**, le **novità** e una riga per genere (drammatici, azione, commedia, famiglie…). In alto scegli **Film** o **Serie**, e da **Categorie** salti direttamente a un genere. L'etichetta **Aggiunto di recente** dice cosa è appena arrivato. Per tornare ai colori di Cerca premi **Indietro** o il logo. I titoli vengono da JustWatch e sono quelli che si guardano adesso in Italia su quella piattaforma.

Cerca si ricorda l'ultima home che hai visto: quando la riapri compare subito, e si aggiorna in sottofondo solo se nel frattempo è cambiato qualcosa (al massimo ogni 10 minuti).

## Serie, anime e musica

### Serie TV

Attivale dalle **impostazioni** (`/impostazioni`, voce *Serie TV*): viene installato **Sonarr**.

- **Da Cerca** (mondo *Serie TV*): tocca una serie, nella home o tra i risultati, e premi **Scarica tutte** (oppure scegli una stagione o una puntata). Cerca la aggiunge a Sonarr con la qualità giusta (e nella cartella Anime se è un anime), e Sonarr scarica le puntate già uscite e, con *Scarica tutte*, anche quelle nuove appena escono.
- **Da questa puntata in avanti**: nella finestra della serie, accanto a ogni puntata non ancora scaricata, c'è il tasto **Da qui**. Scarica quella puntata e tutte quelle dopo (anche delle stagioni successive) già uscite, e poi quelle nuove appena escono. Le puntate prima restano come sono: comodo se hai già visto l'inizio altrove o se vuoi riprendere da metà.
- **Puntate nuove con il titolo italiano**: Sonarr cerca i torrent solo con il titolo inglese, quindi molte serie italiane non le trova da solo (*Mare fuori* per lui è *The Sea Beyond*). Per questo ogni 3 ore Cerca prende le puntate già uscite che Sonarr non ha ancora trovato e le cerca da sola con il titolo italiano, quello originale e quelli di Sonarr (la "&" vale "and": *Law & Order* trova anche i torrent scritti `Law.and.Order`). Scarica la versione nella tua lingua preferita (la puntata singola, o la stagione intera se ne mancano più di una: va bene anche un torrent con un gruppo di puntate, come `S03E01-22`, se le comprende tutte), solo se ha abbastanza fonti, e a download finito la consegna a Sonarr: la puntata compare in Jellyfin. Il titolo italiano Cerca lo impara quando apri la serie dalla sua finestra: per le serie aggiunte prima di questa versione basta aprirla una volta. Ogni 6 ore cerca allo stesso modo anche le puntate **già scaricate in un'altra lingua** (Sonarr le terrebbe "da migliorare" per sempre, perché con il titolo inglese la versione italiana non la trova): qualche serie alla volta, a turno, e quando arriva la versione nella tua lingua Sonarr la mette al posto di quella vecchia. Quelle che Cerca non trova da sé le chiede anche a Sonarr, come la lente della serie: Sonarr riconosce nomi che Cerca non capisce. Cerca riconosce anche gli anime numerati di fila (`Titolo - 02 [ITA]`). Non serve più eliminare la serie e ricercarla.
- **Anche mentre scarica in un'altra lingua**: se Sonarr sta scaricando una puntata in inglese (o in un'altra lingua che non è la preferita), ogni mezz'ora Cerca cerca la versione nella tua lingua. Se la trova parte quella e il download di Sonarr si annulla. Se però è già al 90% lo lascia finire, e la versione buona lo sostituisce appena arriva. I download senza lingua scritta (per esempio *MULTi*, che può avere anche l'italiano) non si toccano. Nella pagina Download, sotto quella puntata, c'è scritto che la sta cercando.
- **Riprovare a mano in italiano**: nella finestra della serie le puntate già in Jellyfin in un'altra lingua hanno la lingua in giallo e il tasto **In italiano** (la lingua è quella che preferisci). Toccalo per cercarla subito, anche con i torrent già provati. Se in una stagione ce ne sono più di una, in alto c'è il tasto per cercarle tutte insieme. Lo stesso tasto c'è nella pagina Download, sotto le puntate che aspettano la versione in italiano. Quello che Cerca trova parte subito e sostituisce il file quando arriva. Il resto lo chiede anche a Sonarr, che lo sostituisce appena esce.
- Le puntate finiscono in `Serie/Nome serie (Anno)/Stagione 01/`. Puoi sempre usare anche Sonarr direttamente ("Apri in Sonarr"), per esempio per scaricare solo una stagione.
- In Jellyfin ogni serie è **una sola scheda**, divisa in **stagioni** ed **episodi**.
- Jellyfin ricorda per ogni utente **gli episodi già visti** e **dove ti sei fermato**: in home trovi "Continua a guardare" e "Prossimi episodi". Se in casa siete in più, scrivili in *Utenti di casa* nelle impostazioni (vedi [Primi passi](#primi-passi)).
- Il plugin Intro Skipper aggiunge i pulsanti **"Salta intro"** e **"Salta titoli di coda"**.


### Anime

Attivali dalle **impostazioni** (voce *Anime*). In Jellyfin compare la libreria **Anime**, separata dalle serie, e Sonarr ottiene la cartella `anime`. Quando aggiungi un anime in Sonarr:

1. come *Cartella principale* scegli **/data/media/anime**;
2. come *Tipo di serie* scegli **Anime**: così Sonarr usa anche la numerazione assoluta degli episodi (es. "One Piece 1071"), che è quella usata da molti rilasci.

Per i sottotitoli degli anime aggiungi l'inglese e, se vuoi, il giapponese alle lingue (voce 6 del menu). Prowlarr passa a Sonarr anche le categorie anime degli indexer.

#### Link diretti (AnimeUnity e AnimeWorld), prima dei torrent

Per gli anime Cerca usa anche due siti con i link diretti: [AnimeUnity](https://animeunity.cx) e [AnimeWorld](https://www.animeworld.ac). Le puntate si scaricano direttamente (HTTP), senza torrent.

- **Si collega da solo**: quando apri un anime in Cerca, lo cerca su entrambi i siti e collega a ogni stagione la voce giusta, sia doppiata (ITA) sia sottotitolata. Gli spin-off (ONA, OVA, film, speciali) non vengono collegati da soli. Le serie lunghe con un'unica voce (es. *One Piece* su AnimeUnity) si collegano con la numerazione assoluta. Le voci collegate le vedi in fondo alla finestra della serie, nella sezione **Link diretti**, con il nome del sito: se ne ha scelta una sbagliata premi **Scollega**, poi cerca quella giusta, scegli la stagione e premi **Collega**.
- **I link diretti sono sempre i preferiti**: *Scarica tutte*, *Stagione*, la singola puntata e *Da qui* prendono dai siti diretti tutto quello che c'è: prima la versione nella tua lingua preferita, poi AnimeUnity, poi AnimeWorld. Se un sito non dà il file di una puntata (per esempio solo in streaming), Cerca prova da solo l'altro. Solo le puntate che nessuno dei due ha le cerca Sonarr come torrent. Le puntate prese dai siti diretti Sonarr non le cerca più, e se le stava già scaricando si fermano.
- **La versione in italiano sostituisce il resto**: se una puntata c'è già ma non in italiano (per esempio un torrent in giapponese) e su un sito diretto esiste doppiata, Cerca la scarica e la mette al posto di quella vecchia. Vale anche per gli anime che non hai mai aperto in Cerca: ogni ora guarda quelli che Sonarr ha in un'altra lingua. E la lente di una puntata (*cerca in italiano*) prova prima i siti diretti, poi i torrent.
- **Le puntate nuove**: ogni ora Cerca controlla gli anime collegati e scarica le puntate nuove (con *Scarica tutte* o *Da qui*). Se una puntata è uscita da più di 2 giorni e nessun sito ce l'ha ancora, la cerca Sonarr.
- Scarica al massimo 2 puntate alla volta per sito; le altre aspettano il loro turno nella pagina **Download**. Un download interrotto riparte da dove era. A download finito la puntata passa a Sonarr e compare in Jellyfin come le altre (`… - S01E05 - ITA.mp4`).
- I siti cambiano spesso indirizzo: se uno non risponde più, scrivi quello nuovo in `ANIMEUNITY_URL` o `ANIMEWORLD_URL` nel file `.env` e scrivi `mediabox configura`. Lascia vuoto l'indirizzo per spegnere quel sito.

#### StreamingCommunity: film e serie con link diretto (da accendere)

Lo stesso principio vale anche per **film e serie** con [StreamingCommunity](https://it.wikipedia.org/wiki/StreamingCommunity) (oggi anche *StreamingUnity*), dove quasi tutto è doppiato in italiano.

- **È spento di base.** Cambia dominio molto spesso, viene bloccato, e i domini vecchi diventano copie truffa: per questo mediabox non sceglie l'indirizzo al posto tuo. Per accenderlo scrivi l'indirizzo attuale in `STREAMINGCOMMUNITY_URL` nel file `.env` (solo se sei sicuro che sia quello vero) e scrivi `mediabox configura`.
- **Film**: il pulsante **Scarica** della scheda, se il film è su StreamingCommunity (stesso codice TMDB, o stesso titolo e anno), lo scarica da lì e lo passa a Radarr, che lo mette in Jellyfin. Se il download non riesce, passa da solo ai torrent (Radarr). Se il film c'è già in Jellyfin, decide Radarr come sempre.
- **Serie**: nella finestra della serie la sezione **Link diretti** compare per tutte le serie. StreamingCommunity si collega da solo se il titolo è proprio quello (non basta che "inizi con": *Dark* non è *Dark Matter*) e l'anno è vicino. Ha le stesse stagioni di Sonarr ("Tutte le stagioni"), e da lì in poi funziona come per gli anime: prima i link diretti, la versione italiana sostituisce le altre, le puntate nuove ogni ora.
- Il video arriva a pezzi (HLS): lo scarica **ffmpeg**, già dentro Cerca, in un file MKV con l'audio italiano. Un download interrotto ricomincia da capo, non da metà.

### Musica

La libreria **Musica** di Jellyfin c'è sempre: copia i tuoi album in `media/musica`, meglio se ordinati come `Artista/Album/01 - Brano.mp3`. Jellyfin scarica copertine e informazioni da MusicBrainz.

Per scaricare e ordinare musica in automatico attiva **Lidarr** (voce 3): cerchi un artista, scegli gli album e Lidarr li mette in `Artista/Album (Anno)/`.

#### Scaricare da Soulseek

**Soulseek** è una rete di persone che condividono la loro musica: c'è tantissimo, anche il singolo brano, album rari e versioni che sugli indexer mancano. È acceso di base (si spegne dalle impostazioni, *Musica da Soulseek*): mediabox accende **slskd**, il programma che si collega alla rete, e da lì in poi **Soulseek è la prima fonte della musica** in Cerca, per i brani, gli album, le playlist importate e le scoperte della settimana.

Come funziona quando premi *Scarica*:

1. Cerca chiede a Soulseek chi ha quel brano (o la cartella di quell'album, con circa il numero giusto di brani) e sceglie l'utente migliore: posto libero, coda corta, connessione veloce, MP3 di buona qualità o FLAC. Le versioni *live*, *remix* e simili si scartano, a meno che non le cerchi tu;
2. per un brano si scarica solo quel file, non l'album intero. Se però il brano da solo non si trova (capita spesso: il file ha un nome strano), Cerca cerca la **cartella del suo album** e, se dentro c'è proprio quel brano, scarica **l'album intero**: le cartelle degli album si trovano molto più facilmente dei singoli file. A download finito la pagina Download te lo dice. I file arrivano in `downloads/soulseek` e, finiti, Cerca li sposta in `media/musica/Artista/Album/`, dove li trovano Jellyfin e Navidrome;
3. se quell'utente non manda niente per mezz'ora, o il download si interrompe, Cerca prova da solo **un altro utente** (fino a tre), e poi gli **indexer di Prowlarr**, come prima. Nella pagina Download vedi da chi arriva e a che posto sei in coda;
4. se non c'è nemmeno sugli indexer, le ultime fonti sono **YouTube** e **SoundCloud** (vedi sotto). Anche un torrent trovato che però non scarica niente per mezz'ora (nessuno lo condivide) si toglie, e il brano o l'album si prende da YouTube o SoundCloud.

Da sapere (se non ti va bene, spegnilo dalle impostazioni):

- **si scarica solo se si condivide**: gli altri utenti vedono la tua cartella `media/musica`, in sola lettura (nessuno può cambiare o cancellare niente). L'upload è limitato (4 persone alla volta, 1 MB/s) per non occupare la connessione di casa;
- **il tuo indirizzo IP è visibile** agli altri utenti, come con i torrent. Molta della musica condivisa è protetta dal diritto d'autore: cosa scaricare lo decidi tu;
- **l'account Soulseek si crea da solo**: nome utente `mediabox-…` e password casuale, scritti nel file `.env` (`SOULSEEK_UTENTE`, `SOULSEEK_PASSWORD`). Se ne hai già uno, scrivili lì e rilancia `mediabox configura`;
- **senza aprire porte sul router** funziona lo stesso. Se apri la porta `50300` (TCP) verso il PC di mediabox, alcuni download in più riescono;
- la pagina di slskd è in `http://mediabox.local/soulseek` (utente e password di amministrazione): da lì vedi i download, le ricerche e chi sta scaricando da te. slskd usa circa 200 MB di memoria.

#### Le ultime fonti: YouTube e SoundCloud

Se un brano non c'è né su Soulseek né sui tuoi indexer (o Prowlarr non risponde), Cerca lo prende da **YouTube** e, se lì non c'è o YouTube blocca, da **SoundCloud**, con **yt-dlp**, già dentro Cerca. Vale per i brani, gli album (un brano alla volta, in ordine: ogni brano dalla prima fonte che ce l'ha), le playlist importate e le scoperte.

- Fra i risultati sceglie quello che è davvero il brano: prima i canali *Artista - Topic* di YouTube Music (l'audio del disco, senza parlato né scene del video) e i profili dell'artista, con la stessa durata del brano su Deezer. Le versioni *live*, *cover*, *remix*, *edit*, *bootleg*, *karaoke* e simili si scartano, a meno che non siano nel titolo del brano;
- si scarica **solo l'audio, così com'è**: niente ricodifica, che peggiorerebbe la qualità. YouTube dà Opus o AAC (circa 130-160 kbps), SoundCloud MP3 a 128 kbps. È meno di un FLAC o di un MP3 a 320 kbps, per questo vengono per ultime;
- **SoundCloud** serve soprattutto per artisti indipendenti, mixtape, remix e brani che su YouTube non ci sono. I brani ufficiali delle grandi etichette lì sono protetti o sono solo anteprime di 30 secondi: Cerca se ne accorge e li salta;
- Cerca scrive artista, titolo, album e numero del brano nel file e mette la copertina di Deezer accanto: i brani arrivano in `media/musica/Artista/Album/`, come gli altri. Nella pagina Download la fonte è *YouTube* o *SoundCloud* e, per un album, vedi a che brano è arrivato; se qualche brano manca te lo dice;
- ogni tanto YouTube blocca i download per qualche ora ("dimostra che non sei un robot"): intanto Cerca prova SoundCloud, e se non c'è neanche lì la pagina Download te lo dice; basta premere *Riprova* più tardi. I siti cambiano spesso: se non scarica più niente, `mediabox update` porta la versione nuova di yt-dlp;
- per spegnerli scrivi `MUSICA_YOUTUBE=no` o `MUSICA_SOUNDCLOUD=no` nel file `.env` e rilancia `mediabox configura`. Cosa scaricare, e i diritti d'autore, lo decidi tu, come per il resto.

#### Ascoltare dal telefono: Navidrome

Jellyfin è fatto soprattutto per i video. Per la musica mediabox accende anche **Navidrome**: legge la stessa cartella `media/musica` (quello che copi tu e quello che scarica Lidarr o Cerca) e funziona con le app musicali migliori, anche **offline**, **fuori casa** (con Tailscale) e **in auto** (CarPlay, Android Auto).

| Dove | App | Prezzo |
|---|---|---|
| iPhone, iPad | **Amperfy** (consigliata: CarPlay, download offline, playlist) | gratis, open source |
| iPhone, iPad | **play:Sub** | a pagamento |
| Android | **Symfonium** (crea anche mix automatici dai tuoi ascolti, come Spotify) | circa 5 € |
| Mac, Windows, Linux | **Feishin** | gratis |
| Browser | `http://mediabox.local/navidrome` | – |

Nell'app scegli **Subsonic** o **Navidrome** se te lo chiede, poi scrivi:

- **Server**: `http://mediabox.local/navidrome` (fuori casa: l'indirizzo Tailscale, es. `http://100.x.y.z/navidrome`);
- **Utente e password**: `admin` con la password di mediabox. Ogni persona di casa (*Utenti di casa* nelle impostazioni) ha anche il suo utente, con il suo nome e, come password, il nome in minuscolo (es. `Anna` / `anna`): così ognuno ha i suoi preferiti e le sue playlist. La password si cambia da Navidrome (in alto a destra → *Personale*).

#### Cercare e scaricare dall'app quello che a casa non c'è

Nelle app (Amperfy, Arpeggi, play:Sub, Symfonium…) la **ricerca** mostra anche quello che a casa non c'è ancora: brani, album e artisti presi da Deezer, con **⤓** davanti al nome. Solo quello che c'entra davvero (tutte le parole cercate nel nome dell'artista, del brano o dell'album) e poco: al massimo 5 brani, 3 album e 2 artisti. In fondo agli album c'è **⤓ Altri risultati per «…»**: aprila per vedere tutti gli altri brani che Deezer trova, anche quelli meno precisi. Li apri come gli altri e, toccando play, senti i **30 secondi di anteprima**. Per scaricarli metti il **cuore** (preferito) oppure premi **Download** nell'app: invece di salvare sul telefono i 30 secondi di anteprima, l'app dice che non è ancora disponibile e a casa parte il download vero. Col cuore: un brano o un album parte come col tasto *Scarica* di Cerca (Soulseek, poi torrent, poi YouTube e SoundCloud) e lo segui nella pagina **Download**; il cuore su un artista lo **segue** con Lidarr (tutti i suoi album ed EP), se Lidarr è acceso. Quando il download finisce il brano compare nell'app senza **⤓**, pronto anche offline.

Funziona solo con un utente di casa (lo stesso con cui accedi all'app). Le app che tengono una copia della libreria sul telefono mostrano i risultati **⤓** solo nella ricerca, non nell'elenco degli artisti e degli album.

#### Scoperte per te: musica nuova, già scaricata

Ogni settimana Cerca prepara per ognuno di casa una playlist **Scoperte · <data>** con 20 brani di artisti nuovi, simili a quelli che ami: guarda i tuoi preferiti, gli album che ascolti di più e le tue playlist in Navidrome (se non c'è ancora niente, quello che ascolti in Jellyfin), chiede a ListenBrainz gli artisti simili e prende da Deezer i loro brani più famosi, mai proposti prima. I brani si scaricano da soli e quando sono pronti arriva un avviso. Le scoperte si accendono e si spengono per ogni persona dalla pagina **Musica** (sono accese di base); le playlist delle settimane passate restano, e si cancellano da Navidrome quando vuoi.

Nella pagina **Musica** trovi anche **Le tue playlist**, quelle importate e le scoperte, da ascoltare per intero. Toccando il lettore in basso si apre il **lettore grande**: copertina, barra per spostarsi nel brano, ordine casuale, ripeti, volume e i brani che vengono dopo. Si chiude con la freccia, con Esc o trascinandolo verso il basso.

#### Ascoltare sulle casse Sonos

Sonos non sa leggere Navidrome né Jellyfin, ma sa leggere una **cartella condivisa in rete**. Accendi **Musica sulle casse Sonos** nelle impostazioni (`/impostazioni`) e salva: mediabox condivide la cartella `media/musica` **in sola lettura** (Sonos non può cambiare né cancellare niente). Poi nell'app Sonos, **Impostazioni → Libreria musicale → Aggiungi cartella condivisa**, scrivi:

- **Percorso**: `//192.168.1.10/musica`, con l'indirizzo IP del PC (Sonos spesso non conosce `mediabox.local`);
- **Nome utente**: `sonos`;
- **Password**: quella che mediabox crea da sola e mostra nelle impostazioni, sotto *Sonos* (è anche in `SONOS_PASSWORD` nel file `.env`).

Sonos vede tutta la musica: i tuoi album, quella scaricata da Cerca, Lidarr e Soulseek, e i brani delle playlist importate (le playlist di Navidrome invece no: Sonos ha le sue). La libreria di Sonos si aggiorna da sola ogni giorno, o subito da *Libreria musicale → Aggiorna*.

Cose da sapere:
- **solo Linux**: usa la porta 445, che su Windows è del sistema. Se sul PC c'è già una condivisione di rete (Samba), la porta è occupata e la condivisione di mediabox non parte: `mediabox logs samba` lo dice;
- serve un Sonos con l'app attuale (S2): i vecchissimi Sonos S1 usano un protocollo di rete troppo vecchio;
- se la musica sta su un disco USB e lo scolleghi, Sonos non la trova finché non lo ricolleghi.

#### Portare qui le playlist di Apple Music (o Spotify)

In Cerca, pagina **Musica → Importa la tua musica** (`/musica/importa`).

**Il modo più semplice è il link**: in Apple Music apri la playlist, tocca ··· → **Condividi** → **Copia link**, e incollalo nella pagina. Cerca legge i brani dalla pagina pubblica della playlist (anche con centinaia di brani), senza esportare niente e senza limiti. Va bene anche per **Brani preferiti**, che diventano i tuoi preferiti in Navidrome. La playlist deve essere condivisa; se non lo è, o se vuoi portare tante playlist insieme (anche da Spotify), usa il file CSV:

1. dal browser esporta le playlist in **CSV** con **TuneMyMusic** o **Soundiiz** (dall'iPhone Apple non lo permette): origine *Apple Music*, destinazione *File → CSV*. Per i preferiti esporta la playlist **Brani preferiti**;
2. carica i file nella pagina. Le playlist vanno all'utente con cui sei entrato in Cerca: ognuno di casa importa le sue;
3. i brani che hai già vanno subito nella playlist con lo stesso nome in Navidrome; gli altri Cerca li cerca su Deezer e li scarica da Soulseek (se è acceso), dai tuoi indexer o, come ultime fonti, da YouTube e SoundCloud, tre alla volta. Man mano che arrivano entrano nella playlist; quelli di *Brani preferiti* diventano i tuoi preferiti. A fine lavoro ricevi un avviso (ntfy), con i brani non trovati elencati nella pagina e il tasto per riprovarli.

Con molti brani ci vogliono ore. Quanti se ne trovano dipende da Soulseek (se è acceso: di solito quasi tutti) e dagli indexer musicali che hai in Prowlarr. Se cambi la password del tuo utente in Navidrome, Cerca non riesce più a creare le tue playlist: la pagina te lo dice.

La musica che c'è già compare dopo la prima scansione, in pochi minuti; quella nuova appena arriva (al più tardi entro un'ora). Navidrome è leggero (circa 50 MB di memoria): se non ti serve, spegnilo dalle impostazioni (*Musica nelle app per telefono*).

#### Radio e ascolti registrati

- **Radio**: nelle app della musica (Amperfy, Symfonium, Feishin), alla voce *Radio*, trovi le **40 radio italiane più ascoltate**, dall'archivio libero [Radio Browser](https://www.radio-browser.info). Si aggiungono solo la prima volta: poi le togli o ne aggiungi altre da Navidrome. Il numero si cambia con `RADIO_INTERNET` (0 = nessuna).
- **ListenBrainz e Last.fm**: ognuno può registrare quello che ascolta, per avere statistiche e consigli. ListenBrainz è gratuito e senza chiavi: in Navidrome apri il tuo profilo → *Impostazioni personali* e incolla il token di [listenbrainz.org](https://listenbrainz.org). Per Last.fm serve prima una chiave API gratuita ([last.fm/api](https://www.last.fm/api)) in `LASTFM_API_KEY` e `LASTFM_SEGRETO` nel file `.env`.

### Scoprire musica nuova

Nella pagina **Musica** di Cerca trovi:

- **Per te**: artisti simili a quelli che ascolti di più in Jellyfin. Più un artista è simile a vari tuoi preferiti, più sale in classifica; quelli che hai già non compaiono.
- **Di tendenza questa settimana**: gli artisti più ascoltati nel mondo.
- con Lidarr attivo, il pulsante **Segui** (nella pagina dell'artista o di un suo album): Lidarr scarica **tutti i suoi album ed EP**, e quelli che usciranno. Solo i dischi dove è lui l'artista: niente raccolte, colonne sonore, live, remix o dischi di altri dove compare solo in un "ft." (in Lidarr è il profilo *Solo i suoi dischi*). Se lo seguivi già (prima si scaricava solo l'ultimo album), premi di nuovo **Segui**: arrivano anche gli altri.

![Pagina Musica](docs/cerca-musica.png)

I suggerimenti arrivano da [ListenBrainz](https://listenbrainz.org), un servizio aperto e gratuito: non serve un account e viene inviato solo il nome degli artisti, non cosa ascolti né quando.

### Sottotitoli

**Bazarr** è attivo di serie: cerca da solo i sottotitoli dei film e delle serie, nelle lingue scelte (all'inizio italiano e inglese). Li salva accanto al video e Jellyfin li mostra subito.

Per trovarne di più in italiano crea un account gratuito su [opensubtitles.com](https://www.opensubtitles.com) e aggiungilo in *Bazarr → Impostazioni → Fornitori*.

### Saghe

I film della stessa saga (es. tutti i "Rocky" o tutti gli "Harry Potter") vengono raggruppati da soli in Jellyfin, nella sezione **Collezioni** della libreria Film.

### Plugin di Jellyfin

Oltre a Intro Skipper, mediabox installa dal catalogo ufficiale di Jellyfin:

- **Trakt**: segna su [trakt.tv](https://trakt.tv) quello che guardi, con cronologia, liste e consigli. Ognuno lo collega una volta: *Pannello di controllo → Plugin → Trakt*, sceglie il suo utente e preme **Autorizza** (serve un account gratuito su trakt.tv);
- **Fanart**: loghi, sfondi e copertine più curate da fanart.tv;
- **AniList**, solo con gli anime: titoli, trame e voti degli anime presi da AniList.

Si scelgono con `JELLYFIN_PLUGIN` nel file `.env` (predefinito `Trakt,Fanart`; vuoto = nessuno).

### Indexer protetti da Cloudflare

Alcuni siti mostrano un controllo "Sei un robot?" che blocca Prowlarr. mediabox installa **FlareSolverr**, che lo supera. Per usarlo, in Prowlarr apri l'indexer e aggiungi l'etichetta **flaresolverr**.

---

### PC con poca memoria

Se il PC ha meno di 6 GB di memoria, l'installer spegne da solo i programmi più pesanti: *Aiuto per i siti protetti* (FlareSolverr), *Musica da scaricare* (Lidarr), *Sottotitoli automatici* (Bazarr) e *Grafici del PC* (Beszel). Lo fa una volta sola e lo scrive nella finestra. Nella configurazione e nelle impostazioni quei programmi mostrano quanta memoria usano: puoi riaccenderli, ma il PC potrebbe rallentare molto e alcuni programmi potrebbero non partire. Su un PC così mediabox serve bene per cercare, scaricare e guardare film in casa; la conversione dei video al volo invece non è possibile.

### Fonti di download automatiche

- **Scarica (un clic)**: nella scheda del film Radarr sceglie da solo la versione migliore, prima quella con audio italiano (ITA/MULTI), la scarica e la mette in Jellyfin. Se più avanti esce in italiano, la sostituisce.
- **Indexer pubblici**: con `PROWLARR_PUBLICI=si` (predefinito) mediabox prova tutti gli indexer pubblici senza account che Prowlarr conosce e tiene quelli che funzionano; quelli in italiano sono usati per primi. Altri indexer (anche con account) si scrivono in `PROWLARR_INDEXER`, quelli Torznab in `INDEXER_TORZNAB`.
- **Telegram (tgarr)**: con `WITH_TGARR=si` mediabox installa [tgarr](https://tgarr.me) e lo collega a Prowlarr, Radarr e Sonarr. Apri `http://mediabox.local:8765`, entra con la password di amministrazione e collega il tuo account Telegram (QR o numero + codice; `TG_API_ID`, `TG_API_HASH` e `TG_PHONE` nel file `.env` sono facoltativi). Per i **gruppi privati** basta iscrivere quell'account ai gruppi: tgarr li indicizza da solo. Meglio un account Telegram dedicato.

## Cambiare le scelte dopo l'installazione

Apri **`http://mediabox.local/impostazioni`**: la trovi anche nel Pannello, tessera *Impostazioni*. Accedi con la password di amministrazione e trovi le stesse scelte della procedura guidata, tutte in una pagina: chiave TMDB, cosa guardi, lingue dei sottotitoli, cartella dei media e avvisi sul telefono. Il tasto **Salva e applica** si accende solo quando cambi qualcosa. mediabox rifà solo quello che usa le voci cambiate (per esempio le lingue dell'audio aggiornano solo Radarr e Sonarr, la chiave TMDB riavvia solo Cerca); gli altri programmi non si toccano. La pagina dice cosa rifà e mostra l'avanzamento. Se cambi cartella, i film già scaricati vengono spostati da soli.

Le modifiche le applica un servizio di sistema (su Linux `mediabox-impostazioni.path`, su Windows l'attività pianificata *mediabox - impostazioni dal browser*). Su un sistema senza systemd scrivi `mediabox applica-impostazioni` dopo aver salvato.

Se preferisci il terminale, c'è ancora il menu di una volta:

```bash
mediabox impostazioni
```

```
   [✔] 1. Serie TV (Sonarr le scarica e le ordina per stagioni)
   [ ] 2. Anime (libreria separata in Jellyfin, gestiti da Sonarr)
   [ ] 3. Musica con Lidarr (scarica e ordina per artista e album)
   [✔] 4. Sottotitoli automatici (Bazarr)
   [✔] 5. FlareSolverr (aiuta gli indexer protetti da Cloudflare)
   [ ] 6. Beszel (grafici di processore, memoria, dischi e temperatura, con avvisi)
   [✔] 7. Aggiornamenti automatici di mediabox quando esce una nuova versione

       l. Lingue dei sottotitoli: it,en
       n. Notifiche sul telefono (ntfy): non impostate
       c. Cartella di film, musica e download: /srv/mediabox/dati
```

Scrivi il numero di una voce per attivarla o disattivarla, oppure una lettera per cambiare lingue, notifiche o cartella. Poi scrivi `s` per salvare: mediabox installa, configura o spegne quello che serve.

Se disattivi un servizio, le sue impostazioni restano salvate: riattivandolo ritrovi tutto com'era. I file scaricati non vengono mai cancellati.

---

## Spazio, pulizia e monitoraggio

### Servizi che si bloccano

Ogni programma ha un **controllo di salute**: ogni 30 secondi dice se risponde. Se non risponde per un minuto e mezzo, il **custode** (un servizio minuscolo: 1 MB di memoria) lo riavvia da solo, e in circa due minuti torna a funzionare. Per Jellyfin, che all'accensione è lento, il controllo aspetta 10 minuti prima di cominciare.

Quando il PC è al massimo, i programmi che usi tu (Cerca, Jellyfin, il Pannello) hanno la precedenza sui lavori in sottofondo (Radarr, Sonarr, Prowlarr, qBittorrent, Bazarr, FlareSolverr). Con il PC libero non cambia niente.

### Nel Pannello

Il **Pannello** (`http://mediabox.local:8081`, da Cerca: voce *Pannello*) è la vecchia pagina iniziale: le tessere di tutti i servizi, con i numeri dal vivo dei download, e in alto processore, memoria e **spazio libero sul disco dei film**.

![Il Pannello con lo stato del PC](docs/pagina-iniziale.png)

### Avviso e pulizia automatica

Quando lo spazio libero scende sotto il **10%** (si cambia con `SOGLIA_DISCO_LIBERO` nel file `.env`), mediabox toglie da solo soltanto i **download abbandonati**, cioè download falliti o annullati che nessuno usa più da almeno 14 giorni.

Film, serie, episodi (anche già visti), musica e registrazioni **non si cancellano mai da soli**: quando serve spazio li elimini tu dalla pagina **Spazio** (vedi [Eliminare a mano](#eliminare-a-mano)).

Se dopo la pulizia lo spazio è ancora poco, ricevi un avviso sul telefono (ntfy) e in Cerca compare un riquadro rosso.

### Eliminare a mano

Nella pagina **Spazio** di Cerca, sotto *Cosa c'è sul disco*, trovi tutto quello che è stato scaricato, diviso in **Film**, **Serie**, **Anime** e **Altro**, dal più pesante. Puoi eliminare un film, una serie intera, una stagione o una singola puntata (tocca *Stagioni e puntate*): tieni premuto *Elimina* per confermare.

Eliminare vuol dire toglierlo **ovunque**:

- dal disco, compreso il torrent ancora in condivisione, così lo spazio si libera davvero;
- da **Jellyfin**, che aggiorna la libreria subito dopo;
- da Radarr e Sonarr: un film o una serie eliminati non sono più **seguiti** e non vengono riscaricati. Per una stagione o una puntata, solo quelle smettono di essere seguite: le puntate nuove continuano ad arrivare;
- i download ancora in corso e i link diretti salvati (AnimeUnity, AnimeWorld, StreamingCommunity) di quella serie.

In **Altro** ci sono le cartelle dentro *film*, *serie* e *anime* che né Radarr né Sonarr conoscono (per esempio copiate a mano): eliminarle le cancella dal disco. Musica e registrazioni non compaiono mai.

Ogni eliminazione finisce nell'elenco *Pulizie fatte*.

Nella pagina **Spazio** di Cerca una lancetta mostra quanto disco è usato, con in rosso la zona in cui si tolgono i download abbandonati. Sotto vedi cosa si potrebbe liberare, puoi lanciare la pulizia a mano tenendo premuto **"Libera"** e trovi l'elenco di tutto quello che è stato tolto. La pagina **Controllo servizi** ricorda, in questo browser, gli ultimi controlli di ogni servizio con una fila di barrette: si vede subito se un servizio "va e viene".

![Pagina Spazio](docs/cerca-spazio.png)

### Beszel: grafici e avvisi del PC

Attivalo dalle impostazioni (voce *Grafici del PC*). All'indirizzo `/beszel` trovi i grafici di processore, memoria, dischi, rete e temperatura delle ultime ore e degli ultimi giorni.

Ricevi un avviso sul telefono, se hai impostato ntfy, quando:

- il PC non risponde;
- il processore o la memoria restano oltre il 90% per 10 minuti;
- il disco supera il 90%;
- la temperatura supera 85 °C.

Per entrare in Beszel usa l'email **admin@mediabox.local** e la password di mediabox. Beszel ha il suo accesso e non usa la password dei pannelli.

![Beszel](docs/beszel.png)

Su Windows Beszel misura la macchina virtuale di Docker e non tutto il PC: i valori di disco e temperatura possono essere diversi da quelli di Windows.

---

## Notifiche sul telefono

mediabox può mandarti notifiche con l'app gratuita **ntfy**, senza account:

1. scegli un **argomento**, cioè un nome difficile da indovinare, es. `mediabox-rossi-4821`. La procedura guidata te ne propone uno, e lo cambi quando vuoi dalle impostazioni (*Avvisi sul telefono*);
2. sul telefono installa **ntfy** (Play Store, F-Droid o App Store), premi **+** e scrivi lo stesso argomento.

Riceverai un avviso quando:

- un film scaricato è **pronto in Jellyfin**;
- Radarr o Sonarr trovano da soli un film o delle puntate **in italiano** (la tua prima lingua): quando parte il download, quando è in Jellyfin, quando sostituisce una versione in un'altra lingua, e quando un MULTI scaricato risulta avere l'audio italiano. Le puntate della stessa serie arrivano in un avviso solo, e gli stessi avvisi li trovi in cima alla pagina Download di Cerca;
- un film della lista "avvisami" diventa **gratis**;
- il disco è **quasi pieno**, o mediabox ha fatto pulizia;
- mediabox si è **aggiornato**, o l'aggiornamento non è riuscito;
- con Beszel attivo, il PC non risponde, è sotto sforzo o troppo caldo.

L'argomento è come una password: chi lo conosce vede le tue notifiche. Non sceglierne uno ovvio.

---

## Aggiornamenti

**Ogni minuto** mediabox controlla su GitHub se c'è una **versione nuova** (un cambiamento nel ramo principale o una nuova Release) e, se c'è, l'aggiornamento **parte da solo**, senza aspettare la notte. Il controllo lo fa il servizio delle impostazioni, sempre acceso. Chiede a GitHub solo "è cambiato qualcosa?": finché non cambia niente, la risposta non consuma il limite di richieste di GitHub. Ogni versione nuova si prova una volta sola: se l'aggiornamento non riesce, non riparte ogni minuto, ma ci riprova il controllo di ogni notte (verso le 4:30) o il pulsante *Aggiorna ora*. Quando parte l'aggiornamento:

1. fa un backup;
2. scarica la versione nuova e installa **solo i file cambiati**;
3. rifà **solo quello che serve**: ricostruisce Cerca solo se è cambiato Cerca, scarica solo i programmi che hanno una versione nuova, riavvia solo i servizi cambiati e riconfigura i servizi solo se è cambiata la configurazione;
   alla fine toglie le versioni vecchie dei programmi, che su un disco piccolo occupano diversi GB;
4. ti avvisa sul telefono (ntfy) quando ha finito, o se qualcosa non è andato.

Il file `.env` e le tue scelte restano come sono. Le versioni dei programmi che hai cambiato a mano nel `.env` non vengono toccate.

**Dal browser:** in **Impostazioni** (`/impostazioni`) c'è il riquadro *Aggiornamenti*. Mostra la versione installata e ha due pulsanti:
- **Verifica aggiornamenti**, che controlla subito su GitHub;
- **Aggiorna ora**, che compare se c'è una versione nuova.

Mentre lavora, la pagina mostra cosa sta facendo e si ricarica da sola alla fine.

**Dal terminale:**
- per aggiornare subito: `mediabox update`;
- per vedere la versione installata e l'ultima disponibile: `mediabox versione`;
- per spegnere gli aggiornamenti automatici: nelle impostazioni, voce *Aggiornamenti automatici*.

Su Linux l'aggiornamento automatico lo fa un timer di systemd (`mediabox-aggiorna.timer`), su Windows un'attività pianificata ("mediabox - aggiornamento automatico"). I passi dell'ultimo aggiornamento sono in `aggiornamenti.log`.

> Per chi pubblica mediabox: se su GitHub ci sono **Release** (tag come `v1.4.0`), mediabox installa l'ultima Release. Ricordati di aggiornare il file `VERSION` con lo stesso numero. Se non ce n'è nessuna, segue il ramo `main`: ogni modifica unita arriva sui PC la notte dopo.

---

## TV in diretta

L'installer cerca da solo un tuner:

- **HDHomeRun** in rete → viene collegato a Jellyfin automaticamente;
- **chiavetta USB DVB-T2** (solo Linux) → viene avviato **TVHeadend** e collegato a Jellyfin, guida TV compresa;
- **nessun tuner** → restano i canali gratuiti su Internet (sotto).

### Canali gratuiti su Internet

Anche senza antenna, nella TV in diretta di Jellyfin trovi i **canali italiani gratuiti in chiaro** che le emittenti trasmettono anche su Internet (Rai, Mediaset, La7, molte locali). Cerca aggiorna ogni giorno gli elenchi di [iptv-org](https://github.com/iptv-org/iptv). Per i nazionali italiani li integra con le dirette delle emittenti elencate da [Nanobuo](https://github.com/Nanobuo/iptv-italia). I canali sono **in ordine come sul televisore**.

- **1–99**: i nazionali con il loro numero del digitale terrestre (1 Rai 1, 2 Rai 2, 3 Rai 3, 4 Rete 4, 5 Canale 5, 6 Italia 1, 7 La7, 8 TV8, 9 Nove, 20, 21 Rai 4, 22 Iris…). I numeri dei canali che non ci sono restano vuoti;
- **dal 100**: tutti gli altri canali, anche le locali, in ordine alfabetico;
- **dal 700**: le radio che trasmettono anche in video (RTL 102.5, Radio Zeta…).

Ogni canale compare una sola volta. Quando apri un nazionale italiano con più sorgenti, Cerca controlla la playlist video dalla rete di casa. Se non risponde, è vuota o rimanda a una variante non disponibile, prova un altro indirizzo dello stesso canale. Jellyfin riceve il video direttamente dalla sorgente scelta. Se la diretta si interrompe durante la visione, riapri il canale per ripetere il controllo. Alcune trasmissioni sono disponibili solo in Italia o solo sulle app delle emittenti.

Se compaiono i canali ma parte solo una diretta, aggiorna le sorgenti in **Jellyfin → Pannello di controllo → TV in diretta → Aggiorna dati guida**. Attendi che finisca e riapri un canale. Per verificare se è stata usata una riserva, esegui `mediabox logs cerca` e cerca il numero del canale. Per gli errori di riproduzione consulta anche il registro FFmpeg di Jellyfin.

`TV_INTERNET` nel file `.env`: `si` (tutti), `nazionali` (solo 1–99), `no` per spegnerli, oppure l'indirizzo di un altro elenco M3U, che Jellyfin usa così com'è. Per la guida TV vale `EPG_XMLTV_URL` (vedi sotto).

Se colleghi un tuner dopo l'installazione, rilancia `./install.sh` (o `installa.cmd`).

Per **registrare** una serie: in Jellyfin apri la *Guida*, scegli un programma e premi *Registra serie*. Le registrazioni finiscono nella libreria **Registrazioni**.

### Tuner USB: cosa resta da fare a mano

L'installer crea la rete DVB-T con l'elenco dei multiplex italiani, collega il tuner e fa partire la ricerca dei canali. Dopo **5-10 minuti**:

1. apri `http://mediabox.local/tv`;
2. vai su *Configurazione → DVB Inputs → Muxes* e controlla che diversi multiplex siano *OK*;
3. vai su *Configurazione → DVB Inputs → Servizi*, premi **"Mappa tutti i servizi"** e conferma;
4. in Jellyfin vai su *Pannello di controllo → TV in diretta* e premi **"Aggiorna dati guida"**.

Se trova pochi canali, controlla l'antenna e poi vai su *Configurazione → DVB Inputs → Reti*, seleziona "DVB-T Italia" e premi **"Forza scansione"**. Poi ripeti dal punto 3.

### HDHomeRun: la guida TV

Jellyfin non legge la guida TV dall'antenna. Per averla, metti in `EPG_XMLTV_URL` nel file `.env` l'indirizzo di una guida in formato XMLTV per l'Italia: ne esistono di gratuite, cerca "XMLTV Italia". Poi esegui `mediabox configura`.

---

## Usare mediabox fuori casa

Su Linux **Tailscale** (una rete privata gratuita) si installa e si aggiorna da solo con mediabox. Serve solo accedere, una volta:

1. apri le impostazioni (`http://mediabox.local/impostazioni`) → **Fuori casa** → **Accedi con il tuo account** (Google, Microsoft, Apple o email);
2. installa l'app **Tailscale** sul telefono, accedi con lo stesso account e tocca **Connect**;
3. apri l'indirizzo `http://100.x.x.x` che la pagina mostra. Nell'app Jellyfin usa `http://100.x.x.x/jellyfin`.

**`http://mediabox.local` anche fuori casa.** mediabox fa già la sua parte da solo: appena Tailscale si collega, sul PC parte un piccolo DNS che risponde a `mediabox.local` con l'indirizzo Tailscale (100.x.x.x), e si aggiorna se l'indirizzo cambia. Resta da dirlo a Tailscale, una volta sola, e lo fa la pagina:

1. su login.tailscale.com → **Settings → Keys** premi **Generate access token** e copia la chiave (`tskey-api-…`);
2. incollala in *Impostazioni → Fuori casa* e premi **Sistema mediabox.local**.

mediabox aggiunge a Tailscale la regola per `mediabox.local` ("Split DNS") e toglie la scadenza dell'accesso del PC (se no dopo 180 giorni sparisce da fuori casa). La chiave non viene salvata: dopo puoi cancellarla. Da quel momento sul telefono collegato a Tailscale `http://mediabox.local` funziona ovunque, anche nell'app Jellyfin (`http://mediabox.local/jellyfin`).

Senza chiave si fa a mano: login.tailscale.com → **DNS** → *Nameservers* → **Add nameserver** → *Custom*, scrivi l'indirizzo 100.x.x.x di mediabox, attiva **Restrict to domain** e scrivi `mediabox.local`; poi in *Machines* scegli "Disable key expiry" per mediabox.

Dal terminale fa lo stesso `mediabox remote`, che mostra il link per accedere. Su Windows `mediabox remote` installa Tailscale; poi si accede dall'icona di Tailscale vicino all'orologio.

Non serve aprire nessuna porta sul router. mediabox risponde solo alla rete di casa e a Tailscale: rifiuta qualsiasi altro accesso.

---

## Assistente del Pannello

La prima schermata del **Pannello** riunisce **Assistente**, **Dettatura** e **Cerca**. Sotto trovi
**Media**, **Casa e automazioni** (quando disponibili) e **Sistema**. Apri **Altri strumenti** per
i programmi di download o **Pannello completo** per tutti i widget e le risorse del PC. I contatori
si aggiornano ogni minuto a pagina visibile. Mostrano i servizi controllati da Sofa, i download di
Cerca, lo spazio dei media e, se hai collegato la chiave e la lista è completa, i flussi n8n attivi.
Gli avvisi segnalano problemi di raggiungibilità, disco quasi pieno ed errori di download delle ultime 24 ore.

### Parlare in italiano

- Tocca **Dettatura** per registrare o importare un file, correggere la trascrizione, ascoltarla,
  copiarla o scaricarla come testo. Salva il testo prima di uscire. Sono ammessi fino a 5 minuti
  e 24 MiB. Il microfono accanto al messaggio in **Assistente** serve a dettare una bozza.
- Per conversare apri **Assistente** e tocca l’onda in alto. Consenti il microfono, parla e fai
  una pausa o premi **Fine frase**. La trascrizione parte automaticamente verso il modello selezionato.
  **Piper** legge la risposta e Sofa torna in ascolto. **Salta voce** passa alla domanda successiva.
  Con **Pausa**, **Riprendi** e **Termina** controlli la sessione. Cambiare pagina spegne il microfono.
  Fai una domanda per volta, entro un minuto. Le azioni proposte richiedono comunque il pulsante di conferma.
  Trovi nella cronologia le domande inviate con successo e le risposte. Puoi riascoltarle con l’altoparlante.
  Una registrazione interrotta prima dell’invio viene scartata.
- Su iPhone e negli altri browser il microfono richiede una pagina HTTPS. Da HTTP puoi importare un audio
  o usare il microfono della tastiera. Con Tailscale connesso su Ubuntu e sul telefono, scrivi
  **Attiva HTTPS voce** in chat e conferma. Dopo un minuto scrivi **Esito HTTPS voce** e apri il link.
  Il timer del PC configura Tailscale Serve per il Pannello sulla porta 8443, senza Funnel. Restano le
  credenziali del Pannello. Il nome DNS del nodo compare nei registri pubblici dei certificati.
  In [Tailscale → DNS](https://login.tailscale.com/admin/dns) devono essere abilitati MagicDNS
  e HTTPS Certificates. Serve deve essere autorizzato sul PC. Configurazioni preesistenti diverse
  restano invariate. **Disattiva HTTPS voce** chiude il collegamento dopo conferma.
- Il servizio Docker **dettatura** si avvia anche con Letta spenta. Al primo avvio scarica circa 253 MB
  di modelli da Hugging Face e verifica le impronte SHA-256. Usa [whisper.cpp](https://github.com/ggml-org/whisper.cpp)
  Small Q5_1 con pywhispercpp e [Piper](https://github.com/OHF-Voice/piper1-gpl) con la voce
  [Paola medium](https://huggingface.co/rhasspy/piper-voices/tree/main/it/it_IT/paola/medium).
  L’audio è elaborato sul PC in memoria temporanea. Su CPU possono passare diversi secondi tra domanda
  e risposta. Le trascrizioni possono contenere errori. Controlla i dati prima di autorizzare azioni.

### Chat e automazioni

Apri **Pannello → Assistente** da casa o con Tailscale. L’indirizzo predefinito è
`http://mediabox.local:8081/assistente/`. Se il nome non risponde usa l’IP Tailscale del PC al posto di
`mediabox.local`. Accedi con le credenziali del Pannello. Le chat sono condivise da chi ha questo accesso.

- **Conversazioni.** Scrivi direttamente nella chat. Per esempio «Controlla Cerca» fa una verifica
  immediata. «Avvisami se smette di rispondere» prepara un piano n8n. Dal menu a sinistra puoi aprire,
  creare e rinominare le conversazioni. Sul telefono tocca il menu in alto a sinistra. Ogni chat
  conserva il suo argomento, il piano in sospeso e la cronologia. Ritrovi gli scambi già disponibili
  sotto **Chat precedente**. Scorri verso l’alto per caricare le pagine precedenti di 40 scambi.
- **Modello locale.** Scrivi «Attiva Letta» e conferma per installare Ollama, Qwen3 4B Instruct e Letta Code locale.
  L’installazione richiede Internet, diversi GB di spazio e qualche minuto. Controlla l’avanzamento in
  **Impostazioni** e ricarica la pagina. Il primo avvio può essere lento. Su 8 GB controlla prima la RAM
  disponibile e spegni eventuali moduli pesanti. Se l’AI non parte puoi disattivarla anche da
  **Impostazioni → Manutenzione**. I comandi e gli appunti funzionano anche senza AI.
- **Domande su Sofa.** Scrivi «Aiuto», «Versione Sofa», «Quali programmi sono attivi?» o «Stato Jellyfin».
  La chat consulta la guida della versione installata per le domande d’uso. «Moduli» indica la
  configurazione, «Controlla i servizi» verifica la raggiungibilità dei programmi supportati.
  «Terminale» e «Esito terminale» avviano e mostrano la diagnosi Linux predefinita.
- **Libreria e download.** Chiedi «Abbiamo scaricato la serie …?», «E la stagione 2?» o «Cosa stiamo
  scaricando?». Per 15 minuti puoi riprendere l’ultimo titolo indicando la stagione. L’Assistente chiede a
  Cerca una lettura amministrativa della libreria Jellyfin, delle serie in Sonarr se configurato, dei
  trasferimenti qBittorrent e degli ultimi 500 download in Cerca. I risultati sono limitati alle prime
  corrispondenze. La presenza di una serie in catalogo da sola non garantisce che ci siano tutti gli episodi.
  Le richieste riconosciute localmente restano sul PC anche con un modello esterno selezionato. Per le
  altre domande, il modello può chiedere una lettura tra quelle ammesse. Sofa mostra i dati direttamente
  in chat. Qwen locale può usarli nelle risposte successive. Chi accede al Pannello può vedere questi risultati e la cronologia.
- **Memoria.** Scrivi «Ricorda che preferisco i thriller» e poi «Cosa ricordi?». Gli appunti espliciti
  (1.500 caratteri complessivi) sono condivisi fra le chat e forniti a Qwen. Con «Cerca nelle chat»
  seguito da parole chiave puoi ritrovare fino a cinque estratti fra gli ultimi 2.000 scambi.
  Per le risposte libere Sofa usa fino a sei scambi recenti della chat con lo stesso provider, entro
  il limite di spazio del modello. Conversazioni, appunti, piani e richieste di coding locale possono
  rimanere nei volumi e nei backup. Evita segreti nei messaggi e nei file.
- **Memoria automatica locale.** Sofa cerca preferenze e abitudini espresse in prima persona negli scambi
  dell’utente, anche nelle chat precedenti (fino a 2.000 scambi al primo recupero). Conserva al massimo
  40 frasi e ne propone fino a 8 a Letta per le risposte locali. Il riconoscimento è basato su regole,
  può sbagliare e lascia invariati i pesi di Qwen. Controlla con «Cosa ricordi?». Puoi scrivere
  «Dimentica ricordo 1», «Svuota memoria automatica» o «Disattiva memoria automatica». Questi comandi
  lasciano intatte la cronologia e le copie di backup.
- **Rete e casa.** «Rete PC» legge gli indirizzi LAN e Tailscale, MAC e gateway rilevati da Ubuntu.
  Per un IP stabile a casa riserva l’indirizzo al MAC della scheda nel DHCP del router.
  Con il token salvato in **Impostazioni → Casa** puoi leggere gli stati di Home Assistant e chiedere
  «Quali luci sono accese?» o «Spegni la luce in cucina». Per luci, prese e ventilatori controlla
  il dispositivo e conferma l’azione. I comandi sono limitati alle operazioni supportate.
- **PC e n8n.** Su Linux la diagnosi raccoglie kernel, uptime, RAM, spazio e stato dei container con il
  controllo di ogni minuto. Scrivi «Esito terminale» per leggere il risultato. Sono ammessi solo comandi
  predefiniti. Riavvii e modifiche ai moduli Letta, n8n e Speedtest richiedono conferma. Per n8n crea subito
  l’utente proprietario, poi aggiungi in **Chiavi e modelli** la chiave generata in **Settings → n8n API**.
  Scrivi «Elenca flussi n8n e cosa fanno», poi «E il secondo?». Sofa descrive le regole dei propri
  flussi e i tipi di nodi abilitati negli altri, fino a 12 dettagli per volta. Controlla in n8n
  collegamenti, parametri ed esecuzioni. Il comando «Crea in n8n un controllo Cerca ogni 15 minuti»
  permette anche senza AI di salvare una bozza semplice. Vale per Jellyfin o Cerca ogni 5, 10, 15 o 30 minuti.
- **Assistente interno di n8n.** Se sono accesi sia n8n sia Letta e Qwen è pronto, nella finestra
  **Connect a model** scegli **Self-hosted or OpenAI-compatible endpoint**. Inserisci
  `http://ollama.internal:11434/v1` in **Base URL**, lascia vuoto **API key** e usa
  `qwen3:4b-instruct-2507-q4_K_M` come **Model**. Il collegamento interno Docker consente di elencare
  i modelli e generare risposte. La chiave n8n usata da Sofa è separata. Questo assistente di n8n
  ha una propria cronologia. Il modello piccolo può fallire su flussi complessi o richieste molto lunghe.
- **Progetta un flusso con l’AI.** Scegli Qwen o un provider collegato e scrivi per esempio «Ogni lunedì alle 8 ricordami di fare il backup e controlla ogni 30 minuti
  se restano meno di 10 GiB liberi». Rispondi alle eventuali domande in chat. Il modello interpreta la richiesta
  e Sofa verifica fino a sei regole per flusso. Puoi combinare promemoria, spazio sul disco dati,
  disponibilità dei servizi, treni diretti, pioggia e altre fonti pubbliche. Sofa costruisce i nodi da
  queste regole. I controlli programmati funzionano anche a modello spento.
  - **Pioggia.** Per esempio «Ogni sera alle 19 controlla se domani alle 8 pioverà a Bologna. Se sì,
    ricordami l’ombrello». In anteprima Sofa cerca il comune italiano su Open-Meteo. All’ora scelta
    consulta la previsione per le coordinate mostrate. Avvisa se la somma di pioggia e rovesci
    prevista nell’ora che inizia all’orario richiesto supera zero millimetri. Fonte
    [Open-Meteo](https://open-meteo.com/), dati geografici [GeoNames](https://www.geonames.org/).
  - **Pagine pubbliche.** Per esempio «Avvisami oggi quando aprono le iscrizioni alla gara…».
    Sofa può cercare la fonte su Brave Search e DuckDuckGo. I motori ricevono parole della domanda
    anche usando l’AI locale. Non inserire dati privati. Qwen sul PC propone una pagina e frasi da cercare.
    Verifica fonte, testo e intervallo prima di confermare. Il controllo predefinito è ogni 5 minuti,
    con un unico avviso alla corrispondenza. «Oggi» e «domani» limitano il giorno in ora italiana.
    Dopo la scadenza il flusso può restare in n8n senza interrogare il sito. Il testo può essere ambiguo.
    Pagine dinamiche, blocchi automatici o login possono impedire la lettura. Per una ricerca singola
    scrivi «Cerca online…». Sofa può combinare fino a quattro letture e riassumerle con Qwen.
  - **Nuovi servizi.** Indica un’API pubblica HTTPS che risponde in JSON e il campo da controllare.
    Per esempio «Ogni 30 minuti leggi l’URL … e se dati.0.posti è inferiore a 5 invia Rimangono
    {valore} posti». Puoi chiedere confronti numerici, uguaglianza, diversità o «contiene».
    Controlla l’indirizzo completo, eventuali parametri e il testo in anteprima. Usa esclusivamente
    indirizzi pubblici e senza credenziali. Il modello può sbagliare URL o nome del campo.
    **Crea e attiva** prova la lettura dopo la conferma, prima di creare il flusso. **Salva bozza**
    la rimanda all’esecuzione. Sono ammessi solo GET verso nomi DNS con IPv4 pubblici sulla porta
    HTTPS standard, senza reindirizzamenti, fino a 512 KiB. Non si possono aggiungere script o
    autorizzazioni nell’URL. I controlli raggiungono il sito indicato dall’indirizzo IP del PC.
  - Se la connessione con Letta si interrompe durante la preparazione del piano, Sofa riprova
    direttamente con lo stesso Qwen locale tramite Ollama. In questo caso il piano riporta
    **Qwen locale · Letta non disponibile**. La chat ordinaria continua a usare Letta per la memoria.
    Se ViaggiaTreno risponde HTTP 403, Sofa consulta l’elenco e i tabelloni pubblici di RFI.
    Su RFI i cambi di binario si riferiscono al primo binario osservato durante il controllo.
    Le fermate intermedie devono essere identificabili sul tabellone. Una fermata assente o
    ambigua può impedire il riconoscimento della corsa.
  - Verifica giorni, orari italiani e soglie. Puoi correggere il piano scrivendo «Solo il lunedì»
    o «Sposta alle 9». Scrivi «Rivedi piano» per rinnovare la conferma oppure «Annulla» per chiudere
    la proposta. L’anteprima funziona anche prima di collegare n8n. Solo **Salva bozza**
    o **Crea e attiva in n8n** inviano il flusso a n8n. La conferma vale una volta per due minuti.
    La chiave n8n deve consentire la creazione e, per pubblicare, l’attivazione. Per elencare i flussi
    serve il permesso di lettura. Puoi sospendere il flusso da n8n.
  - Per attivare gli avvisi, configura un argomento ntfy riservato in **Impostazioni** e iscriviti
    dal telefono. Il server ntfy riceve il testo degli avvisi. Proteggi anche l’accesso a n8n,
    che conserva le esecuzioni e il token di ciascun controllo. Le regole sono nel volume
    `assistente_dati` e richiedono il servizio Assistente in funzione.
  - Per i treni indica stazioni e orari di partenza, anche per il ritorno. In assenza di indicazioni
    il modello usa lunedì–venerdì e un ritardo minimo di 6 minuti. Sofa cerca le stazioni su ViaggiaTreno
    già durante l’anteprima. Controlla la corsa ogni due minuti da 40 minuti prima a 10 minuti dopo
    la partenza e segnala anche soppressioni e cambi di binario dichiarati. Un treno assente dal
    tabellone non genera un avviso di soppressione. La disponibilità dei dati non è garantita.
    ViaggiaTreno può reindirizzare le letture pubbliche a HTTP in chiaro sullo stesso sito.
- **Chiavi e modelli.** Dal menu puoi aggiungere OpenAI, DeepSeek, OpenRouter, Groq o Gemini e cambiare il modello suggerito.
  OpenRouter offre anche `openrouter/free`. Verifica sempre disponibilità, quote e prezzi. Se scegli un
  provider esterno, al momento dell’invio può ricevere la domanda, gli scambi recenti con quel provider nella
  stessa chat, estratti della guida, il tipo di consultazione locale, il nome del servizio appena
  verificato, il contesto dell’automazione con le regole disponibili oppure il file con percorso e
  richiesta di coding. Gli appunti vengono inclusi nelle domande libere solo se spunti la casella.
  Puoi anche autorizzare l’invio della domanda e dell’esito dell’ultimo controllo locale per farlo
  interpretare dal modello. Entrambe le scelte valgono per un singolo invio. Le chiavi sono in file locali
  con accesso limitato, leggibili dall’amministratore del sistema. Il volume `assistente_chiavi` è escluso
  dai backup. Reinseriscile se cambi PC. Su HTTP usa Tailscale o una rete fidata.
- **Coding.** Collega un token GitHub limitato ai repository necessari, con permessi di lettura e scrittura
  su Contents e Pull requests. Specifica `proprietario/repository` e un file esistente sul ramo predefinito
  (massimo 30 kB, fino a 3.600 caratteri per Qwen). Modificalo a mano o chiedi una proposta. Verifica
  il confronto completo, specialmente eventuali tagli del modello. Approvando crei un ramo e una pull
  request in bozza. Potrebbero partire le automazioni del repository. Controlla i test e fai il merge su
  GitHub. Il servizio non esegue il codice sul PC.

## Casa: mediabox come server di casa

Oltre a film e musica, mediabox può tenere acceso qualche programma utile per la casa. Sono **spenti** finché non li accendi, tranne **Casse Alexa in AirPlay**, che è acceso di base (su Linux) ma non fa niente finché non lo colleghi.

Si accendono dal telefono: **`http://mediabox.local/impostazioni` → Casa**, spunta il programma e premi **Salva e applica**. mediabox scarica e avvia solo quello, lo prepara e ti manda una **notifica** con l'indirizzo e il primo passo. Sotto ogni programma acceso, nella stessa pagina, ci sono i **primi passi** in ordine. Spegnendolo, i suoi dati restano (anche nel backup): riaccendendolo ritrovi tutto.

| Programma | Cosa fa | Indirizzo | Memoria |
|---|---|---|---|
| AdGuard Home | blocca pubblicità e tracker per tutta la casa e per i telefoni con Tailscale | `http://mediabox.local:3053` | ~80 MB |
| Home Assistant | domotica: condizionatori, prese, inverter, auto, HomeKit | `http://mediabox.local:8123` | ~600 MB |
| evcc | carica l'auto con il surplus del fotovoltaico | `http://mediabox.local:7070` | ~80 MB |
| n8n | automazioni tra i tuoi servizi, con notifiche sul telefono | `http://mediabox.local:5678` | ~400 MB |
| Speedtest Tracker | un test della linea ogni ora, con avviso se va piano | `http://mediabox.local:8099` | ~150 MB |
| Casse Alexa in AirPlay | gli Echo nel menu AirPlay di iPhone e Mac | `http://mediabox.local:8098` | ~120 MB |

Le pagine si aprono solo da casa o con Tailscale (nessuna porta da aprire sul router; solo le casse Alexa usano un tunnel, per il flusso audio). Ognuno ha la sua porta perché non funziona sotto un percorso di mediabox; gli indirizzi brevi `http://mediabox.local/adguard`, `/casa`, `/evcc`, `/n8n`, `/speedtest`, `/airplay` ti portano lì. n8n e Speedtest Tracker girano "in sottofondo": se il PC è impegnato, Cerca, Jellyfin e il Pannello hanno la precedenza; Home Assistant ed evcc restano sempre pronti. Nel **Pannello** trovi **Casa e automazioni** e, sotto **Sistema**, gli strumenti di rete. **Pannello completo** contiene anche i widget. Su un PC con poca memoria la pagina avvisa prima di accendere Home Assistant o n8n. Su Windows AdGuard Home, Home Assistant e le casse Alexa in AirPlay non ci sono (servono la rete del PC e la porta 53).

Le password e i token stanno solo nel file `.env` del PC, mai nel codice di mediabox. La pagina delle impostazioni non li mostra mai: un campo vuoto vuol dire "tieni quello di adesso".

**Foto dei telefoni (Immich)** si accende allo stesso modo, in *Impostazioni → Cosa guardi → Foto dei telefoni*.

### AdGuard Home (blocco della pubblicità)

**Cosa fa.** Fa da DNS: quando un dispositivo cerca un sito di pubblicità o di tracciamento, risponde "non esiste". Funziona per tutto quello che usa il suo DNS: telefoni, TV, console, anche dentro le app. È già pronto con DNS cifrati (Cloudflare e Quad9) e tre liste di blocco comuni (AdGuard DNS filter, AdAway, OISD small).

**Come si accende.** *Impostazioni → Casa → Blocco della pubblicità*.

**Primi passi dal telefono.**

1. Apri `http://mediabox.local:3053` ed entra con **admin** e la password di mediabox (oppure quella scritta in `ADGUARD_PASSWORD` nel `.env`, se l'hai messa prima di accenderlo).
2. **Fuori casa, con Tailscale** (consigliato): login.tailscale.com → **DNS** → *Nameservers* → **Global nameservers** → **Add nameserver** → *Custom*, scrivi l'indirizzo 100.x.x.x di mediabox (lo trovi in *Impostazioni → Fuori casa*) e attiva **Override local DNS**. Da quel momento ogni dispositivo con Tailscale acceso usa AdGuard, ovunque sia, e `mediabox.local` continua a funzionare. Non serve nessun "exit node".
3. **In casa, per tutta la rete** (facoltativo): nel router dai prima al PC un indirizzo fisso (*prenotazione DHCP*), poi metti come DNS l'indirizzo di casa del PC (es. `192.168.1.50`) e **lascia vuoto il secondo DNS** (se no la pubblicità passa da lì).

**Come funziona.** Davanti ad AdGuard c'è il piccolo DNS di mediabox (lo stesso che fa funzionare `mediabox.local` fuori casa). Risponde a `mediabox.local` con l'indirizzo giusto per chi chiede (quello di casa in casa, quello Tailscale da Tailscale) e passa tutto il resto ad AdGuard. Non tocca il DNS del PC stesso (systemd-resolved), quindi niente conflitti sulla porta 53. Se AdGuard si ferma (aggiornamento, guasto), il DNS di mediabox passa **da solo** a un DNS normale: Internet e `mediabox.local` continuano a funzionare, senza filtro; dopo 3 minuti arriva un avviso sul telefono e un altro quando AdGuard torna. Spegnendo AdGuard dalle impostazioni, il DNS torna da solo come prima.

**Problemi comuni.**

- *Un sito o un'app non funziona più*: in AdGuard → **Registro delle query** cerca il nome bloccato e premi **Sblocca**.
- *Nelle statistiche c'è un solo dispositivo*: è normale, tutte le richieste passano dal DNS di mediabox, che le gira ad AdGuard.
- *Fuori casa senza Internet con Tailscale acceso*: il PC di casa è spento o senza rete. Spegni Tailscale sul telefono o togli il nameserver globale da login.tailscale.com finché il PC non torna.
- *Ho cambiato la password di AdGuard dalla sua pagina*: scrivi quella nuova in `ADGUARD_PASSWORD` nel `.env`, se no mediabox (e il Pannello) non riescono più ad entrare.

### Home Assistant (domotica)

**Cosa fa.** Controlla e automatizza i dispositivi di casa. mediabox installa la versione "Container" con la rete del PC (serve per HomeKit e per trovare i dispositivi), con già dentro **HACS**, **Midea AC LAN** (condizionatori Midea/NetHome Plus), **Meross LAN** e **Solarman** (inverter ZCS Azzurro ibridi, con le definizioni Sofar compatibili). Queste integrazioni restano alla versione provata con mediabox e si aggiornano con mediabox; se ne aggiorni una da HACS, da quel momento la gestisci tu e mediabox non la tocca più. La tua configurazione non viene mai sovrascritta.

**Come si accende.** *Impostazioni → Casa → Domotica*. Il primo avvio richiede qualche minuto.

**Primi passi dal telefono.**

1. Apri `http://<indirizzo del PC>:8123` (es. `http://192.168.1.50:8123`) e crea il tuo account: il primo è l'amministratore. Poi nome della casa, posizione e fuso orario.
2. *Impostazioni → Dispositivi e servizi → Aggiungi integrazione*: trovi già **Midea AC LAN**, **Meross LAN** e **Solarman**. Per l'inverter ZCS Azzurro scegli `sofar_hybrid.yaml` se è monofase, `sofar_g3hyd.yaml` se è trifase. **HACS** chiede di collegare il tuo account GitHub con un codice.
3. Dallo stesso pulsante aggiungi le integrazioni ufficiali: **Blink**, **Teslemetry**, **Tesla Fleet**, **HomeKit Bridge**.
4. **HomeKit Bridge**: l'abbinamento con l'app Casa va fatto con il telefono **sulla Wi-Fi di casa** (non da fuori con Tailscale). Il codice da inquadrare compare tra le notifiche di Home Assistant.
5. Per i numeri nel Pannello: il tuo profilo (in basso a sinistra) → **Sicurezza** → **Token di accesso a lungo termine** → **Crea token**. Copialo e incollalo in *Impostazioni → Casa → Token di Home Assistant*, poi **Salva e applica**.

**Problemi comuni.**

- *mediabox.local:8123 non si apre ma l'indirizzo numerico sì*: alcuni telefoni non risolvono `.local` per le porte diverse dalla 80; usa l'indirizzo numerico.
- *HomeKit non trova il bridge*: telefono e PC devono essere sulla stessa rete Wi-Fi/cavo di casa, non su una rete ospiti.
- *Un'integrazione personalizzata non c'è*: il PC era senza Internet quando l'ha scaricata; riprova da *Impostazioni → Salva e applica* (o al prossimo aggiornamento).
- *Inverter ZCS "HP"*: le definizioni comprese in Solarman sono quelle Sofar (HYD ES/EP e G3); per un modello non coperto si può aggiungere un file in `custom_components/solarman/inverter_definitions` da HACS.

### evcc (ricarica dell'auto col sole)

**Cosa fa.** Decide quando e quanto caricare l'auto guardando la produzione del fotovoltaico, la batteria di casa e il prezzo. Si configura tutto dalla sua pagina, senza scrivere file.

**Come si accende.** *Impostazioni → Casa → Ricarica dell'auto col sole*. Se al PC è collegato un adattatore USB-RS485, mediabox lo passa da solo a evcc come `/dev/ttyUSB0` (se non c'è, evcc parte lo stesso).

**Primi passi dal telefono.**

1. Apri `http://mediabox.local:7070` e scegli la password di amministrazione.
2. Menu → **Configurazione**: aggiungi l'impianto (**ZCS Azzurro Hybrid Inverter** o **Sofar Solar**: *Modbus TCP* con l'indirizzo dell'adattatore Wi-Fi/LAN dell'inverter, oppure *RS485* con `/dev/ttyUSB0`), poi il veicolo **Tesla** e la tua wallbox.
3. Collegamento con Home Assistant (facoltativo, senza broker MQTT): in Home Assistant **HACS → cerca "evcc" → installa**, poi aggiungi l'integrazione con l'indirizzo `http://127.0.0.1:7070`. Al contrario, se l'inverter lo legge già Home Assistant, in evcc puoi usarlo come fonte con l'indirizzo che trovi nei primi passi della pagina e un token di Home Assistant.

**Problemi comuni.**

- *L'inverter non risponde in Modbus TCP*: l'adattatore dell'inverter accetta spesso un collegamento solo; se lo usa già Home Assistant (Solarman), usa in evcc la fonte "Home Assistant".
- *Ho collegato o staccato l'adattatore USB*: mediabox se ne accorge da solo entro un minuto (anche dopo un riavvio del PC) e fa ripartire solo evcc. Per non passarlo mai: `EVCC_SERIALE=no` nel `.env`; per sceglierne uno preciso tra più adattatori: `EVCC_SERIALE=/dev/serial/by-id/…`.

### n8n (automazioni)

**Cosa fa.** Flussi automatici "quando succede questo, fai quello" tra servizi web, Home Assistant e le notifiche sul telefono. Dati in un database SQLite nel suo volume (anche nel backup).

**Come si accende.** *Impostazioni → Casa → Automazioni*.

**Primi passi dal telefono.**

1. Apri `http://mediabox.local:5678` e crea l'**utente proprietario** (email e password a tua scelta): chi si registra per primo comanda n8n.
2. Per una notifica sul telefono: nodo **HTTP Request**, metodo POST, indirizzo `{{ $env.NTFY_SERVER }}/{{ $env.NTFY_TOPIC }}`, il testo nel corpo (le variabili sono già impostate da mediabox).
3. Per parlare con Home Assistant usa l'indirizzo indicato nei primi passi della pagina e un token di Home Assistant.

**Problemi comuni.** n8n funziona in HTTP (in casa e su Tailscale), con i cookie "non sicuri" già permessi: se il browser rifiuta l'accesso, apri l'indirizzo esatto `http://mediabox.local:5678` (non `https`).

### Speedtest Tracker (velocità di Internet)

**Cosa fa.** Un test della linea ogni ora e i grafici; se imposti una soglia, una notifica quando il download scende sotto. Pensato per qualche settimana: quando non serve più spegnilo, i risultati restano nel backup.

**Come si accende.** *Impostazioni → Casa → Velocità di Internet*; nello stesso riquadro scrivi la soglia in Mbps (vuoto = nessun avviso).

**Primi passi dal telefono.**

1. Apri `http://mediabox.local:8099` ed entra con **admin@mediabox.local** e la password di mediabox.
2. Per i numeri nel Pannello: profilo → **API Tokens** → crea un token con permesso *read* e incollalo in *Impostazioni → Casa → Token di Speedtest Tracker*.

**Problemi comuni.** La soglia e il canale delle notifiche li tiene allineati mediabox: se li cambi dalla pagina di Speedtest Tracker, al prossimo *Salva e applica* tornano quelli delle impostazioni di mediabox.

### Casse Alexa in AirPlay

**Cosa fa.** Ogni Echo che scegli diventa una cassa AirPlay 2: la trovi nel menu AirPlay di iPhone, iPad e Mac, da qualsiasi app. Usa [alexa-via-airplay](https://github.com/btreitz/alexa-via-airplay) (licenza MIT), costruito dal codice fermo a una versione precisa (`AIRPLAY_SORGENTE`): non si aggiorna da solo.

**Come si accende.** È già acceso; per spegnerlo: *Impostazioni → Casa → Casse Alexa in AirPlay*. La prima volta si costruisce il programma: qualche minuto. Se la costruzione non riesce, mediabox spegne solo questo modulo e va avanti con il resto: riaccendilo da lì per riprovare.

**Primi passi.**

1. Su dash.cloudflare.com → **Zero Trust → Networks → Tunnels** crea un tunnel di tipo *Cloudflared*. Incolla il token in *Impostazioni → Casa → Token del tunnel Cloudflare*, poi **Salva e applica**.
2. Nel tunnel aggiungi un **Public hostname**, es. `airplay.iltuodominio.it` (un solo livello, se no il certificato gratuito non vale), tipo **HTTP**, indirizzo `127.0.0.1:8095`. Non indicare mai la porta 8098: quella pagina non ha password.
3. Apri `http://mediabox.local:8098` e segui i quattro passi: indirizzo pubblico, accesso ad Amazon, skill privata da incollare nella console Alexa, scelta degli Echo.
4. Sull'iPhone, con la Wi-Fi di casa: **Centro di Controllo → AirPlay** e scegli l'Echo.

**Sicurezza.** Da Internet si raggiunge solo il flusso audio, e solo con un link firmato valido 60 secondi, dall'indirizzo di casa e mentre stai ascoltando. L'accesso ad Amazon resta nel volume `airplay_dati`, quindi anche nei backup: trattali come una password.

**Limiti.** Ritardo da 1 a 4 secondi (non adatto ai video). Le coppie stereo e i gruppi creati nell'app Alexa non funzionano. Usa un'API di Amazon non ufficiale, che può cambiare senza preavviso.

**Problemi comuni.**

- *"Another mDNS responder" in Diagnostics*: è quello che fa funzionare `mediabox.local`. Di solito convivono; conta solo se gli Echo non compaiono.
- *Gli Echo non compaiono*: iPhone e PC devono essere sulla stessa rete di casa; da fuori con Tailscale AirPlay non funziona.
- *L'Echo dice che c'è un problema*: controlla l'indirizzo pubblico nella pagina e che il tunnel sia collegato su Cloudflare.

---

## Il comando mediabox

Su Linux scrivilo in un terminale; su Windows in PowerShell o nel Prompt dei comandi.

| Comando | Cosa fa |
|---|---|
| `mediabox status` | mostra quali servizi sono accesi |
| `mediabox up` / `mediabox down` | accende / spegne tutto |
| `mediabox restart [servizio]` | riavvia tutto o un servizio (es. `mediabox restart jellyfin`) |
| `mediabox logs [servizio]` | mostra i messaggi di un servizio (Ctrl+C per uscire) |
| `mediabox impostazioni` | cambia cosa usi dal terminale (più comodo dal browser: `/impostazioni`) |
| `mediabox azzera-jellyfin` | rifà Jellyfin da zero con l'utente di mediabox (i film restano) |
| `mediabox configura` | riapplica la configurazione dopo una modifica al file `.env` |
| `mediabox update` | aggiorna mediabox (fa prima un backup, poi rifà solo quello che è cambiato) |
| `mediabox versione` | mostra la versione installata e l'ultima disponibile |
| `mediabox backup` | crea un backup |
| `mediabox restore <file>` | ripristina un backup |
| `mediabox trasloco` | prepara il cambio di PC: copia fresca della configurazione sul disco dei media, poi spegne mediabox |
| `mediabox remote` | mostra il link per accedere a Tailscale (accesso da fuori casa) |
| `mediabox indirizzi` | mostra gli indirizzi da aprire nel browser |

---

## Backup

```bash
mediabox backup
```

Il comando crea un file in `/opt/mediabox/backup/` (Windows: `C:\Mediabox\backup\`) con:

- le impostazioni di mediabox (`.env`, che contiene anche la password);
- la configurazione di tutti i servizi (con Immich anche il database delle foto: album, volti, account), compresi i programmi di *Casa* (Home Assistant, evcc, n8n, AdGuard, Speedtest Tracker), anche se adesso sono spenti;
- la cronologia di Cerca.

**I film non sono inclusi**, perché sono troppo grandi: per quelli usa un disco esterno.

Ogni backup lascia anche una copia nella cartella dei media, in `configurazione-mediabox/` (restano le ultime 3; nella cartella `backup/` le ultime 7). mediabox ne fa uno da solo **ogni notte** (verso le 4:30, i servizi si fermano per un minuto) e **prima di ogni aggiornamento**: così il disco di film e musica ha sempre la configurazione del giorno prima, anche se il PC si rompe all'improvviso.

Per ripristinare un backup a mano, anche su un PC nuovo dopo aver installato mediabox:

```bash
mediabox restore /percorso/mediabox-backup-AAAA-MM-GG_HHMM.tar.gz
```

Il ripristino rimette anche i programmi che sul PC nuovo non avevi ancora acceso (per esempio Sonarr o Lidarr), con le loro configurazioni. Restano invece di questo PC utente, indirizzo, scheda grafica, tuner, cartella dei media e porta.

---

## Cambiare PC

La configurazione di mediabox viaggia con il disco di film e musica: sul PC nuovo si installano solo i programmi, tutto il resto si riprende dal disco.

**Sul PC di adesso**, prima di staccare il disco:

```bash
mediabox trasloco
```

Fa un backup fresco nella cartella `configurazione-mediabox/` del disco dei media, controlla che si possa aprire e ti chiede se spegnere mediabox (consigliato: così sul disco non cambia più niente). Spegnendolo, il PC smette anche di farsi trovare come `mediabox.local` e non si riaccende da solo con l'aggiornamento della notte: se no, finché resta acceso, il browser e le app andrebbero lì invece che al PC nuovo. Per farlo tornare mediabox: `mediabox up`. Se il PC di adesso non si accende più, va bene lo stesso: sul disco c'è la copia della notte prima.

**Sul PC nuovo**, collega il disco e installa mediabox come la prima volta (`./install.sh` su Linux, `installa.cmd` su Windows). L'installer:

1. trova la cartella `configurazione-mediabox` sui dischi collegati. Su Linux, se il disco è attaccato ma non montato (Ubuntu Server non monta da solo i dischi USB), lo prova in sola lettura e, se c'è la configurazione, lo monta in `/mnt/<nome del disco>` anche ai prossimi avvii (riga in `/etc/fstab`, con `nofail`: senza disco il PC parte lo stesso);
2. riprende **password, scelte, chiavi, notifiche, utenti e cronologia di Jellyfin, indexer di Prowlarr, film e serie seguiti, download in corso, cronologia di Cerca**: niente procedura guidata;
3. rileva di nuovo solo quello che dipende dal PC: utente, indirizzo IP, scheda grafica, tuner, memoria. La cartella dei media diventa quella dove ha trovato il disco, anche se ora ha un'altra lettera o un altro nome;
4. se sul disco (formattato in Linux) i file erano di un utente con un altro numero, li passa al tuo.

Funziona anche tra Windows e Linux, in tutte e due le direzioni. Restano da rifare a mano solo:

- **Tailscale** (accesso da fuori casa): accedi di nuovo da `/impostazioni` → *Fuori casa* o con `mediabox remote`;
- su Windows, l'**accesso automatico** a Windows (vedi [Accensione automatica su Windows](#accensione-automatica-su-windows)).

Le app (Jellyfin sulla TV, Amperfy, Symfonium…) usano `mediabox.local`: se il PC nuovo ha un altro indirizzo IP e le avevi impostate con l'IP, aggiornalo nell'app.

Vuoi installare da zero anche se il disco ha la configurazione di prima? `./install.sh --nuova` (su Windows `installa.cmd -Nuova`).

---

## Dove sono i file

| Cosa | Linux | Windows |
|---|---|---|
| Film | `/srv/mediabox/dati/media/film` | `D:\Mediabox\media\film` |
| Serie | `.../media/serie` | `...\media\serie` |
| Anime | `.../media/anime` | `...\media\anime` |
| Musica | `.../media/musica` | `...\media\musica` |
| Registrazioni TV | `.../media/registrazioni` | `...\media\registrazioni` |
| Download in corso | `.../downloads` | `...\downloads` |
| Impostazioni (`.env`) | `/opt/mediabox/.env` | `C:\Mediabox\.env` |
| Copia della configurazione per il cambio di PC | `.../configurazione-mediabox` | `...\configurazione-mediabox` |

I film vengono rinominati come `Titolo (Anno) [tmdbid-123]/Titolo (Anno) Qualità.mkv`, così Jellyfin li riconosce sempre.

Puoi anche copiare tu dei film nella cartella `film`: per farli riconoscere a colpo sicuro, mettili in una cartella chiamata `Titolo (Anno)`.

---

## Risoluzione dei problemi

Primo passo, sempre: `mediabox status`. Se un servizio è spento, usa `mediabox restart <servizio>`. Se continua a spegnersi, guarda `mediabox logs <servizio>`.

### `mediabox.local` non si apre

- **Usa l'indirizzo IP**: lo trovi con `mediabox indirizzi`. Funziona sempre.
- **Android e molte smart TV non riconoscono i nomi `.local`**: lì usa l'IP.
- Su **Linux**: controlla con `systemctl status mediabox-avahi` che il servizio sia attivo, e che il dispositivo sia nella stessa rete (non nella rete "ospiti" del router).
- Su **Windows**: il PC deve chiamarsi MEDIABOX e la rete deve essere impostata come **Privata**: *Impostazioni → Rete e Internet → la tua rete → Tipo di profilo di rete: Privata*.
- Se l'IP del PC cambia spesso, nel router assegna un **IP fisso** al PC di mediabox (si chiama "DHCP statico" o "prenotazione indirizzo").

### Un film scaricato non compare in Jellyfin

1. Apri **Cerca → Download** e guarda lo stato del film:
   - **"Scegli il film"**: mediabox non ha capito di che film si tratta. Premi il pulsante e sceglilo.
   - **"Problema"**: leggi il messaggio sotto. Spesso basta premere **Riprova**.
2. Apri **Radarr → Attività → Coda**: se c'è un avviso giallo, passaci sopra con il mouse per vedere il motivo, ad esempio "file di campione" o "archivio .rar".
3. In Jellyfin vai su *Pannello di controllo → Librerie* e premi **"Scansiona tutte le librerie"**.
4. Se la locandina è sbagliata: in Jellyfin apri il film, poi *⋯ → Identifica* e scegli quello giusto.

### Un torrent non parte o resta fermo

- Se ha pochi o nessun **seed**, scegline un altro con più seed.
- Il limite di upload a 100 KiB/s è voluto. Alcuni tracker privati però penalizzano chi non condivide: con quei tracker mediabox non è adatto.

### La transcodifica non funziona (video a scatti, errore di riproduzione)

- Solo su **Linux** con grafica Intel. Controlla che `/dev/dri/renderD128` esista: `ls -l /dev/dri`. Se non c'è, il driver della grafica non è caricato: aggiorna il sistema (`sudo apt upgrade`) e riavvia.
- Se avevi installato mediabox prima di collegare/attivare la grafica, rilancia `./install.sh`.
- In Jellyfin: *Pannello di controllo → Riproduzione → Transcodifica*. Deve esserci "VAAPI" con dispositivo `/dev/dri/renderD128`.
- I processori Intel più vecchi (prima del 2015 circa) non decodificano HEVC/H.265: togli la spunta da "HEVC" in quella pagina.
- Per vedere l'errore preciso: *Pannello di controllo → Log*, apri l'ultimo file che inizia con `FFmpeg.Transcode`.

### Il tuner TV non viene trovato

- **USB (Linux)**: con il tuner collegato scrivi `ls /dev/dvb`. Se la cartella non esiste:
  - prova un'altra porta USB;
  - installa i firmware con `sudo apt install firmware-linux-nonfree`, poi riavvia.

  Quando `/dev/dvb` compare, rilancia `./install.sh`.
- **USB (Windows)**: non è supportato, usa un HDHomeRun.
- **HDHomeRun**:
  - deve essere nella stessa rete del PC: controlla che l'app HDHomeRun sul telefono lo veda;
  - se l'installer non lo trova da solo, scrivi il suo IP in `HDHOMERUN_IP` nel file `.env` e poi esegui `mediabox configura`.
- **Nessun canale**: vedi [Tuner USB: cosa resta da fare a mano](#tuner-usb-cosa-resta-da-fare-a-mano). Controlla anche l'antenna: deve essere quella del tetto, non un'antennina da interno lontana dalla finestra.

### Ho dimenticato la password / voglio cambiarla

Modifica `ADMIN_PASSWORD` nel file `.env` (`/opt/mediabox/.env` oppure `C:\Mediabox\.env`), poi esegui `mediabox down` e `mediabox configura`.

La password di **Jellyfin** si cambia da Jellyfin stesso (*Impostazioni → Profilo*). Se la cambi, mettila uguale anche nel file `.env`: Cerca la usa per avvisare Jellyfin dei film nuovi.

### "La porta 80 è già usata"

Un altro programma usa già la porta del sito, ad esempio IIS su Windows o un altro web server. L'installer passa da solo alla 8080: l'indirizzo diventa `http://mediabox.local:8080`.

### La procedura nel browser non si apre

Durante l'installazione la pagina è servita direttamente dal PC di mediabox. Usa l'indirizzo con il numero (es. `http://192.168.1.20`), che l'installer scrive nel terminale: `mediabox.local` a volte non funziona sui telefoni Android. Su Windows controlla che la rete sia *Privata*. Se hai chiuso il terminale, rilancia l'installer: la procedura riparte da dove eri.

### Cerca resta in caricamento o mostra un errore

Cerca tiene da parte le risposte di JustWatch, Radarr, TMDB e Internet Archive. Se uno di questi non risponde, mostra l'ultima risposta che ha ricevuto (fino a una settimana prima) invece di un errore. Questa memoria non supera i 60 MB e si pulisce da sola ogni 6 ore.

Apri **Controllo** in alto in Cerca (sul telefono: *Altro → Controllo servizi*). In pochi secondi vedi quali servizi rispondono, quanto ci mettono e, per quelli che non vanno, cosa fare. Accanto a ogni servizio di mediabox c'è il pulsante **Riavvia** (solo per l'amministratore): il PC lo riavvia entro un minuto e la pagina si ricontrolla da sola; sotto trovi gli **ultimi riavvii** e com'è andata. Funziona dopo aver lanciato una volta `mediabox configura` con questa versione; senza systemd (Linux) il riavvio si fa ancora con `mediabox restart <servizio>`. Senza chiave TMDB i film arrivano da **Radarr**: se Radarr è spento, la home lo dice dopo pochi secondi invece di restare in caricamento. Sui PC con poca memoria, dopo l'accensione può volerci qualche minuto prima che Radarr risponda.

Se Cerca stesso smette di rispondere (succede sui PC lenti, soprattutto su Windows), si riavvia da solo dopo 3 minuti e scrive nei suoi messaggi dove si era fermato: per leggerli scrivi `docker logs --tail 80 mediabox-cerca-1`.

### Jellyfin non accetta utente e password

Se la configurazione automatica non è ancora arrivata a Jellyfin, scrivi `mediabox configura`: crea l'utente **admin** con la password di mediabox. Se invece la prima configurazione di Jellyfin è stata fatta a mano con un altro utente, scrivi `mediabox azzera-jellyfin`: toglie utenti e impostazioni di Jellyfin e lo rifà da zero con l'utente di mediabox. I film nelle cartelle restano dove sono.

### Cerca dice "TMDB rifiuta la chiave API"

Controlla la chiave nelle impostazioni (`/impostazioni`): deve essere tutta, senza spazi. Oppure toglila: Cerca funziona anche senza.

### Senza chiave alcune righe sono vuote

Le righe per genere e "Originali Netflix" vengono da Wikidata, le serie da TVmaze. Se uno dei due non risponde (capita di rado, ad esempio quando chiede di rallentare), la riga sparisce o mostra meno titoli: riprova più tardi. I risultati restano in memoria per giorni, quindi succede soprattutto la prima volta.

---

## Per chi vuole mettere le mani nel codice

### Come è fatto

```
install.sh, mediabox          installer e comando per Linux (bash)
install.ps1, mediabox.ps1     installer e comando per Windows (PowerShell)
installa.cmd, mediabox.cmd    avvio con doppio clic / da Prompt
lib/                          funzioni comuni bash e PowerShell, servizio avahi
configuratore/                container Python che fa il lavoro vero:
  configuratore/templates/      modelli di docker-compose, Caddyfile, Homepage
  configuratore/servizi/        configurazione via API di ogni servizio
cerca/                        il servizio Cerca (FastAPI) + test, la pagina principale
  cerca/app/static/movimento.js animazioni e componenti animati (GSAP, in vendor/)
.env.example                  tutte le impostazioni, con spiegazioni
```

- Gli script bash e PowerShell fanno solo le cose che dipendono dal sistema: prerequisiti, hardware, avvio della procedura nel browser.
- Tutto il resto lo fa il **configuratore**, uguale su Linux e Windows: genera i file in `generato/`, prepara i volumi, configura i servizi via API e stampa il riepilogo.
- Ogni impostazione si cambia **solo dal file `.env`**. I file in `generato/` vengono riscritti a ogni `mediabox configura`.
- I dati dei servizi stanno in volumi Docker (`mediabox_*`), separati dai file generati.

### Controlli

```bash
make dipendenze   # una volta: pytest, ruff, shellcheck
make check        # sintassi degli script, lint (shellcheck, ruff, PSScriptAnalyzer) e test
```

I test di `cerca/tests/test_scelta_archive.py` usano metadati reali di Internet Archive, salvati in `cerca/tests/fixtures/`.

### Componenti usati

Alcune idee (Bazarr, FlareSolverr, anime, menu delle scelte) vengono dal progetto [media-server-setup](https://github.com/Hikki-dev/media-server-setup).

L'aspetto di Cerca è stato ridisegnato con il metodo [unslop](https://github.com/heydamir/unslop) di Damir Sokolovsky ([@heydamir](https://x.com/heydamir), CC BY 4.0). Le animazioni seguono il modo di lavorare di [OpenMotion](https://github.com/nexu-io/openmotion) (timeline [GSAP](https://gsap.com), linee che si disegnano, titoli che compaiono da una maschera); alcuni componenti sono rifatti senza React a partire da [kokonutui](https://github.com/kokonut-labs/kokonutui) (tieni premuto per confermare, campanella, schede con l'indicatore che scorre, avvisi, barre dei controlli) e da [bklit-ui](https://github.com/bklit/bklit-ui) (la lancetta del disco e la linea della velocità). I dettagli e le licenze sono in `cerca/app/static/vendor/CREDITI.md`.

[Jellyfin](https://jellyfin.org), [qBittorrent](https://www.qbittorrent.org), [Radarr](https://radarr.video), [Prowlarr](https://prowlarr.com), [Sonarr](https://sonarr.tv), [Lidarr](https://lidarr.audio), [Navidrome](https://www.navidrome.org), [Bazarr](https://www.bazarr.media), [FlareSolverr](https://github.com/FlareSolverr/FlareSolverr), [TVHeadend](https://tvheadend.org), [Caddy](https://caddyserver.com), [Homepage](https://gethomepage.dev), [Intro Skipper](https://github.com/intro-skipper/intro-skipper), [Unpackerr](https://unpackerr.zip), [Gluetun](https://github.com/qdm12/gluetun), [Immich](https://immich.app). Per la casa: [AdGuard Home](https://adguard.com/adguard-home/overview.html), [Home Assistant](https://www.home-assistant.io) con [HACS](https://hacs.xyz), [Midea AC LAN](https://github.com/wuwentao/midea_ac_lan), [Meross LAN](https://github.com/krahabb/meross_lan) e [Solarman](https://github.com/davidrapan/ha-solarman), [evcc](https://evcc.io), [n8n](https://n8n.io), [Speedtest Tracker](https://github.com/alexjustesen/speedtest-tracker). Canali TV da [iptv-org](https://github.com/iptv-org/iptv), radio da [Radio Browser](https://www.radio-browser.info). I dati dei film vengono da [TMDB](https://www.themoviedb.org) e quelli sulla disponibilità da [JustWatch](https://www.justwatch.com). Questo prodotto usa l'API di TMDB ma non è approvato né certificato da TMDB.

### Uso responsabile

mediabox è pensato per film di pubblico dominio, contenuti che possiedi e servizi legali. Scaricare opere protette da diritto d'autore senza autorizzazione è illegale in Italia: la responsabilità di cosa scarichi è tua.
