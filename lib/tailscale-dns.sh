#!/usr/bin/env bash
# Fa funzionare "mediabox.local" anche fuori casa, con Tailscale.
#
# Fuori casa mediabox.local non si trova da solo (l'annuncio mDNS vale solo nella rete di casa):
# qui un piccolo DNS (dnsmasq) risponde a "mediabox.local" con l'indirizzo Tailscale del PC
# (100.x.x.x), e solo sull'interfaccia di Tailscale. Tailscale lo usa per i telefoni collegati
# grazie al "Split DNS" (una volta sola, su login.tailscale.com → DNS: vedi il README).
#
# Avviato da systemd (mediabox-tailscale-dns.service), come amministratore (porta 53).
# Aspetta che Tailscale sia collegato; se l'indirizzo cambia, si aggiorna da solo.
# Se sul PC c'è già il servizio dnsmasq (chi l'ha configurato a mano), riscrive il suo file
# /etc/dnsmasq.d/mediabox.conf invece di avviarne un altro: due insieme si darebbero fastidio.
set -uo pipefail

NOME="${1:-mediabox.local}"
CONF_SISTEMA=/etc/dnsmasq.d/mediabox.conf

ip_tailscale() {
  ip -4 -o addr show dev tailscale0 2>/dev/null | awk '{print $4}' | cut -d/ -f1 | grep '^100\.' | head -n1
}

dnsmasq_di_sistema() {
  systemctl is-enabled dnsmasq >/dev/null 2>&1
}

conf_per() {
  printf 'bind-dynamic\nlisten-address=%s\nno-resolv\naddress=/%s/%s\n' "$1" "$NOME" "$1"
}

# dnsmasq del sistema: scrive il file solo se cambia e lo fa ripartire
aggiorna_sistema() {
  local ip="$1" nuovo
  nuovo="$(conf_per "$ip")"
  if [[ "$(cat "$CONF_SISTEMA" 2>/dev/null)" != "$nuovo" ]]; then
    mkdir -p "$(dirname "$CONF_SISTEMA")"
    printf '%s\n' "$nuovo" > "$CONF_SISTEMA"
    systemctl restart dnsmasq || true
  elif ! systemctl is-active dnsmasq >/dev/null 2>&1; then
    systemctl restart dnsmasq || true
  fi
}

pid=""
ip_servito=""
trap '[[ -n "$pid" ]] && kill "$pid" 2>/dev/null; exit 0' TERM INT
while true; do
  ip="$(ip_tailscale || true)"
  if [[ -z "$ip" ]]; then
    : # Tailscale non ancora collegato (o spento): si riprova al prossimo giro
  elif dnsmasq_di_sistema; then
    [[ -n "$pid" ]] && { kill "$pid" 2>/dev/null; pid=""; }
    aggiorna_sistema "$ip"
    ip_servito="$ip"
  elif [[ "$ip" != "$ip_servito" || -z "$pid" ]] || ! kill -0 "$pid" 2>/dev/null; then
    [[ -n "$pid" ]] && kill "$pid" 2>/dev/null
    # solo questo nome, solo sull'indirizzo di Tailscale; il resto lo risolve Tailscale
    dnsmasq --keep-in-foreground --conf-file=/dev/null --pid-file= --user=nobody --group=nogroup \
      --bind-dynamic --listen-address="$ip" --no-resolv --no-hosts --address="/$NOME/$ip" &
    pid=$!
    ip_servito="$ip"
  fi
  sleep 30
done
