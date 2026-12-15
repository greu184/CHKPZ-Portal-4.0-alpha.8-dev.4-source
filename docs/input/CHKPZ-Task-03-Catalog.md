# Задание Agent-03 — этап 3: каталог проектов, наблюдение и мониторинг
Ветка feature/stage-03-catalog. База Alpha 2. Ты реализуешь backend и UI каталога CHKPZ 4.0. Получи Alpha 2, общий CHKPZ-23-Integration-Contract.md, документацию. Изучи TD §§5,6,7,10,11,13, дельту v1.4, app/main.py, app/db/schema.py, app/auth/security.py, app/static/core.js, docs/design. Не жди Agent-02: делай fake UDS server по контракту, затем интеграция с реальным агентом.

## Цель
Настоящий каталог зарегистрированных и обнаруженных приложений, read-only привязка Compose группы, карточка проекта с сервисами, статусами, ресурсами, логами и историей операций. Сохрани утверждённый дизайн. Не реализовывай управление контейнерами, деплой, обновление, provisioning, файловый/SQL менеджер и расписания.

## Пул задач
| ID | Требование |
|---|---|
| C03-01 | app/agent_client/ типизированный клиент UDS: timeout, bounded response, schema validation, backoff, safe errors; fake server (offline/stale/malformed/duplicates). Никакого docker.sock/CLI |
| C03-02 | app/projects/, app/monitoring/, app/api/v1/ APIRouter; текущие auth, CSRF, аудит, SQLAlchemy Core; общий код меняется координатором |
| C03-03 | Alembic 0002_catalog, поля/таблицы: binding, services, agent cursor, latest projection, заявки/idempotency. Миграция SQLite dev/MariaDB; 0001 immutable, сохранить карточки/UUID/users |
| C03-04 | API discovery + read-only adopt + reconcile; persisted command_id до IPC; Idempotency-Key; 202 status URL; завершение только после succeeded, конфликт 409; повтор тем же ID |
| C03-05 | Каталог и детализация/filters/stable pagination ≤200; сохранить прежние routes/response fields; separate observed/desired, timestamps |
| C03-06 | health/metrics/logs/operations/steps/host resources; корректный unknown при отсутствии агента, coverage и gaps; cursor transaction, resync при gap/agent_id change |
| C03-07 | UI «Проекты»: каталог, поиск/фильтр, названия, Compose name, observed status, required services, last seen, действия по правам |
| C03-08 | Discovery dialog: реальные candidates, conflicts, already bound, выбор карточки и явное подтверждение read-only; подтверждение результата, no fake success |
| C03-09 | Карточка: обзор, сервисы, ресурсы, логи, операции; графики 1h/24h/7d/30d с пропусками; CPU cores/% host, raw/working set, сеть/IO; host admin view |
| C03-10 | Защита и тесты: RBAC, CSRF, audit, XSS escaping, offline asset check, mobile/light/dark, миграция, интеграция mock→real agent |

## API
- GET /api/v1/projects и /projects/{id}: прежний список и поля совместимы, расширение optional или отдельные routes; slug/compose_name раздельно.
- POST /api/v1/projects/discover и /projects/{id}/adopt: admin/project.manage + CSRF, согласованный payload candidate_id/expected_compose_name/inventory_revision, Idempotency-Key.
- GET /api/v1/projects/{id}/health, /metrics?window=..., /logs?service_key=...&cursor=...; /api/v1/operations/{id} и /steps; /api/v1/admin/resources; /api/v1/dashboard (сохранить старые поля).
- Portal хранит заявки, binding и проекции, агент — физическое состояние и durable execution journal/raw metrics. Привязка observed только после confirmed success, timeout -> pending/reconcile/dependency unavailable. Не помечать зарегистрированный проект running без фактов.
- Alpha 2 compose_name по умолчанию = slug; обновить точное реальное имя только при подтверждении агента, уникальность обоих. Отдельное binding status: unbound/pending/observed/failed/conflict; не смешивать operation и Docker status.
- Cursor agent_id/stream/seq, commit projection+cursor транзакционно; older observation не перетирает новую. UI polling с backoff/hidden pause, не инициирует Docker polling.
- RBAC на сервере для каждого ID: admin discovery/adopt/host/logs; operator/reader чтение зарегистрированных карточек/метрик по существующему global project.read. Проектные scope пока отсутствуют и блокируют production. Не выдавать системные логи reader. Audit discovery, binding, outcome, logs access; safe detail, no secrets.

## UI
Использовать CSS variables и геометрию approved design, отдельный catalog.js/css и минимальный hook в core.js через shared.patch. Локальные SVG/Canvas или vendored библиотека с лицензией. Не CDN. Достоверные счётчики/статусы; loading/empty/error, stale/unknown с last known timestamp, никаких фиктивных показателей, no zero for missing. Responsive, keyboard/focus, safe text, escaped logs. Не изменять login, users, audit без согласования. Будущие вкладки версии/настройки/файлы/БД/вики/расписание честно недоступны либо скрыты. Нет start/stop/restart.

## Приёмка
1. Core tests Alpha 2, upgrade 0001→0002 и повтор, данные сохранены. MariaDB на отдельной VM, SQLite локально.
2. Mock UDS discover/bind/duplicate/409/stale/timeout before+after ACK, restart/reconcile, malformed result/pagination, unknown, missing metrics/gaps. Real integration с Agent-02 отдельно.
3. Аноним 401, admin actions, reader/operator denial discovery/adopt/log/host, CSRF 403; IDOR проверки в пределах текущего global scope; scoped grants NOT_RUN/blocker.
4. Browser: login, catalogue, search, discovery, card, graphs/gaps, logs XSS, light/dark, mobile, offline banner; no external network and no console errors. Screenshots с синтетическими данными.
5. Portal доступен при отсутствующем agent, не выдаёт фиктивный success. Existing routes не сломаны. Нет Docker socket/CLI в web.
6. Offline bundle, dependency lock diff, missing dependency fail; реальная VM not run если недоступна. Не трогать действующие проекты.

## Поставка
Рабочие модули, 0002 migration, specs/fixtures mock, tests/catalog/, docs/catalog/, screenshots и CHKPZ-03-REPORT.md: SHA базы, список файлов, API, команды/exit code/хеши PASS/FAIL/NOT_RUN, риски, migration notes, shared.patch, действия координатора. Не перезаписывать app/main.py/db/schema.py/auth/security.py/static/core.js и общие installer/requirements напрямую. Вернуть вклад ZIP или diff к Alpha 2, без секретов и БД. Координатор объединит ветки и выпустит общий релиз.
