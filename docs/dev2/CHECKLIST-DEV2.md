# Чек-лист Alpha 8-dev.2

Локальные результаты в build/dev2/report.json. Пункты ниже — задания для отдельной ВМ.

- [ ] SHA256, --check, --extract; install на чистой VM; повторный update.
- [ ] Сохранились пользователи, роли, настройки, .env, DB, vault versions, spool, quarantine.
- [ ] chkpz-agent, vault, storage healthy; проверены systemd permissions, tmpfs, root-only keys.
- [ ] MFA enroll/login/recovery/step-up, replay deny, CSRF; чужой project ID deny.
- [ ] Web UID не может читать мастер-ключ, открыть vault material или файлы напрямую.
- [ ] Чужой peer UID получает 403 IPC; неизвестный root/binding запрещён; audit без секретов.
- [ ] TLS verify_identity: неверный CA/hostname отклоняется. Проверить host endpoint.
- [ ] Создание новой schema и двух отдельных учёток; root input исчезает после чтения.
- [ ] Adoption существующей test schema только с одобрением и backup; не трогать пилоты.
- [ ] SHOW GRANTS: приложение только своя schema, SELECT только своя schema, нет wildcard.
- [ ] Нельзя читать portal/forgejo/соседа, выполнять DROP/ALTER/INSERT/LOAD_FILE/GET_LOCK.
- [ ] SQL timeout и output limit; проверить неизвестную таблицу, view, неверный пароль.
- [ ] Отзыв secret version блокирует следующие запросы; смена пароля не происходит автоматически.
- [ ] Ошибка provisioning после DDL выдаёт reconcile_required; проверка без blind retry.
- [ ] Worker с реальным отличным UID/GID; parent ownership; chmod 0700, no supplementary groups.
- [ ] EPF/JSON create/read/download/edit/rename/delete; CAS conflict; quota, links, hardlinks, traversal.
- [ ] immutable root write deny; чужой project/path ID deny, mount escape; RSS и idle worker.
- [ ] Простая test schema: резервная копия, checksum, rehearsal, сравнение строк, cleanup scratch.
- [ ] Corrupted backup отклоняется; unsupported objects отклоняются явно; нехватка места.
- [ ] Crash/timeout rehearsal: ручная сверка временной схемы, рабочие данные сохранены.
- [ ] SQLite snapshot integrity/FK, real MariaDB transfer, row count/hash, source unchanged, cutover rehearsal.
- [ ] Browser E2E: настройки, vault, MariaDB, файлы, backup, темы и mobile, без внешних CDN.
- [ ] Полный этап 4: расширенный backup (проверка FK, routines/events/files), scoped service identities,
      автоматический provisioning account lifecycle, socket activation/physical quota, RPO/RTO.

Gate P1/P2/0A-2 остаются открыты. Не подключать рабочие пилоты и не включать deploy/CI.
