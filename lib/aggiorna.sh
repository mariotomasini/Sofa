#!/usr/bin/env bash
# Aggiornamento di mediabox da GitHub (Linux).
# Richiede: MEDIABOX_DIR, ENV_FILE e lib/comune.sh, lib/docker.sh già inclusi.

versione_installata() {
  tr -d '[:space:]' < "$MEDIABOX_DIR/VERSION" 2>/dev/null || echo "0.0.0"
}

notifica_ntfy() {
  local topic server
  topic="$(leggi_env NTFY_TOPIC "$ENV_FILE")"
  [[ -n "$topic" ]] || return 0
  server="$(leggi_env NTFY_SERVER "$ENV_FILE")"
  curl -fsS -m 20 -H "Title: mediabox" -d "$1" "${server:-https://ntfy.sh}/$topic" >/dev/null 2>&1 || true
}

# Le novità della versione (file NOVITA, una riga), da aggiungere alla notifica dell'aggiornamento
novita() {
  local riga
  riga="$(head -n1 "$MEDIABOX_DIR/NOVITA" 2>/dev/null | tr -d '\r')"
  [[ -n "$riga" ]] && printf ' %s' "$riga"
  return 0
}

# Lo stato che la pagina delle impostazioni mostra: fase e messaggio
# fasi: controllo | scarico | installo | fatto | aggiornato | errore | in_attesa
stato_aggiornamento() {
  printf '{"fase": "%s", "messaggio": "%s", "quando": "%s"}\n' "$1" "${2:-}" "$(date +%Y-%m-%dT%H:%M:%S)" \
    > "$MEDIABOX_DIR/aggiornamento.stato"
}

# All'uscita dello script: se è finito a metà (la fase è ancora "in corso") la pagina deve dirlo.
# Se no resta per sempre su "Aggiorno…" e i controlli automatici pensano che stia ancora lavorando.
segna_interrotto() {
  if grep -qE '"fase": "(in_attesa|controllo|scarico|installo)"' "$MEDIABOX_DIR/aggiornamento.stato" 2>/dev/null; then
    stato_aggiornamento errore "L'aggiornamento si è interrotto: riprova con Aggiorna ora."
  fi
}

# Il controllo e il download li fa il configuratore (la stessa logica su Linux e Windows).
# Codici: 0 = c'è una versione nuova / installata, 3 = niente di nuovo, altro = errore
configuratore_aggiornamento() {
  # MEDIABOX_GITHUB_API serve solo per le prove (un GitHub finto)
  "${DOCKER[@]}" run --rm --user "$(id -u):$(id -g)" -v "$MEDIABOX_DIR:/mediabox" -e MEDIABOX_GITHUB_API \
    mediabox/configuratore:locale aggiornamento "$1"
}

# Vero se nel piano dell'aggiornamento c'è da rifare questa parte (cerca, configuratore, configura)
nel_piano() {
  grep -q "\"$1\": true" "$MEDIABOX_DIR/generato/aggiornamento.json" 2>/dev/null
}

# Scarica solo i programmi che mancano (quelli con una versione nuova)
scarica_mancanti() {
  local immagine
  while read -r immagine; do
    [[ -n "$immagine" ]] || continue
    "${DOCKER[@]}" image inspect "$immagine" >/dev/null 2>&1 && continue
    info "Scarico la versione nuova di ${immagine##*/}"
    "${DOCKER[@]}" pull -q "$immagine" >/dev/null 2>&1 \
      || avviso "Non riesco a scaricare ${immagine##*/}: riprovo all'avvio."
  done < <(compose config --images 2>/dev/null | grep -v '^mediabox/' | sort -u)
}

# Dopo un aggiornamento: via le versioni vecchie dei programmi di mediabox e gli avanzi delle
# costruzioni di Cerca e del configuratore. Su un PC con un disco piccolo sono diversi GB.
# Si toglie solo un'immagine dello stesso programma con una versione diversa da quella in uso.
pulisci_versioni_vecchie() {
  local in_uso nomi immagine
  in_uso="$(compose config --images 2>/dev/null | sort -u)"
  [[ -n "$in_uso" ]] || return 0
  nomi="$(sed 's/:[^:/]*$//' <<<"$in_uso" | sort -u)"
  while read -r immagine; do
    [[ -n "$immagine" && "$immagine" != *"<none>"* ]] || continue
    grep -qxF "$immagine" <<<"$in_uso" && continue
    grep -qxF "${immagine%:*}" <<<"$nomi" || continue
    # se un contenitore la usa ancora, Docker si rifiuta: va bene così
    "${DOCKER[@]}" rmi "$immagine" >/dev/null 2>&1 && info "Tolta la versione vecchia: ${immagine##*/}"
  done < <("${DOCKER[@]}" images --format '{{.Repository}}:{{.Tag}}' 2>/dev/null)
  "${DOCKER[@]}" image prune -f >/dev/null 2>&1 || true
  "${DOCKER[@]}" builder prune -f --filter until=168h >/dev/null 2>&1 || true
}

