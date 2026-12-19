#!/usr/bin/env bash
set -euo pipefail

SOURCE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
WORKDIR="$(mktemp -d)"
readonly SOURCE WORKDIR
trap 'rm -rf "$WORKDIR"' EXIT
readonly SERVICE=cable-relay
readonly USER_NAME=cable
readonly BIN=/usr/local/bin/cable-relay
readonly CONF_DIR=/etc/cable
readonly TLS_DIR=/etc/cable/tls
readonly ENV_FILE=/etc/cable/relay.env
readonly HOOK=/etc/cable/deploy-hook.sh
readonly UNIT=/etc/systemd/system/cable-relay.service

DOMAIN=""
PORT=14770
EMAIL=""
MAX_CLIENTS=1024
MAX_PER_IP=8
CERT_MODE=letsencrypt
CERT_FILE=""
KEY_FILE=""
PKG=""
FIREWALL=none

say() { printf '\n\033[1m==> %s\033[0m\n' "$*"; }
note() { printf '    %s\n' "$*"; }
fail() {
    printf '\033[31merror:\033[0m %s\n' "$*" >&2
    exit 1
}

ask() {
    local prompt=$1 default=${2:-} answer
    read -rp "    $prompt${default:+ [$default]}: " answer
    printf '%s' "${answer:-$default}"
}

confirm() {
    local answer
    read -rp "    $1 [y/N]: " answer
    [[ $answer == [yY]* ]]
}

usage() {
    cat <<EOF
usage: sudo ./install.sh [install|uninstall]

  install     set up or update the cable relay (default)
  uninstall   stop the relay and remove its files
EOF
}

require_root() {
    [[ $EUID -eq 0 ]] || fail "run this script as root: sudo ./install.sh"
}

detect_system() {
    command -v systemctl >/dev/null || fail "systemd is required"
    if command -v apt-get >/dev/null; then
        PKG=apt
    elif command -v dnf >/dev/null; then
        PKG=dnf
    else
        fail "this script supports Debian, Ubuntu and Fedora family systems"
    fi
    if command -v ufw >/dev/null && ufw status | grep -q "Status: active"; then
        FIREWALL=ufw
    elif command -v firewall-cmd >/dev/null && firewall-cmd --state >/dev/null 2>&1; then
        FIREWALL=firewalld
    fi
}

load_previous() {
    [[ -f $ENV_FILE ]] || return 0
    source "$ENV_FILE"
    DOMAIN=${CABLE_DOMAIN:-$DOMAIN}
    PORT=${CABLE_PORT:-$PORT}
    MAX_CLIENTS=${CABLE_MAX_CLIENTS:-$MAX_CLIENTS}
    MAX_PER_IP=${CABLE_MAX_PER_IP:-$MAX_PER_IP}
    note "found an existing setup for $DOMAIN, its values are the defaults"
}

