# Задание Agent-02 — этап 2: системный агент и устойчивое состояние
Ветка feature/stage-02-agent. База Alpha 2. Ты разработчик системной службы CHKPZ Portal 4.0; не меняй весь портал. Обязательно реализуй рабочий код и тесты, а не только план. Получи вместе с заданием архив Alpha 2 и CHKPZ-23-Integration-Contract.md. Изучи архитектуру §§3,4,7,10,13, дельту v1.4, app/domain/states.py, README и Compose.

## Цель
Отдельный Linux host-agent, независимый от web и MariaDB, с durable SQLite, безопасным IPC и read-only Docker discovery. Agent-03 строит каталог на этом контракте.

## Пул задач
| ID | Требование |
|---|---|
| A02-01 | agent/ Python 3.12 entrypoint, настройки, health/readiness, fake adapter |
| A02-02 | UDS HTTP/JSON, mode 0660, GID и проверка SO_PEERCRED всех клиентов; строгие схемы, JSON limits, errors, no TCP |
| A02-03 | operations.sqlite (WAL+FULL), commit до 202, unique command_id и scoped idempotency, hash, intent/completion, monotonic seq, steps, expiry, restart/recovery |
| A02-04 | Реестр типизированных команд inventory.refresh и registry.bind; отказы неизвестным командам; states.py единственный источник переходов |
| A02-05 | Диспетчер: глобальные приоритеты recovery P0/deploy P1/build P2/GC P3, локальный project lock, deadlines/lease, admission до и после ожидания, таймаут/причина. Синтетический executor для тяжёлых команд только в тестах |
| A02-06 | Docker adapter: только фиксированные read-only CLI (shell=False, массив аргументов, bounded timeout/output, limited env), labels discovery, exclude platform, conflict, registry UUID↔Compose name |
| A02-07 | Сбор каждые 30с: inspect/events/stats/probes/host resources, latest+observations; stale unknown; required services, отдельный observed status |
| A02-08 | metrics.sqlite: raw 7d, aggregates 30d, 1h/24h/7d/30d, coverage/gaps/count/sum/max/histogram, counters reset, nullable. Контроль квоты, bounded logs, safe host status |
| A02-09 | contracts/chkpz-agent-ipc-v1.yaml + fixtures, docs/agent/, тесты для Agent-03; все endpoint/форматы по общему контракту |
| A02-10 | systemd unit, runtime paths, ACL, logrotate, restart, offline host-agent wheelhouse/installer, предложение shared.patch для Compose и offline bundle |

## Особые требования
Агент — единственный доступ к Docker; web не монтирует docker.sock. Не отдавать env/raw inspect/secret paths. Все команды/пути из registry, не из пользовательского ввода. Registry binding только read-only сопоставление карточки и группы, без relabel/rename/recreate. Никаких Docker start/stop/restart, prune, SQL, произвольного shell, file.write, provisioning, deploy/build на данном этапе; даже admin не может их вызвать. Не обходить /opt и чужие данные. Не устанавливать WatchdogSec без sd_notify. При падении Docker status unknown; durable журнал переживает web/DB outage. Не повторять слепо внешний эффект. В тестах опасных команд fake executor, не скрытый endpoint.
Права и ресурсные ограничения по общему контракту. Реальные пилоты не трогать.

## Приёмочные испытания
- Дубликат ID/hash возвращает исходный ACK, конфликт 409; отсутствующий durable commit не получает 202; expired до эффекта.
- Unauthorized UID, malformed/oversized body, hash mismatch, shell/path traversal, arbitrary args/compose name, unknown command отвергаются.
- Crash/restart посреди обработки, повторное чтение журнала, no duplicates, независимость от MariaDB/web.
- Конкурентные заявки, lock/deadline/admission/recovery; одна тяжёлая synthetic задача; безопасный timeout.
- Valid/invalid/conflicting Compose labels, excluded groups, idempotent binding, stale revision, duplicate UUID/Compose name.
- partial/stopped/unavailable/unknown, stale, null metrics, counter reset, missing samples, aggregation coverage, bounded logs и redaction.
- Реальный UDS ACL/permission/restart lifecycle на isolated VM, не подменять fake тестом; если VM отсутствует NOT_RUN.
- Offline подготовка и запуск без внешней сети, missing bundle -> fail; Docker/MariaDB и лимиты отдельно на VM.

## Выходные материалы
agent/, infra/systemd/chkpz-agent.*, contracts/chkpz-agent-ipc-v1.yaml, tests/agent/, docs/agent/README.md, конфиг-пример, runbook, отчёт CHKPZ-02-REPORT.md. Shared edits только отдельным changes/shared.patch. Не менять app/main.py, UI, auth, общие DB migrations; не трогать внешний ingest/tasks v1.2.0/0A-1. Отчёт: SHA базы, список файлов, API, команды/exit code/хеши тестов, PASS/FAIL/NOT_RUN, риски, измеренный или расчётный бюджет (не смешивать), действия координатора. Верни ZIP своего вклада или diff, без реальных БД и секретов.
