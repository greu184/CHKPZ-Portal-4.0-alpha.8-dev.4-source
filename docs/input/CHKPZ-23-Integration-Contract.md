# CHKPZ Portal 4.0 — координационный контракт этапов 2 и 3
Редакция 1.0, 11.12.2026. База: CHKPZ-Portal-4.0-core-alpha.2.zip. Координатор утверждает изменения протокола и общий релиз.
SHA-256 базы: c1a30de6671cb0a28282cefbcf45aebe3fb7f75e7cb0bdca34d1d6c85f59fe06.

## Исходные документы
CHKPZ-Architecture-MVP.md, CHKPZ-Technical-Design.md (§§3–7,10–13), CHKPZ-Project-Integration.md, нормативная дельта v1.4 и журнал допуска из Alpha 2. Канонические ingest/tasks v1.2.0, Gate 0A-1 (11/11) не изменять. Receiver/worker и 0A-2 позже. app/domain/states.py — единственный источник переходов.
Alpha 2: FastAPI, SQLAlchemy Core/Alembic, MariaDB (SQLite dev), глобальные роли, cookie+CSRF, аудит, локальный Swagger и утвержденный дизайн. MFA, scoped grants, production bootstrap ещё не готовы.

## Владение файлами и merge
| Зона | Владелец |
|---|---|
| agent/, infra/systemd/chkpz-agent.*, contracts/chkpz-agent-ipc-v1.yaml, tests/agent/, docs/agent/ | Agent-02 |
| app/projects/, app/monitoring/, app/agent_client/, app/api/v1/, app/static/catalog.*, migrations/versions/0002_catalog*, tests/catalog/, docs/catalog/ | Agent-03 |
| app/main.py, app/db/schema.py, app/auth/security.py, app/static/core.js, compose.yaml, общие requirements/installer | координатор |
Ветки feature/stage-02-agent и feature/stage-03-catalog. Общие файлы не перезаписывать: предложить отдельный shared.patch. Каждый возвращает ZIP только своих изменений или diff к Alpha 2, список файлов, baseline SHA-256, README, тестовый отчёт. Миграцию 0001 не редактировать. Демо-данные, секреты, .env, реальные БД, образы и кеши исключить.
Agent-03 сразу работает на fake UDS server; Agent-02 реализует реальный сервис. Контракт менять только через RFC с согласованием координатора.

## Общие ограничения
Не изменять портал 3.x и три действующих пилота. Read-only discovery и наблюдение, без stop/start/restart/remove/prune, изменений ports/volumes/labels, grants, SQL/provisioning, deployment/build, файловых операций и произвольного shell. Привязка — только запись соответствия локального registry и карточки проекта, НЕ управляемый adoption; этап 4–6 позже.
Host-agent — единственный компонент с доступом к Docker. Web не получает Docker socket. IPC HTTP/JSON через Unix socket /run/chkpz/agent.sock (0660, выделенный GID, SO_PEERCRED и allow-list UID), не через TCP. Mount только выделенного IPC каталога, согласовать mapping/restart lifecycle; не весь /run/chkpz. Отдельный watchdog endpoint закрыт от сетей проектов.
Все ID UUID, UTC ISO8601, seq монотонный в пределах agent_id/stream. POST ≤64 KiB, page ≤200, safe error: {"code":"...","message":"...","request_id":"uuid"}. 202 durable accepted, 200 read/replay, 403 denied, 404 unknown, 409 conflict, 413 too_large, 422 validation, 429/503 capacity/dependency. Не отдавать секреты, env, raw inspect, traceback.
Офлайн — обязательна: local assets, pinned deps, подготовка образов и host-agent wheelhouse на online хосте, на закрытом сервере no pip/apt/docker pull/build online. Не изменять общий installer без координатора.
VM: 8 ГБ RAM, 4 vCPU, 80 ГБ SSD; бюджет portal/agent/receiver/worker ~0,65 ГиБ штатно; один тяжёлый job, сборка MemAvailable ≥2,6 ГиБ. Реальные замеры только на отдельной ВМ. WatchdogSec=60 только с sd_notify.
RBAC временно: admin inventory/bind/host/logs, reader/operator чтение зарегистрированных карточек/метрик по существующему global project.read. Не утверждать наличие scoped grants. Производственный допуск блокирован до MFA/scoped RBAC и проверок. Даже admin не выполняет Docker-мутации.

## IPC v1 (новый внутренний контракт; не внешний ingest/tasks)
Agent-02 закрепляет OpenAPI и fixtures. Agent-03 реализует клиент и mock строго по полям ниже.

### Команды
POST /v1/commands:
    {"command_id":"uuid","actor_id":"uuid","kind":"task","command_type":"inventory.refresh","project_id":null,"issued_at":"UTC","expires_at":"UTC","idempotency_key":"opaque","target":{},"payload_hash":"sha256"}
payload_hash = SHA-256 canonical_bytes (app/domain/canonical.py) объекта без payload_hash. kind из states.py; command_type из allow-list. В этой версии только inventory.refresh и registry.bind. Не копировать Enum. Не принимать произвольные paths/CLI/shell/env. SQLite FULL+WAL commit до ACK, dedup command_id и actor/project scoped idempotency, конфликт payload 409. Истечение до внешнего эффекта, no blind retry. Ответ:
    {"command_id":"uuid","state":"requested","seq":123,"accepted_at":"UTC","duplicate":false}
GET /v1/commands/{id}: command_id,kind,command_type,project_id,state,seq,accepted_at,updated_at,result,error.
GET /v1/commands/{id}/steps?after_seq=0&limit=50: items[{seq,state,step,at,result_code}], next_after_seq.
При timeout клиент повторяет тот же ID/hash или GET. Источник физического состояния — agent SQLite; MariaDB хранит заявки/проекции.

