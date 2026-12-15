# Портал ЧКПЗ — техническое проектирование v1.2
Дата: 11.12.2026. Новый проект с нуля. Нормативная основа — CHKPZ-Architecture-MVP.md, редакция v1.2. Контракт проекта: CHKPZ-Project-Integration.md, chkpz-ingest-v1.yaml и chkpz-project-tasks-v1.yaml. Продукт CHKPZ Portal 4.0. Настройки ниже являются стартовыми и проверяются на пилоте.

## 1. Цели и границы

Единое окно эксплуатации внутренних проектов на одной ВМ (4 vCPU, 8 ГиБ RAM, 80 десятичных ГБ SSD). Администратор загружает архив исходников, портал импортирует его в main, запускает CI, показывает готовый релиз, предлагает установить сейчас или по расписанию. Действующие приложения и их API, базы, постоянные файлы, адреса и настройки сохраняются. Портал управляет приложениями через выделенного агента. Наблюдатель и оператор используют простые интерфейсы. Критические операции имеют историю и возможность восстановить предыдущую рабочую версию.

MVP включает регистрацию и подключение действующих проектов, сборку, управление релизами, проекты и настройки, MariaDB, файлы, метрики, события, расписания, уведомления, вики, мобильное представление, RBAC, логирование, обновление портала и аварийные инструкции. Мультихостовая архитектура, Kubernetes, отдельный staging, Prometheus/Grafana/Loki, Redis и собственный DR-контур всей ВМ остаются за пределами MVP.

## 2. Стек и структура репозитория

Python 3.12, FastAPI, Pydantic 2, SQLAlchemy 2, Alembic, MariaDB 10.11+ (совместимость с фактической установленной версией проверить), Jinja2, HTML/CSS/JS без тяжёлого SPA. Uvicorn один веб-процесс на старте с ограничением параллельности; каждый фоновый сервис — отдельный процесс, запускаемый systemd или Compose. Для доступа к MariaDB выбрать один драйвер и зафиксировать версии зависимостей в lock-файле (старт — PyMySQL, синхронные сервисы через ограниченный пул потоков). Агент и воркеры используют SQL/SQLite в собственных соединениях. Веб-контейнер без Docker socket. Nginx reverse proxy, Forgejo и Runner, Buildx docker-container. Никакого динамического выполнения Python из HTTP-запросов. Для UI локальные статические файлы и прогрессивное улучшение через fetch; без внешних CDN.

```text
portal/
  pyproject.toml
  lock/
  app/
    main.py
    db/                  # модели, сессии, транзакции
    auth/                # сессии, MFA, RBAC, CSRF
    projects/            # каталог, настройки, манифест
    releases/            # импорт, версии и сборки
    deployments/         # заявки, история, сверка
    operations/          # задачи, расписания
    monitoring/          # метрики, статусы
    events/              # история, правила и уведомления
    administration/      # БД, файлы, пользователи, аудит
    wiki/
    api/v1/
    templates/
    static/
  agent/                 # systemd, Unix-socket, durable state, Docker
  receiver/              # HTTP ingest, SQLite spool
  worker/                # ingest → MariaDB, delivery
  contracts/             # JSON Schema, fixtures, protocol
  migrations/
  infra/                 # Compose, proxy, CI, systemd
  scripts/               # bootstrap, update, recover, measure
  tests/                 # unit, integration, failure injection
  docs/                  # runbooks and pilots
```

Все модули используют один пакет доменных типов, перечисления состояний и схемы сообщений. Репозиторий платформы отделён от репозиториев пилотов. При сборке пользовательского релиза выполняется только фиксированный workflow из платформы/доверенной инфраструктуры; импортированный ZIP не заменяет CI workflow. Сборка исходников остаётся исполнением доверенного кода администратора в ограниченной сборочной среде.

## 3. Топология и права процессов

| Компонент | Размещение и интерфейс | Разрешения и состояние |
|---|---|---|
| Nginx | Compose, 443/TLS, 80 для редиректа по согласованию | Прокси только к вебу и разрешённым HTTP-маршрутам |
| portal-web | Compose, внутренняя сеть | DB portal_runtime, доступ к сокету агента через GID, без Docker |
| chkpz-agent | systemd, /run/chkpz/agent.sock, закрытый watchdog endpoint | Docker/control, утверждённые корни ФС, SQLite operations, локальные расписания |
| chkpz-receiver | отдельный контейнер, адрес внутренней сети | SQLite spool, токены источников, без доступа к сокету и рабочей БД |
| chkpz-worker | Compose, отдельный от веба процесс | spool consumer через внутренний интерфейс или локальный socket, DB portal_worker, SMTP |
| MariaDB | существующий экземпляр или отдельный Compose-сервис | базы по проектам; внешний доступ только утверждённой сети |
| Forgejo | Compose, приватный Git/API/OCI registry через TLS | своя схема/служебный пользователь и постоянный Git/registry storage |
| Runner | systemd/Compose под агентским admission | один job, выделенный BuildKit, отдельные токены, отдельная сеть |
| chkpz-files | systemd, отдельные workers с UID проекта | fd-relative разрешённые mutable-data корни |
| Пилоты | Compose с прежними project names | собственные UID, сети, БД, тома и права |

Доставка spool: приёмник — единственный владелец файла SQLite; воркер получает batch через закрытый локальный IPC, записывает событие и notification jobs в одной транзакции MariaDB, после commit подтверждает batch. При потере подтверждения приёмник отдаёт запись повторно. Доступ по файловым правам и peer credentials для Unix-socket. Сервисные ключи не передаются пользовательским клиентам.

## 4. Каталоги и установка

| Путь на хосте | Назначение |
|---|---|
| /opt/chkpz-portal/ | код / файлы установленной версии платформы, Compose |
| /etc/chkpz/ | настройки хоста без открытых секретов, allow-list, права 0750 |
| /run/chkpz/ | agent.sock, volatile credentials, отдельные tmpfs проектов |
| /var/lib/chkpz/agent/ | operations.sqlite, расписания, lease, журнал шагов |
| /var/lib/chkpz/spool/ | SQLite, WAL, DLQ-представление |
| /var/lib/chkpz/metrics/ | агрегаты метрик, SQLite |
| /var/lib/chkpz/projects/<id>/ | render Compose, refs, release snapshots (без секретов) |
| /var/lib/chkpz/rollback/<project-id>/<operation-id>/ | дампы, checksums, файлы, логи, manifest |
| /var/lib/chkpz/quarantine/ | временные upload ID, закрытая распаковка |
| /var/lib/chkpz/forgejo/ | Git и реестр в отдельных квотах |
| /var/lib/chkpz/data/ | выделенные каталоги новых проектов; старые пути явно маппируются |
| /var/log/chkpz/ | ротируемые технические логи |

