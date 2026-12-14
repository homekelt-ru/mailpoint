#!/bin/bash
# MailPoint — выпуск и обслуживание TLS-сертификатов.
#   TLS_MODE=acme     — Let's Encrypt (нужен публичный DNS: MAIL_HOSTNAME -> IP)
#   TLS_MODE=selfsigned — самоподписанный (тестовый режим)
#   $1=renew          — разовый выпуск/продление и выход (make cert-renew)
#
# Мультидоменность: сертификат выпускается на MAIL_HOSTNAME + mail.<домен>
# каждого активного домена. Список имён приходит из панели (общий том
# /acme-names/domains.txt) и/или из ACME_EXTRA_DOMAINS.
#
# Живучесть: в заказ попадают только имена с реальными A/AAAA-записями
# (DoH dns.google — встроенный DNS Docker врёт), указывающими на наш сервер
# (MAIL_IP). Если заказ на все имена всё же не удался — продлеваем сертификат
# хотя бы для MAIL_HOSTNAME, чтобы действующий сертификат не пропал.
#
# Сертификаты пишутся в /certs/mail.crt|mail.key (общий том);
# postfix/dovecot/nginx перечитывают их через свой certwatch.
set -uo pipefail

: "${MAIL_HOSTNAME:?MAIL_HOSTNAME обязателен}"
TLS_MODE="${TLS_MODE:-selfsigned}"
ACME_EMAIL="${ACME_EMAIL:-admin@${MAIL_HOSTNAME}}"
MODE_RENEW="${1:-}"
# Дополнительные имена сертификата через запятую/пробел (не обязательны:
# имена mail.<домен> панель добавляет сама через /acme-names/domains.txt)
ACME_EXTRA_DOMAINS="${ACME_EXTRA_DOMAINS:-}"
NAMES_FILE="${ACME_NAMES_FILE:-/acme-names/domains.txt}"
MAIL_IP="${MAIL_IP:-}"
ACME_SERVER_IPS="${ACME_SERVER_IPS:-}"

CERT_DIR=/certs
WEBROOT=/var/www/acme
mkdir -p "$CERT_DIR" "$WEBROOT"

log() { echo "[acme] $*" >&2; }  # строго в stderr: stdout используется для списков имён

# ── имена сертификата ──────────────────────────────────────────────────

