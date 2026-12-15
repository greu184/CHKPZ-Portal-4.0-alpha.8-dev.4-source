# CHKPZ Portal Alpha 7 — общий отчёт этапов 4–5
Дата: 14.12.2026. База — CHKPZ-Portal-4.0-core-alpha.6.zip, SHA-256 26b321addf226a10e9f0331c0f930093218f516c8d682c957a2fd6ce6bbf5cd8, проверена по приложенному SHA256SUMS.
**Статус: тестовый кандидат с частичной реализацией. Не полноценная production-поставка этапов 4 и 5; P1/P2/0A-2 не закрыты.** 
## Что работает
- Этап 4: schema-driven configuration, immutable desired revision/If-Match/checksum, history/masked diff, DB profile и plans, fixed-role access controls/CSRF/audit. Локальные FD и AES-GCM примитивы и SQL parser tested; нет физического provision/restore.
- Этап 5: authenticated streaming quarantine, проверка ZIP/TAR, deterministic snapshot/checksum/context, diff, typed manifest, settings matching, preview, version plan (blocked) и port reservations; local bare Git CAS test only. 
- Сохранены предыдущие страницы, каталог, мониторинг, ingest, agent; новый frontend использует исходные tokens/компоненты и локальные assets. Миграции 0001–0003 и канонические контракты не изменены; добавлены 0004 и 0005.
- Install/update сохраняет .env, secrets, DB volumes, agent state, spool, карантин; при обновлении web/worker/receiver останавливаются для согласованной резервной копии. MariaDB config budget 512 MiB, 100 connections, local_infile=0; реальное применение не проверено.
## Результаты
Базовая Alpha 6: 28 tests, 26 PASS, 2 skipped AF_UNIX. Итоговый локальный suite: 37 tests, 35 PASS, 2 NOT_RUN, 0 FAIL; см. build/45-report.json и build/alpha7/regression.log. Отдельные Stage 4 и Stage 5 отчёты содержат детальную таблицу scope. 
Browser smoke attempted: wrapper /usr/bin/chromium не имеет фактического binary, exit 127. UI screenshots нового релиза отсутствуют (исторические изображения в build не являются Alpha 7). UI JS syntax проверена; реальный визуальный review NOT_RUN.
0A-1: canonical states и fixtures rerun; Redocly/tsc/codegen не повторены, прошлые доказательства исторические. 0A-2: regression локально; реальные G01–G03/G05–G10 не повышены. 
Docker, MariaDB, Forgejo/Runner/Registry, 1C, VM provisioning, offline images и resource measurements: NOT_RUN (недоступная среда), не считать PASS. 
## Что осталось
MFA / root vault bootstrap / provisioning/actual scoped material / read-only SQL runtime / per-project worker/full file manager / project backup-rehearsal; реальные Forgejo/Runner/registry integration, authenticated publisher, heavy-operation journal/admission, blob retention, release immutable ready, GC. Эти части не реализованы либо не интегрированы, а не просто не протестированы. Нельзя снять gate конфигурацией или mock. 
Раздел 6 (deploy/rollback пилота) не реализован; пилоты не подключались. Coordinator должен решить дальнейшее завершение этапов 4/5 после тестовой проверки.