Путь проекта формируется только из серверного UUID. Пользовательские названия никогда не участвуют в shell/пути. Загружаются поддерживаемые архивы в /tmp или через сайт; bootstrap интерактивно проверяет Docker/Compose, версии, доступность MariaDB, сети, свободные порты, диски и UID/GID. При наличии существующих сервисов выполняет инвентаризацию, не изменяет их автоматически. Порт 8500 поддерживается для начальной проверки, боевой HTTPS через утверждённый DNS. Конфиг сохраняется, повторный запуск идемпотентен, существующие файлы и базы сохраняются. Раздельные квоты проверяются до регистрации пилотов. Точный план разделов зависит от реальной ФС, LVM и внешнего бэкапа; изменение разметки на рабочей ВМ отдельно согласовать.

## 5. Модель данных MariaDB

Основная схема chkpz_portal. ID — UUID в CHAR(36) CHARACTER SET ascii; UUIDv7 для новых записей. UTC datetime(6), отображение в IANA TZ. Индексы создаются на FK и сочетаниях фильтров. Размеры payload ограничены. Конфигурации версионируются, секреты вынесены отдельно. Удаление проектов — архивирование, физическое удаление только отдельной подтверждаемой операцией.

| Таблица | Поля (кроме id, created_at, updated_at) | Ограничения / связи |
|---|---|---|
| users | login, display_name, email, password_hash, status, mfa_required, auth_provider | UNIQUE(login); защита последнего админа |
| roles | code, name, system, revision | UNIQUE(code); admin/operator/reader |
| permissions | code, description | stable action codes |
| role_permissions | role_id, permission_id | PK пары |
| user_grants | user_id, role_id, scope_type, scope_id | unique grant; scope global/project/group |
| project_groups, group_projects | name; group_id, project_id | UNIQUE pair |
| sessions | token_hash, user_id, expires_at, idle_at, revoked_at, mfa_at | токен только хеш; индекс expiry |
| mfa_credentials | user_id, encrypted_seed, key_version, last_step | защита replay TOTP |
| recovery_codes | user_id, code_hash, consumed_at | одноразовые |
| projects | slug, name, description, status, compose_name, desired_config_id, active_installation_id, archived_at | UNIQUE slug, compose_name; FK config/install |
| project_configs | project_id, rev, schema_rev, values_json, created_by, checksum | UNIQUE(project_id,rev); immutable, только ссылки на secret |
| project_secret_bindings | config_id, key, secret_version_id | UNIQUE(config_id,key); immutable |
| secrets | project_id, key, current_version_id | UNIQUE(project_id,key) |
| secret_versions | secret_id, version, ciphertext, nonce, key_version, valid_from, revoked_at | AES-GCM; UNIQUE(secret_id,version); immutable ciphertext |
| db_profiles | name, engine, host, port, tls_mode, provisioning_policy, default_profile, provisioning_secret_version_id | default managed profile; unique name |
| project_services | project_id, service_key, required, health_policy_json, cpu_limit, memory_limit, pids_limit | UNIQUE project/service |
| project_paths | project_id, mount_key, host_root, container_path, access_mode, ownership_class, quota | approved roots only |
| project_databases | project_id, profile_id, logical_key, schema_name, runtime_user, readonly_user, secret_version_id, status | UNIQUE(profile_id,schema_name); UNIQUE(project_id,logical_key); отдельные учётки |
| build_profiles | project_id, rev, template, args_json, source_mode | immutable; template/custom |
| imports | project_id, file_sha256, status, file_size, source_commit, error, uploaded_by | unique idempotency request; no raw secrets |
| releases | project_id, version, commit_sha, profile_rev, manifest_json, context_digest, state, notes, created_by | UNIQUE(project_id,version); immutable after ready |
| release_images | release_id, service_key, registry_ref, digest, platform | UNIQUE release/service, sha256 |
| build_runs | release_id, runner_job_id, state, queued_at, started_at, finished_at, log_ref, exit_code | one active job globally via dispatcher |
| installations | project_id, release_id, config_id, state, operation_id, observed_digest_json, opened_at | активная ссылка в projects |
| operations | project_id nullable, kind, state, priority, requested_by, idempotency_key, target_json, scheduled_for, deadline, error, agent_seq | unique request scope/key; индекс state/time |
| operation_steps | operation_id, seq, step, status, started_at, ended_at, detail_json | UNIQUE op/seq; append history |
| rollback_sets | operation_id, project_id, from_installation_id, dump_ref, checksums_json, size_bytes, consistency_at, validated_at, pinned, expires_at | связанная схема/файлы/образ |
| task_definitions | project_id, release_id, task_key, spec_json, version | immutable на релиз |
| schedules | project_id, action, target_json, cron_expr, timezone, enabled, overlap_policy, missed_policy, timeout_s, max_retries, revision | target release/task/config revision |
| schedule_runs | schedule_id, scheduled_for_utc, operation_id, state | UNIQUE(schedule_id,scheduled_for_utc) |
| events | project_id, source_id, event_id, occurred_at, received_at, severity, code, payload_hash, payload_json, correlation_id | UNIQUE(source_id,event_id); индекс project/time |
| event_code_schemas | project_id, code, schema_json, revision | allow-list и versioned validation |
| event_sources | project_id, name, token_hash, token_hash_next, next_valid_from, current_expires_at, enabled | токен и окно двойного приёма |
| rules | project_id nullable, filter_json, threshold_json, quiet_hours_json, severity, enabled, revision | validated DSL, без произвольного кода |
| rule_recipients | rule_id, user_id, channel | UNIQUE pair/channel |
| incidents | project_id, fingerprint, state, opened_at, last_seen, resolved_at, occurrences | active uniqueness via current key |
| notification_jobs | incident_id/event_id, recipient, channel, state, attempts, next_at, last_error, dedup_key | UNIQUE dedup_key; retry/DLQ |
| audit | actor_type, actor_id, action, project_id, target, request_id, result, safe_detail_json, occurred_at | INSERT+SELECT runtime; отдельная retention |
| wiki_pages | project_id nullable, slug, current_revision_id, archived | UNIQUE scope/slug |
| wiki_revisions | page_id, rev, markdown, author_id | immutable, UNIQUE page/rev |
| wiki_attachments | page_id, storage_ref, size, checksum, mime | allowed size/type; no active preview default |
| platform_settings | key, revision, value_json, changed_by | whitelist writable settings; limits constrained |
| agent_cursors | agent_id, stream, last_seq | mirror replay dedup |

