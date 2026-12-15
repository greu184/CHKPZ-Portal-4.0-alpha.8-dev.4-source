# CHKPZ Portal 4.0 — Alpha 8-dev.2, этап 4

14.12.2026. База: Alpha 8-dev.1, один Git-репозиторий. Изменения ограничены этапом 4.
**Контрольная сборка, P1 не закрыт.** Реальные сервер и пилоты не изменялись.

| Требование | Реализация | Остаток |
|---|---|---|
| F01 MFA / scope | Существующие MFA/CSRF/project grants, свежая MFA для всех storage runtime маршрутов, audit, peer UID | service identities/group grants, реальный IPC и эксплуатационная проверка |
| F02 vault | Веб передаёт только зашифрованные версии; root storage agent открывает pin через отдельный vault UDS, отзыв проверяется до IPC; UI записи/отзыва/выбора refs | Полный key rotation/escrow lifecycle, pin enforcement при будущей установке, конкурентный revoke во время операции |
| F03 MariaDB | Запуск PyMySQL на хосте, TLS/approved endpoint, одноразовый root input, CREATE DATABASE/USER, точные grants, отдельный SELECT user, проверка соединений, adoption при root approval | Реальная MariaDB и exact SHOW GRANTS, bootstrap reusable provisioning account, reconcile после частичного DDL |
| F04 SQL | Реальный SELECT runtime, AST, только base table, проверка grants, timeout, rows/bytes bounds, отдельная учётка и UI | Реальный timeout/cancel, расширение AST (по требованиям), live DB test |
| F05 files | Root-owned allowlist, открытый fd, subprocess с отдельным UID/GID, list/read/write/mkdir/rename/delete, EPF/JSON, CAS, quota check, UI | 16 МиБ лимит, kernel quotas, external writer/TOCTOU, socket activation/idle 60s, real UID isolation |
| F06 backup | Согласованный InnoDB snapshot базовых таблиц, запрет unsupported schema, gzip/SHA256, отдельная схема/учётка rehearsal, row verification, cleanup | cross-schema FK/views/routines/events/triggers, file snapshot/rollback set, полноценный DDL fence и admission по всем пулам, crash recovery |
| F07 migration | Offline SQLite backup/integrity check, transfer всех portal tables в новую пустую schema, row counts/content hashes, сохранение source | Реальная MariaDB migration, проверенный cutover/rollback, согласованная копия separate ingest |
| F13 stage4 UI | Формы vault, привязки, provisioning, test, SELECT, file manager, backup/rehearsal, исходный стиль | Browser E2E, UX role/scope и длительные операции, status/retry полной интеграции |

F08–F12 (Forgejo, CI/registry) и этап 6 не изменены. Не считать их готовыми.

## Технические детали

Host service `chkpz-storage` не получает Docker socket и не исполняет shell команды.
Использует отдельный UDS и root-owned конфигурацию; browser не задаёт host path, UID,
DB endpoint или аккаунт непосредственно в runtime. Последние утверждаются root по ID
привязки. MFA и разрешения проверяются сервером портала, peer UID проверяет агент.
API не передаёт plaintext из vault пользователю. Одноразовый DB admin вводится
на хосте через скрытый ввод, в root-only tmpfs; не нужен постоянный root пароль в БД портала.
Поддержка migration отдельной offline командой: исходный SQLite остаётся нетронутым,
автоматического переключения рабочего портала нет. Миграции 0001–0007 не изменены.

## Локальные доказательства

См. build/dev2/report.json, logs и тесты. Реальные file operations в scratch,
синтетический API/IPC substitution, миграция SQLite→SQLite surrogate, AST/registry deny;
настоящий AF_UNIX, MariaDB, systemd, Docker, браузер и 1С NOT_RUN. Реальный host deploy
и backup restore не выполнялись. RPO/RTO не измерены. Лимиты строк проверены.

## Открытые ограничения выпуска

Сборка содержит работающий код новых runtime путей, но нельзя считать этап 4 полностью
принятым. Для сложных MariaDB схем backup явно отказывает; нет автоматического
полноценного rollback комплекта, persistent provisioning identity и физической квоты.
Нет проверки P1 на реальной VM. Подробные инструкции и чек-лист в docs/dev2.
