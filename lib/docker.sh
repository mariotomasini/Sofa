#!/usr/bin/env bash
# Comandi Docker usati da install.sh e mediabox (Linux).
# Richiede: MEDIABOX_DIR impostata e lib/comune.sh già incluso.

# Docker si usa con sudo finché l'utente non è nel gruppo "docker"
# (dopo l'installazione serve uscire e rientrare perché valga).
DOCKER=(docker)
prepara_docker() {
  if ! command -v docker >/dev/null 2>&1; then
    errore "Docker non è installato." "Esegui di nuovo install.sh: lo installa da solo."
  fi
  if docker info >/dev/null 2>&1; then
    DOCKER=(docker)
  elif sudo -n true 2>/dev/null || [[ -t 0 ]]; then
    DOCKER=(sudo docker)
    if ! "${DOCKER[@]}" info >/dev/null 2>&1; then
      sudo systemctl start docker 2>/dev/null || true
      "${DOCKER[@]}" info >/dev/null 2>&1 || errore "Docker non risponde." \
        "Prova a riavviare il PC. Se il problema resta: sudo systemctl status docker"
    fi
  else
    errore "Non ho i permessi per usare Docker." "Esci e rientra nel PC (o riavvialo), poi riprova."
  fi
}

compose() {
  "${DOCKER[@]}" compose --project-directory "$MEDIABOX_DIR/generato" \
    -f "$MEDIABOX_DIR/generato/docker-compose.yml" "$@"
}

configuratore_costruisci() {
  local immagine_base
  immagine_base="$(leggi_env IMG_PYTHON "$MEDIABOX_DIR/.env")"
  immagine_base="${immagine_base:-docker.io/library/python:3.13-slim}"
  info "Preparo il configuratore…"
  "${DOCKER[@]}" build -q --build-arg "BASE_IMAGE=$immagine_base" \
    -t mediabox/configuratore:locale "$MEDIABOX_DIR/configuratore" >/dev/null \
    || errore "Non riesco a preparare il configuratore." "Controlla la connessione a Internet e riprova."
}

# Stampa l'IP del primo HDHomeRun trovato in rete (o niente)
cerca_hdhomerun() {
  "${DOCKER[@]}" run --rm --network host mediabox/configuratore:locale hdhomerun 2>/dev/null || true
}

# Menu "Cosa guardi?" (0 = scelte salvate, 3 = nessuna modifica)
menu_impostazioni() {
  local opzioni=(-i)
  [[ -t 0 && -t 1 ]] && opzioni=(-it)
  local esito=0
  "${DOCKER[@]}" run --rm "${opzioni[@]}" --user "$(id -u):$(id -g)" -v "$MEDIABOX_DIR:/mediabox" \
    mediabox/configuratore:locale impostazioni "$@" || esito=$?
  return "$esito"
}

configuratore_genera() {
  configuratore_costruisci
  "${DOCKER[@]}" run --rm --user "$(id -u):$(id -g)" -v "$MEDIABOX_DIR:/mediabox" \
    mediabox/configuratore:locale genera || errore "Non riesco a generare i file di configurazione." \
    "Leggi il messaggio qui sopra, correggi il file .env e riprova."
}

# Riavvia i servizi che il configuratore ha segnato (es. Caddyfile cambiato)
riavvia_segnati() {
  local file="$MEDIABOX_DIR/generato/.da-riavviare" servizio
  [[ -f "$file" ]] || return 0
  while read -r servizio; do
    [[ -n "$servizio" ]] || continue
    info "Riavvio $servizio per applicare le modifiche…"
    compose restart "$servizio" >/dev/null 2>&1 || true
  done < "$file"
  rm -f "$file"
}

# "Riavvia" nella pagina Controllo servizi di Cerca: Cerca lascia il file richieste/riavvia-<servizio>,
# il controllo di ogni minuto (timer del disco) riavvia il servizio e scrive l'esito in richieste/riavvii.log
RICHIESTE="richieste"

# Dati della rete di Ubuntu per Assistente, senza montare la rete host nel container.
# Si leggono solo la scheda della rotta predefinita e tailscale0, mai comandi dalla chat.
scrivi_rete_pc() {
  local cartella="$MEDIABOX_DIR/$RICHIESTE" rotta scheda gateway mac indirizzo ts temporaneo
  [[ -d "$cartella" ]] || return 0
  rotta="$(ip -4 route show default 2>/dev/null | head -n1 || true)"
  scheda="$(awk '{for(i=1;i<NF;i++) if($i=="dev") print $(i+1)}' <<<"$rotta")"
  gateway="$(awk '{for(i=1;i<NF;i++) if($i=="via") print $(i+1)}' <<<"$rotta")"
  mac="" indirizzo=""
  if [[ "$scheda" =~ ^[[:alnum:]][[:alnum:]_.-]{0,14}$ ]]; then
    mac="$(ip -o link show dev "$scheda" 2>/dev/null | awk '{for(i=1;i<NF;i++) if($i=="link/ether") print $(i+1)}' || true)"
    indirizzo="$(ip -o -4 addr show dev "$scheda" scope global 2>/dev/null | awk '!/ secondary /{print $4; exit}' || true)"
  fi
  ts="$(ip -o -4 addr show dev tailscale0 2>/dev/null | awk -F'[ /]+' '{print $4; exit}' || true)"
  temporaneo="$(mktemp "$cartella/.rete.XXXXXXXX")" || return 1
  printf '%s\n' "$scheda" "$indirizzo" "$mac" "$gateway" "$ts" > "$temporaneo" &&
    mv -fT "$temporaneo" "$cartella/rete-pc"
}

