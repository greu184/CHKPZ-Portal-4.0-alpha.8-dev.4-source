# Чек-лист VM — Alpha 6 / Gate 0A-2
Только тестовая ВМ. Записывать дату, команду, exit code, версию, SHA-256 доказательств. Не публиковать токены, Cookie, пароль, payload реальных проектов. NOT_RUN не считается PASS.
| ID | Проверка | Ожидаемый результат | Статус VM |
|---|---|---|---|
| U01 | SHA256SUMS + .run --check, --extract | payload цел | ☐ |
| U02 | Снимок VM, повтор install | прежние users/projects, .env, IP/port, DB volume, agent state | ☐ |
| U03 | docker compose ps, /ready, миграция | 0003_ingest; 4 healthy сервиса | ☐ |
| U04 | SHOW GRANTS worker | SELECT/INSERT events, INSERT outbox только в chkpz_ingest | ☐ |
| G01 | A/B/C >300 МиБ; заполнить A, B посылает событие | отказ регистрации; A 429, B 202; spool+WAL+SHM ≤400 МиБ | ☐ |
| G02 | Test-only override 6 × средний canonical payload, batch 20 | 6×202, 14×429, drain и повтор 14, 20 unique; duplicate ID 400, ноль эффектов | ☐ |
| G03 | Остановить DB >60 с; rotation, expiry, revoke, disable, schema update | известный 202; старый/unknown/revoked 401; disabled 403; schema 422; incomplete 503 | ☐ |
| G04 | Повтор JSON, изменить payload с тем же ID | 200 тот же receipt_id; 409, GET исходного неизменен | ☐ |
| G05 | Kill receiver в batch; restart/replay; kill worker до commit и после commit до ACK | нет потерь ACK, нет дублей, outbox одна запись | ☐ |
| G06 | Инъекция времени >30д, GET, replay конфликта при DB offline | 404; pending 202, после DB rejected, DB запись неизменна | ☐ |
| G07 | 3000 @ arrival 1/с cap 5/с; 30000 soak | ориентир 750с/7500с; реальные время/размер/RSS | ☐ |
| G08 | Oversize, JSON, schema, rate, диск, IPC/DB failure, stale revision | 400/413/422/429/503; без ACK при отказе и без секретов | ☐ |
| G09 | Раздельные internal A/B, sender A к B, /agent/status, IPC, DB | межсетевой доступ/IPC запрещены, три ingest routes доступны | ☐ |
| G10 | verify_0a1.sh, unittest, мониторинг, theme/mobile, portal+agent+catalog | без регрессий; актуальный 0A1-report passed | ☐ |
| G10b | Update Alpha 5, repeat Alpha 6, offline VM, rollback snapshot | данные и spool сохранены, offline images проверены | ☐ |
| INV-18 | 1С exact canonical hex, NFC/NFD | bytes совпадают с fixtures; Unicode формы различаются | ☐ |
## Замеры
sudo docker stats --no-stream (web, receiver, worker), RSS агента, свободное место. 0,65 ГиБ — по фактическому RSS. sudo du -ab /opt/chkpz-portal/ingest-state; отдельно SQLite/WAL/SHM. Диагностика: /api/v1/admin/ingest/diagnostics.
Сохранить результаты в build/0a2-report.json. FAIL/NOT_RUN остаются блокерами. Координатор принимает решение.
