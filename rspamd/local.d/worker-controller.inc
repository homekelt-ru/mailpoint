# Rspamd controller (UI + API для админки) — только внутренняя сеть.
# Доступ по паролю для всех, кроме localhost (широких доверенных подсетей нет).
bind_socket = "*:11334";
password = "${RSPAMD_PASSWORD}";
secure_ip = "127.0.0.1";
secure_ip = "::1";
count = 1;