valid_number() {
    [[ $1 =~ ^[0-9]+$ ]] && ((10#$1 >= $2 && 10#$1 <= $3))
}

port_busy() {
    ss -Hltn "sport = :$1" | grep -q .
}

ask_settings() {
    say "Settings"
    while true; do
        DOMAIN=$(ask "Domain name of this server (for example relay.example.com)" "$DOMAIN")
        [[ $DOMAIN =~ ^([a-zA-Z0-9]([a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?\.)+[a-zA-Z]{2,}$ ]] && break
        note "that does not look like a domain name"
    done
    if ! getent ahosts "$DOMAIN" >/dev/null; then
        fail "$DOMAIN does not resolve yet; point its A or AAAA record to this server first"
    fi
    note "$DOMAIN resolves to: $(getent ahosts "$DOMAIN" | awk '{print $1}' | sort -u | xargs)"

    while true; do
        PORT=$(ask "Port for the relay" "$PORT")
        valid_number "$PORT" 1 65535 && break
        note "choose a number between 1 and 65535"
    done
    if port_busy "$PORT" && ! systemctl is-active --quiet "$SERVICE"; then
        fail "port $PORT is already in use by another program"
    fi

    while true; do
        MAX_CLIENTS=$(ask "Most clients at the same time" "$MAX_CLIENTS")
        valid_number "$MAX_CLIENTS" 1 100000 && break
        note "choose a number between 1 and 100000"
    done
    while true; do
        MAX_PER_IP=$(ask "Most connections from one IP address" "$MAX_PER_IP")
        valid_number "$MAX_PER_IP" 1 100000 && break
        note "choose a number between 1 and 100000"
    done

    say "Certificate"
    note "1) get a free certificate from Let's Encrypt (needs port 80 for a moment)"
    note "2) use certificate files I already have"
    if [[ $(ask "Choose" "1") == 2 ]]; then
        CERT_MODE=files
        CERT_FILE=$(ask "Full chain certificate file (PEM)")
        KEY_FILE=$(ask "Private key file (PEM)")
        [[ -r $CERT_FILE && -r $KEY_FILE ]] || fail "cannot read the certificate files"
    else
        CERT_MODE=letsencrypt
        EMAIL=$(ask "Email for expiry notices (leave empty to skip)" "")
        if port_busy 80; then
            fail "port 80 is in use; stop that program for a moment or choose option 2"
        fi
    fi
}

show_plan() {
    say "Plan"
    note "domain        $DOMAIN"
    note "port          $PORT"
    note "max clients   $MAX_CLIENTS (max $MAX_PER_IP per IP)"
    note "certificate   $([[ $CERT_MODE == files ]] && echo "$CERT_FILE" || echo "Let's Encrypt, renewed automatically")"
    note "firewall      $FIREWALL"
    confirm "Install now?" || fail "stopped, nothing was changed"
}

install_packages() {
    say "Installing packages"
    if [[ $PKG == apt ]]; then
        export DEBIAN_FRONTEND=noninteractive
        apt-get update -q
        apt-get install -y -q build-essential libssl-dev ca-certificates openssl iproute2 certbot
    else
        dnf install -y -q gcc make openssl-devel ca-certificates openssl iproute certbot
    fi
}

build_relay() {
    say "Building the relay"
    cp -r "$SOURCE/server" "$WORKDIR/"
    make -C "$WORKDIR/server" -s
    make -C "$WORKDIR/server" -s test
    install -m 0755 "$WORKDIR/server/cable-relay" "$BIN"
    note "installed $BIN"
}

create_user() {
    if ! id "$USER_NAME" >/dev/null 2>&1; then
        useradd --system --no-create-home --home-dir /nonexistent --shell /usr/sbin/nologin "$USER_NAME"
        note "created system user $USER_NAME"
    fi
    install -d -m 0750 -o root -g "$USER_NAME" "$CONF_DIR" "$TLS_DIR"
}

write_hook() {
    cat >"$HOOK" <<EOF
#!/bin/sh
set -e
install -m 0640 -o root -g $USER_NAME "\$RENEWED_LINEAGE/fullchain.pem" $TLS_DIR/cert.pem
install -m 0640 -o root -g $USER_NAME "\$RENEWED_LINEAGE/privkey.pem" $TLS_DIR/key.pem
systemctl reload $SERVICE 2>/dev/null || true
EOF
    chmod 0750 "$HOOK"
}

firewall_hooks() {
    case $FIREWALL in
    ufw) printf '%s\n%s\n' "ufw allow 80/tcp" "ufw delete allow 80/tcp" ;;
    firewalld) printf '%s\n%s\n' "firewall-cmd --add-service=http" "firewall-cmd --remove-service=http" ;;
    *) printf '%s\n%s\n' "true" "true" ;;
    esac
}

get_certificate() {
    say "Getting the certificate"
    write_hook
    if [[ $CERT_MODE == files ]]; then
        cp "$CERT_FILE" "$WORKDIR/fullchain.pem"
        cp "$KEY_FILE" "$WORKDIR/privkey.pem"
        RENEWED_LINEAGE=$WORKDIR "$HOOK"
        note "copied your certificate; replace the files and run this script again when it expires"
        return
    fi

    local hooks pre post
    hooks=$(firewall_hooks)
    pre=$(sed -n 1p <<<"$hooks")
    post=$(sed -n 2p <<<"$hooks")
    local contact=(--register-unsafely-without-email)
    [[ -n $EMAIL ]] && contact=(--email "$EMAIL")

    certbot certonly --standalone --non-interactive --agree-tos "${contact[@]}" \
        --cert-name "$DOMAIN" -d "$DOMAIN" --keep-until-expiring \
        --pre-hook "$pre" --post-hook "$post" --deploy-hook "$HOOK"
    RENEWED_LINEAGE="/etc/letsencrypt/live/$DOMAIN" "$HOOK"
    systemctl enable --now certbot-renew.timer >/dev/null 2>&1 || true
    note "certificate is ready and renews by itself"
}

write_config() {
    say "Writing the service"
    cat >"$ENV_FILE" <<EOF
CABLE_DOMAIN=$DOMAIN
CABLE_PORT=$PORT
CABLE_MAX_CLIENTS=$MAX_CLIENTS
CABLE_MAX_PER_IP=$MAX_PER_IP
EOF
    chmod 0640 "$ENV_FILE"
    chgrp "$USER_NAME" "$ENV_FILE"

    local caps=""
    ((PORT < 1024)) && caps=CAP_NET_BIND_SERVICE
    cat >"$UNIT" <<EOF
[Unit]
Description=cable relay
Documentation=https://github.com/hamzainaan/cable
After=network-online.target
Wants=network-online.target

[Service]
User=$USER_NAME
Group=$USER_NAME
EnvironmentFile=$ENV_FILE
ExecStart=$BIN -c $TLS_DIR/cert.pem -k $TLS_DIR/key.pem -p \${CABLE_PORT} -m \${CABLE_MAX_CLIENTS} -i \${CABLE_MAX_PER_IP}
ExecReload=/bin/kill -HUP \$MAINPID
Restart=on-failure
RestartSec=2
LimitNOFILE=65536
AmbientCapabilities=$caps
CapabilityBoundingSet=$caps
NoNewPrivileges=yes
ProtectSystem=strict
ProtectHome=yes
PrivateTmp=yes
PrivateDevices=yes
ProtectKernelTunables=yes
ProtectKernelModules=yes
ProtectKernelLogs=yes
ProtectControlGroups=yes
ProtectClock=yes
ProtectHostname=yes
ProtectProc=invisible
ProcSubset=pid
RestrictAddressFamilies=AF_INET AF_INET6
RestrictNamespaces=yes
RestrictRealtime=yes
RestrictSUIDSGID=yes
LockPersonality=yes
MemoryDenyWriteExecute=yes
SystemCallArchitectures=native
SystemCallFilter=@system-service
SystemCallFilter=~@privileged @resources
UMask=0077

[Install]
WantedBy=multi-user.target
EOF
    systemctl daemon-reload
}

open_firewall() {
    case $FIREWALL in
    ufw) ufw allow "$PORT/tcp" >/dev/null ;;
    firewalld)
        firewall-cmd --permanent --add-port="$PORT/tcp" >/dev/null
        firewall-cmd --reload >/dev/null
        ;;
    *) note "no active firewall found; make sure TCP port $PORT is open" ;;
    esac
}