Для операций состояние агента — источник истины о физическом выполнении. MariaDB хранит заявки и отображаемую историю. На случай недоступности БД агент хранит состояние результата локально с монотонной последовательностью, а worker/portal сверяет и переносит повторно до подтверждения. Изменение схемы только через Alembic под отдельной учёткой. Пароли входа хешируются Argon2id, конфиденциальные настройки AES-256-GCM с уникальными nonce и AAD project/secret ID/secret_version_id/key_version. TOTP seeds шифруются, recovery-коды хешируются. Ключ и восстановление — по архитектуре.

SQLite-хранилища разделены физически:
- operations (WAL, synchronous FULL): request_id PK, payload_hash, state, step intent/completion, lease, observed state, timestamps, result outbox, schedule snapshot, occurrence IDs.
- spool: monotonically increasing seq, source_id, event_id, payload_hash, payload, received_at, state, attempts, lease_until; unique source/event. FULL + WAL; commit до ACK. File/WAL квота контролируется; checkpoint, incremental maintenance, DLQ/retry по политике.
- metrics: series_id+ts, cpu_cores, memory_bytes, network/disk deltas, sample flags; агрегаты с count,sum,max,histogram, gaps. Показатели stopped/stale не выдавать за нулевую нагрузку; пропуски учитываются в coverage.

## 6. Контракты API

HTTP JSON /api/v1, UTC ISO 8601, UUIDs; пользовательская сессия cookie + CSRF, service tokens отдельной зоны. Для изменений If-Match/revision при редактировании и Idempotency-Key для запуска операций. 202 с operation_id и URL статуса, 409 конфликт версии/занятости, 422 некорректные данные, 429 capacity/rate limit, 503 зависимость недоступна, 413 архив слишком велик. Ошибки имеют code, message, field_errors, request_id. Не возвращать командную строку, секреты или traceback. List cursor/pagination, стандарт page size 50, max 200. Backend проверяет право и область для каждого ID, в том числе логов, выгрузок и файлов.

| Метод и маршрут | Назначение | Право |
|---|---|---|
| POST /auth/login, /auth/mfa, /auth/logout | вход, второй фактор, выход | public/session |
| GET /me, /me/permissions | текущий пользователь и итоговые права | session |
| GET /dashboard, /projects, /projects/{id} | каталог, детализация, агрегаты | project.read |
| POST /projects/discover, /projects, /projects/{id}/adopt | обнаружение/подключение | project.manage |
| PATCH /projects/{id}/config | версия параметров | config.write |
| GET /projects/{id}/config/schema, /config | динамическая форма и значения | config.read (секреты masked) |
| PUT /projects/{id}/secrets/{key} | заменить/сгенерировать секрет, без возврата | secret.write + MFA |
| GET /projects/{id}/releases | версии, digest и совместимость | release.read |
| POST /projects/{id}/imports | multipart ZIP/tar.gz, version, notes | release.import |
| POST /imports/{id}/commit, /releases/{id}/build | импорт и сборка | release.import/build |
| POST /projects/{id}/deployments | release_id, config_revision, schedule | deployment.write + MFA |
| POST /projects/{id}/rollback | rollback_set_id, mode, expected_installation | deployment.rollback + MFA |
| POST /projects/{id}/actions/{action} | start/stop/restart, разрешённые операции | project.operate |
| GET /operations/{id}, /operations/{id}/steps | статус и журнал этапов | operation.read + project scope |
| POST /operations/{id}/cancel | до применения или safe boundary | operation.cancel |
| GET /projects/{id}/health, /metrics, /logs, /events | диапазоны, метрики, текст, фильтры | monitoring.read/log.read |
| GET/POST /projects/{id}/tasks/{key}/runs | история или запуск типовой задачи | task.read/task.run |
| GET/POST /projects/{id}/schedules; PATCH/DELETE /schedules/{id} | правила расписания | schedule.read/write |
| GET/POST /rules; PATCH/DELETE /rules/{id} | правила и получатели | notification.manage |
| GET /notifications, POST /notifications/{id}/read | входящие, прочитано | self |
| POST /notification-jobs/{id}/retry | повтор доставки | notification.manage |
| GET/POST /admin/users, /admin/roles, /admin/grants | управление, revocation | security.manage |
| GET /projects/{id}/databases; POST /admin/databases | создание/проверка БД | database.manage |
| GET/POST /admin/db-profiles; PATCH /admin/db-profiles/{id}; POST /admin/db-profiles/{id}/test | профиль, default, проверка подключения | database.manage |
| POST /projects/{id}/database-binding | выбрать профиль и подготовить config revision | database.manage + MFA |
| POST /databases/{id}/query, /dump, /restore | ограниченная консоль, задания | database.read/write/restore + MFA для записи |
| GET /projects/{id}/files?root_id=&path= | листинг, breadcrumbs | file.read |
| GET /projects/{id}/files/content | скачивание/просмотр разрешённого объекта | file.read |
| POST/PATCH/DELETE /projects/{id}/files | загрузка, mkdir, edit, rename/delete | file.write + scope |
| GET/POST /wiki; PATCH /wiki/{id}; GET /wiki/{id}/revisions | страницы, редактирование, история | wiki.read/write |
| GET /admin/audit, /admin/resources, /admin/settings | аудит и системные настройки | admin |
| PATCH /admin/settings | валидация диапазонов, применение агентом при необходимости | admin |
| GET /mobile/dashboard | те же права, компактная сводка | session |
| POST /mobile/actions/confirm | одноразовый токен действия и проекта (60 сек) | project.operate |
| GET /ready, /health | готовность/живость | probe, без чувствительных данных |

Отдельный receiver endpoint POST /ingest/v1/events с project/source token. Private watchdog GET /agent/status — boot_id, agent_version, key_state, waiting_projects, db_state, timestamp, без секретов/названий; доступ по утверждённому адресу/ACL. Токен источника не позволяет управлять проектами. Внешние команды от проектов в MVP только явно разрешённые business-task requests через отдельный тип и отдельные scopes, поступают как события и преобразуются в заявку после проверки allow-list/срока/идемпотентности. Управление контейнерами от таких источников запрещено.

Пример события (JSON):
```json
{"event_id":"c00b71dc-2a36-4e1e-87ee-b98cc2b86450","occurred_at":"2026-12-11T02:00:00Z","kind":"event","severity":"ERROR","code":"sync.failed","message":"Синхронизация не завершена","correlation_id":"run-123","details":{"processed":10}}
```
project_id и source_id выводятся из токена. 64 КиБ на событие, 100 событий в batch при отдельном bounded endpoint; валидация типов и размера. Повтор с тем же ID и другим хешем отклоняется 409. ACK 202 после durable commit, повтор 200 с тем же receipt. 429/503 без ACK при заполнении или недоступности. Отправитель хранит 32 МиБ на постоянном томе, повтор с jitter (1 с → 60 с), критические события сохраняются до подтверждения, переполнение — явный отказ/обратное давление.

