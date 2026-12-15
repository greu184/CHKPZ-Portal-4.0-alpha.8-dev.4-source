# Этап 5 — Alpha 7, отчёт реализации
Дата 14.12.2026. Исторический отчёт Alpha 5 находится в docs/history. **Этап 5 частично реализован; P2 не закрыт.** В составе Alpha 7 реализован безопасный подготовительный pipeline, не runtime CI. Никакого запуска пользовательского кода, контейнеров, публикации портов.
| ID | Реальное состояние |
|---|---|
| S05-01 | Диагностика not_configured/not_verified. Forgejo, OCI registry, Runner и их отдельная DB **не развёрнуты и не интегрированы** |
| S05-02 | Единый .run платформы, online/offline workflow для существующих сервисов; установка CI-компонентов **не реализована** |
| S05-03 | UI drag/drop ZIP/TAR.GZ, прогресс upload, streaming quarantine, SHA256, 512 MiB archive / 2 GiB aggregate, 1 global upload, space/inode precheck. EPF 255 MB допускается по лимиту, реальные 255 MB не проверены |
| S05-04 | Безопасная проверка архива, лимиты entries/depth/expanded bytes/ratio, ZIP EOCD bounds, TAR standard headers only; materialize private fresh tree helper, full diff incl deletion |
| S05-05 | Запрет .env/.git/workflows/keys/credentials/dumps/cache/vendor, ограниченная эвристика secret scan, не доказательство отсутствия секретов; trusted workflow **не подключён** |
| S05-06 | Typed manifest, stage4 settings matching, template/custom proposal, base digest, port/volume metadata и preview; generated Dockerfile лишь preview, не runnable build recipe |
| S05-07 | Локальный bare Git plumbing CAS full snapshot tested; **не подключён к вебу или Forgejo**, remote reconcile/idempotency not implemented |
| S05-08 | Content hashes EPF и deterministic context_digest; blob metadata pinned к архиву. Отдельное immutable blob store и retention **не реализованы** |
| S05-09 | Durable release plan со state=blocked и причиной; dispatcher/lease/heavy lock/admission/cancel **не реализованы** |
| S05-10 | Trusted Runner workflow, BuildKit, runtime rehearsal **не реализованы**, build endpoint 503 |
| S05-11 | Unique version+context CAS metadata; registry push/digest ready **не реализованы**, commit/image_digest отсутствуют, active installation не меняется |
| S05-12 | UI «Версии»: imports, previews/diff, план версии, статус blocked, checksum, reasons, explicit confirmation. Live build logs/progress/ready **не реализованы** |
| S05-13 | Quarantine сохраняется и резервируется при update; Git/registry/image GC и pinned releases retention **не реализованы** |
| S05-14 | Additive migration 0005, internal typed APIs, tests & documentation; actual CI integration NOT_RUN |
## Локальные проверки
ZIP/TAR happy path, materialize checksum, links/traversal/case collisions, secret filtering, YAML duplicate/alias, deterministic context across ZIP/TAR and mtime/order; changed base → changed context. Bare Git CAS and full deletion. API CSRF/RBAC, upload duplicate idempotency, preview schema matching, blocked build. История 0003 preserved.
## Блокеры
Forgejo/Runner/registry pinned artifacts и actual cgroups отсутствуют; CI backend требуется реализовать и доказать изоляцию. INV-11 локальный digest PASS, P2 NOT_RUN, gate 0A-2 остаётся открытым. Нельзя считать stage 5 завершённым, переходить к этапу 6 или подключать пилоты.
