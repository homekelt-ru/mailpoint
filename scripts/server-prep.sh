#!/usr/bin/env bash
# Идемпотентная подготовка сервера: Docker, firewalld, укрепление SSH.
# Поддерживается AlmaLinux/RHEL 9–10; проверено на AlmaLinux 10 (x86_64/aarch64).
# Запуск: ./scripts/server-prep.sh (на целевом сервере под root)
set -euo pipefail

[[ $EUID -eq 0 ]] || { echo "нужен root"; exit 1; }

echo "== 1. Проверка ОС и базовые пакеты =="
[[ -r /etc/os-release ]] || { echo "не найден /etc/os-release"; exit 1; }
# shellcheck disable=SC1091
. /etc/os-release
case "${ID:-}" in
  almalinux|rhel|rocky|centos) ;;
  *) echo "Предупреждение: скрипт рассчитан на AlmaLinux/RHEL 9–10 (обнаружено: ${ID:-unknown})." >&2 ;;
esac
major="${VERSION_ID%%.*}"
if [[ ! "$major" =~ ^[0-9]+$ ]] || (( major < 9 )); then
  echo "Нужна AlmaLinux/RHEL 9 или 10 (обнаружено: ${PRETTY_NAME:-unknown})." >&2
  exit 1
fi
arch="$(uname -m)"
case "$arch" in
  x86_64|aarch64) ;;
  *) echo "Архитектура $arch не поддерживается (нужны x86_64 или aarch64)." >&2; exit 1 ;;
esac

dnf -y install \
  curl ca-certificates firewalld \
  openssl python3 rsync tar util-linux findutils gawk iproute \
  openssh-server libselinux-utils nftables >/dev/null
echo "   ${PRETTY_NAME:-$ID $VERSION_ID} ($arch)"

echo "== 2. Docker CE =="
if ! command -v docker >/dev/null || ! docker compose version >/dev/null 2>&1; then
  if ! curl -fsI "https://download.docker.com/linux/centos/${major}/${arch}/stable/repodata/repomd.xml" >/dev/null 2>&1; then
    echo "Репозиторий Docker CE для el${major}/${arch} недоступен." >&2
    exit 1
  fi
  curl -fsSL https://download.docker.com/linux/centos/docker-ce.repo \
    -o /etc/yum.repos.d/docker-ce.repo
  dnf -y install docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin >/dev/null
fi
systemctl enable --now docker
docker compose version >/dev/null 2>&1 || {
  echo "Docker Compose plugin не установлен; проверьте репозиторий Docker CE." >&2
  exit 1
}
echo "   docker $(docker version --format '{{.Server.Version}}'), compose $(docker compose version --short)"

echo "== 3. Firewall (firewalld) =="
systemctl enable --now firewalld >/dev/null 2>&1 || true
for port in 22/tcp 25/tcp 80/tcp 443/tcp 465/tcp 587/tcp 993/tcp 995/tcp; do
  firewall-cmd --quiet --permanent --add-port="$port"
done
# Docker обычно сам создаёт зону docker; не переносим docker0 в trusted,
# если интерфейс уже привязан к зоне. Для нестандартных установок оставляем fallback.
docker_zone="$(firewall-cmd --get-zone-of-interface=docker0 2>/dev/null || true)"
if [[ -z "$docker_zone" || "$docker_zone" == "no zone" ]]; then
  firewall-cmd --quiet --permanent --zone=trusted --add-interface=docker0 || true
fi
firewall-cmd --quiet --permanent --zone=trusted --query-masquerade >/dev/null 2>&1 ||
  firewall-cmd --quiet --permanent --zone=trusted --add-masquerade || true
firewall-cmd --quiet --reload
echo "   зона public: $(firewall-cmd --list-ports)"

echo "== 4. Укрепление SSH =="
cat > /etc/ssh/sshd_config.d/00-mailpoint.conf <<'CFG'
# MailPoint hardening (первый файл = приоритет)
PasswordAuthentication no
KbdInteractiveAuthentication no
PermitRootLogin prohibit-password
MaxAuthTries 3
LoginGraceTime 30
X11Forwarding no
AllowAgentForwarding no
CFG
systemctl enable --now sshd >/dev/null 2>&1 || true
sshd -t
systemctl reload sshd
echo "   парольный вход отключён, root — только по ключу"

echo "== 5. Сетевые параметры и SELinux =="
cat > /etc/sysctl.d/99-mailpoint.conf <<'CFG'
net.ipv4.ip_forward = 1
net.ipv4.tcp_syncookies = 1
net.ipv4.conf.all.accept_redirects = 0
net.ipv4.conf.all.send_redirects = 0
CFG
sysctl --system >/dev/null
echo "   режим SELinux: $(getenforce)"

echo "PREP_DONE"
