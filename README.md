# 📮 MailPoint

Самодостаточный почтовый сервер в Docker: **Postfix + Dovecot + Roundcube + Rspamd**
(SPF/DKIM/DMARC), пользователи в **MySQL/MariaDB**, своя безопасная админ-панель.

```
                    Internet
                       │
        ┌──────────────┼──────────────────────────┐
        │ 25/465/587   │ 993/995        80/443    │
        ▼              ▼                ▼         │
   ┌─────────┐   ┌──────────┐     ┌─────────┐     │
   │ postfix │   │ dovecot  │     │  nginx  │     │  edge
   └────┬────┘   └────┬─────┘     └──┬───┬──┘     │
        │  milter     │              │   │        │
        ▼             │        ┌─────┘   └────┐   │
   ┌─────────┐        │        ▼              ▼   │
   │ rspamd  │◄───────┼──► roundcube        admin │
   └────┬────┘        │   (веб-почта)   (панель)  │
        ▼             ▼                           │
   ┌─────────┐   ┌──────────┐   ┌──────────┐      │
   │  redis  │   │ mariadb  │   │  acme    │      │  internal
   └─────────┘   └──────────┘   └──────────┘      │
        (опц.) clamav — профиль `av`              │
        └──────────────────────────────────────────┘
```

## Возможности

| Компонент | Что делает |
|---|---|
| **Postfix** | SMTP 25, SMTPS 465, Submission 587; milter → Rspamd; MySQL-мапы виртуальных доменов |
| **Dovecot** | IMAPS 993, POP3S 995, LMTP-доставка, SASL, sieve-фильтры, квоты в MySQL |
| **Rspamd** | Спам-фильтр (замена DSPAM), проверка SPF/DKIM/DMARC, **DKIM-подпись** исходящих, greylist, RBL |
| **Roundcube** | Веб-почта: смена пароля, sieve-фильтры, архивация |
| **MariaDB** | Пользователи/домены/алиасы/квоты/DKIM — всё в SQL |
| **Админка** | Своя панель FastAPI + React: домены, ящики, алиасы, DKIM, DNS-статус, очередь, логи, 2FA, аудит, настройки подключения для Thunderbird/Outlook/Apple Mail/Android, сборщики почты из Яндекс/Mail.ru/Gmail |
| **nginx + acme** | Единый TLS-вход, Let's Encrypt с автопродлением (или самоподписанный для тестов) |

## Скриншоты

> На скриншотах — демонстрационные данные `example.com` / `example.net`.

| | |
|:---:|:---:|
| ![Обзор](docs/screenshots/dashboard.png) | ![Домены](docs/screenshots/domains.png) |
| ![Почтовые ящики](docs/screenshots/mailboxes.png) | ![Сборщики почты](docs/screenshots/collectors.png) |
| ![DNS-записи домена](docs/screenshots/domain-dns.png) | ![Вход](docs/screenshots/login.png) |

## Требования к серверу

- **AlmaLinux 10** (проверено на 10.2, x86_64/aarch64) или совместимый RHEL 9/10-дистрибутив.
- Root-доступ и systemd; открыты порты 22, 25, 80, 443, 465, 587, 993, 995.
- Установщик `scripts/server-prep.sh` сам ставит Docker CE, Compose, firewalld,
  `openssl`, `python3`, `rsync`, `nftables` и утилиты, нужные для бэкапа и восстановления.

## Быстрый старт

```bash
# 1. Подготовка сервера (Docker, firewall, SSH-hardening) — один раз
sudo ./scripts/server-prep.sh

# 2. Секреты
make init            # создаёт .env с паролями (проверьте MAIL_HOSTNAME/MAIL_DOMAIN)

# 3. Запуск
make up

# 4. Первый админ панели
make admin-create EMAIL=admin@example.com PASSWORD='надёжный-пароль'

# 5. Проверки
make test
make security-check
```

Панель: `https://<MAIL_HOSTNAME>/admin/` · Почта: `https://<MAIL_HOSTNAME>/`

## DNS-записи (обязательно для работы почты)

Подробности и готовые значения — в [docs/dns-records.md](docs/dns-records.md).
Админка показывает актуальный статус каждой записи на вкладке «DNS» домена.

| Запись | Значение |
|---|---|
| `A` mail.ваш-домен | IP сервера (⚠️ Cloudflare — только «DNS only», без прокси) |
| `MX` @ | `mail.ваш-домен` (приоритет 10) |
| `TXT` @ | `v=spf1 mx ip4:<IP сервера> -all` |
| `TXT` `<selector>._domainkey` | из админки (генерация DKIM) |
| `TXT` `_dmarc` | `v=DMARC1; p=quarantine; rua=mailto:dmarc@ваш-домен` |
| `PTR` (у хостера) | `IP → mail.ваш-домен` |

