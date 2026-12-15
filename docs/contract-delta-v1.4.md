# CHKPZ Portal 4.0 — нормативная дельта v1.4 (11.12.2026)
Вставляется в ТД как §17.1–17.6, в Integration как §6, в Architecture — как правки.
Заменяет ссылки на несуществующие разделы в журнале v1.3.

## ТД 17.1 Контракт ingest
Канонические спеки: contracts/chkpz-ingest-v1.yaml (3 маршрута) и
contracts/chkpz-project-tasks-v1.yaml (4 обязательных + опциональный cancel).
Объединённый chkpz-project-api-v1.yaml удаляется из репозитория; при необходимости
генерируется из двух канонических и помечается как справочный.

Профиль CHKPZ-JCS-1, эталон app/domain/canonical.py. Хеш — от канонической формы
разобранного объекта; пробелы и порядок ключей в транспорте не значимы. Запрещены
duplicate keys, lone surrogates, нецелые числа, не-ASCII ключи, int вне ±(2^53−1).
Нормализация Unicode не выполняется. -0 → 0. receipt_id = UUIDv5(namespace
a936fa14-3f39-4ffc-a326-3733e68bdcdc, lower(source)+":"+lower(event)). Replay 30 дней,
после горизонта GET receipt → 404.

Поля верхнего уровня: heartbeat.version (обязателен), heartbeat.config_revision;
task_result.operation_id/result_status (обязательны), result_code/duration_ms/counters.
details — только скаляры: string ≤256, int safe range, bool/null; ключи ASCII; ≤20.
Проверка allow-list по event_code_schemas.

Batch: конверт ≤100 элементов и ≤1 МиБ (эффективно ≤16 сообщений по 64 КиБ).
Невалидный конверт, включая повтор event_id внутри него, отклоняется целиком
(400 batch_duplicate_event_id / 400 / 413) до обработки. Валидный конверт → общий 200
и results[] в порядке входа с index. Частичный приём: 200/202 durable, 429/503
повторяются, 409/413/422 — нет. Пакет списывает N единиц rate limit.

Квоты: квота на источник (по умолчанию 100 МиБ), сумма квот ≤300 МиБ, ещё 100 МиБ на
overhead/ledger/системные. Регистрация источника при превышении суммы отклоняется.
Rate limit 5/с burst 20 на источник.
Формулы: горизонт_часы = квота_байт / (средний_размер × скорость × 3600);
drain_секунды = backlog / (rate_limit − arrival). Обязательное правило:
rate_limit ≥ 2 × измеренный пиковый приход, иначе backlog не рассасывается.
Опорные числа при 1 КиБ: приёмник 102 400 соб = 5,69 ч при 5/с, для 24 ч ≤1,19/с;
буфер отправителя 32 768 соб = 1,82 ч при 5/с, для 24 ч ≤0,379/с.

Кеш приёмника авторитетен и обновляется write-through: портал при ротации токена,
отзыве, выключении источника или изменении event_code_schemas сначала пишет в кеш
приёмника через локальный IPC и получает подтверждение, только затем рапортует успех;
при недоступности приёмника операция показывается как «не применено на приёмнике».
Состав кеша: token_hash, token_hash_next, next_valid_from, current_expires_at, enabled,
revoked_at, quota_bytes, event_code_schemas, revision, complete.
При недоступной MariaDB известный действующий токен принимается без ограничения по
давности. Fail-closed: неизвестный токен, выключенный источник, неполный/повреждённый
кеш (503 cache_incomplete). Lease применяется только к свежести кеша схем: при
устаревании известные коды принимаются, неизвестные отклоняются 422 unknown_event_code.
Принятый риск: отзыв, не доставленный до отказа БД, вступает в силу после восстановления.

## ТД 17.2 Provisioning и adoption
Bootstrap: генерация мастер-ключа → подтверждение эскроу → однократный ввод админ-кредов
в память (без shell history, env, временных файлов) → создание provisioning-аккаунта.
Root-пароль не сохраняется. Новые схемы: префикс chkpz_prj_, явные гранты на каждую
зарегистрированную схему, без wildcard, охватывающего chkpz_portal и схему Forgejo.
CREATE USER — только агент; без FILE/SUPER/SHUTDOWN.

Выбран вариант (b): при adoption каждой СУЩЕСТВУЮЩЕЙ схемы требуется повторный
однократный ввод админ-кредов, поскольку выдать гранты на чужую схему без них нечем.
Это явное исключение из правила Integration §2 «повторный запуск использует сохранённые
значения»: правило сохраняется для всех остальных шагов.

Доступ агента к provisioning-секрету: внутренний маршрут
GET /internal/v1/secret-versions/{id}/material, только внутренняя сеть/loopback,
не публикуется nginx; сервисный токен агента в root-only файле /run/chkpz/agent-token
(0600), недоступном веб-контейнеру; scope — только provisioning-версии профилей этого
агента; каждый доступ в аудит; Cache-Control: no-store; rate limit. Plaintext не
попадает в UI, журнал агента и логи.

