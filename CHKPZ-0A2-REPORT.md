# CHKPZ Portal 4.0 Core Alpha 6 — отчёт 0A-2
Дата: 14.12.2026. База: Alpha 5, SHA-256 1fae5830b88d2ff343347f264f0bd3c60d27c10fc74b7b3c040d751f7321e543, проверена по входному SHA256SUMS. Контракты v1.2.0, canonical.py, states.py и миграции 0001/0002 не изменены.
**Статус: тестовый кандидат Alpha 6. Gate 0A-2 не закрыт; production/pilots blocked.**
## Реализация
| ID | Результат |
|---|---|
| R01 | Отдельный receiver, ровно 3 ingest routes, strict JSON, UUID, schema/allow-list, token scope, ограничение body/time/concurrency |
| R02 | SQLite WAL/FULL; commit до ACK; canonical SHA256, UUIDv5; ledger, конфликт не перезаписывает активный receipt |
| R03 | Batch 100/1 MiB, event 64 KiB, валидация конверта до эффектов, ordered частичные результаты |
| R04 | Сумма квот ≤300 MiB; source quota, token bucket 5/s burst 20, лимит SQLite страниц 390 MiB + резерв WAL/SHM; checkpoint, cleanup, ограничение ledger на источник. Независимость при физическом насыщении требует проверки VM |
| R05 | Durable конфигурация с checksum и revision, rotation/revoke/disable, известные коды без зависимости от текущей MariaDB |
| R06 | Закрытые Unix IPC mount по ролям, ограниченная lease, транзакция MariaDB events + outbox, ACK после commit, retry при потере ACK |
| R07 | Admin API с security.manage, CSRF, audit, reveal-once, reconcile, test-only whitelist quota override. UI портала визуально сохранён; управление через текущий Swagger |
| R08 | Admin diagnostics: source capacity, queue depth, age, throughput, drain estimate, retries, DLQ, cache revision, worker status, physical bytes |
| R09 | Compose internal receiver network; отдельные UID и worker DB grants; отдельные state/socket dirs; migration 0003, backup/restore инструкции, online .run и offline workflow |
| R10 | Тесты, реальные crash локального spool, имитация DB commit/ACK, regression, file limits, benchmark, машиночитаемый отчёт |
## Локальные проверки
- unittest discovery: 28 тестов, 26 PASS, 2 NOT_RUN (реальные AF_UNIX недоступны).
- strict JSON, per-event wire length, batch 20 с частичной квотой 6/14, повтор до 20 unique, дубль envelope 400, rate limit, conflict, stale revision, simulated clock rotation/revoke, cache corruption, реальный SQLite SQLITE_FULL page-budget, rollback до commit, потеря ACK после commit, повтор после horizon, hard process exit после 6 принятых; migration 0002→0003 с сохранением проекта.
- Admin API: проверены права, CSRF, регистрация, ротация, revoke, ошибка IPC и stale revision через direct fake IPC. Реальная Unix transport не проверена.
- Monitoring render (synthetic), JS и shell syntax, Python heredoc syntax, states/fixtures self-check / validation и file limits — PASS.
- 3000 событий, local SQLite queue и surrogate SQLAlchemy SQLite import, без arrival/rate ожидания: 985 байт canonical/event; физический snapshot очереди после приёма 4 714 496 байт, после drain 4 734 976 байт; accept 2.95 с  drain 2.54 с. Не timed G07, не реальная MariaDB или HTTP нагрузка. Результат в build/alpha6/benchmark.json.
- 0A-1: предыдущий отчёт сохранён, canonical/contracts unchanged; повторены states и fixtures. Redocly/codegen/tsc заново не прогнаны (NPM toolchain отсутствует; внешние registry недоступны). Предыдущий PASS не выдаётся за новый.
## Gate — состояние
| Gate | Локальное доказательство | Итоговый статус |
|---|---|---|
| G01 | квоты и превышение суммы, source A/B изолированы на малой квоте | NOT_RUN: реальное физическое заполнение |
| G02 | synthetic 6/14, 20 unique, duplicate batch 400 | NOT_RUN: test override через реальный admin/IPC + DB |
| G03 | clock, rotation, expiry, revoke/disable, schema, corrupt cache | NOT_RUN: actual DB outage >60s |
| G04 | HTTP repeat/conflict/GET неизменён | PASS локально; VM контроль |
| G05 | subprocess hard exit receiver store, DB rollback и loss ACK surrogate | NOT_RUN: MariaDB + реальный worker/IPC crash |
| G06 | время + horizon replay pending/rejected через SQLite surrogate | NOT_RUN: MariaDB |
| G07 | ускоренный 3000 без arrival. | NOT_RUN: 750/7500s soak |
| G08 | malformed, oversize, schema/rate, SQLITE_FULL, stale revision | NOT_RUN: реальный диск, load/IPC/DB |
| G09 | статически isolation, отсутствие published receiver ports, отдельные mounts | NOT_RUN: VM |
| G10 | 26 PASS, 2 skip, local migration/fixtures/monitor rendering, fake offline | NOT_RUN: toolchain/VM/real offline/1C |
## Открытые риски и ограничения
- В среде нет Docker daemon/CLI и MariaDB, AF_UNIX запрещён. Реальные compose, grants, migration MariaDB, сетевой isolation, update/rollback и реальные offline образы не проверены.
- Квота payload и собственный ledger limit не эквивалентны точному физическому размеру: реальные page overhead, fragmentation и saturation потребуют VM проверки G01/G07. SQLite освободившиеся страницы могут переиспользоваться, размер файла не обязательно уменьшается после ACK. Не обещается полный теоретический буфер при любом размере событий.
- Rate bucket в памяти receiver — reset при restart; durable ledger и очередь сохраняются. No actual timed soak/RSS. Worker status виден в operator diagnostics, но недоступность worker не делает receiver unready при запасе spool.
- Отдельные сети для пилотов подключаются вручную только после допуска, автоматическое внедрение пилотов не выполнялось. Task request сейчас отвергается task_not_allowed, так как внешнее исполнение относится к следующему этапу; событие heartbeat/task_result хранится, outbox готов к последующему этапу 7.
- R09 — online installer подготовлен; offline workflow только через подготовительную машину. Состояние других INV, не проверенных в Alpha 5, не повышено. Нет разрешения переходить к этапу 4 или пилотам без gate.
## Артефакты
Исходники, fixtures, scripts/verify_0a2_local.py, scripts/benchmark-ingest.py, scripts/send-test-event.py, docs/release/INSTALL-ALPHA6.md, docs/release/CHECKLIST-0A2.md, build/0a2-report.json, build/alpha6/*.log. Внешние SHA256SUMS для итогового .run и ZIP.
