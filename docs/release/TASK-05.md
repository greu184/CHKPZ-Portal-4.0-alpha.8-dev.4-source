# Этап 5 — поставка исходников, Forgejo, CI и релизы
Цель: администратор загружает полный снимок проекта через сайт, проверяет изменения, коммитит в приватный Git, запускает сборку и получает неизменяемую версию образа в registry. Активный релиз не меняется.

## Пул задач
| ID | Требование |
|---|---|
| S05-01 | Forgejo + OCI registry + Runner в единой инфраструктуре, приватные Git repos по UUID проекта, одна ветка main, отдельная схема MariaDB/учётка, TLS/internal network, persistent storage, backup coverage |
| S05-02 | Установка/инициализация идемпотентна из .run/сайта: проверка/создание только собственных сервисов, интеграционные диагностики, без ручного редактирования конфигов для штатного сценария; offline preparation и зависимости pinned |
| S05-03 | UI drag/drop ZIP/TAR.GZ, streaming quarantine, upload ID, прогресс, размер/хеш SHA-256 и quotas, ошибка нехватки места/неподдерживаемого формата; поддержать EPF архив ~255 МБ при подтверждённой ёмкости |
| S05-04 | Safe extraction и полный snapshot: запрет path traversal, absolute paths, symlink/hardlink/devices, duplicate/ambiguous paths/zip bomb, limits entries/depth/expanded bytes; файл не исполнять при просмотре; preview diff added/changed/deleted |
| S05-05 | Secret/path filtering: .env, keys, credentials, Git metadata, cache/vendor/DB dumps, external workflows блокировать/исключать по прозрачной политике, не отправлять секреты в Git/CI; фиксированный trusted workflow платформы |
| S05-06 | Manifest chkpz-project.yaml, связь с настройками этапа 4, schema validation, выбор profile template (python-asgi/python-flask/static) или approved custom Dockerfile, preview Dockerfile/Compose, ports/healthcheck/volumes metadata; без запуска проекта |
| S05-07 | Git commit service: expected HEAD CAS, idempotency, full snapshot (удалённые файлы действительно удаляются), commit→build pinned commit; reconnect/reconcile при сбое Git, понятный conflict |
| S05-08 | Immutable EPF blobs SHA-256, manifest digest, pinned refs/rollback retention; deterministic context_digest от sorted path/hash + blobs manifest + build profile rev + base digest; не tar order/mtime |
| S05-09 | Agent dispatcher build priority P2, очередь, глобальный тяжёлый lock, MemAvailable/disk/inodes/cgroup preflight и повтор после ожидания; durable state/steps; 1 build, progress/logs, cancel+cleanup без orphan процессов |
| S05-10 | Trusted Forgejo Runner workflow: ограниченный Buildx docker-container, unit/contract tests в build target, отдельно MariaDB runtime rehearsal на временной схеме под тем же lock, не параллельно CI; source archive никогда не заменяет workflow |
| S05-11 | Push registry только Runner/publisher, pull только agent, digest verification, immutable release/version metadata; failed build не активирует release, same version+different content конфликт; base digest change → новая версия |
| S05-12 | UI «Версии»: история релизов, статусы импорт/очередь/сборка/тест/ready/failed, notes, commit/digest, log tail, прогресс этапов, причины блокировки, pinned active/rollback, retry только идемпотентных стадий |
| S05-13 | Политика хранения 2–3 релиза по квоте, active и rollback pinned, штатный Forgejo GC отдельно через lock и безопасную процедуру; dry-run/подтверждение перед удалением, никакого broad docker prune |
| S05-14 | API/IPC, migrations, integration/failure tests, проверка ресурсов, инструкции эксплуатации |

## Контракт и безопасность
Pipeline: quarantine → validate/checksum/secret scan → preview → explicit commit with CAS → pinned build request → admission → build/test → registry push → digest resolve → immutable ready release. Для ZIP и TAR одинаковые правила полного снимка. Привилегированный build выполняет только код доверенного администратора, с подтверждением checksum и diff. Не исполнять архив автоматически на upload. Не разрешать произвольные binds, privileged, host network/PID, Docker socket внутри build, произвольные shell команды агента. Runner не получает provisioning/MariaDB root/master key/токен web/проектные secrets. Доверенная инфраструктура отделена от пользовательского кода; если безопасную изоляцию нельзя подтвердить, сборку блокировать, а не обходить.
- Версия immutable после ready. commit_sha, context_digest, release manifest, image platform/digest, profile_rev фиксируются; повтор с другим контекстом 409. Ни active_installation_id, ни запущенные контейнеры не меняются.
- Ресурсы: один build, ≤2 vCPU, общий предел Runner 300 МиБ + BuildKit 1,7 ГиБ, swap limit=memory, max-parallelism=1, timeout 30 мин, MemAvailable ≥2,6 ГиБ перед стартом и после ожидания; действующие сервисы платформы сохраняют ресурс. Учитывать shared registry/git/blobs/quarantine/build cache/rollback и реальные дисковые пулы. Остановить admission при нехватке. Отдельно измерить cgroups и дочерние процессы.
- Quarantine temp/expanded size limits, Nginx temp в той же квоте; дефолт согласовать с фактической ёмкостью, не ограничить заранее EPF 255 МБ. 1,5 GB установщик клиента 1С — отдельный будущий управляемый тип артефакта, не произвольный executable upload на этом этапе.
- Порты: хранить container port отдельно от host/address mapping, валидировать конфликтующие порты и зарегистрированные reservations, UI collision preview. Не открывать host port, не менять реально запущенные контейнеры/пилоты. Деплой этап 6.
- Backup Git/registry либо проверенный экспорт digest, blobs, manifests. GC не удаляет pinned версии и не совпадает с build/restore; fail-safe.
- Внешний интернет может быть недоступен: approved mirrors/pinned versions, wheelhouse/images offline. Не заявлять реальную интеграцию Forgejo/Runner без проверки. Не делать фиктивный Git или mock success в production UI.

## Приёмка
1. ZIP/TAR happy path, diff/deletion, malformed archives, traversal, links, bombs, quotas, secret leakage, version conflict, CAS race, retry/restart.
2. Deterministic digest INV-11: порядок tar/mtime одинаковые logical files → тот же digest; новая base digest → новый release; immutable old release.
3. Реальный изолированный Forgejo/Runner/registry: upload→commit→build/test→push→digest ready. Сбой Git/registry/network, failed/cancelled build, agent restart, idempotency, no orphan. Active installation неизменна.
4. Изоляция Runner/build, cgroups, RSS/CPU/disk admission/GC, no plaintext logs, pinned refs.
5. Browser UI и regression Alpha 6 + этап 4, migration preserve, install/update/rollback процедуры платформы и offline checks. Не переходить к deployment и не закрывать P1/P2 без подтверждения.
