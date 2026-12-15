# Этап 7 — события, автоматизация, задачи и уведомления
| ID | Работа |
|---|---|
| E01 | Полный журнал событий на базе receiver/worker/outbox Alpha 6: фильтры project/source/severity/code/date/correlation, pagination, drill-down, dedup |
| E02 | Версионируемые правила разрешённого DSL, fingerprint incidents, dedup/recovery, 3 отрицательных/2 положительных проверки, quiet hours кроме CRITICAL |
| E03 | SMTP/внутренние уведомления, получатели и подписки по scope, durable delivery jobs, retry 1/5/15/60 min, DLQ/manual retry, stable Message-ID, безопасная redaction |
| E04 | Независимый watchdog и аварийный SMTP агента при отказе веба/DB/ключа/диска, boot_id дедуп, закрытый /agent/status и утверждённый relay |
| E05 | Канонический tasks/health API v1.2.0, type-safe manifest task definitions, task tokens отдельны от source token, allow-list business tasks, no Docker management by project |
| E06 | Заявки task_request из событий, validate scope/expiry/depth/idempotency; operation_id уникален на проект между task_key; состояние по states.py, cancel только supports_cancel |
| E07 | Durable scheduler у агента, cron+IANA TZ, revision sync с ACK, occurrence UTC uniqueness, lookahead 5, retries только idempotent, overlap policy, missed skip/coalesce_once |
| E08 | UI календаря: день/неделя/месяц, выбор дней недели/месяца, ежемесячно/ежеквартально, время, timezone, разовое окно деплоя pinned release, конфликт, история запусков |
| E09 | Очередь операций, история exit code/длительности/attempts/log links, показ причин ожидания и отложенных задач |
| E10 | Метрики очереди/инцидентов, resource alert, OOM, диск/квоты, 80% spool warning; графики отмечают deploy/build/task |

MVP DST: пропущенное время skip, повторное — один запуск. Не стартовать просроченный deploy вне согласованного окна; обычная задача по заданной missed policy. Не исполнять произвольный shell/HTTP URL от внешних источников. При падении веба agent scheduler и receiver живут; MariaDB outage не теряет durable ACK. Проверить duplicate/replay, token rotation, partial batch, restart и timed drain (0A-2). SQL транзакция event+outbox до ACK; не отправлять уведомления до commit. SMTP не exactly-once. Внешние отправки только в изолированный тестовый sink. Не использовать реальные адреса сотрудников в проверках.
