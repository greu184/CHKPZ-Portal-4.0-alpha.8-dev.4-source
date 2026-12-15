# Alpha 8-dev.2 — установка и проверка этапа 4

Только изолированная Ubuntu 24.04 amd64. Сначала сверить SHA256SUMS, выполнить
`bash CHKPZ-Portal-4.0-alpha.8-dev.2-linux-amd64.run --check`.
Для изучения `--extract /tmp/chkpz-dev2`. Для установки/обновления тестовой ВМ:
`sudo bash CHKPZ-Portal-4.0-alpha.8-dev.2-linux-amd64.run`.
Сделать внешний backup до обновления. Не удалять volumes, .env, secrets или state.
Новый образ portal; схема 0007 остаётся прежней. Не запускаются Forgejo/CI и деплой.

## Хостовые службы

Проверить `systemctl status chkpz-agent chkpz-vault chkpz-storage` и журнал службы.
Storage имеет собственный UDS `/run/chkpz/storage/storage.sock`, только web UID;
web не получает Docker socket или мастер-ключ. Agent/Vault/Storage сохраняют разделение.
После reboot ключ загрузить из escrow по инструкции docs/checkpoint/INSTALL-CHECKPOINT.md.
Настроить TOTP, сохранить recovery, выполнить step-up. Для передачи секретов обязательно
использовать HTTPS или локальный SSH tunnel на тестовой ВМ; прежний LAN HTTP — тестовый режим.

## MariaDB

1. В карточке проекта создать план привязки к DB profile. Скопировать project ID,
   binding ID, имя схемы из API или таблицы. Во вкладке Настройки создать два разных
   секрета (пароль приложения и пароль SELECT), скопировать version IDs.
2. Хостовый root одобряет точный endpoint, schema, account, refs. Файл
   `/etc/chkpz/storage-approved.json` принадлежит root, mode 0600. Не хранить там пароли.
   Пример записи (заменить все значения на реальные ID тестового проекта):

```json
{
  "databases": {
    "BINDING_UUID": {
      "project": "PROJECT_UUID",
      "schema": "chkpz_prj_demo",
      "account": "chkpz_demo_app",
      "reader": "chkpz_demo_ro",
      "account_host": "%",
      "runtime_version": "APP_SECRET_VERSION_UUID",
      "reader_version": "RO_SECRET_VERSION_UUID",
      "adopt": false,
      "backup_ddl_fence_confirmed": false,
      "profile": {
        "host": "db.example.invalid",
        "port": 3306,
        "tls_mode": "verify_identity",
        "ca_ref": "SHA256_CA_PEM"
      }
    }
  },
  "roots": {}
}
```

TLS CA: положить файл в `/etc/chkpz/storage-ca/<SHA256>.pem`, root-only.
Agent работает на хосте, поэтому `db` hostname Docker-сети сам по себе недоступен.
Использовать реально доступный хосту endpoint, согласованный администратором.
Для локального доверенного сегмента явно указать `tls_mode: internal` и
`internal_network_verified: true` только после проверки изоляции. Не открывать порт
MariaDB наружу автоматически. `adopt: true` разрешается только для согласованной
существующей схемы, с остановкой писателей и подготовленной копией.
3. Не передавать root пароль в браузер/командную строку. На хосте выполнить:

```bash
sudo python3.12 /opt/chkpz-portal/scripts/storage-admin-input.py PROJECT_UUID BINDING_UUID
```

Ввести пароль скрытым вводом. Файл 0600 в tmpfs `/run/chkpz/storage-input`, срок 120 с,
считывается и удаляется до подключения. Если не использован, root удаляет файл вручную.
4. На вкладке MariaDB выбрать binding и две версии, выполнить provisioning. При отказе
   `reconcile_required` — сверить схемы/учётки вручную; DDL не откатывается транзакцией.
   Не повторять CREATE вслепую. После успеха — test, затем `SELECT id FROM items LIMIT 10`.
   Учётки приложения и SELECT отдельные. SQL console принимает только явные колонки
   одной базовой таблицы, до 200 строк, 5 секунд server-side statement limit.
5. Проверить SHOW GRANTS и попытку доступа к portal/Forgejo/соседней схеме.
   Любые лишние гранты — отказ в допуске. Для существующего MariaDB профиля
   автоматическая раздача root полномочий и смена сетевых параметров не делается.

## Файлы EPF/JSON

Создать план каталога в карточке. Под root выбрать уникальный проектный UID/GID
20000–60000 (убедиться, что свободен), зарегистрировать новый изолированный каталог:

```bash
cd /opt/chkpz-portal
sudo env PYTHONPATH=/opt/chkpz-vault /opt/chkpz-vault/venv/bin/python scripts/approve-storage-root.py PROJECT_UUID PATH_UUID --uid 20001 --quota-mib 256
```

Корень `/srv/chkpz-projects/PROJECT_UUID/PATH_UUID`, mode 0700, отдельный UID.
Операции list/read/mkdir/write/rename/delete через worker с пониженными UID/GID,
без supplementary groups, на заранее открытом fd, с O_NOFOLLOW. UI позволяет читать,
скачивать EPF/JSON, редактировать JSON, создавать каталоги и обновлять по SHA-256.
Размер одного файла до 16 МиБ; крупный архив 255 МиБ этапа 5 не поддержан здесь.
Квота проверяется по дереву, не kernel quota; внешние писатели должны быть остановлены
на время изменения. Не монтировать существующие произвольные `/opt` каталоги.
`release-owned` и `config-rendered` не доступны для записи.

## Копия и rehearsal

Только после согласованного запрета конкурентных DDL установить `backup_ddl_fence_confirmed`
в записи хоста. Подать одноразовый админ-доступ, нажать создание копии. Контейнеры
не останавливаются автоматически. Реализован snapshot простых InnoDB base tables,
без cross-schema FK/views/triggers/routines/events, до 64 МиБ логических данных; неподдерживаемые
объекты запрещают создание копии. Корень `/var/lib/chkpz-storage`, проверка SHA256.
Повторно подать одноразовый доступ, выполнить rehearsal. Новая случайная schema и
ограниченная учётка восстанавливают таблицы, сравнивают содержимое, затем удаляются.
Рабочая схема не меняется. При crash провести ручную сверку только временных объектов.
Это не полноценный комплект отката, file snapshot и полный backup сложных схем остаются открыты.

## SQLite → MariaDB

Только при остановленных писателях. Подготовить новый пустой выделенный schema и
миграционную учётку. Не применять к работающему portal schema. На машине с Python
зависимостями из wheelhouse:

```bash
PYTHONPATH=. python3 scripts/migrate-sqlite-mariadb.py \
  --source /path/portal.sqlite --snapshot /backup/portal-before.sqlite \
  --host db.example.invalid --schema chkpz_portal_new --user portal_migrate \
  --password-file /path/root-only-password --ca /path/ca.pem \
  --report /backup/migration-report.json --offline-confirmed
```

Source должен быть на 0007_wiki. Скрипт снимает SQLite backup, проверяет integrity/FK,
переносит все таблицы текущей portal metadata в пустую schema, сравнивает hash/count
каждой таблицы и сохраняет report. При отказе оригинал не изменяется, частичная новая
schema остаётся изолированной для диагностики. Cutover — отдельное действие
администратора после подтверждения grants и готовности; переключение исходного
Compose автоматически не выполняется. Receiver spool и отдельная ingest DB не входят
в перенос portal DB; их сохранить отдельно. Реальная MariaDB-проверка NOT_RUN.
