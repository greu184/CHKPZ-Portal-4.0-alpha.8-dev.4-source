# Обязательное завершение runtime этапов 4–5
Alpha 7 отчёт прямо говорит: частично реализовано. Нельзя выполнять deployment, пока следующие зависимости отсутствуют. Выполнить код в этой же ветке, без переписывания готовых schema/manifest, import/preview/CAS, UI и миграций.

| ID | Незавершённая задача | Критерий |
|---|---|---|
| F01 | MFA TOTP/recovery, anti-replay, reauth/step-up, scoped grants и service identities | Серверный deny для чужого scope, недавнее MFA на опасных действиях; отзыв сессий |
| F02 | Интегрированный AES-GCM vault, bootstrap/escrow, root-only tmpfs key, rotate/revoke, pin | Нет plaintext в Docker metadata/логах/backup; revoked -> 409 |
| F03 | Реальный DB profile connect/TLS, provisioning и adoption variant b | Точный grant на chkpz_prj_ schema, одноразовый root только в памяти; не portal/Forgejo/чужая DB, никогда не сохранять root |
| F04 | Read-only SQL runtime с AST, отдельным user, timeout/cancel, запрет опасных функций | INV-08, bounded output, запрет multi-statement, no PROCESS/FILE/SUPER |
| F05 | approved root registry + socket-activated per-project UID worker, idle60s, explorer EPF/JSON | fd-relative nofollow, TOCTOU, links, quotas, ownership classes; INV-09/10 |
| F06 | backup/dump, checksum/manifest/fresh rehearsal в временной схеме, rollback комплект | Только изолированная схема, DDL fence, preflight; INV-12/13 |
| F07 | SQLite→MariaDB проверенный перенос портала с backup/verify/rollback | Не автоматический switch, миграция с целостностью данных |
| F08 | Forgejo/registry/Runner реальные службы, private repo, отдельная schema, pinned artifacts | Health/credentials/ACL, install/update; no fake success |
| F09 | Git CAS commit полного snapshot через API, immutable blob store EPF, context digest | Реальные diff/deletion/preview, expected HEAD, reconcile; INV-11 |
| F10 | Durable heavy lock/admission/queue, fixed trusted workflow и BuildKit | 1 build, Runner <=300 MiB + builder <=1.7 GiB, <=2 vCPU, 30 min, MemAvailable>=2.6 GiB, проверка cgroups |
| F11 | Тесты build, runtime MariaDB rehearsal отдельно, authenticated push→resolve digest→ready | Failed/cancelled не меняют active, immutable release, retry без дублей |
| F12 | Pinned active/rollback/blobs, 2–3 релиза по квоте, штатный GC под lock | Не удалять используемые digest/данные; no docker prune |
| F13 | UI для реальных операций, status/readiness, logs/progress, retry, admin audit | Нет blocked заглушек вместо готовой интеграции; при реальном отказе честный fail-closed |

Точный scope и параметры из docs/input/CHKPZ-Technical-Design.md и delta v1.4. Сохранить все текущие проверки 0A-1, Alpha 6 receiver и Alpha 7. Закрыть 0A-2 G01–G10, INV-18 при наличии VM/1C, P1 до управляемого запуска пилота, P2 до финального допуска. Не пытаться имитировать недоступные реальные тесты. 