# Due richieste fisse. Nessun parametro di rete arriva dalla chat.
https_voce() {
  local cartella="$MEDIABOX_DIR/$RICHIESTE" azione porta temporaneo
  local cli_voce=("${DOCKER[@]}" compose --project-directory "$MEDIABOX_DIR/generato"
                 -f "$MEDIABOX_DIR/generato/docker-compose.yml" exec -T tailscale tailscale)
  for azione in disattiva attiva; do
    [[ -f "$cartella/https-voce-$azione" ]] || continue
    temporaneo="$(mktemp "$cartella/.voce.XXXXXXXX")" || return 1
    porta="$(leggi_env PANNELLO_PORT "$ENV_FILE")"
    if tailscale_sul_pc; then cli_voce=(tailscale); fi
    python3 "$MEDIABOX_DIR/lib/https_voce.py" "$azione" "${porta:-8081}" "${cli_voce[@]}" > "$temporaneo" || echo permessi > "$temporaneo"
    mv -fT "$temporaneo" "$cartella/https-voce.log"
    rm -f "$cartella/https-voce-$azione"
    return 0
  done
}

rispondi_richieste_riavvio() {
  https_voce || true
  local cartella="$MEDIABOX_DIR/$RICHIESTE" fatti f servizio servizi esito
  # Diagnosi del PC per il Pannello. Solo comandi fissi, nessun testo della chat nella shell.
  if [[ -d "$cartella" && -f "$cartella/diagnosi-pc" ]]; then
    local temporaneo
    rm -f "$cartella/diagnosi-pc"
    temporaneo="$(mktemp "$cartella/.diagnosi.XXXXXXXX")" || return 1
    {
      date -Is
      uname -sr
      uptime
      free -h
      df -h /
      compose ps --format '{{.Service}} {{.State}}'
    } > "$temporaneo" 2>/dev/null || true
    chmod 644 "$temporaneo"
    mv -fT "$temporaneo" "$cartella/diagnosi-pc.log"
  fi
  fatti="$cartella/riavvii.log"
  compgen -G "$cartella/riavvia-*" >/dev/null || return 0
  servizi="$(compose config --services 2>/dev/null)" || return 0
  for f in "$cartella"/riavvia-*; do
    servizio="${f##*/riavvia-}"
    rm -f "$f"
    # il nome arriva da una pagina web: solo i servizi di mediabox, scritti in modo semplice
    [[ "$servizio" =~ ^[a-z0-9][a-z0-9-]{0,40}$ ]] || continue
    grep -qxF -- "$servizio" <<<"$servizi" || continue
    if compose restart "$servizio" >/dev/null 2>&1; then esito=ok; else esito=errore; fi
    printf '%s\t%s\t%s\n' "$(date +%s)" "$servizio" "$esito" >> "$fatti"
    info "Riavvio di $servizio chiesto dalla pagina: $esito"
  done
  # il registro resta corto
  if (( $(wc -l < "$fatti") > 100 )); then
    tail -n 50 "$fatti" > "$fatti.nuovo" && mv "$fatti.nuovo" "$fatti"
  fi
}

# Scarica le immagini una alla volta: la pagina nel browser mostra "3 di 12"
scarica_immagini() {
  local immagini=() i=0 immagine
  mapfile -t immagini < <(compose config --images 2>/dev/null | grep -v '^mediabox/' | sort -u)
  for immagine in "${immagini[@]}"; do
    i=$((i + 1))
    info "Scarico ${immagine##*/} ($i di ${#immagini[@]})"
    "${DOCKER[@]}" pull -q "$immagine" >/dev/null 2>&1 \
      || avviso "Non riesco a scaricare ${immagine##*/}: riprovo all'avvio."
  done
}

# Tutto il ciclo: genera → prepara → avvia → configura via API
# Cosa fa un passo della costruzione di Cerca, in parole semplici ("" = non vale la pena dirlo)
descrivi_passo() {
  case "$1" in
    *apt-get*ffmpeg*) echo "installo ffmpeg (è il passo più lungo)" ;;
    *pip\ install*) echo "installo i programmi di Cerca (pacchetti Python)" ;;
    COPY\ app*) echo "copio il codice di Cerca" ;;
    *) echo "" ;;
  esac
}

durata_leggibile() {
  local s="${1%.*}"
  if (( s >= 60 )); then echo "$(( s / 60 )) min $(( s % 60 )) s"
  elif (( s >= 1 )); then echo "$s s"
  else echo "meno di un secondo"; fi
}

