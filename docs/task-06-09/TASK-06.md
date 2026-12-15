# Этап 6 — управление проектами, развёртывание и откат
Цель: администратор из карточки готового релиза запускает, обновляет, останавливает, перезапускает и откатывает допущенные проекты без CLI. Read-only наблюдаемые и не прошедшие проверку проекты остаются защищены.

| ID | Работа |
|---|---|
| D01 | Типизированный API/IPC deploy/rollback/start/stop/restart/apply_config, approval MFA+scope, command registry, expected installation/revision/digest, Idempotency-Key |
| D02 | План установки: pinned release_id, config revision, secret versions, image digest, порты/IP, limits, networks, storage, DB, health; dependency/collision/space admission, preview и явное подтверждение |
| D03 | Durable state machine из states.py; operation_steps/leases/outbox, global heavy lock и per-project mutation lock, recovery/reconcile после сбоя |
| D04 | Maintenance: перекрыть записи, остановить jobs, дождаться транзакций, сохранить трафик, безопасный abort/expiry до applying |
| D05 | Свежий проверенный DB dump, persistent files snapshot, manifest+checksum, previous digest, config и secret refs; pinned rollback set |
| D06 | Rehearsal на временной схеме/контейнере с отключёнными integrations, smoke checks, timeout, cleanup; несовместимая migration требует проверенной точки возврата |
| D07 | Applying: intent до эффекта, фиксированный Compose render, immutable digest pull, безопасные mounts/UID, секреты в tmpfs files, migration ID/fence, reconcile observed state |
| D08 | Verifying: required services, health/HTTP и специфичные smoke. Opening как отдельный durable шаг, active installation меняется атомарно лишь после проверки |
| D09 | Rollback: совместимая схема → прежний образ/config; несовместимая → восстановление в новую изолированную схему, проверка и переключение; возврат файлов из той же точки |
| D10 | UI операций: preview, прогресс по фактическим шагам, лог, ожидание/locks, безопасная отмена, history, manual intervention, выбор версии/rollback point; operation survives web restart |
| D11 | Failure injection на каждом критическом шаге, crash recovery, cancellation, retry, no lost writes, network/port/health failures, DB/agent/web outage |

## Инварианты
- Переходы только из app/domain/states.py. Не выдумывать enum. При неизвестном DDL outcome не делать blind retry; сохранить maintenance, сверка и restoring/manual_intervention. MariaDB DDL implicit commit.
- Preflight по каждому пулу free_usable >= ceil(1.2×incremental_peak)+emergency reserve; оценить schema/DDL scratch/tmpdir/binlog/temp/recovery, не считать compression гарантией. Если не помещается — блокировать. Комплект pinned даже после pre-apply abort/expiry, если дамп уже проверен. Не удалять именованные volumes.
- До opening повторная запись запрещена. После opening возврат старого дампа может потерять новые изменения — только после явного предупреждения и отдельного подтверждения; автоматический restore prohibited. Revoked pinned secret ->409 и согласование новой конфигурации.
- Изменение active только после verified open/restored. Desired и observed раздельно. Логи bounded, секреты отфильтрованы.
- Тестировать на синтетическом проекте, реальный пилот только P1 + 0A-2 + утверждённое окно. Не считать успешный build доказательством deployment.