start_service() {
    say "Starting the relay"
    systemctl enable "$SERVICE" >/dev/null 2>&1
    systemctl restart "$SERVICE"
    sleep 1
    systemctl is-active --quiet "$SERVICE" || fail "the relay did not start; see: journalctl -u $SERVICE"

    local group
    group=$(openssl s_client -connect "127.0.0.1:$PORT" -servername "$DOMAIN" -brief </dev/null 2>&1 |
        awk -F': ' '/group/ {print $2}') || true
    note "the relay is running, tls key exchange: ${group:-unknown}"
}

finish() {
    say "Done"
    note "Your relay:  $DOMAIN:$PORT"
    note "Try it:      python3 clients/python/examples/chat.py $DOMAIN alice --port $PORT"
    note "             (after: pip install ./clients/python)"
    note "Status:      systemctl status $SERVICE"
    note "Logs:        journalctl -u $SERVICE"
    note "Update:      git pull && sudo ./install.sh"
}

install_relay() {
    require_root
    detect_system
    load_previous
    ask_settings
    show_plan
    install_packages
    build_relay
    create_user
    get_certificate
    write_config
    open_firewall
    start_service
    finish
}

uninstall_relay() {
    require_root
    detect_system
    load_previous
    confirm "Remove the cable relay from this server?" || fail "stopped, nothing was changed"
    systemctl disable --now "$SERVICE" >/dev/null 2>&1 || true
    rm -f "$UNIT" "$BIN"
    systemctl daemon-reload
    case $FIREWALL in
    ufw) ufw delete allow "$PORT/tcp" >/dev/null 2>&1 || true ;;
    firewalld)
        firewall-cmd --permanent --remove-port="$PORT/tcp" >/dev/null 2>&1 || true
        firewall-cmd --reload >/dev/null 2>&1 || true
        ;;
    esac
    if [[ -n $DOMAIN && -d /etc/letsencrypt/live/$DOMAIN ]]; then
        note "the certificate for $DOMAIN uses hooks that are about to be removed"
        if confirm "Delete the certificate too? (recommended)"; then
            certbot delete --non-interactive --cert-name "$DOMAIN"
        else
            note "keep in mind: remove the hooks in /etc/letsencrypt/renewal/$DOMAIN.conf"
        fi
    fi
    rm -rf "$CONF_DIR"
    userdel "$USER_NAME" >/dev/null 2>&1 || true
    say "The cable relay is removed"
}

case ${1:-install} in
install) install_relay ;;
uninstall) uninstall_relay ;;
-h | --help | help) usage ;;
*)
    usage
    exit 2
    ;;
esac
