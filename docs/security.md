# Безопасность MailPoint

## Сетевая модель

- Две сети Docker: `edge` (публикуемые порты) и `internal` (БД, redis, rspamd, мосты).
- MariaDB/Redis/Rspamd/ops-мост **не публикуют порты** — доступны только контейнерам.
- На хосте firewalld: открыты только 22/25/80/443/465/587/993/995.

## Почта

| Мера | Где |
|---|---|
| TLS 1.2/1.3 only, слабые шифры исключены | postfix/dovecot/nginx |
| Релей запрещён (`reject_unauth_destination`) | postfix main.cf |
| Подмена конверта отправителя запрещена (`reject_sender_login_mismatch` + sender_login_maps); несовпадающий заголовок From не подписывается DKIM | submission/smtps, rspamd |
| VRFY отключён, HELO-ограничения, `smtpd_helo_required` | postfix |
| RBL Spamhaus/SpamCop на входе | rspamd |
| SPF/DKIM/DMARC проверка входящих, DKIM-подпись исходящих | rspamd |
| Greylist, байесовский классификатор (Redis) | rspamd |
| Rate-limit сессий/получателей (`smtpd_client_*_rate_limit`) | postfix |
| Квоты ящиков | dovecot dict-quota → MySQL |
| Антивирус ClamAV | профиль `av` (rspamd подключает clamav автоматически) |
| SRS для внешних пересылок | postsrsd |

## Админ-панель

- Пароли админов — **argon2id**; пароли ящиков — `{BLF-CRYPT}` (bcrypt, тот же формат у Dovecot).
- **TOTP 2FA** — включается в настройках администратора и подтверждается кодом; для всех администраторов рекомендуется включить её сразу.
- Сессии — серверные (Redis), куки `HttpOnly; Secure; SameSite=Lax`, TTL 8 часов.
- **CSRF**: double-submit токен на все изменяющие запросы; куки админки ограничены путём `/admin`.
- **CSP** для админки и ограничение частоты попыток входа в Roundcube на уровне nginx; неудачные входы в веб-почту также попадают в Fail2ban.
- Брутфорс: лимиты на IP и email, блокировка аккаунта на 15 минут после 5 неудач.
- Роли: `superadmin` / `admin` / `viewer` (только чтение).
- Полный **аудит-журнал**: кто, что, когда, с какого IP.
- Пароли внешних сборщиков (IMAP/POP3) шифруются Fernet-ключом `COLLECTOR_SECRET`, не выводятся в API и аудит.
- Первый админ создаётся только CLI (`make admin-create`) — дефолтных паролей нет.

## Контейнеры

- `no-new-privileges: true` у всех сервисов.
- Секреты — только в `.env` (права 600, в `.gitignore`); конфиги рендерятся из env
  при старте контейнера — секретов в образах и репозитории нет.
- Healthchecks у всех сервисов; `restart: unless-stopped`.
- БД/redis слушают только внутреннюю сеть.

## Хост

- SSH: `PasswordAuthentication no`, `PermitRootLogin prohibit-password`, `MaxAuthTries 3`.
- SELinux остаётся в режиме по умолчанию (Enforcing) — тома используют правильные метки.
- `net.ipv4.ip_forward=1` (нужен Docker), SYN-cookies, отключены ICMP-redirect.

## Что сделать после запуска в продакшен

1. Включить `TLS_MODE=acme` (после настройки DNS) и HSTS в `nginx/templates/default.conf.template`.
2. DMARC перевести `p=none → quarantine → reject`.
3. Настроить PTR-запись у хостера (без неё письма уходят в спам).
4. Включить ClamAV: `docker compose --profile av up -d && docker compose restart rspamd` (rspamd подхватит clamav при старте).
5. Ежедневные зашифрованные снимки: `mailpoint-backup.timer`, `make restore-check` (см. README).
6. Мониторинг: `make logs`, очередь в админке, отчёты DMARC.