## ТД 17.3 Состояния операций
Enum по видам и таблица переходов — app/domain/states.py (единственный источник).
deployment: requested, admitted, rehearsing, dumping, rehearsing_fresh, applying,
verifying, opening, open, aborted, expired, failed, restoring, restored,
manual_intervention. task/build/db_admin: requested, admitted, executing/building,
succeeded, failed, cancelled, expired.
Маппинг TaskRun: queued→requested|admitted, running→executing, terminal — по имени.
expired допустим только до внешнего эффекта; cleanup возвращает исходную доступность.
manual_intervention выходит в restoring или terminal failed решением админа.

## ТД 17.4 Исполнители, сборка, откат
chkpz-files: сокет /run/chkpz/files.sock, socket-activated worker на проект с UID
проекта, выход по idle 60 с; постоянные три воркера не держать. Бюджет — в строке
платформы 0,65 ГиБ, замер RSS при трёх активных и idle.
ownership_class: release-owned и config-rendered недоступны file.write; mutable-data —
по ACL. Проверка при bootstrap, регистрации и каждом доступе.

Тесты: unit/контрактные — в BuildKit build target (тот же бюджет 2 ГиБ). Интеграционные
с MariaDB — отдельным агентским шагом runtime-rehearsal на пробной схеме под тем же
замком, не одновременно с CI, со своим бюджетом RAM.

context_digest = sha256 над каноническим JSON: отсортированный список (path, sha256)
исходников + blobs manifest digest + build profile revision + base image digest.
Байты tar, mtime и порядок записей в расчёт не входят. Смена base digest даёт НОВУЮ
версию; переиздание той же версии запрещено.

Отмена/истечение до applying: проверенный сжатый дамп сохраняется как pinned точка
восстановления с TTL и регистрируется в rollback_sets, а не удаляется вместе с операцией.

## ТД 17.5 Секреты и MariaDB
Активная installation пинит secret_version_id до apply; ротация создаёт новую версию и
не меняет материализованные файлы до применения конфигурации. Rollback на ревизию с
отозванной версией → 409 secret_version_revoked с процедурой повторной выдачи/согласования.
AAD = project_id || secret_id || secret_version_id || key_version.
Ротация пароля БД: второй пользователь с переключением привязки либо окно с перезапуском;
одновременных двух паролей не предполагать (проверить на фактической версии).
Консоль: AST-парсер, запрет GET_LOCK/RELEASE_LOCK/IS_FREE_LOCK, LOAD_FILE, LOCAL INFILE,
INTO OUTFILE/DUMPFILE, KILL, SET GLOBAL, включая вложенные SELECT; local_infile=0 на
сервере и клиенте; отсутствие PROCESS/FILE/SUPER у консольной учётки.

## ТД 17.6 Эксплуатационные стартовые значения
free_usable — свободные байты конкретного пула за вычетом его emergency_reserve;
нераспределённые 12,5 ГиБ в free_usable НЕ входят, пока не заняты явно решением админа.
emergency_reserve старт: MariaDB 1 ГиБ, комплекты 200 МиБ (аварийный хвост логов),
образы 512 МиБ, реестр 512 МиБ, карантин 256 МиБ, логи 200 МиБ, прочие 100 МиБ.
Pre-flight: free_usable >= ceil(1.2 × incremental_peak_bytes) + emergency_reserve.
Rate limits старт: вход 5 попыток/мин на учётку и 20/мин на IP; ingest 5/с burst 20 на
источник; upload 2 параллельных на админа, распаковка 1. logrotate: daily, rotate 14,
compress, maxsize 100M. systemd: WatchdogSec=60 для агента/приёмника/воркера,
Restart=on-failure, RestartSec=5, StartLimitBurst=5.

## Integration 6 (новый раздел)
Контракт заморожен версией 1.2.0. Обязательные маршруты: ingest — 3, tasks/health — 4;
cancel опционален и объявляется манифестом tasks[].supports_cancel. Реестр error_code
зафиксирован в обеих спеках и не расширяется без новой минорной версии.
operation_id уникален в пределах проекта между всеми task_key. expires_at в прошлом —
422 expired_request. Тело задачи ≤64 КиБ, глубина parameters ≤4.
Исключение по повторному вводу админ-кредов при adoption существующей схемы — см. ТД 17.2.
Объединённый YAML удалён; справочная копия, если нужна, генерируется.

## Правки Architecture
1. Удалить фразу «Общий предел охватывает сборщик и процессы Runner/тестов через
   выделенную cgroup» — действуют раздельные Runner MemoryMax=300 МиБ и BuildKit ≤1,7 ГиБ.
2. В таблицу RAM добавить колонку «Во время репетиции»: те же строки плюс временный
   контейнер по профилю проекта; сумма проверяется тем же порогом MemAvailable.
3. Приёмку 0A заменить на два gate: 0A-1 (контракт, без ВМ) и 0A-2 (приёмник, до адаптации
   пилотов). Критический путь: 0 → 0A-1 → 1 → 2 → 3 → 0A-2 → 4 → 5 → 6 → 9.