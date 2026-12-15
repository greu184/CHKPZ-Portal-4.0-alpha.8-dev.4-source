# Этап 4 — Alpha 7, отчёт реализации
Дата 14.12.2026. База Alpha 6 проверена по SHA256SUMS. Работа выполнена до этапа 5 в том же дереве. **Этап 4 частично реализован; P1 не закрыт.** В Alpha 6 отсутствует MFA; по 00-START-HERE.md операции с секретами, provisioning и restore должны быть заблокированы до готовности защиты. Не выдаём план за физическое исполнение.
| ID | Реальное состояние |
|---|---|
| S04-01 | Реализованы manifest settings v1, string/int/bool/enum/url/path/secret, типизация/default/help/restart_required, immutable revisions, optimistic If-Match/CAS, canonical checksum |
| S04-02 | Карточка Настройки: форма, desired revision, installed unknown/none, history, masked diff; не выполняет deploy |
| S04-03 | Модели secret/version/pin и локальная AES-256-GCM примитива с AAD/nonce; интегрированный vault, ротация/отзыв и pin enforcement **не реализованы**, операции закрыты |
| S04-04 | Root-only key bootstrap/escrow/timeout/external vault **не реализованы**, key_state locked; криптография только в локальном тесте, не входит в wheelhouse |
| S04-05 | Сохранение метаданных MariaDB profiles, default profile, TLS metadata/CA digest; реальные connect/metrics/credential выдача **не реализованы**, status not_tested |
| S04-06 | Планы chkpz_prj_ схем, unique reservations и история привязок; реальные CREATE/GRANT/adoption **не реализованы**; root credentials не запрашиваются |
| S04-07 | Строгий ограниченный SELECT AST parser (явные столбцы, одна таблица, limit); preview без выполнения. SQL runtime/grants/timeout/cancel **не реализованы**, защищённый endpoint deny |
| S04-08 | Версии desired settings и DB bindings, текущий режим DB. Переключение SQLite↔MariaDB и миграция данных между движками **не реализованы**, запрещено переключение автоматически |
| S04-09 | Планы path metadata, quota и ownership; фактический approved root registry/UID/GID worker **не реализован** |
| S04-10 | UI планы файлов; локальная FD-relative read/list/atomic JSON replace, deny links/hardlink/readonly. Полноценный explorer/upload/download/rename/delete/EPF management **не реализованы**, root mount не разрешён |
| S04-11 | Worker primitives, но socket-activated worker, per-project UID/idle/physical quota **не реализованы**; старый агент не расширен |
| S04-12 | Backup metadata/history, кнопка disabled с причиной. DB dump/rehearsal project worker **не реализован**. Платформенные backups сохранены и расширены карантином |
| S04-13 | Additive migration 0004, API + RBAC + CSRF + audit, negative tests; глобальные fixed roles не выдаются за scoped project grants; новые операции требуют глобального admin |
## Доказательства
tests/test_storage.py: types/CAS helpers, AST deny, AES-GCM AAD tampering, FD symlink/hardlink/traversal/read-only. tests/test_core.py: авторизация, If-Match, desired != installed, deny privileged. tests/test_stage45_upgrade.py: populated 0003 upgrade through 0005, repeated upgrade.
## Блокеры
INV-01–04/08–10/12/15 и P1 не закрыты. Для завершения нужен implementation MFA, root-only vault/cert provider, per-project socket worker, DB provisioning actor + exact grants, verified SQL execution, backup rehearsal. Docker/MariaDB не доступны; VM тесты NOT_RUN. Не подключать пилоты.