desired_names() {
  local d
  echo "$MAIL_HOSTNAME"
  for d in ${ACME_EXTRA_DOMAINS//,/ }; do
    [[ -n "$d" ]] && echo "$d"
  done
  if [[ -f "$NAMES_FILE" ]]; then
    sed -e 's/#.*$//' -e 's/^[[:space:]]*//' -e 's/[[:space:]]*$//' -e '/^$/d' "$NAMES_FILE"
  fi
}

unique_desired() { desired_names | sort -u; }

# Реальные A/AAAA-записи имени через DoH (dns.google). ВАЖНО: не nslookup —
# встроенный DNS Docker резолвит имена контейнеров (mail.x -> IP контейнера)
# и врёт о «существовании» записи. Берём ТОЛЬКО записи типов A (1) и AAAA (28):
# CNAME/SOA в Answer не должны засчитываться как адреса.
public_ips() {
  local type out
  for type in 1 28; do
    out=$(curl -fsS --max-time 5 --get --data-urlencode "name=$1" \
      --data "type=$type" https://dns.google/resolve) || return 1
    python3 -c 'import json,sys
data=json.load(sys.stdin)
if data.get("Status") != 0 or data.get("TC"):
    sys.exit(1)
for answer in data.get("Answer", []):
    if answer["type"] == int(sys.argv[1]):
        print(answer["data"])' "$type" <<<"$out" || return 1
  done
}

# Канонический вид IPv6 для сравнения (раскрыть :: и ведущие нули).
# Адреса с зоной (%eth0) и прочие нераспознанные — без вывода (не сравнимы).
canon_ip() {
  python3 -c 'import ipaddress, sys
try:
    value = sys.argv[1]
    if "%" in value:
        sys.exit(1)
    ip = ipaddress.ip_address(value)
    print(getattr(ip, "ipv4_mapped", None) or ip)
except ValueError:
    sys.exit(1)' "$1"
}

# HTTP-01 may use any published address, including IPv6.
name_usable() {
  local ips ip want got
  local -A allowed=()
  dns_problem="$1: не удалось проверить A и AAAA"
  ips=$(public_ips "$1") || return 1
  [[ -n "$ips" ]] || { dns_problem="$1: нет A/AAAA"; return 1; }
  dns_problem="$1: проверьте MAIL_IP и ACME_SERVER_IPS"
  for ip in $MAIL_IP ${ACME_SERVER_IPS//,/ }; do
    want=$(canon_ip "$ip") || return 1
    allowed[$want]=1
  done
  (( ${#allowed[@]} )) || return 1
  while IFS= read -r ip; do
    got=$(canon_ip "$ip") || return 1
    if [[ -z "${allowed[$got]:-}" ]]; then
      dns_problem="$1: адрес $ip не входит в список IP сервера ($MAIL_IP $ACME_SERVER_IPS)"
      return 1
    fi
  done <<<"$ips"
  return 0
}

# Покрыт ли сертификат всеми именами из списка (по SAN).
cert_covers() {
  local cert="$1" entries n
  shift
  entries=$(openssl x509 -in "$cert" -noout -ext subjectAltName 2>/dev/null \
    | tr ',' '\n' | sed 's/^[[:space:]]*//')
  for n in "$@"; do
    grep -qxF "DNS:${n}" <<<"$entries" || return 1
  done
}

# ── сертификаты ────────────────────────────────────────────────────────

selfsigned() (
  local stage
  stage=$(mktemp -d "$CERT_DIR/.pair-XXXXXXXX") || return 1
  trap 'discard_unpublished "$stage"' EXIT
  local names=() n san="DNS:localhost,IP:127.0.0.1"
  while IFS= read -r n; do names+=("$n"); done < <(unique_desired)
  for n in "${names[@]}"; do
    san+=",DNS:${n}"
  done
  log "генерирую самоподписанный сертификат: ${names[*]}"
  openssl req -x509 -nodes -newkey rsa:4096 -days 825 \
    -keyout "$stage/mail.key" -out "$stage/mail.crt" \
    -subj "/CN=${MAIL_HOSTNAME}" \
    -addext "subjectAltName=${san}" \
    >/dev/null 2>&1 || return 1
  publish_pair "$stage" || return 1
  log "самоподписанный сертификат установлен"
)

discard_unpublished() {
  if [[ $(readlink "$CERT_DIR/.current") != "${1##*/}" ]]; then
    rm -f "$1/mail.key" "$1/mail.crt" "$1/.acme_issued"
    rmdir "$1"
  fi
}

publish_pair() {
  chmod 640 "$1/mail.key" && chmod 644 "$1/mail.crt" &&
    python3 /usr/local/lib/mailpoint/publish.py "$1"
}

cert_ok_for() {
  [[ -s "$CERT_DIR/mail.crt" ]] && openssl x509 -checkend "$1" -noout -in "$CERT_DIR/mail.crt" >/dev/null 2>&1
}

is_acme_cert() {
  [[ -f "$CERT_DIR/.acme_issued" ]] && cert_ok_for 86400 && key_matches "$CERT_DIR"
}

acme_client() {
  /root/.acme.sh/acme.sh --config-home /acme.sh "$@"
}

key_matches() {
  local key cert
  key=$(openssl pkey -in "$1/mail.key" -pubout) &&
    cert=$(openssl x509 -in "$1/mail.crt" -pubkey -noout) && [[ "$key" == "$cert" ]]
}

install_from_store() (
  local store="/acme.sh/$1" stage
  stage=$(mktemp -d "$CERT_DIR/.pair-XXXXXXXX") || return 1
  trap 'discard_unpublished "$stage"' EXIT
  cp "$store/$1.key" "$stage/mail.key" && cp "$store/fullchain.cer" "$stage/mail.crt" &&
    key_matches "$stage" &&
    openssl verify -purpose sslserver -untrusted "$stage/mail.crt" "$stage/mail.crt" &&
    openssl x509 -noout -checkend 86400 -in "$stage/mail.crt" &&
    cert_covers "$stage/mail.crt" "$@" &&
    touch "$stage/.acme_issued" && publish_pair "$stage"
)

# Выпуск/установка для конкретного набора имён (первым всегда MAIL_HOSTNAME).
issue_set() {
  local names=("$@") args=() n rc
  for n in "${names[@]}"; do
    args+=(-d "$n")
  done

  log "запрашиваю Let's Encrypt для ${names[*]} (webroot ${WEBROOT})"
  acme_client --set-default-ca --server letsencrypt >/dev/null 2>&1
  acme_client --register-account -m "$ACME_EMAIL" --server letsencrypt >/dev/null 2>&1 || true
  rc=0
  acme_client --issue "${args[@]}" -w "$WEBROOT" \
      --keylength 4096 --server letsencrypt || rc=$?

  if [[ $rc -eq 2 ]]; then
    # RENEW_SKIP: до окна продления ещё далеко — это НЕ ошибка. Пропускаем
    # установку только если УЖЕ стоит действующий ACME-сертификат с нужными
    # именами; иначе восстанавливаем сохранённый из хранилища.
    log "Let's Encrypt: продление пока не требуется"
    if is_acme_cert && cert_covers "$CERT_DIR/mail.crt" "${names[@]}"; then
      return 0
    fi
    log "устанавливаю ранее выпущенный сертификат из хранилища acme.sh"
  elif [[ $rc -ne 0 ]]; then
    return "$rc"
  fi

  install_from_store "${names[@]}"
}

monitor=/usr/local/lib/mailpoint/monitor.py

report() {
  local message="$2"
  if (( ${#problems[@]} )); then message+=" ${problems[*]}"; fi
  log "$message"
  python3 "$monitor" "$version" "$1" "$message" "${pending[@]}"
}

# One DNS snapshot per run. A transient lookup failure must not silently
# remove another active customer's SAN while adding a new one.
reconcile() {
  local n primary_ok=true blocked=false now last=0 before after
  local names=("$MAIL_HOSTNAME") pending=() problems=() dns_problem=""
  report checking "Проверяем публичные записи A и AAAA."
  while IFS= read -r n; do
    if name_usable "$n"; then
      [[ "$n" == "$MAIL_HOSTNAME" ]] || names+=("$n")
    else
      pending+=("$n")
      problems+=("$dns_problem")
      [[ "$n" != "$MAIL_HOSTNAME" ]] || primary_ok=false
      if cert_covers "$CERT_DIR/mail.crt" "$n"; then blocked=true; fi
    fi
  done < <(unique_desired)

  if ! $primary_ok; then
    report waiting "Проверьте DNS основного хоста $MAIL_HOSTNAME. Повтор через 10 минут."
    return 1
  fi
  if is_acme_cert && cert_ok_for 2592000; then
    if cert_covers "$CERT_DIR/mail.crt" "${names[@]}"; then
      if (( ${#pending[@]} )); then
        report waiting "Ожидаем DNS: ${pending[*]}. Повтор через 10 минут."
        return 1
      fi
      report current "Все активные имена покрыты. Перевыпуск не требуется."
      return 0
    fi
    if $blocked; then
      report waiting "Сохраняем текущие SAN. Проверьте DNS: ${pending[*]}. Повтор через 10 минут."
      return 1
    fi
  fi

  # Shared by the daemon and CLI, persisted across container restarts.
  now=$(date +%s)
  last=$(stat -c %Y "$CERT_DIR/.last-order" 2>/dev/null) || last=0
  if (( now - last < 3600 )); then
    report deferred "Защита от частых заказов. Повтор не ранее чем через $(( (3600 - now + last + 59) / 60 )) мин."
    return 1
  fi
  touch "$CERT_DIR/.last-order" || return 1
  before=$(sha256sum "$CERT_DIR/mail.crt" 2>/dev/null) || before=''
  report issuing "Запрашиваем сертификат для ${names[*]}."
  if ! issue_set "${names[@]}"; then
    # Only reduce to the primary name if the current certificate is at risk.
    if (( ${#names[@]} > 1 )) && ! { is_acme_cert && cert_ok_for 604800; } && issue_set "$MAIL_HOSTNAME"; then
      report error "Заказ SAN не удался. Установлен сертификат основного хоста $MAIL_HOSTNAME."
    else
      report error "Не удалось выпустить или проверить сертификат для ${names[*]}. Проверьте DNS и доступность порта 80."
    fi
    return 1
  fi
  after=$(sha256sum "$CERT_DIR/mail.crt") || return 1
  if [[ "$before" == "$after" ]]; then
    report current "Продление пока не требуется. Действующий сертификат сохранён."
  else
    report installed "Установлен сертификат для ${names[*]}. Сервисы применят его в течение минуты."
  fi
  (( ${#pending[@]} == 0 ))
}

# Serialize scheduled checks and manual renewals; never hold the lock while asleep.
if [[ -z "$MODE_RENEW" ]]; then
  exec python3 "$monitor" watch "$0"
fi
exec 9>"$CERT_DIR/.writer.lock" && flock -x 9 || exit 1

if [[ "$TLS_MODE" == "acme" ]]; then
  version="${2:-$(python3 "$monitor" revision)}"
  if ! reconcile; then
    if [[ "$MODE_RENEW" != renew ]]; then
      { cert_ok_for 0 && key_matches "$CERT_DIR"; } || selfsigned
    fi
    exit 1
  fi
elif [[ "$MODE_RENEW" == renew ]]; then
  selfsigned || exit 1
else
  # selfsigned: поддерживаем сертификат, но не затираем выпущенный ACME
  if ! is_acme_cert; then
    allwant=()
    while IFS= read -r n; do allwant+=("$n"); done < <(unique_desired)
    cert_ok_for 604800 && cert_covers "$CERT_DIR/mail.crt" "${allwant[@]}" || selfsigned
  fi
  log "режим ${TLS_MODE}: поддерживаю сертификат для ${MAIL_HOSTNAME}"
fi