## Порты

| Порт | Служба | Наружу |
|---|---|---|
| 25 | SMTP (входящие) | ✔ |
| 465 | SMTPS (submission, TLS) | ✔ |
| 587 | Submission (STARTTLS) | ✔ |
| 993 / 995 | IMAPS / POP3S | ✔ |
| 80 / 443 | ACME + nginx (веб-почта, админка) | ✔ |
| 3306, 6379, 11332-11334, 9090, 8000 | БД/redis/rspamd/мосты | только внутренняя сеть |

## Хранилище на сервере

Bind mounts заданы в основном `docker-compose.yml`. Для перехода с прежней схемы
уберите строку `COMPOSE_FILE=docker-compose.yml:docker-compose.bind.yml` из `.env`
и выполните `bash scripts/init-storage.sh` от root до пересоздания контейнеров.
Проверка: `docker compose config --quiet` и `docker inspect mailpoint-dovecot-1 --format '{{json .Mounts}}'`.

В `/opt/mailpoint-data` (root, режим 700): `mail/` — Maildir по доменам и ящикам,
`mysql/` — MariaDB, `dkim/` — ключи и списки Rspamd, `certificates/` — действующая
пара TLS, `acme/` — состояние ACME. `backups/` хранит зашифрованные снимки Restic.
Остальные данные, включая очередь Postfix, Redis и исключения Fail2ban, используют Docker volumes.

Для переноса с именованных томов сначала сделайте резервную копию старой версией, остановите сервисы
и проверьте штатное завершение MariaDB. Скопируйте содержимое томов `vmail`, `mariadb_data`,
`rspamd_dkim`, `certs`, `acme_state` в соответствующие каталоги через `rsync -aHAX --numeric-ids`,
сверьте контрольные суммы и выполните `bash scripts/init-storage.sh`. Запустите `docker compose up -d`
и `make test`. Старые тома после переключения не синхронизируются.

## Команды

```bash
make help            # список команд
make up / down       # старт/стоп
make logs SERVICE=postfix
make backup          # зашифрованный снимок Restic
make backup-list     # список снимков
make restore-check   # проверка последнего снимка, включая импорт в изолированную MariaDB
make restore RESTORE=01234567  # заменить данные снимком с указанным ID
make dkim-gen DOMAIN=example.com
make cert-renew      # продлить сертификат
```

## Сборщики почты

Раздел **«Сборщики»** в админке забирает письма из внешних ящиков и доставляет их
в выбранный ящик MailPoint через внутренний LMTP. Поддерживаются IMAP и POP3;
для Яндекса есть готовые профили `imap.yandex.ru:993` и `pop.yandex.ru:995`.

Для Яндекс Почты:

1. Включите доступ по IMAP или POP3 в настройках Почты Яндекс ID.
2. Создайте **пароль приложения** на `id.yandex.ru/security/app-passwords`.
3. В разделе «Сборщики» выберите профиль Яндекса, укажите полный адрес и пароль приложения.

Обычный пароль не подойдёт, если включена двухфакторная аутентификация.
Пароли внешних ящиков хранятся зашифрованными (`COLLECTOR_SECRET`), не выводятся
в API и не попадают в аудит. Перед доставкой письмо проверяется Rspamd. Сборщик работает внутри контейнера `admin`, проверяет
расписание раз в минуту и за один запуск доставляет не более 50 писем; при большом
архиве следующие партии уходят через минуту. Опция «Удалять на внешнем сервере»
после успешной доставки удаляет письмо из выбранной папки источника.
Опция «Только новые письма» при первом запуске запоминает текущую границу
ящика и не загружает уже существующую переписку — дальше забираются только новые письма.

## Резервное копирование

От root в `/opt/mailpoint` на Linux с Docker Compose, Python 3, OpenSSL, rsync и systemd:

```bash
bash scripts/backup.sh init
install -m 644 scripts/mailpoint-backup.{service,timer} /etc/systemd/system/
systemctl daemon-reload
systemctl enable --now mailpoint-backup.timer
systemctl start mailpoint-backup.service
journalctl -u mailpoint-backup.service -n 30
```

Сохраните `/etc/mailpoint/restic.key` отдельно от сервера в менеджере секретов.
Без ключа снимки не расшифровать. Репозиторий `/opt/mailpoint-data/backups/restic` зашифрован,
расписание — ежедневно в 03:00 МСК, ротация — 7 дневных, 4 недельных и 3 месячных снимка.
После успешного копирования удаляются каталоги `.purged` старше 30 дней по времени удаления.
Снимки хранят удалённые данные до истечения их собственной ротации.