## 7. Контракт агента и диспетчер

Unix domain socket HTTP JSON /v1/commands, /v1/commands/{id}, /v1/observations, /v1/schedules/sync. Запрос содержит command_id, actor_id, kind, project_id, target revision/digest, issued_at, expires_at, idempotency_key, payload hash. Сокет 0660, GID только у веб-процесса; проверка SO_PEERCRED. Агент принимает типизированные команды из allow-list, получает пути только из локального registry. Не принимает shell strings, произвольные аргументы Docker, binds, build context paths. Аргументы CLI массивом, shell=False, ограниченное окружение, время/размер вывода. Команды проекта идентифицируются точным Compose project name и подтверждёнными labels. Привязка нового проекта — отдельная административная операция. Перед принятием запись в SQLite, затем ACK. Повтор ID с одинаковым hash возвращает исходный результат, с другим — 409. После принятия истечение срока запрещает новый старт, не обрывает миграцию.

Глобальный диспетчер тяжёлых задач: recovery P0, deploy P1, build P2, GC P3. Для rebuild/GC допускается отмена до доказанной безопасной границы. Для миграции — ожидание безопасного завершения/восстановления. Отмена сборки включает Runner, BuildKit и проверку отсутствия дочерних процессов. Безопасный timeout ожидания по умолчанию 60 с для аварийного запроса (затем видимая блокировка с причиной, админ может отменить сборку); для обычных задач — deadline окна. Локальная блокировка на проект запрещает параллельные install/restart/task mutation. Время удержания global lock и ожидающие заявки видны в UI. Admission перед lock/start и повторно после ожидания: MemAvailable >= 2,6 ГиБ для сборки, CPU и I/O pressure, место и inode по пулам, активные задачи, отсутствие незавершённой опасной операции. Пороги настраиваются после замеров в пределах утверждённого хостового бюджета.

## 8. Манифест проекта и публикация

Стандарт chkpz-project.yaml описывает схему поставки, а не секреты. Минимальный пример:
```yaml
schema_version: 1
project: control-users
name: Блокировка пользователей 1С
build:
  mode: dockerfile
  context: .
  dockerfile: Dockerfile
services:
  api:
    image: build:api
    port: 5000
    required: true
    health:
      type: http
      path: /status
      timeout_seconds: 3
settings:
  - key: DB_HOST
    type: string
    required: true
    delivery: env
  - key: DB_PASSWORD
    type: secret
    required: true
    delivery: file
    path: /run/secrets/db_password
storage:
  - key: data
    container_path: /data
    lifetime: persistent
database:
  engine: mariadb
  migration: unknown
  mutable_storage: [data]
tasks: []
```
Типы string/int/bool/enum/url/path/secret, constraints, default, label, help, restart_required; секреты без defaults. mode template/custom Dockerfile; для шаблона python-flask/python-asgi/static задать зависимости, entrypoint, порт. Типы задач http (заданный внутренний endpoint), exec (фиксированный argv в конкретном сервисе), compose action. Для нового проекта без манифеста админ один раз заполняет форму профиля; сайт генерирует Compose/Dockerfile из allow-listed шаблона. Для существующего импортирует профиль и привязки томов. Отсутствие обязательного параметра блокирует установку, сохраняя релиз. Архив является полным снимком дерева; удалённые файлы действительно удаляются, workflow платформы хранится отдельно.

Pipeline: карантин и checksum → проверка формата/лимитов → фильтр секретов и исключённых путей → preview diff summary → commit под сервисной Git-учёткой в main с CAS ожидаемого HEAD → build request pinned commit → admission → build/test → push registry → resolve digest → сохранение immutable release → install по выбору админа. При падении Git/registry ретраи только идемпотентных фаз, проверять фактический commit/digest; повторная версия с другим содержимым запрещена, создать новую версию. Версия не становится активной до проверенного запуска. Для existing prebuilt archive допускается импорт исходного образа как baseline через административный режим без исполнения; тип архива подтверждается инвентаризацией, код/образ не смешивать. Архивы, содержащие vendor/cache или образы вместо исходников, показывают понятную причину несовместимости и инструкцию отделить исходники. Размер EPF архивов учитывается до выбора лимита. Registry token push — только runner/publisher, pull — агент; хранение 2–3 релизов по квоте с pinned активным и рабочим rollback.

## 9. Деплой, откат, восстановление

```mermaid
stateDiagram-v2
    [*] --> requested
    requested --> admitted
    requested --> expired
    requested --> aborted
    admitted --> expired
    admitted --> rehearsing
    admitted --> dumping
    rehearsing --> expired
    rehearsing --> dumping
    dumping --> rehearsing_fresh
    dumping --> expired
    dumping --> applying
    rehearsing_fresh --> expired
    rehearsing_fresh --> applying
    applying --> verifying
    verifying --> opening
    opening --> open
    admitted --> aborted
    rehearsing --> aborted
    dumping --> aborted
    rehearsing_fresh --> aborted
    applying --> failed
    verifying --> failed
    opening --> failed
    failed --> restoring
    restoring --> restored
    restoring --> manual_intervention
    manual_intervention --> restoring
    manual_intervention --> failed
```
Состояния requested/admitted могут ждать времени или ресурсов с причиной. Перед dumping закрыть всех писателей, сохранить состояние маршрута и задач. До applying создать проверенный комплект, включая snapshot effective config, image digest, volume map, file checksum, dump metadata, migration compatibility, секретные refs/version без plaintext. В rehearsing_fresh отдельно зафиксировать временную схему и ограничения. Applying фиксирует intent до команд; каждая команда проверяет observed state и результат. Для DDL при неопределённом результате не повторять автоматически, сохранить maintenance и перейти к безопасному восстановлению. Версия схемы и migration ID проверяются. Verifying: состояние Docker required services, health/HTTP и специфичный smoke-test. Opening: отдельная фиксация открытия записи; при сбое определить фактический трафик и возможные новые данные. После opening автоматическое восстановление данных без нового подтверждения запрещено. Restoring до открытия записи может вернуть прежний образ или переключить на восстановленную схему. Результат rollback отдельный terminal restored, release active сменить атомарно после проверки. Если pre-apply отмена — очистить rehearsal, вернуть предыдущие маршруты и jobs, не восстанавливать БД. Сохранять логи перед удалением, при нехватке места хвост и аварийное подтверждение. Locks, journal, outbox остаются до завершения сверки. Не удалять именованные тома автоматом.