# Prima parte: controlla, fa il backup e installa i file nuovi. Poi passa al nuovo script.
aggiorna_mediabox() {
  local esito=0
  titolo "Controllo gli aggiornamenti"
  stato_aggiornamento controllo "Controllo se c'è una versione nuova…"
  configuratore_costruisci
  configuratore_aggiornamento controlla >/dev/null || esito=$?
  if [[ "$esito" -eq 3 ]]; then
    stato_aggiornamento aggiornato "mediabox è già all'ultima versione."
    ok "mediabox è già all'ultima versione ($(versione_installata))"
    return 0
  elif [[ "$esito" -ne 0 ]]; then
    stato_aggiornamento errore "Non riesco a controllare gli aggiornamenti: manca Internet?"
    errore "Non riesco a controllare gli aggiornamenti." "Controlla la connessione a Internet e riprova."
  fi
  # si scarica PRIMA del backup: dopo, con tutti i servizi che ripartono insieme, GitHub può non
  # rispondere per qualche minuto. Così l'installazione non ha più bisogno di Internet.
  esito=0
  configuratore_aggiornamento scarica || esito=$?
  if [[ "$esito" -eq 3 ]]; then
    ok "mediabox è già all'ultima versione ($(versione_installata))"
    return 0
  elif [[ "$esito" -ne 0 ]]; then
    errore "Non riesco a scaricare la versione nuova." "Riprova più tardi: mediabox continua a funzionare con la versione di prima."
  fi
  backup
  esito=0
  configuratore_aggiornamento installa || esito=$?
  [[ "$esito" -eq 3 ]] && return 0
  if [[ "$esito" -ne 0 ]]; then
    errore "L'aggiornamento non è riuscito." "Riprova più tardi: mediabox continua a funzionare con la versione di prima."
  fi
  chmod +x "$MEDIABOX_DIR/mediabox" "$MEDIABOX_DIR/install.sh" "$MEDIABOX_DIR"/lib/*.sh 2>/dev/null || true
  # il nuovo codice va eseguito dal nuovo script
  exec "$MEDIABOX_DIR/mediabox" aggiorna-servizi
}

# Seconda parte (con il nuovo script): rifà solo quello che è cambiato
aggiorna_servizi() {
  stato_aggiornamento installo "Aggiorno i programmi cambiati…"
  titolo "Aggiorno solo quello che è cambiato"
  # indirizzi e Tailscale (se c'è già sul PC mediabox non avvia il suo)
  aggiorna_ip
  configuratore_genera
  scarica_mancanti
  costruisci_airplay
  if nel_piano cerca; then
    info "Preparo la nuova versione di Cerca (se cambiano i programmi dentro Cerca ci vogliono alcuni minuti)"
    costruisci_cerca || {
      stato_aggiornamento errore "Non riesco a preparare la nuova versione di Cerca."
      errore "Non riesco a preparare Cerca." "Controlla la connessione a Internet e riprova: mediabox update"
    }
  fi
  cartella_media_pronta || { stato_aggiornamento errore "Il disco con film e musica non è collegato: ricollegalo e riprova."; richiedi_disco_media; }
  # cartelle e permessi dei volumi: un programma nuovo (es. Navidrome) ha un volume nuovo, creato di root
  compose run --rm --remove-orphans -T configuratore prepara || avviso "Non sono riuscito a preparare le cartelle."
  compose up -d --remove-orphans || {
    stato_aggiornamento errore "Alcuni servizi non sono ripartiti."
    errore "Alcuni servizi non sono ripartiti." "Riprova con: mediabox configura"
  }
  riavvia_segnati
  if nel_piano configura; then
    titolo "Riconfiguro i servizi"
    stato_aggiornamento installo "Riconfiguro i servizi…"
    compose run --rm -T configuratore configura || {
      stato_aggiornamento errore "La configurazione dei servizi non è finita: guarda il registro."
      return 1
    }
  fi
  pulisci_versioni_vecchie
  # il backup di prima dell'aggiornamento anche sul disco dei media (per il cambio di PC)
  compose run --rm -T configuratore trasloco copia >/dev/null 2>&1 || true
  rm -f "$MEDIABOX_DIR/generato/aggiornamento.json"
  stato_aggiornamento fatto "mediabox aggiornato alla versione $(versione_installata)."
  ok "mediabox aggiornato alla versione $(versione_installata)"
}

# Timer giornaliero (systemd) che controlla se è uscita una nuova versione
installa_aggiornamenti_automatici() {
  if [[ ! -d /run/systemd/system ]]; then
    avviso "Questo sistema non usa systemd: aggiornamenti automatici non attivati (usa \"mediabox update\")."
    return 0
  fi
  # Il timer c'è sempre: se gli aggiornamenti sono spenti nelle impostazioni, non fa nulla
  sudo tee /etc/systemd/system/mediabox-aggiorna.service >/dev/null <<UNIT
[Unit]
Description=mediabox: controlla e installa gli aggiornamenti
After=network-online.target docker.service
Wants=network-online.target

[Service]
Type=oneshot
User=$(id -un)
ExecStart=$MEDIABOX_DIR/mediabox aggiorna-automatico
UNIT
  sudo tee /etc/systemd/system/mediabox-aggiorna.timer >/dev/null <<'UNIT'
[Unit]
Description=mediabox: aggiornamento automatico ogni notte

[Timer]
OnCalendar=*-*-* 04:20
RandomizedDelaySec=40min
Persistent=true

[Install]
WantedBy=timers.target
UNIT
  sudo systemctl daemon-reload
  sudo systemctl enable --now mediabox-aggiorna.timer >/dev/null 2>&1
  if [[ "$(leggi_env AGGIORNAMENTI_AUTOMATICI "$ENV_FILE")" == "no" ]]; then
    info "Aggiornamenti automatici spenti (si accendono dalle impostazioni)"
  else
    ok "Aggiornamenti automatici attivi (controllo ogni minuto, più uno di riserva ogni notte)"
  fi
}

# mediabox è un server: se il PC si sospende (coperchio chiuso, inattività) si ferma tutto,
# anche Tailscale e i download. Sui portatili con Ubuntu la sospensione è attiva di serie.
# Restano accesi anche lo schermo, i dischi USB e il Wi-Fi (niente risparmio energetico).
impedisci_sospensione() {
  [[ -d /run/systemd/system ]] || return 0
  if [[ "$(leggi_env SOSPENSIONE "$ENV_FILE")" == "si" ]]; then
    info "Sospensione lasciata attiva (SOSPENSIONE=si nel file .env)"
    return 0
  fi
  sudo mkdir -p /etc/systemd/logind.conf.d
  sudo tee /etc/systemd/logind.conf.d/mediabox.conf >/dev/null <<CONF
# mediabox: il PC resta acceso anche con il coperchio chiuso, senza toccare niente
# o premendo per sbaglio il tasto di sospensione
[Login]
HandleLidSwitch=ignore
HandleLidSwitchExternalPower=ignore
HandleLidSwitchDocked=ignore
HandleSuspendKey=ignore
HandleHibernateKey=ignore
IdleAction=ignore
CONF
  sudo systemctl mask sleep.target suspend.target hibernate.target hybrid-sleep.target \
    suspend-then-hibernate.target >/dev/null 2>&1 || true
  # rilegge le impostazioni senza chiudere la sessione
  sudo systemctl kill -s HUP systemd-logind >/dev/null 2>&1 || true
  ok "Il PC non si sospende più, nemmeno con il coperchio chiuso"
  tieni_sempre_acceso
}

# Schermo, dischi USB e Wi-Fi: niente risparmio energetico (anche con il desktop di Ubuntu)
tieni_sempre_acceso() {
  # a ogni accensione: schermo del terminale e porte USB (lib/sempre-acceso.sh)
  sudo chmod +x "$MEDIABOX_DIR/lib/sempre-acceso.sh"
  sudo install -m 0644 "$MEDIABOX_DIR/lib/mediabox-sempre-acceso.service" /etc/systemd/system/mediabox-sempre-acceso.service
  sudo sed -i "s#/opt/mediabox#$MEDIABOX_DIR#g" /etc/systemd/system/mediabox-sempre-acceso.service
  # le porte USB dei dischi collegati dopo l'accensione
  sudo tee /etc/udev/rules.d/50-mediabox-usb.rules >/dev/null <<'REGOLA'
# mediabox: le porte USB (e il disco dei film) non vanno mai in pausa
ACTION=="add", SUBSYSTEM=="usb", TEST=="power/control", ATTR{power/control}="on"
REGOLA
  sudo udevadm control --reload >/dev/null 2>&1 || true
  sudo systemctl daemon-reload
  sudo systemctl enable mediabox-sempre-acceso.service >/dev/null 2>&1 || true
  sudo systemctl restart mediabox-sempre-acceso.service >/dev/null 2>&1 || true
  # Wi-Fi: il risparmio energetico lo rende lento e a volte lo stacca (vale solo con NetworkManager)
  if [[ -d /etc/NetworkManager/conf.d ]]; then
    printf '# mediabox: Wi-Fi senza risparmio energetico\n[connection]\nwifi.powersave = 2\n' \
      | sudo tee /etc/NetworkManager/conf.d/mediabox-wifi.conf >/dev/null
    sudo systemctl reload NetworkManager >/dev/null 2>&1 || true
  fi
  # Desktop di Ubuntu (GNOME): lo schermo non si spegne e il PC non si sospende dopo l'inattività
  if command -v dconf >/dev/null 2>&1 && [[ -d /etc/dconf ]]; then
    sudo mkdir -p /etc/dconf/profile /etc/dconf/db/local.d/locks
    if [[ ! -f /etc/dconf/profile/user ]]; then
      printf 'user-db:user\nsystem-db:local\n' | sudo tee /etc/dconf/profile/user >/dev/null
    elif ! grep -q '^system-db:local' /etc/dconf/profile/user; then
      echo 'system-db:local' | sudo tee -a /etc/dconf/profile/user >/dev/null
    fi
    sudo tee /etc/dconf/db/local.d/00-mediabox >/dev/null <<'DCONF'
# mediabox: schermo sempre acceso, niente sospensione dopo l'inattività
[org/gnome/desktop/session]
idle-delay=uint32 0

[org/gnome/settings-daemon/plugins/power]
sleep-inactive-ac-type='nothing'
sleep-inactive-battery-type='nothing'
idle-dim=false
DCONF
    sudo tee /etc/dconf/db/local.d/locks/mediabox >/dev/null <<'BLOCCHI'
/org/gnome/desktop/session/idle-delay
/org/gnome/settings-daemon/plugins/power/sleep-inactive-ac-type
/org/gnome/settings-daemon/plugins/power/sleep-inactive-battery-type
BLOCCHI
    # anche la schermata di accesso (GDM), quando nessuno è entrato
    if [[ -f /etc/dconf/profile/gdm ]]; then
      sudo mkdir -p /etc/dconf/db/gdm.d
      sudo cp /etc/dconf/db/local.d/00-mediabox /etc/dconf/db/gdm.d/00-mediabox
    fi
    sudo dconf update >/dev/null 2>&1 || true
  fi
  ok "Schermo, dischi USB e Wi-Fi sempre accesi (niente risparmio energetico)"
}

# Le impostazioni salvate dal browser si applicano da sole: systemd guarda il file .da-applicare
installa_controllo_impostazioni() {
  if [[ ! -d /run/systemd/system ]]; then
    avviso "Senza systemd le modifiche fatte nel browser si applicano con: mediabox applica-impostazioni"
    return 0
  fi
  sudo tee /etc/systemd/system/mediabox-impostazioni.path >/dev/null <<UNIT
[Unit]
Description=mediabox: guarda se nel browser sono cambiate le impostazioni

[Path]
PathExists=$MEDIABOX_DIR/.da-applicare

[Install]
WantedBy=multi-user.target
UNIT
  sudo tee /etc/systemd/system/mediabox-impostazioni.service >/dev/null <<UNIT
[Unit]
Description=mediabox: applica le impostazioni cambiate nel browser
After=docker.service

[Service]
Type=oneshot
User=$(id -un)
SupplementaryGroups=docker
# la nuova cartella dei media la crea l'amministratore, il resto gira con il tuo utente
ExecStartPre=+$MEDIABOX_DIR/mediabox prepara-cartella
ExecStart=$MEDIABOX_DIR/mediabox applica-impostazioni
UNIT
  sudo systemctl daemon-reload
  sudo systemctl enable --now mediabox-impostazioni.path >/dev/null 2>&1
  installa_controllo_dischi
  ok "Impostazioni dal browser pronte: $(indirizzo_principale)/impostazioni/"
}

# Controllo dei dischi: "Cerca i dischi" nella pagina e il disco dei media scollegato.
# Funziona anche da amministratore (prepara-cartella, avviato da systemd quando salvi dal browser):
# così chi aveva già mediabox lo riceve senza scrivere niente sul PC.
installa_controllo_dischi() {
  [[ -d /run/systemd/system ]] || return 0
  local root="sudo" utente
  [[ "$EUID" -eq 0 ]] && root=""
  utente="$(stat -c %U "$MEDIABOX_DIR")"
  # "Cerca i dischi" nella pagina: rilegge i dischi collegati, senza riavviare nulla
  $root tee /etc/systemd/system/mediabox-dischi.path >/dev/null <<UNIT
[Unit]
Description=mediabox: guarda se la pagina chiede di rileggere i dischi

[Path]
PathExists=$MEDIABOX_DIR/.dischi-da-leggere

[Install]
WantedBy=multi-user.target
UNIT
  $root tee /etc/systemd/system/mediabox-dischi.service >/dev/null <<UNIT
[Unit]
Description=mediabox: rilegge i dischi collegati e il loro spazio

[Service]
Type=oneshot
User=$utente
ExecStart=$MEDIABOX_DIR/mediabox leggi-dischi
UNIT
  # il disco dei media: se si scollega avvisa e mette in pausa, quando torna fa ripartire
  $root tee /etc/systemd/system/mediabox-disco.service >/dev/null <<UNIT
[Unit]
Description=mediabox: controlla che il disco di film e musica sia collegato
After=docker.service

[Service]
Type=oneshot
User=$utente
SupplementaryGroups=docker
ExecStart=$MEDIABOX_DIR/mediabox controlla-disco
UNIT
  $root tee /etc/systemd/system/mediabox-disco.timer >/dev/null <<'UNIT'
[Unit]
Description=mediabox: controlla il disco di film e musica ogni minuto

[Timer]
OnBootSec=1min
OnUnitActiveSec=1min

[Install]
WantedBy=timers.target
UNIT
  $root systemctl daemon-reload
  $root systemctl enable --now mediabox-dischi.path mediabox-disco.timer >/dev/null 2>&1
}

# mediabox.local anche fuori casa, con Tailscale: un piccolo DNS risponde con l'indirizzo
# Tailscale del PC (lib/tailscale-dns.sh), che legge da solo quando Tailscale si collega.
# Come il controllo dei dischi, funziona anche da amministratore (prepara-cartella): così chi
# aveva già mediabox lo riceve senza scrivere niente sul PC.
installa_dns_tailscale() {
  [[ -d /run/systemd/system ]] || return 0
  local root="sudo"
  [[ "$EUID" -eq 0 ]] && root=""
  if ! command -v dnsmasq >/dev/null 2>&1; then
    # solo il programma (dnsmasq-base), senza il servizio di sistema che occuperebbe la porta 53
    $root apt-get update -qq >/dev/null 2>&1 || true
    $root env DEBIAN_FRONTEND=noninteractive apt-get install -y -qq dnsmasq-base >/dev/null 2>&1 || {
      avviso "Non sono riuscito a installare dnsmasq: mediabox.local fuori casa non funzionerà (usa l'indirizzo 100.x)."
      return 0
    }
  fi
  chmod +x "$MEDIABOX_DIR/lib/tailscale-dns.sh" 2>/dev/null || $root chmod +x "$MEDIABOX_DIR/lib/tailscale-dns.sh"
  $root install -m 0644 "$MEDIABOX_DIR/lib/mediabox-tailscale-dns.service" /etc/systemd/system/mediabox-tailscale-dns.service
  $root sed -i "s#/opt/mediabox#$MEDIABOX_DIR#g" /etc/systemd/system/mediabox-tailscale-dns.service
  $root systemctl daemon-reload
  $root systemctl enable mediabox-tailscale-dns.service >/dev/null 2>&1
  $root systemctl restart mediabox-tailscale-dns.service >/dev/null 2>&1 || true
}