Копируются обе базы (логический дамп), Maildir, DKIM, исключения Fail2ban, TLS, ACME,
конфигурация проекта и `.env`. Снимок делается без остановки почты: БД и файлы могут
различаться на время копирования. Очередь Postfix, Redis и журналы в снимок не входят.
После каждого запуска службы выполняется проверочное восстановление последнего снимка
в отдельный каталог и временную MariaDB. Для него требуется свободное место под полную копию.
`bash scripts/backup.sh check` читает все данные. Для полной репетиции используйте
`bash tests/restore-drill.sh ID` при наличии места на копию репозитория и восстановленные данные.

Для SFTP подготовьте отдельный репозиторий Restic с тем же ключом на удалённом сервере,
поместите SSH-конфигурацию, ключ и проверенный `known_hosts` в `/etc/mailpoint/ssh/`
и запишите адрес `sftp:alias:/путь` в `/etc/mailpoint/sftp-repository`.
При каждой архивации `restic copy` отправит недостающие снимки. Удалённая ротация независима.

Для аварийного развёртывания извлеките `snapshot/config` из снимка через `restic restore`
в отдельный каталог, проверьте `.env` и разверните проект с исходными секретами.
`make restore` работает на уже инициализированном стеке с рабочей MariaDB. Сначала
проверяются файлы и SQL в отдельном контейнере. Затем останавливаются сервисы, заменяются
данные, очищаются сессии, пересчитываются квоты и запускаются smoke-тесты. Текущие `.env`
и код не заменяются автоматически. Для отката остаётся закрытый каталог `.before-restore.*`
с незашифрованными данными; удалите его после подтверждения результата.

## Безопасность

- TLS 1.2+ везде, слабые шифры отключены; `PasswordAuthentication no` на SSH
- Rspamd: SPF/DKIM/DMARC-проверка, RBL Spamhaus/SpamCop, greylist; ClamAV подключается через профиль `av`
- Пересылка алиасов на внешние адреса через SRS (`postsrsd`), чтобы не ломать SPF/DMARC
- Fail2ban: 5 ошибок авторизации за 10 минут блокируют новые подключения на час отдельно для SMTP (25/465/587), IMAPS (993), POP3S (995), SSH (22) и входа в веб-почту (80/443). В «Домены → Fail2ban» суперадминистратор управляет общими исключениями IPv4/IPv6. Добавление снимает текущие блокировки. Списки Rspamd независимы.
- Postfix: запрет релея, `sender_login_maps` (нельзя подменить конверт отправителя), ограничения HELO/SASL и rate-limit'ы
- Админка: argon2id, TOTP 2FA (включается в настройках администратора; рекомендуется включить всем), CSRF, rate-limit, аудит-журнал, роли (superadmin/admin/viewer)
- Контейнеры: non-root где возможно, `no-new-privileges`, секреты только в `.env` (600, в git не попадает)
- При обновлении существующей установки добавьте в `.env` отдельные `ROUNDCUBE_DES_KEY` (не менее 24 символов) и `SRS_SECRET` (для postsrsd): `ROUNDCUBE_DES_KEY` больше не совпадает с `ADMIN_SESSION_SECRET`
- Логи ограничены: Docker json-file (20 МБ × 3) и ротация файлов в томе `logs/` (50 МБ × 7)
- БД/redis/rspamd недоступны из интернета (отдельная внутренняя сеть Docker)

Fail2ban требует Linux с nftables и журналом systemd для SSH. Контейнер работает в сети хоста и управляет таблицей `inet mp_f2b` до DNAT. Проверка: `docker compose exec fail2ban fail2ban-client status sshd` (аналогично `smtp`, `imap`, `pop3`).

Подробности — [docs/security.md](docs/security.md).

## Структура

```
mailpoint/
├── docker-compose.yml      # весь стек
├── db/init/                # схема MySQL (домены/ящики/алиасы/квоты/DKIM/админы)
├── postfix/ dovecot/       # почтовые серверы (+ ops-мост очереди)
├── rspamd/                 # спам + DKIM-подпись
├── roundcube/              # веб-почта
├── nginx/ acme/            # TLS-вход и сертификаты
├── admin/                  # админ-панель (backend FastAPI + frontend React)
├── scripts/                # init секретов, бэкап/восстановление, подготовка сервера
└── tests/                  # smoke.sh + security-check.sh
```