Плановая установка привязана к release_id и config revision, окно и TZ. Перед стартом проверить изменения конфигурации/секретов, несовместимость — запросить повторное согласие. Если новая запись не нужна, всё равно сделать преддеплойный дамп. Портал показывает шаги, проценты только по завершённым этапам, сообщения о причине ожидания и кнопку безопасной отмены. Никаких автоматических рестартов по единичной неуспешной пробе.

## 10. Мониторинг и эксплуатация

Агент собирает каждые 30 с Docker container stats, events/inspect, host meminfo/CPU/disk, service probes. Сохраняет агрегаты и последние observations. CPU в ядрах и % хоста; RAM working set с определением и отдельно raw usage; host MemAvailable. Сумма по проектам в одном интервале. Сетевые/IO counters преобразовать в rates с обработкой reset при смене container ID. Диск измерять безопасным обходом выделенных корней с throttling и без следования symlink, общие image layers отдельно. Порог p95 оценивается из агрегируемой гистограммы, raw точность за 7 дней. Окна 1h/24h/7d/30d; coverage и timestamp обязательны. Основной статус running/partial/unavailable/stopped/updating/unknown; фактический статус отдельно от desired. Требуемые контейнеры и probes задаются в карточке. Графики отмечают build/deploy/task. Переполнение квот и OOM формируют системные события.

Уведомления: worker создаёт incident по fingerprint (проект+code+safe target); 3 отрицательных, 2 положительных проверки, сообщения о восстановлении. INFO/WARNING/ERROR/CRITICAL, CRITICAL обходит quiet hours. Delivery outbox транзакционен, retry 1/5/15/60 минут до лимита, DLQ с ручным повтором; внешний SMTP не гарантирует exactly-once, использовать стабильный Message-ID. Отдельный watchdog и прямой SMTP агента для отказа MariaDB, ключа, критического диска, приоритет аварийных алертов. Сайт принимает события при выключенном вебе через receiver. Удаление spool только после ACK commit; не удалять неподтверждённое при GC, 80% warning, квота и 503. Метрики, логи, аудит и очередь имеют собственные retention/квоты.

Scheduler: cron с UI календарём (дни недели/месяца, месяцы, квартал, время), IANA TZ, UTC occurrence ID, тест следующих пяти дат. Политика DST explicit skip/replay однократно, MVP default пропустить отсутствующее время и запустить один раз при повторном. Разовое окно на конкретный release. После обновления определения новое расписание передаётся агенту с revision и подтверждением. Пропущенный deploy не запускать вне окна, обычная задача по политике skip/coalesce_once. Запуск только разрешённого определения задачи закреплённого релиза. История exit code, длительность, attempts, link logs. Retry только для задач явно помеченных идемпотентными.

## 11. RBAC, интерфейс и навигация

Три базовые роли: Админ (глобально все действия), Оператор (назначенный проект: чтение статусов, логов, выполнение разрешённых задач и start/restart/stop по отдельному праву), Читатель (статус, ресурсы, сводка событий и вики). Создание пользовательской роли из гранулярных permission codes, выдача по одному проекту, группе или глобально; права складываются разрешениями, без wildcard по умолчанию. Защита последнего активного админа, отзыва сессий при блокировке/смене прав. UI показывает итоговые права и источник grant, групповые select all/deselect для раздела/колонки. MFA при администрировании секретов, деплоях, write SQL и восстановлении. Все checks server-side, CSRF, rate limit. Локальные пользователи; LDAP отдельный адаптер после доступности AD/MFA.

Стиль: корпоративный насыщенный синий, белый и графит, читаемые таблицы, компактные статусы и кнопки. Навигация:
- Главная — все проекты, инциденты, ресурсы ВМ, очередь, ближайшие задачи, фильтры, работающие и остановленные; быстрые действия по правам.
- Проекты — каталог → карточка: Обзор, Версии, Настройки, Ресурсы, События, Логи, Операции, Расписание, Файлы, База, Вики. Локальные бизнес-адаптеры добавляют вкладки.
- Версии: active, ready, building, failed, rollback-ready. Drag & drop archive, preview ошибок, установка/расписание, откат с указанием изменения данных.
- Календарь — разовые и периодические операции, окна обслуживания, конфликты.
- Уведомления — правила, подписки, активные инциденты, журнал доставки.
- MariaDB — схемы, размеры, доступность, создать схему/учётку, тест, ограниченная консоль; секреты masked, смена отдельным действием. Read-only по умолчанию, write explicit MFA, один statement, серверный и клиентский abort, lock waits, предупреждение/дамп перед изменением. Аудит с удалением конфиденциальных значений.
- Файлы — project root allow-list, список, breadcrumbs, редактирование JSON, пары EPF/JSON, загрузка, mkdir, rename, удаление с подтверждением. Проверять пути через fd-relative nofollow, symlink/hardlink forbidden, размер и quota, atomic replace revision.
- Вики — страницы проекта, глобальные руководства, поиск, версии, attachments, санитизация.
- Администрирование — пользователи, роли, аудит, системные настройки (ограниченные диапазоны квот), интеграции, обновление портала, состояние агента и ключа.
- Мобильные /mobile и /mobile/monitor — избранное, крупные кнопки start/restart, простой confirmation, статус операции, фильтры ошибок. Та же авторизация. Полноценный мобильный браузер без обязательного приложения.

UX: состояние отсутствующих данных явно показывать, сохранять фильтры, ошибки рядом с полем; при потере веба polling статуса после восстановления, не повторять операцию с новым ID. Настройка проекта хранится независимо от релиза и применяется без повторного ввода, секреты не показываются. Apply config создаёт отдельное задание, текущая installed config меняется только после подтверждения агентом. PDF актов сверки — временные task-scoped файлы и удаление после завершения.

## 12. Пилоты и адаптеры

Найдены три подходящие поставки в разделе проекта:
| Поставка | Размер архива | Приоритет обследования |
|---|---:|---|
| control-user-1c-v1.2.tar.gz | 49 606 байт | Flask API с MariaDB и существующим /portal-admin, подходит для первой проверки |
| kombain1s-v1.0.tar.gz | 121 650 640 байт | проверить состав, API, внешние адреса, конфигурацию и долговременные данные |
| epf-v1.0.tar.gz | 262 058 097 байт | проверить состав, формат поставки, наличие крупных бинарников/образов, доступ к обработкам и томам |

Названия взяты из фактического каталога файлов. Дополнительно доступен старый 1c-epf-master (1).tar.gz; нужно сопоставить его с текущим EPF на ВМ. Размер архива не является размером образа или БД. Анализ содержимого бинарных архивов и фактической конфигурации ВМ ещё не проведён. До разработки project-specific adapters требуется прочитать точные архивы, подтвердить версию рабочего контейнера, healthcheck и зависимости; общие контракты выше от этого не зависят. Для EPF входной лимит по умолчанию 300 МиБ покрывает размер файла, а распакованный лимит и состав проверяются отдельно.