### Inventory и binding
GET /v1/inventory?cursor=&limit=50:
    {"agent_id":"uuid","inventory_revision":"opaque","observed_at":"UTC","stale":false,"items":[{"candidate_id":"opaque","compose_name":"exact","services":[{"service_key":"web","container_id":"opaque","state":"running","image_ref":"safe"}],"observed_at":"UTC","binding_project_id":null}],"next_cursor":null}
Группировать по подтверждённым Compose labels; исключить платформу и запрещённые группы. Конфликт labels явно обозначить; не отдавать Config.Env. candidate_id стабилен, не путь.
registry.bind: kind=task, project_id=UUID карточки, target={candidate_id,expected_compose_name,inventory_revision}. Агент перепроверяет labels/revision, атомарно сохраняет уникальную связь UUID↔точное Compose name, без изменения контейнеров. Валидация stale/conflict до ACK → HTTP 409, если конфликт возник после durable ACK — terminal failed с безопасным error code conflict; portal отображает конфликт. Не переписывать ранее подтверждённый binding. Portal не подтверждает binding до succeeded; при потере ответа reconcile по тому же command_id. Slug и Compose name не одно и то же.

### Observations
GET /v1/observations?after_seq=0&limit=50:
    {"agent_id":"uuid","items":[{"seq":127,"project_id":"uuid","observed_at":"UTC","status":"running","services":[{"service_key":"web","container_id":"opaque","status":"running","required":true,"health":"healthy","observed_at":"UTC"}],"source":"docker","reason":null}],"next_after_seq":127,"has_more":false}
GET /v1/observations/latest?project_id=UUID — аналогичная запись. При отсутствии observed_at=null, status=unknown. При stale (старт 90с, сбор 30с) status=unknown + last_known_status и timestamp. Статусы running/partial/unavailable/stopped/updating/unknown; updating лишь при подтверждённой активной операции, не смешивать с states.py. health healthy/unhealthy/starting/unknown/not_configured. До настройки required services считать сервисы подтвержденной привязки required и пометить default. Desired/observed раздельно. Retention gap — resync snapshot, не выдумывать историю.

### Metrics, logs, host
GET /v1/metrics?project_id=UUID&window=1h|24h|7d|30d&limit=200:
    {"agent_id":"uuid","observed_at":"UTC","window":"1h","bucket_seconds":30,"coverage":0.9,"items":[{"from":"UTC","to":"UTC","samples":9,"expected_samples":10,"coverage":0.9,"cpu_cores_avg":0.2,"cpu_host_pct_avg":5,"memory_working_set_bytes_avg":123,"memory_raw_bytes_avg":456,"net_rx_bytes_per_sec_avg":null,"net_tx_bytes_per_sec_avg":null,"io_read_bytes_per_sec_avg":null,"io_write_bytes_per_sec_avg":null}],"next_cursor":null}
bucket_seconds выбирается сервером так, чтобы окно укладывалось в ≤200 корзин (для 1h допускается 30 с); cursor для больших страниц, стабильная граница окна и общий timestamp; nullable метрики, gaps; count/sum/max/histogram внутри БД, p95 estimated. raw 7d, aggregates 30d, квоты. CPU cores и % host, RAM raw/working set; delta/time; counter reset/container replacement -> null. Суммы по общему интервалу. GET /v1/host/status: safe host MemAvailable, CPU, disk pool available/used/inodes, observed_at/status; без секретов. Диск проекта по approved roots после этапа 4; теперь unknown.
GET /v1/logs?project_id=...&service_key=...&cursor=...&limit=100 → items[{at,stream,message}],next_cursor,truncated,source,observed_at. Только связанный service key, ≤200 строк, ≤256 KiB ответ, ≤4 KiB строка, bounded read, masking известных секретов, без произвольного пути. RBAC log.read/admin, UI escape. Документировать реальную retention, не обещать логи после удаления контейнера.
GET /v1/health и /v1/ready: status,agent_id,version, 200/503, без секретов. /v1/schedules/sync зарезервирован, расписания не реализовывать.

## Порядок обработки связки
Portal сначала сохраняет заявку и уникальную reservation на project_id/compose_name; agent проверяет и записывает связь; portal фиксирует подтверждение/точное имя после reconcile. Сбой между этими шагами не создаёт новую заявку. Конфликт локальной записи после подтверждения не исправлять автоматически — показать состояние reconciliation_required. При отсутствии подтверждения нельзя показывать наблюдение другого проекта. Физические журналы агентские, веб не имеет прямого доступа к SQLite.
Отдельные фиксированные capability codes (inventory.read, project.manage, monitoring.read, log.read, operation.read) предлагаются координатору для seed_roles. До их интеграции действуют ограничительные правила RBAC выше. Не расширять права автоматически. Нужные версии схем и новые packages огласить в отчёте.

## Приёмка и очередность
1. Stage 2: durable journal, UDS ACL, discovery, state recovery, locks/admission, безопасный adapter.
2. Stage 3: migration, catalogue, binding/reconcile, observations/metrics/logs, UI и RBAC.
3. Merge: реальные IPC fixtures, core tests, Gate 0A-1 неизменен, browser offline, offline bundle, isolated VM Docker/MariaDB. Не использовать рабочие пилоты.
Все тесты PASS/FAIL/NOT_RUN с командами, exit code, артефактами и причиной. FAIL блокирует gate; недоступность ВМ не считать PASS. Координатор выпускает единую новую сборку.