# Dall'uscita di "docker compose build" (BuildKit, testo semplice) tiene solo i passi:
# "passo 3 di 6: installo ffmpeg…", poi "già pronto" o "fatto in 4 min 12 s".
passi_costruzione() {
  local riga n descrizione
  declare -A nomi=()
  while IFS= read -r riga; do
    if [[ $riga =~ ^#([0-9]+)\ \[([A-Za-z0-9_.-]+\ )?([0-9]+)/([0-9]+)\]\ (.*)$ ]]; then
      n="${BASH_REMATCH[1]}"
      [[ -n "${nomi[$n]+x}" ]] && continue
      descrizione="$(descrivi_passo "${BASH_REMATCH[5]}")"
      nomi[$n]="$descrizione"
      [[ -n "$descrizione" ]] && printf '    passo %s di %s: %s…\n' "${BASH_REMATCH[3]}" "${BASH_REMATCH[4]}" "$descrizione"
    elif [[ $riga =~ ^#([0-9]+)\ CACHED ]]; then
      [[ -n "${nomi[${BASH_REMATCH[1]}]:-}" ]] && printf '      già pronto\n'
    elif [[ $riga =~ ^#([0-9]+)\ DONE\ ([0-9.]+)s ]]; then
      [[ -n "${nomi[${BASH_REMATCH[1]}]:-}" ]] && printf '      fatto in %s\n' "$(durata_leggibile "${BASH_REMATCH[2]}")"
    fi
  done
}

# Prepara l'immagine di Cerca mostrando a che passo è: con "build -q" la pagina degli
# aggiornamenti restava ferma su "Building" anche per un quarto d'ora, senza dire niente.
# Se non riesce, mostra le ultime righe di Docker per capire perché.
costruisci_cerca() {
  local registro esito
  registro="$(mktemp)"
  BUILDKIT_PROGRESS=plain COMPOSE_PROGRESS=plain compose build cerca dettatura 2>&1 | tee "$registro" | passi_costruzione
  esito="${PIPESTATUS[0]}"
  [[ "$esito" -eq 0 ]] || tail -n 15 "$registro" | sed 's/^/      /'
  rm -f "$registro"
  return "$esito"
}

# Casse Alexa in AirPlay: il programma si costruisce dal codice su GitHub. Se non riesce si spegne
# solo questo modulo: "compose up" altrimenti si fermerebbe e resterebbero indietro tutti gli altri.
costruisci_airplay() {
  local immagini immagine registro
  # prima tutto l'elenco, poi la ricerca: se chi cerca smette di leggere prima della fine, compose
  # si chiude con un errore (SIGPIPE) e con "pipefail" si fermava tutto l'aggiornamento
  immagini="$(compose config --images 2>/dev/null || true)"
  immagine="$(sed -n '/^mediabox\/alexa-airplay:/p' <<<"$immagini" | sort -u)"
  [[ -n "$immagine" ]] || return 0
  "${DOCKER[@]}" image inspect "$immagine" >/dev/null 2>&1 && return 0
  info "Preparo Casse Alexa in AirPlay (la prima volta ci vuole qualche minuto)"
  registro="$(mktemp)"
  if compose build airplay >"$registro" 2>&1; then
    rm -f "$registro"
    return 0
  fi
  tail -n 15 "$registro" | sed 's/^/      /'
  rm -f "$registro"
  avviso "Non riesco a preparare Casse Alexa in AirPlay: lo spengo. Riprova da Impostazioni → Casa."
  scrivi_env WITH_AIRPLAY no "$ENV_FILE"
  configuratore_genera
}

applica() {
  # si rifà tutto: un piano rimasto da un cambio di impostazioni non serve più
  rm -f "$MEDIABOX_DIR/generato/impostazioni.piano"
  configuratore_genera
  titolo "Scarico i programmi (la prima volta può richiedere diversi minuti)"
  scarica_immagini
  info "Preparo Cerca"
  costruisci_cerca || errore "Non riesco a preparare Cerca." "Controlla la connessione a Internet e riprova."
  costruisci_airplay
  titolo "Avvio i servizi"
  richiedi_disco_media
  ripristina_volumi_trasloco
  compose run --rm --remove-orphans -T configuratore prepara
  # la pagina della configurazione passa a Caddy (/impostazioni): libera la porta
  ferma_procedura_web
  compose up -d --remove-orphans || errore "Alcuni servizi non sono partiti." \
    "Guarda i messaggi qui sopra; spesso basta riprovare con \"mediabox configura\"."
  riavvia_segnati
  ok "Servizi avviati"
  # configura restituisce errore se qualcosa non è andato: il riepilogo lo spiega
  compose run --rm -T configuratore configura || return 1
}

# Dopo un cambio di impostazioni dal browser: solo quello che serve (generato/impostazioni.piano,
# scritto dalla pagina). "compose up" ricrea solo i servizi con impostazioni diverse; i programmi
# si riconfigurano solo se usano le voci cambiate. Senza piano si rifà tutto, come prima.
voce_piano() {
  sed -n "s/^$1=//p" "$MEDIABOX_DIR/generato/impostazioni.piano" 2>/dev/null | head -n1
}

applica_necessario() {
  local piano="$MEDIABOX_DIR/generato/impostazioni.piano" servizi prepara
  if [[ ! -f "$piano" ]]; then
    applica
    return
  fi
  servizi="$(voce_piano configura)"
  prepara="$(voce_piano prepara)"
  configuratore_genera
  titolo "Applico le modifiche"
  richiedi_disco_media
  scarica_mancanti
  costruisci_airplay
  if [[ "$prepara" == "si" ]]; then
    compose run --rm --remove-orphans -T configuratore prepara
  fi
  compose up -d --remove-orphans || errore "Alcuni servizi non sono partiti." \
    "Guarda i messaggi qui sopra; spesso basta riprovare con \"mediabox configura\"."
  riavvia_segnati
  rm -f "$piano"
  case "$servizi" in
    "") ok "Fatto: nessun programma da riconfigurare" ;;
    tutto) compose run --rm -T configuratore configura || return 1 ;;
    *) compose run --rm -T configuratore configura --solo "$servizi" || return 1 ;;
  esac
  ok "Modifiche applicate"
}

# --- Configurazione dal browser -----------------------------------------------------------
NOME_PROCEDURA="mediabox-procedura"

indirizzo_principale() {
  local porta ip
  porta="$(leggi_env HTTP_PORT "$ENV_FILE")"
  ip="$(leggi_env HOST_IP "$ENV_FILE")"
  [[ "${porta:-80}" == "80" ]] && porta="" || porta=":$porta"
  printf 'http://%s%s' "${ip:-mediabox.local}" "$porta"
}

stato_installazione() {
  printf '%s\n' "$1" > "$MEDIABOX_DIR/installazione.stato"
}

# Esegue un comando scrivendo tutto anche nel registro che la pagina legge
con_registro() {
  local registro="$MEDIABOX_DIR/installazione.log" esito=0
  : > "$registro"
  stato_installazione in_corso
  ( "$@" ) 2>&1 | tee -a "$registro" || esito="${PIPESTATUS[0]}"
  if [[ "$esito" -eq 0 ]]; then stato_installazione fatto; else stato_installazione errore; fi
  return "$esito"
}

# Testo sicuro dentro le virgolette del JSON
_json_testo() { local t="${1//\\/\\\\}"; t="${t//\"/\\\"}"; printf '%s' "${t//$'\t'/ }"; }

# I dischi da proporre per i media, con lo spazio: quello di sistema e tutti gli altri montati,
# anche le chiavette e i dischi USB (che Ubuntu monta in /media/<utente>/<nome>).
# Si rifà ogni volta che la pagina lo chiede: un disco attaccato dopo compare subito.
scrivi_dischi() {
  local file="$MEDIABOX_DIR/dischi.json" libero_root totale_root dev_root
  local sorgente totale libero punto etichetta nome visti="" separa=", " righe=""
  read -r dev_root totale_root libero_root < <(df -P -B1G / | awk 'NR==2 {print $1, $2, $4}')
  righe="{\"percorso\": \"/srv/mediabox/dati\", \"nome\": \"Disco del sistema\", \"libero_gb\": $libero_root, \"totale_gb\": $totale_root}"
  # --output con il punto di montaggio in fondo: così funzionano anche i nomi con gli spazi
  while read -r sorgente totale libero punto; do
    [[ -n "$punto" && "$punto" != "/" && "$sorgente" == /dev/* && "$sorgente" != "$dev_root" ]] || continue
    [[ "$punto" =~ ^/(boot|snap|run/(user|snapd|docker)|dev|sys|proc|var/lib/docker|efi)(/|$) ]] && continue
    [[ "$totale" -ge 2 ]] || continue
    # lo stesso disco montato in due posti si propone una volta sola
    [[ "$visti" == *"|$sorgente|"* ]] && continue
    visti+="|$sorgente|"
    etichetta="$(lsblk -no LABEL "$sorgente" 2>/dev/null | head -n1)"
    nome="Disco ${etichetta:-$(basename "$punto")}"
    [[ "$(lsblk -no HOTPLUG "$sorgente" 2>/dev/null | head -n1 | tr -d ' ')" == "1" ]] && nome="$nome (USB)"
    righe+="$separa{\"percorso\": \"$(_json_testo "${punto%/}/mediabox")\", \"nome\": \"$(_json_testo "$nome")\", \"libero_gb\": $libero, \"totale_gb\": $totale, \"consigliato\": $([[ "$libero" -gt $((2 * libero_root)) && "$libero" -ge 20 ]] && echo true || echo false)}"
  done < <(df -B1G --output=source,size,avail,target -x tmpfs -x devtmpfs -x overlay -x squashfs -x efivarfs 2>/dev/null \
             | awk 'NR>1 {gsub(/G/, "", $2); gsub(/G/, "", $3); print}')
  # prima un file nuovo, poi lo scambio: la pagina non legge mai un file a metà
  printf '[%s]\n' "$righe" > "$file.nuovo" && mv -f "$file.nuovo" "$file"
}

# Dischi attaccati ma non ancora montati (es. chiavetta su Ubuntu Server): solo per avvisare
dischi_non_montati() {
  lsblk -rno PATH,FSTYPE,MOUNTPOINT,HOTPLUG,SIZE 2>/dev/null \
    | awk '$2 != "" && $2 != "swap" && $2 != "LVM2_member" && $2 != "crypto_LUKS" && $3 == "" && $4 == "1" {print $1 " (" $5 ")"}'
}

# "mediabox dischi": rilegge i dischi e li mostra
mostra_dischi() {
  scrivi_dischi
  titolo "Dischi per film e musica"
  sed 's/}, {/}\n{/g; s/^\[//; s/\]$//' "$MEDIABOX_DIR/dischi.json" \
    | sed -E 's/.*"percorso": "([^"]*)", "nome": "([^"]*)", "libero_gb": ([0-9]+), "totale_gb": ([0-9]+).*/  \2: \3 GB liberi su \4 GB  →  \1/'
  local fermi
  fermi="$(dischi_non_montati)"
  if [[ -n "$fermi" ]]; then
    echo
    avviso "Collegato ma non ancora aperto da Linux: $fermi"
    echo "  Per usarlo: sudo mkdir -p /mnt/usb && sudo mount <disco> /mnt/usb  (poi \"mediabox dischi\")"
  fi
}

# La pagina nel browser chiede di rileggere i dischi creando questo file
DISCHI_RICHIESTA=".dischi-da-leggere"
rispondi_richiesta_dischi() {
  [[ -f "$MEDIABOX_DIR/$DISCHI_RICHIESTA" ]] || return 0
  rm -f "$MEDIABOX_DIR/$DISCHI_RICHIESTA"
  scrivi_dischi
}

avvia_procedura_web() {
  local porta
  porta="$(leggi_env HTTP_PORT "$ENV_FILE")"
  ferma_procedura_web
  # se c'è un mediabox vecchio acceso, la porta è sua: lo spengo
  [[ -f "$MEDIABOX_DIR/generato/docker-compose.yml" ]] && compose stop caddy >/dev/null 2>&1 || true
  "${DOCKER[@]}" run -d --name "$NOME_PROCEDURA" -p "${porta:-80}:8080" \
    --user "$(id -u):$(id -g)" -v "$MEDIABOX_DIR:/mediabox" \
    mediabox/configuratore:locale web >/dev/null \
    || errore "Non riesco ad aprire la pagina di configurazione sulla porta ${porta:-80}." \
      "Controlla che nessun altro programma usi quella porta e rilancia l'installer."
}

ferma_procedura_web() {
  "${DOCKER[@]}" rm -f "$NOME_PROCEDURA" >/dev/null 2>&1 || true
}

# Aspetta che la configurazione nel browser sia finita
attendi_procedura_web() {
  local flag="$MEDIABOX_DIR/.configurazione-pronta"
  info "Aspetto che tu finisca la configurazione nel browser… (per interrompere: Ctrl+C)"
  until [[ -f "$flag" ]]; do
    if ! "${DOCKER[@]}" ps -q --filter "name=^${NOME_PROCEDURA}\$" | grep -q .; then
      avviso "La pagina di configurazione si è chiusa: la riapro."
      avvia_procedura_web
    fi
    rispondi_richiesta_dischi
    sleep 2
  done
  rm -f "$flag"
  ok "Configurazione ricevuta"
}

# --- Il disco dei media ------------------------------------------------------------------------
# Se il disco scelto (es. USB) si scollega, la scelta resta quella: mediabox mette in pausa i
# programmi che lo usano, avvisa sul telefono e li fa ripartire da solo quando il disco torna.
# Non ricrea mai la cartella vuota sul disco di sistema (si riempirebbe al posto del disco giusto).
SEGNO_DISCO=".mediabox-disco"         # dentro la cartella dei media: c'è solo se il disco è collegato
DISCO_SCOLLEGATO=".disco-scollegato"  # nella cartella di mediabox: la pagina mostra l'avviso
CARTELLA_IN_USO="cartella-media"      # l'ultima cartella dei media vista collegata

# Vero se la cartella dei media si può usare. Falso solo se era già in uso e ora manca:
# una cartella nuova (appena scelta) va bene, la crea l'installer.
cartella_media_pronta() {
  local cartella="${1:-$(leggi_env MEDIA_DIR "$ENV_FILE")}"
  if [[ ! -f "$cartella/$SEGNO_DISCO" && -d "$cartella/media" && -d "$cartella/downloads" ]]; then
    # installazioni di prima del segno: le cartelle dei media bastano a riconoscerla
    printf 'Cartella dei media di mediabox: non cancellare questo file.\n' > "$cartella/$SEGNO_DISCO" 2>/dev/null || true
  fi
  if [[ -f "$cartella/$SEGNO_DISCO" ]]; then
    [[ "$(cat "$MEDIABOX_DIR/$CARTELLA_IN_USO" 2>/dev/null)" == "$cartella" ]] \
      || { printf '%s\n' "$cartella" > "$MEDIABOX_DIR/$CARTELLA_IN_USO"; } 2>/dev/null || true
    return 0
  fi
  [[ "$(cat "$MEDIABOX_DIR/$CARTELLA_IN_USO" 2>/dev/null)" != "$cartella" ]]
}

# Prima di accendere i programmi: se il disco non c'è, ci si ferma con un messaggio chiaro
richiedi_disco_media() {
  cartella_media_pronta && return 0
  [[ -f "$MEDIABOX_DIR/$DISCO_SCOLLEGATO" ]] || date '+%Y-%m-%dT%H:%M:%S' > "$MEDIABOX_DIR/$DISCO_SCOLLEGATO"
  errore "Il disco con film e musica non è collegato: $(leggi_env MEDIA_DIR "$ENV_FILE")" \
    "Ricollegalo: entro un minuto mediabox riparte da solo. La cartella scelta resta questa."
}

# Ferma i programmi che usano la cartella dei media (gli altri, es. la pagina, restano accesi)
ferma_programmi_media() {
  local cartella="$1" id fonti accesi=() da_fermare=()
  mapfile -t accesi < <(compose ps -q 2>/dev/null)
  [[ ${#accesi[@]} -gt 0 ]] || return 0
  while IFS='|' read -r id fonti; do
    [[ "|$fonti|" == *"|$cartella|"* || "|$fonti|" == *"|$cartella/"* ]] && da_fermare+=("$id")
  done < <("${DOCKER[@]}" inspect --format '{{.Id}}|{{range .Mounts}}{{.Source}}|{{end}}' "${accesi[@]}" 2>/dev/null)
  [[ ${#da_fermare[@]} -eq 0 ]] || "${DOCKER[@]}" stop "${da_fermare[@]}" >/dev/null 2>&1 || true
}

# Ogni minuto (timer di systemd): disco scollegato → pausa e avviso; ricollegato → riparte
controlla_disco() {
  [[ -f "$MEDIABOX_DIR/generato/docker-compose.yml" ]] || return 0
  local cartella stato="$MEDIABOX_DIR/$DISCO_SCOLLEGATO"
  cartella="$(leggi_env MEDIA_DIR "$ENV_FILE")"
  [[ -n "$cartella" ]] || return 0
  if cartella_media_pronta "$cartella"; then
    [[ -f "$stato" ]] || return 0
    rm -f "$stato"
    compose up -d >/dev/null 2>&1 || true
    ok "Disco dei media di nuovo collegato: programmi ripartiti"
    notifica_ntfy "Il disco di film e musica è di nuovo collegato: mediabox è ripartito."
    return 0
  fi
  # finché manca, si controlla che nessun programma ci scriva (es. ripartito dopo un riavvio)
  ferma_programmi_media "$cartella"
  [[ -f "$stato" ]] && return 0
  date '+%Y-%m-%dT%H:%M:%S' > "$stato"
  avviso "Il disco dei media non è collegato ($cartella): programmi in pausa"
  notifica_ntfy "Il disco di film e musica non è collegato ($cartella). Ho messo in pausa i programmi che lo usano: ricollegalo e ripartono da soli. La cartella scelta resta quella."
}

# evcc: l'adattatore USB-RS485 per l'inverter, se è collegato (nome stabile in /dev/serial/by-id)
seriale_collegata() {
  local d
  for d in "${SERIALI_DIR:-/dev/serial/by-id}"/*; do
    [[ -e "$d" ]] && { printf '%s' "$d"; return 0; }
  done
  return 0
}

# Ogni minuto (dal timer del disco): se l'adattatore USB-RS485 di evcc viene collegato o staccato,
# evcc ripartirebbe con un dispositivo che non c'è più (Docker non lo avvia): si rigenera e si
# ricrea solo evcc. Vale anche dopo un riavvio del PC senza adattatore.
controlla_seriale() {
  local scelta adesso
  scelta="$(leggi_env WITH_EVCC "$ENV_FILE" | tr '[:upper:]' '[:lower:]')"
  [[ "$scelta" == si || "$scelta" == sì ]] || return 0
  [[ -z "$(leggi_env EVCC_SERIALE "$ENV_FILE")" ]] || return 0  # scelto a mano: non si tocca
  adesso="$(seriale_collegata)"
  [[ "$adesso" != "$(leggi_env SERIALE_RILEVATA "$ENV_FILE")" ]] || return 0
  scrivi_env SERIALE_RILEVATA "$adesso" "$ENV_FILE"
  configuratore_genera >/dev/null
  compose up -d evcc >/dev/null 2>&1 || true
  if [[ -n "$adesso" ]]; then ok "evcc: adattatore USB-RS485 collegato ($adesso → /dev/ttyUSB0)"
  else ok "evcc: adattatore USB-RS485 staccato, evcc riparte senza"; fi
}

# Crea la cartella dei media; sudo solo se serve davvero (mai se è quella di un disco scollegato)
assicura_cartella() {
  local cartella="$1"
  cartella_media_pronta "$cartella" || errore "Il disco con film e musica non è collegato: $cartella" \
    "Ricollegalo e riprova. La cartella scelta resta questa."
  if mkdir -p "$cartella" 2>/dev/null && [[ -w "$cartella" ]]; then
    return 0
  fi
  sudo mkdir -p "$cartella"
  sudo chown "$(id -u):$(id -g)" "$cartella"
}

# Sposta film, musica e download quando cambia MEDIA_DIR (servizi spenti)
sposta_media() {
  local vecchia="$1" nuova="$2"
  [[ -n "$vecchia" && -n "$nuova" && "$vecchia" != "$nuova" ]] || return 0
  titolo "Sposto film, musica e download"
  info "Da $vecchia a $nuova (con tanti film può richiedere molto tempo: non spegnere il PC)"
  compose stop >/dev/null 2>&1 || true
  assicura_cartella "$nuova"
  if [[ -d "$vecchia" ]]; then
    if [[ "$(stat -c %d "$vecchia")" == "$(stat -c %d "$nuova")" ]]; then
      # stesso disco: spostamento istantaneo
      find "$vecchia" -mindepth 1 -maxdepth 1 -exec mv -t "$nuova" {} +
    else
      cp -a "$vecchia/." "$nuova/" || errore "La copia in $nuova non è riuscita (spazio finito?)." \
        "I file originali sono ancora in $vecchia. Libera spazio e riprova con: mediabox impostazioni"
      find "$vecchia" -mindepth 1 -maxdepth 1 -exec rm -rf {} +
    fi
  fi
  ok "File spostati in $nuova"
}

# --- Trasloco su un altro PC ---------------------------------------------------------------------
# Ogni backup lascia una copia nella cartella dei media (configurazione-mediabox/): la
# configurazione viaggia con il disco di film e musica. Sul PC nuovo l'installer la trova e
# riprende tutto da lì, senza la procedura guidata. I programmi si installano sul PC nuovo.
CARTELLA_TRASLOCO="configurazione-mediabox"
TRASLOCO_DA_RIPRISTINARE=".trasloco-da-ripristinare"  # nella cartella di mediabox: volumi ancora da rimettere

# Cerca i backup per il trasloco sotto una cartella (senza entrare tra film e download)
# shellcheck disable=SC2016  # "$RECYCLE.BIN" è un nome di cartella di Windows, non una variabile
_cerca_trasloco_in() {
  find "$1" -maxdepth 4 \( -name media -o -name downloads -o -name foto -o -name 'lost+found' \
    -o -name '.Trash*' -o -name '$RECYCLE.BIN' -o -name 'System Volume Information' \) -prune \
    -o -type f -path "*/$CARTELLA_TRASLOCO/mediabox-backup-*.tar.gz" -print 2>/dev/null
}

# I punti dove sono montati i dischi (quello di sistema solo in /srv, dove mediabox mette i media)
_punti_montaggio() {
  echo /srv
  df --output=source,target -x tmpfs -x devtmpfs -x overlay -x squashfs -x efivarfs 2>/dev/null \
    | awk 'NR>1 && $1 ~ /^\/dev\// && $2 != "/" {sub(/^[^ ]+ +/, ""); print}' \
    | grep -Ev '^/(boot|snap|run/(user|snapd|docker)|dev|sys|proc|var/lib/docker|efi)(/|$)' || true
}

# Le partizioni attaccate ma non montate (es. disco USB su Ubuntu Server), con un file system che si legge
_partizioni_non_montate() {
  local dev tipo
  while read -r dev tipo; do
    [[ "$tipo" == part || "$tipo" == disk ]] || continue
    [[ -z "$(findmnt -rno TARGET --source "$dev" 2>/dev/null)" ]] || continue
    case "$(lsblk -dno FSTYPE "$dev" 2>/dev/null)" in
      ext4|ext3|xfs|btrfs|ntfs|ntfs3|exfat|vfat) echo "$dev" ;;
    esac
  done < <(lsblk -rpno PATH,TYPE 2>/dev/null)
}

# Monta il disco per sempre (riga in /etc/fstab, con "nofail": se manca, il PC parte lo stesso)
monta_disco_per_sempre() {
  local dev="$1" fstype uuid etichetta punto tipo opzioni
  fstype="$(lsblk -dno FSTYPE "$dev")"
  uuid="$(lsblk -dno UUID "$dev")"
  etichetta="$(lsblk -dno LABEL "$dev" | tr -c 'A-Za-z0-9._-' '-' | sed 's/-*$//')"
  punto="/mnt/${etichetta:-mediabox-disco}"
  [[ -n "$uuid" ]] || return 1
  case "$fstype" in
    ntfs|ntfs3) tipo=ntfs3; opzioni="uid=$(id -u),gid=$(id -g),umask=022" ;;
    exfat|vfat) tipo="$fstype"; opzioni="uid=$(id -u),gid=$(id -g),umask=022" ;;
    *) tipo="$fstype"; opzioni="defaults" ;;
  esac
  sudo mkdir -p "$punto"
  if ! sudo mount -t "$tipo" -o "$opzioni" "$dev" "$punto" 2>/dev/null; then
    # NTFS senza il driver del kernel: quello classico, se c'è
    [[ "$tipo" == ntfs3 ]] && tipo=ntfs-3g && sudo mount -t "$tipo" -o "$opzioni" "$dev" "$punto" 2>/dev/null || return 1
  fi
  if ! grep -q "UUID=$uuid" /etc/fstab; then
    sudo cp /etc/fstab /etc/fstab.prima-di-mediabox 2>/dev/null || true
    printf 'UUID=%s %s %s %s,nofail,x-systemd.device-timeout=15s 0 0  # disco di mediabox\n' \
      "$uuid" "$punto" "$tipo" "$opzioni" | sudo tee -a /etc/fstab >/dev/null
    sudo systemctl daemon-reload 2>/dev/null || true
  fi
  ok "Disco $dev montato in $punto (anche ai prossimi avvii)"
}

# Stampa il backup per il trasloco più recente trovato sui dischi collegati (niente se non c'è).
# Un disco attaccato ma non montato si prova in sola lettura; se ha la configurazione, si monta per sempre.
trova_trasloco() {
  local punto dev montato trovati
  trovati="$(while read -r punto; do _cerca_trasloco_in "$punto"; done < <(_punti_montaggio))"
  if [[ -z "$trovati" ]]; then
    while read -r dev; do
      [[ -n "$dev" ]] || continue
      montato="$(mktemp -d)"
      if sudo mount -o ro "$dev" "$montato" 2>/dev/null; then
        [[ -n "$(_cerca_trasloco_in "$montato" | head -n1)" ]] && trovati="si"
        sudo umount "$montato" 2>/dev/null || true
      fi
      rmdir "$montato" 2>/dev/null || true
      if [[ "$trovati" == si ]]; then
        info "Sul disco $dev c'è la configurazione di mediabox: lo monto" >&2
        monta_disco_per_sempre "$dev" >&2 || { avviso "Non riesco a montare $dev." >&2; trovati=""; continue; }
        trovati="$(while read -r punto; do _cerca_trasloco_in "$punto"; done < <(_punti_montaggio))"
        break
      fi
    done < <(_partizioni_non_montate)
  fi
  # il più recente: il nome contiene data e ora
  [[ -n "$trovati" ]] && awk -F/ '{print $NF "\t" $0}' <<<"$trovati" | sort -r | head -n1 | cut -f2-
  return 0
}

# "mediabox-backup-2025-01-31_2100.tar.gz" → "31/01/2025 alle 21:00"
data_backup() {
  local nome="${1##*/}"
  if [[ "$nome" =~ ([0-9]{4})-([0-9]{2})-([0-9]{2})_([0-9]{2})([0-9]{2}) ]]; then
    printf '%s/%s/%s alle %s:%s' "${BASH_REMATCH[3]}" "${BASH_REMATCH[2]}" "${BASH_REMATCH[1]}" "${BASH_REMATCH[4]}" "${BASH_REMATCH[5]}"
  fi
}

# Sul PC nuovo: riprende il .env dal backup trovato sul disco; i volumi si rimettono in "applica"
riprendi_trasloco() {
  local file="$1" cartella_media nome
  nome="${file##*/}"
  cartella_media="$(dirname "$(dirname "$file")")"
  titolo "Riprendo mediabox dal disco"
  info "Trovata la configurazione salvata il $(data_backup "$file"): $file"
  # disco formattato in Linux (ext4…) e utente con un altro numero sul PC nuovo: i file tornano tuoi
  if [[ "$(stat -c %u "$cartella_media")" != "$(id -u)" ]] \
     && [[ "$(stat -f -c %T "$cartella_media")" =~ ^(ext2/ext3|xfs|btrfs)$ ]]; then
    info "Sistemo i permessi di film e musica per il tuo utente (con tanti file ci vuole qualche minuto)…"
    sudo chown -R "$(id -u):$(id -g)" "$cartella_media"
  fi
  configuratore_costruisci
  # come amministratore: il backup è leggibile solo dal suo proprietario (sul disco di un altro PC)
  "${DOCKER[@]}" run --rm -v "$MEDIABOX_DIR:/mediabox" -v "$(dirname "$file"):/trasloco:ro" \
    mediabox/configuratore:locale trasloco riprendi "/trasloco/$nome" "$cartella_media" \
    || errore "Non riesco a riprendere la configurazione dal disco." \
      "Per installare da zero, senza riprenderla: ./install.sh --nuova"
  sudo chown "$(id -u):$(id -g)" "$ENV_FILE"
  chmod 600 "$ENV_FILE"
  local copia_foto
  copia_foto="$(leggi_env FOTO_COPIA_DIR "$ENV_FILE")"
  if [[ -n "$copia_foto" && ! -d "$copia_foto" ]]; then
    avviso "La copia notturna delle foto andava in $copia_foto, che qui non c'è: la tolgo (rimettila da /impostazioni)."
    scrivi_env FOTO_COPIA_DIR "" "$ENV_FILE"
  fi
  printf '%s\n' "/data/$CARTELLA_TRASLOCO/$nome" > "$MEDIABOX_DIR/$TRASLOCO_DA_RIPRISTINARE"
  ok "Niente procedura guidata: password e scelte sono quelle del PC di prima"
}

# Dentro "applica", con il docker-compose giusto e i programmi ancora spenti
ripristina_volumi_trasloco() {
  local flag="$MEDIABOX_DIR/$TRASLOCO_DA_RIPRISTINARE"
  [[ -f "$flag" ]] || return 0
  titolo "Rimetto le configurazioni dei programmi dal PC di prima"
  info "Utenti e cronologia di Jellyfin, indexer, film seguiti, download in corso…"
  compose run --rm --remove-orphans -T configuratore ripristina --senza-env "$(cat "$flag")" \
    || errore "Non riesco a rimettere le configurazioni dei programmi." \
      "Ricollega il disco e rilancia ./install.sh: riprende da qui."
  rm -f "$flag"
}

# Ogni notte: se la copia sul disco ha più di un giorno, un backup nuovo (che la aggiorna).
# Così il disco ha sempre la configurazione di ieri, anche se il PC si rompe all'improvviso.
copia_trasloco_se_vecchia() {
  local cartella
  cartella="$(leggi_env MEDIA_DIR "$ENV_FILE")/$CARTELLA_TRASLOCO"
  cartella_media_pronta || return 0
  [[ -n "$(find "$cartella" -maxdepth 1 -name 'mediabox-backup-*.tar.gz' -mmin -1200 2>/dev/null | head -n1)" ]] && return 0
  backup
}