По документации CONTROL-USERS-v1.2.md: Flask/Waitress, MariaDB, API POST /api/employee-data, GET /api/get-task, POST /api/ack-task, POST /api/publish-task, GET /status. /portal-admin/settings, /monitor, /task/{uuid}, /subscribers с Bearer. Настройки /data/portal-settings.json приоритетнее .env; перед подключением нужно устранить двойной источник истины: импорт эффективных значений, перенос секретов из файла с ротацией, портал владеет управляемыми полями, приложение читает сформированный конфиг и его административный API отображает их read-only; drift фиксируется событием. Порт 5000 и внешние API 1С сохранить; старые неавторизованные API ограничить доверенной сетью и согласовать токены с обработками до изменений. В UI отдельная вкладка «Блокировка пользователей 1С» (статус задач/доставок, базы-подписчики, правила, API). Не считать доставку равной блокировке; сохранить подтверждения, таймаут и idempotency. Проектные события без персональных данных в общем журнале, расширенные детали только по scope. Бизнес-процессы проекта не переписывать в оркестратор.

Для Комбайна и EPF: сохранить внешние URL, зависимости от 1С, конфиги и каталоги. EPF-папки разрешать только в конкретном зарегистрированном подкаталоге /opt, без пересечения с платформой, пары epf/json обновлять с валидацией JSON и атомарной публикацией. Точное подключение определить по архивам и результату inventory. Раздел «Акты сверки» — существующая бизнес-функция портала в отдельном модуле или отдельном проекте после анализа API; контракт контрагентов/договоров и временных PDF необходимо сохранить. Не предполагать, что все три приложения уже работают по новому манифесту.

## 13. План реализации и критерии

| Этап | Результат и зависимости | Приёмка |
|---|---|---|
| 0. Обследование | host inventory, три исходных архива, карту ports/volumes/schema/UID/API, реальные размеры и внешние backup/watchdog | подтверждён список проектов, согласованы окна и первый пилот |
| 0A. Контракт интеграции | API v1, манифест и тестовые сценарии, первичная интеграция MariaDB | контракт фиксируется до изменений пилотов |
| 1. Основание | репозиторий, bootstrap, Compose, модели/миграции, auth/RBAC, UI framework | запуск на чистой конфигурации, health, auth/MFA, повторный bootstrap, сохранение настроек |
| 2. Агент и состояние | Unix-socket, durable journal, command registry, project discovery, locks/admission | повтор команды не даёт дублей, прерванная операция восстанавливается, отказ веба |
| 3. Каталог и наблюдение | read-only adoption, метрики, статусы, логи | сверка с Docker, графики, unknown, сохранение логов, реальный inventory |
| 4. Хранилища и конфиг | settings schema, секреты, MariaDB, файловый менеджер, команды backup | нет plaintext в Docker metadata; schema isolation; safe paths; дамп и проверочный импорт |
| 5. Поставка и релизы | Forgejo+Runner, карантин, commit, digest, история, сборка по шаблону | полный ZIP, TAR, safe archive tests, failed build не меняет active, cgroup measured |
| 6. Деплой и rollback | state machine, rehearsals, restore, logs, безопасная отмена | первый пилот: install, rollback образа и данных, crash-injection на каждом критическом шаге |
| 7. События и автоматизация | receiver, spool, worker, rules, calendar, notifications | сайт/БД отключены, сообщения сохранены; replay, дедуп, алерты, missed schedule |
| 8. Эксплуатационный UI | мобильный, вики, матрица, админ-панель, адаптеры пилотов | e2e права, доступность на mobile, сценарии пользователя без CLI |
| 9. Восстановление и остальные пилоты | внешняя копия, watchdog, self-update, runbooks, протокол нагрузки | холодный старт, DR или проверенный экспорт комплектов, реальные RPO/RTO, подключение остальных двух после допуска |

Этапы 1–8 могут частично пересекаться по модулям, зависимости критического пути 0→0A→1→2→3→4→5→6→9; 7 и 8 интегрируются до итоговой приёмки. Не запускать одновременно тяжёлые испытания на рабочей ВМ. Реализация нового портала не означает удаление действующего; переход выполняется через окно обслуживания и сохранённую исходную точку возврата.

## 14. Протокол измерений и входные данные

Измерять не только покой: 24 часа минимум, предпочтительно 7 дней; отдельно обычная работа, одна реальная CI-сборка, тяжёлая задача каждого проекта, репетиция миграции/дамп (без совпадения запрещённых операций). Метрики каждые 30 секунд и дополнительно kernel peak/oom, iostat/pressure, disk delta. Сборка отменяется по порогам и не выполняется при отсутствии резерва. В протокол записать timestamp, версия, interval, current/avg/p95/max, coverage, CPU cores, RSS/cgroup memory, host available/swap, IO, free/used per pool, DB/schema size, image unique bytes, log growth, runtime statuses, job elapsed, checksum комплектов.

| Показатель | Пилот 1 | Пилот 2 | Пилот 3 |
|---|---|---|---|
| Точные контейнеры и digest | ожидает inventory | ожидает inventory | ожидает inventory |
| RAM средняя/p95/пик, CPU | нет замера | нет замера | нет замера |
| RAM и CPU при CI | нет замера | нет замера | нет замера |
| БД, тома, writable layer | нет замера | нет замера | нет замера |
| Образы/кеш и рост SSD | нет замера | нет замера | нет замера |
| Дамп / восстановление / окно | нет замера | нет замера | нет замера |
| Health/API, порты, доступ | подтвердить | подтвердить | подтвердить |

Перед стартом обследования собрать docker compose ls/ps, docker inspect с исключением секретных полей, docker diff с повтором после остановки записей при adoption, docker system df -v, df -hT/df -i, free -h, swapon, параметры БД и размеры схем, сведения о бэкапе и сети. Выводы с паролями и токенами в отчёт не помещать. Назначить владельца DR, дату окна, внешний endpoint watchdog и канал. Результаты измерений могут менять стартовые лимиты, но сохранение активных данных, комплектов и защитных правил сохраняется.

## 15. Тестирование и эксплуатационные документы

Автоматизированные проверки: права и scope IDOR, session/MFA/CSRF, архивы traversal/symlink/bomb/setuid, schema migration, idempotent import/commit, stale revisions, secret rotation, message ACK crash после commit, spool full, scheduler DST/missed, resource admission, fail-injection agent at intent/effect, API timeouts, rollback схемы и файлов, сохранение Docker logs, аудит INSERT/SELECT, UI desktop/mobile. CI тестирует на искусственных данных и временных контейнерах. Боевой acceptance выполняется админом на ВМ по отдельному журналу. Проверка отсутствия plaintext в образе бэкапа — с контрольными секретами, не выводить реальные пароли.

