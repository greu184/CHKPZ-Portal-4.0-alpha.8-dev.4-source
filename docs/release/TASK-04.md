# Этап 4 — хранилища, конфигурация, секреты и MariaDB
Цель: сделать управляемую конфигурацию, изолированные хранилища и операции резервного копирования для зарегистрированного проекта, не меняя запущенные приложения до этапа 6.

## Пул задач
| ID | Требование |
|---|---|
| S04-01 | Версионируемый manifest/settings schema v1, типы string/int/bool/enum/url/path/secret, constraints/default/help/restart_required, серверная валидация, неизменяемые config revisions, If-Match, checksum |
| S04-02 | Карточка проекта «Настройки»: schema-driven форма, desired vs installed revision, просмотр истории и diff без секретов; apply не меняет работающий контейнер на этапе 4 |
| S04-03 | Secret vault AES-256-GCM, уникальные nonce, AAD project/secret/secret_version/key_version, ротация и отзыв, masked UI/write-only. Active installation pin; revoked version blocks rollback (409), не удалять pinned version |
| S04-04 | Bootstrap ключа, подтверждение эскроу, загрузка ключа из внешнего сейфа в root-only runtime tmpfs, key state cold start, timeout, отсутствие plaintext в резервных копиях; fail closed |
| S04-05 | Профили MariaDB: default, host, port, TLS/CA, provisioning policy, test connection, безопасная выдача/rotation credentials, список схем, размер, доступность, connections; не сохранять root |
| S04-06 | Создание новой проектной схемы с prefix chkpz_prj_, уникальными именами и runtime/readonly users; отдельный provisioning account только агенту; adoption существующей схемы требует повторного одноразового админ-ввода по варианту b |
| S04-07 | Read-only SQL console: AST parser + DB grants, один statement, SELECT/SHOW допустимого scope, bounded rows/time/output, read-only transaction, cancel/timeout; запрет опасных функций/команд; audit без конфиденциальных значений |
| S04-08 | Версионируемая привязка проекта к DB profile/schema и settings. SQLite dev / MariaDB production; показать текущий режим портала, тест целевого подключения, документировать/проверить явную миграцию данных при переходе. Не переключать работающую БД без backup, validation, confirmation и rollback |
| S04-09 | Проектные approved roots/paths, ownership: mutable-data / release-owned / config-rendered, quota, UID/GID, чтение/поддерживаемая запись только по разрешениям; безопасный explorer в карточке |
| S04-10 | File manager: breadcrumbs, list/search, mkdir, upload/download, rename, JSON редактор с валидацией и atomic replace/revision, EPF+JSON пары; delete только с подтверждением в разрешённом mutable-data. Хостовые пути задаёт admin через allow-list, не произвольный доступ к /opt |
| S04-11 | chkpz-files socket-activated per-project worker UID, idle 60s; fd-relative nofollow, hardlink/symlink запрещены, защита TOCTOU, root/device escape, limits, quota, журнал |
| S04-12 | Backup jobs через агент: отдельные дампы проектной схемы, checksums/manifest/size/duration/version; согласованные data files; проверочный импорт только в временную изолированную схему и cleanup. Отображение истории, скачивание по правам |
| S04-13 | Scope, migrations, typed API/IPC, tests, safe recovery и инструкции администратора |

## Обязательные ограничения
- Точные grants согласно v1.4: schema-level явные, без wildcard, исключить portal/Forgejo/чужие schemas. CREATE USER только у provisioning account агента, не FILE/SUPER/SHUTDOWN; не передавать его проекту. Одноразовые root creds только в памяти, ни env, ни CLI, ни temp files, ни history. Входящие секреты не выводить даже при ошибке.
- Scoped secret material API только internal, отдельный root-only agent token /run/chkpz/agent-token (0600), проверка ownership/версии/профиля, audit, rate limits, Cache-Control no-store. Не публиковать через Nginx, недоступен web-container. Секреты выдавать read-only runtime file из tmpfs; plaintext никогда не в Docker Config.Env или образе. Legacy read-file→exec допустим по архитектуре; реальный Docker apply этап 6.
- Привилегированный provisioning не должен изменять уже работающие схемы/права без явной регистрации и отдельного допуска. Тестировать на временных схемах. Не удалять существующие БД. DDL fencing + global lock/admission, проверка схемы до операций.
- SQL AST: неизвестный синтаксис отказ, запрет GET_LOCK/RELEASE_LOCK/IS_FREE_LOCK/LOAD_FILE/LOCAL INFILE/INTO OUTFILE/DUMPFILE/KILL/SET GLOBAL и опасных функций даже во вложенных SELECT; учётка без PROCESS/FILE/SUPER; client/server timeout, запрет multi-statement. Write console и restore рабочей схемы после доказанного отката пилота (этап 6), не сейчас.
- MariaDB стартовый бюджет 1 ГиБ, buffer_pool 512 МиБ, 100 max_connections, общий DB pool 10 ГиБ включая portal/Forgejo. Реальный замер, preflight space/inodes/reserve: free_usable ≥ ceil(1.2×incremental_peak_bytes)+emergency_reserve. Не менять разметку ВМ автоматически. При неизвестной оценке — не выполнять тяжёлую операцию.
- Запрещённые roots: /opt целиком, portal, /etc/chkpz, agent/spool/rollback, Docker data-root, соседний проект. Проверка на каждом запросе, только точный UUID registry. Release-owned/config-rendered не writable. Не использовать небезопасный path resolve как единственную защиту. Upload потоковый, bounded, временный файл на том же FS. EPF binary immutable для release-owned; mutable EPF пары по ACL как данные; архивы релизов отдельно (этап 5).
- Разделы MariaDB, Файлы, Настройки и Backup доступны из действующего UI, ошибки понятны, кнопки недоступных/опасных операций не скрывают причину. Нельзя применять новую конфигурацию без последующего этапа деплоя.

## Приёмка
INV-01–04,08–10,12,15; secret rotation/pin/revoke, дамп/проверочный импорт, scoped grants, отрицательные тесты и отсутствие plaintext, MFA/CSRF, path traversal/symlink/hardlink/race, quota, worker RSS/idle, migration и UI. Реальная MariaDB/VM отдельно; PASS локального mock не закрывает P1. Сохранить существующие проекты, пользователей, spool, агент и мониторинг.
