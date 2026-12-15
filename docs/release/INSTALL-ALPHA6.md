# Alpha 6 — установка / обновление / откат (Ubuntu 24.04 amd64)
**Только изолированная тестовая ВМ до допуска 0A-2.** Реальные пилоты не подключать.
## Online
1. Скопировать .run в /tmp, проверить SHA-256 по отдельному SHA256SUMS.
2. bash CHKPZ-Portal-4.0-alpha.6-linux-amd64.run --check
3. Сохранить VM snapshot (при остановленных приложениях); убедиться, что свободно достаточно места для образа, дампов и spool 400 МиБ. Сохранить прежний .run Alpha 5.
4. sudo bash /tmp/CHKPZ-Portal-4.0-alpha.6-linux-amd64.run
5. Установщик сохраняет .env, секреты, core-db, состояние агента, порт/IP; добавляет секрет ingest_password и ingest-state, ingest-ipc. Миграция 0003_ingest, отдельная MariaDB-схема chkpz_ingest. При повторном обновлении останавливает worker/receiver и создаёт согласованную копию SQLite (включая WAL) и дамп ingest. Volumes не удаляет.
6. cd /opt/chkpz-portal && sudo docker compose -f compose.yaml -f compose.agent.yaml ps
7. Проверить прежний URL, /ready, каталог, мониторинг и администрирование. При отказе сохранить логи и резервные копии, не выполнять down -v.
## API управления
Авторизация в существующем Swagger /docs или HTTP-клиент с cookie сессии и X-CSRF-Token для POST. Все endpoints требуют security.manage.
- GET /api/v1/admin/ingest/diagnostics — readiness, очередь, физический размер, квоты, возраст, throughput, retries, DLQ, ревизии и статус worker; без payload или хешей токенов.
- POST /api/v1/admin/ingest/sources: {"project_id":"UUID существующего тестового проекта","event_code_schemas":{"test.event":{"type":"object"}},"quota_bytes":104857600}. Ответ 201 содержит source_id, revision, token (один раз).
- POST /api/v1/admin/ingest/sources/SOURCE_ID: {"revision":1,"action":"rotate","window_seconds":90}; также disable, enable, revoke, schemas (event_code_schemas), quota (quota_bytes). Ревизия обязательна. Окно начинается сразу.
- POST /api/v1/admin/ingest/sources/SOURCE_ID/reconcile — синхронизация публичной проекции после потери ответа/DB commit. Потерянный токен нужно ротировать; не показывать повторно.
- Test-only: в отдельной тестовой compose override задайте web.environment.CHKPZ_INGEST_TEST_MODE: "1", перезапустите web; action test-quota, quota_bytes=6 × средний canonical event size. Запись whitelist ingest.source_quota_override + аудит. После теста вернуть обычную квоту и удалить override.
## Тестовые сети
Receiver слушает 8080 только внутри Docker, published ports отсутствуют. Отдельная сеть ingest internal используется только для временного sender; worker и DB в default, receiver к ним не подключён. Для проверки изоляции создать две отдельные internal bridge сети, подключить к каждой receiver и один тестовый sender, не подключая sender к default или другой сети. Реальные пилоты до допуска не подключать.
Пример: sudo docker network create --internal chkpz-test-a
sudo docker network connect --alias chkpz-receiver chkpz-test-a "$(sudo docker compose ps -q chkpz-receiver)"
Тестовый контейнер на этой сети может обращаться к http://chkpz-receiver:8080. Используйте scripts/send-test-event.py с интерактивным вводом токена. Для точного повтора сохранить и повторить те же байты (время в sender меняется).
## Offline (процедура, не проверена с реальными образами)
На подготовительном Docker amd64 хосте извлечь исходники; bash scripts/prepare-offline.sh /tmp/alpha6-offline.tar.gz
Распаковать tar.gz; в папке portal: python3.12 scripts/build-installer.py --offline --output /tmp/CHKPZ-Portal-4.0-alpha.6-offline-linux-amd64.run
На офлайн ВМ заранее установить необходимые Ubuntu пакеты из локального репозитория; --check, затем sudo bash .run. Скрипт проверяет SHA256, архитектуру, image IDs. Представленная .run — online с локальными Python wheels, но требует базовых Docker образов/зависимостей.
## Откат
Восстановить согласованный VM snapshot до установки. Alpha 5 требует ревизию 0002_catalog; простой запуск старого .run после 0003 оставит несовместимую БД. Не выполнять destructive downgrade. Если snapshot недоступен, остановить сервисы, сохранить текущие БД, ingest-state и секреты, восстановить проверенную копию portal DB и предыдущую версию файлов/образов с прежними .env и agent state, затем запустить Alpha 5.
Spool Alpha 6: остановить receiver/worker, сохранить текущую копию, восстановить весь согласованный архив spool и соответствующий дамп chkpz_ingest; затем запустить. Нельзя копировать живой SQLite без snapshot; не смешивать БД и WAL разных снимков.