Runbooks: первоначальная установка и проверка /ready, подключение проекта, обновление/откат и несовместимые миграции, аварийный SSH и cold boot/ключ, внешнее восстановление ВМ и гранулярный экспорт, очистка/переполнение, сбой SMTP/spool, ротация ключей, self-update портала, поддержка пользователей и восстановление MFA. Офлайн-копия рядом с эскроу. Внешний DR и доступ к серверу бэкапа зависят от подтверждения владельцем; пока это условия допуска, а не выполненные испытания.

## 16. Решения, требующие уточнения на обследовании

Точные три working Compose-конфигурации и содержимое архивов; ОС/версия Docker/Compose/cgroup, структура диска, размеры образов и схем; доступ к корпоративному DNS/TLS/SMTP, Git базовым образам и pip; тип и периодичность бэкапа, гранулярное извлечение, vTPM/systemd-creds, разрешённый внешний узел watchdog; выбор конкретного пилота и окна DR. Эти данные нужны для конкретных рабочих профилей и развёртывания, но не блокируют разработку общего каркаса.

Источники сведений о пилотах: CONTROL-USERS-v1.2.md, PORTAL-UPDATES.md (сохранённые документы предыдущего проекта), метаданные архивов в разделе «Создание сайта». Старый код портала используется как справочный материал о бизнес-функциях и совместимости; новый код создаётся отдельно.


## Уточнения v1.1 по ревью и автоматизации

- **Установка** через один bootstrap install/update: определить существующую MariaDB, подключить и зарегистрировать её как управляемый профиль по умолчанию либо поднять экземпляр в Compose при отсутствии. Первичный ввод только для неизбежных внешних параметров (существующий админ-доступ к БД, DNS/TLS, пароль/MFA, режим ключа); затем повторный запуск использует сохранённые значения. Не останавливать существующие контейнеры автоматически. Доступность компонентов и адреса выводятся после проверки. Для профиля БД изменения endpoint/схемы готовятся новой ревизией и применяются через агент после теста, исходные данные не перемещаются автоматически. По умолчанию отдельная схема и отдельный пользователь каждого проекта создаются автоматически; секреты выдаются файлами. Установка новой версии использует существующую привязку. Видны host, port, TLS, состояние, версия, схема, логин и статус заданного пароля. Поддержать внешний совместимый MariaDB/MySQL по профилю; другие СУБД через будущий адаптер, если проект требует.
- **Хранилище бинарников**: EPF — отдельные immutable SHA-256 blobs + manifest в Git, JSON текст остаётся в Git. Общий бюджет Git/вики 2 ГиБ; blobs учитываются в отдельном подквоте рабочих файлов (старт 2 ГиБ из 8, изменить по inventory). Ссылки релизов и rollback pin препятствуют GC. Проверяем состав архива до выбора профиля; крупный бинарный исходник не отбрасывается. Локальные Docker-образы сохранять только active/rollback и используемые, остальные в registry.
- **CI**: фильтр .forgejo/workflows, .github/workflows, .git/hooks, .git и иных CI путей при импорте; Actions в репозиториях пилотов выключены, main защищён от force push/delete. Runner только на платформенном workflow; job без Docker socket, host mounts, privileged. Сборка через агентом управляемый ограниченный buildkitd, предпочтительно rootless с проверкой возможностей; выделенный builder endpoint, доступ только фиксированной процедуре, egress к разрешённым mirrors. Runner MemoryMax=300 МиБ, BuildKit ≤1,7 ГиБ в суммарном 2 ГиБ бюджете с проверкой дочерних процессов; memory-swap=memory для сборщика. Запрет insecure entitlements. Доступ к зеркалам и lock с hashes — допуск к CI.
- **Диск и откат**: квоты по проектам после замеров, для крупных схем 2 комплекта вместо 3, pinned точки защищены; при недостатке места блокировать применение до исправной проверенной копии. Комплекты желательно выгружать на существующий сервер бэкапа независимо от уровня снапшотов, предпочтительно pull с внешнего сервера, либо write-only export без удаления. Шифрование отдельным ключом и проверка импорта; внешний доступ должен быть согласован. DDL fence через общий агентский lock и MariaDB GET_LOCK для управляемых операций/SSH, проверка processlist перед снятием; не считать GET_LOCK защитой от произвольного клиента. При долгом DDL показать блокирующую операцию, оценить время, отмену проводить с контролем окончания отката. Репетиция — отдельный бюджет RAM/диска/IO по проекту; возможен рост latency соседей.
- **Секреты**: immutable версии значений и мастер-ключей, config и rollback pin на конкретные version IDs. Откат пароля требует проверки действительности во внешней системе или повторной выдачи/согласования; отозванные значения не активировать автоматически. Cold boot: secret-dependent Compose services без автоматического restart до загрузки файлов; агент поднимает их после key_state=loaded с fail-closed entrypoint. systemd ordering после Docker/network и проверенный watchdog/Restart=on-failure. При self-update freeze новых тяжёлых задач, уже начатые довести до safe point. Автозапуск зависит от подтверждённого механизма ключа.
- **Файлы**: выделенный непривилегированный исполнитель chkpz-files, fd-relative allow-list. Корни проекта не могут пересекаться с каталогами портала, /etc/chkpz, agent/spool/rollback, Docker data-root и другими проектами. /opt целиком не разрешать. Проверка при bootstrap, регистрации и каждом доступе.
- **Очередь**: бюджет 1 ГиБ: metrics 300 МиБ, spool+receipt 400 МиБ, operations 200 МиБ, свободный запас 124 МиБ; WAL входит в лимиты. hash + deterministic receipt сохраняются в MariaDB и локальном ledger на ограниченный горизонт replay 30 дней, при недоступной БД старые неизвестные повторы могут быть приняты pending и проверяются после доставки. Конфликт не выдавать за успешную обработку, фиксировать rejected receipt. Payload allow-list, без ПД в общих событиях, received_at для порядка, допускаемый skew 24 ч, старые буферизованные события разрешены с флагом stale. Метрики через кумулятивные counters, disk обход 30 мин или quota stats; число рядов пересчитать после inventory.
- **DB и загрузки**: 100 max_connections стартово, служебные лимиты web 8, worker 4, agent 4, Forgejo 8, каждый проект 10, console/dump/admin резерв 12; свободные соединения для аварийного доступа. Пулы и recycle под wait_timeout; проверить потребности. SQL local_infile выключить на клиенте и сервере после проверки зависимостей, отсутствие FILE, read-only transaction, deny опасных функций/глобальных команд, write режим ограничен SQL parser/permissions; KILL QUERY и ожидание завершения. Архив писать потоково на диск, nginx temp в карантинной квоте, один импорт/распаковка; ограничение на фактические bytes.
- **Состояния**: expired до applying, aborted при отмене до применения, cleanup обязан вернуть исходную доступность. Операционный журнал SQLite FULL + WAL и durable intent до side effect.
- **MVP**: сохраняем согласованную функциональность (гибкие роли, вики, файловый менеджер, write-консоль, календарь, уведомления), внедряем ступенчато. В первом вертикальном срезе три базовые роли и read-only DB; расширения до итоговой приёмки. Никаких дополнительных платформенных подсистем.

 
## Контрактные и эксплуатационные решения по последнему ревью

- Канонические API раздельны: ingest (три маршрута, source token) и project tasks/health (четыре маршрута, task token). Объединённый YAML только справочный. CI этапа 0A проверяет строгий OpenAPI lint, разрешение refs, JSON Schema, фикстуры и генерацию клиентов отдельно по каждому направлению. Фикстура chkpz-contract-fixtures.json проверяет кириллицу, escaping, перестановку ключей, SHA-256 и UUIDv5. Реальная совместимость с 1С подтверждается контрактным тестом пилота.
- Событие heartbeat содержит version/config_revision; task_result содержит operation_id/result_status, опциональные counters/duration_ms/result_code; details — ограниченные scalar значения string ≤256, int в safe range, bool/null. Проверка allow-list по event_code_schemas, копия схем на receiver при недоступности БД. Заявка task_request имеет idempotency key = source_id + event_id. Состояния задач: queued→requested/admitted, running→executing, succeeded/failed/cancelled→соответствующие terminal task states; состояние задачи не смешивается с деплоем.
- Spool 400 МиБ включая WAL/ledger: три источника по максимум 100 МиБ, оставшиеся 100 МиБ на overhead/ledger и системные события; физический размер и логические квоты проверять независимо. Rate limit старт 5 событий/с на источник с burst 20; batch списывает число элементов; 100 МиБ — около 102 тыс. событий по 1 КиБ или 1600 по 64 КиБ до overhead. Фактический горизонт зависит от нагрузки. При исчерпании квоты A независимый B продолжает принимать в своём бюджете. Двойной токен источника и task token с ограниченным окном ротации, отзыв старого после подтверждения новой версии, секретные значения не журналировать.
- Provisioning: bootstrap сначала генерирует мастер-ключ и подтверждает эскроу, внешние админ-креды используются однократно в памяти. Root пароль MariaDB не сохраняется. Для новых управляемых схем использовать отдельный префикс chkpz_prj_ с корректным экранированием wildcard в DB grants, не включающий chkpz_portal/Forgejo. Provisioning служба проверяет зарегистрированную схему и точные имена, выдаёт отдельные явные гранты project runtime/readonly; существующие схемы подключаются с явными грантами владельца. CREATE USER является привилегированной операцией, доступ только агента, без FILE/SUPER/SHUTDOWN. Не давать проекту provisioning credential; тест DROP чужой базы и портала обязан завершиться отказом. Ротация пароля — второй пользователь с проверкой и переключением или окно с перезапуском, старый отзывается после проверки. Bootstrap-админ не хранится, provisioning secret хранится только как версия с ограниченными правами.
- MariaDB 1 ГиБ: buffer_pool 512 МиБ, старт max_connections 100 с per-user лимитами по утверждённому бюджету; per-connection буферы sort/join/read_rnd старт 256 КиБ, tmp_table_size/max_heap_table_size старт 4 МиБ, проверить конфиги на реальной версии и под нагрузкой. Схемы портала и Forgejo входят в общие 10 ГиБ. Forgejo DDL проходит тот же замок. SQL console использует AST parser (sqlglot с проверкой поддерживаемого диалекта, неизвестный синтаксис отклонить), запрет GET_LOCK/RELEASE_LOCK/IS_FREE_LOCK, LOAD_FILE, LOCAL INFILE, INTO OUTFILE/DUMPFILE, KILL, SET GLOBAL и опасных функций; отсутствие PROCESS/FILE/SUPER у консольного пользователя.
- Pre-flight по каждому пулу: free_usable >= ceil(1.2 × incremental_peak_bytes) + emergency_reserve, incremental_peak = новые temporary/rehearsal/restore schema + largest DDL scratch + tmpdir/online-alter log + ожидаемый binlog, с исключением двойного подсчёта и учётом уже занятых рабочих схем, портала, Forgejo. Для комплектов отдельно reserve >= сжатый дамп + изменяемые файлы + логи. Не считать прогноз сжатия гарантией, использовать замеры и запас. При невозможности держать повреждённую схему — только после проверенного сжатого дампа, отдельного подтверждения и возможности восстановления удалить её; если места всё равно нет, блокировать деплой до переноса комплекта/освобождения места. Recovery не требует наличия одновременно трёх схем. Обязательны проверяемая точка отката и внешний DR; экспорт pull с отдельным ключом при согласованном доступе. RPO/RTO и ёмкость остаются предметом проверки.
- EPF blobs immutable по SHA-256, pinned digest включён в rollback manifest; backup покрывает Git, registry (или проверенный экспорт образов), blobs, wiki attachments, portal DB, configs, rollback sets, project data, agent/operations и spool с согласованным WAL. Build cache можно пересобрать. Контекст сборки определяется commit + blobs manifest + build profile revision + base image digest; фиксировать context_digest. Тесты внутри BuildKit build target в том же 2 ГиБ бюджете. Runner ≤300 МиБ, builder ≤1,7 ГиБ, swap limit = memory, проверка фактических дочерних процессов; отдельный runtime-rehearsal budget по замеру, не одновременно с CI.
- Files workers используют UID проекта (или агент передаёт безопасные fd), права на mutable-data; release-owned и config-rendered только через версии/настройки. Receiver контейнер на сетях приёмника, без IP forwarding/маршрутизации между сегментами и без доступа к watchdog endpoint. Отмена и истечение срока любого шага до applying проходит cleanup, при активном DDL только safe point; manual_intervention разрешается админом после сверки с переходом restoring или terminal failed, без слепого retry. AAD версий секретов включает secret_version_id, циклические FK добавляются после создания таблиц.
- Первый вертикальный срез начинается с фиксированных ролей и read-only SQL, конструктор ролей и write-консоль после доказанного отката первого пилота. Приёмка 0A: lint/codegen, проверка fixture Python и 1С, отдельные квоты источников, replay с конфликтом, ограничение грантов, защита DDL fence, EPF rollback с blobs, формула места на самой большой схеме. Эти испытания на ВМ/1С ещё не проведены.
