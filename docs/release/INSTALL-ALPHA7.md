# Alpha 7 — тестовая установка и обновление
Только изолированная Ubuntu 24.04 amd64 ВМ. Это частичный кандидат, не закрытие stage 4/5.
1. Создать согласованный VM snapshot до изменения; сохранить Alpha 6 .run, .env, secrets, volumes, agent state, spool и данные. Не выполнять down -v.
2. Загрузить .run в /tmp, проверить SHA256SUMS и внутренний payload:
   bash /tmp/CHKPZ-Portal-4.0-alpha.7-linux-amd64.run --check
3. sudo bash /tmp/CHKPZ-Portal-4.0-alpha.7-linux-amd64.run
4. cd /opt/chkpz-portal; sudo docker compose -f compose.yaml -f compose.agent.yaml ps
   Ожидаются db/web/chkpz-receiver/chkpz-worker healthy. Forgejo/Runner/Registry НЕ устанавливаются в этой сборке.
5. Прежний URL и /ready. Открыть карточку тестового проекта: Настройки, MariaDB, Файлы, Backup, Версии. Изменение desired settings не трогает запущенный проект.
6. Карантин /opt/chkpz-portal/quarantine (web UID, 0700), лимит 2 GiB; source archive до 512 MiB плюс проверка места и inodes. Хранится immutable validated archive и DB metadata; не удалять вручную.
## Синтетический импорт
Пример fixtures/stage45-sample.zip. Manifest chkpz-project.yaml в корне; настоящий release требует подтверждённого base digest, demo digest заведомо фиктивен и не используется для build. В «Настройки» задать schema из примера либо оставить пустую схему для sample. «Версии» → upload → preview → сравнить с предыдущим импортом → подтвердить checksum/diff → blocked plan. 
Не загружать реальные секреты и закрытые рабочие базы. Secret filtering — эвристика, не proof. TAR только standard header, extended/PAX links denied; архив не исполняется.
## Управление
Admin API: /docs, /api/v1/projects/{id}/settings, /settings/schema (PUT If-Match: "0"), /settings/history, /settings/diff, /storage/db-profiles, /database-bindings, /paths, /backups, /imports, /releases. Reader/operator global read-only по новым правам. Опасные endpoints возвращают deny; не вводить root-пароль/секреты.
## Offline
Подготовка только прежнего платформенного стека: bash scripts/prepare-offline.sh /tmp/alpha7-offline.tar.gz на имеющем интернет Docker host. После распаковки папки portal: python3.12 scripts/build-installer.py --offline --output /tmp/alpha7-offline.run. Установить host dependencies из локального репозитория, verify, запускайте на тестовой VM. No real offline images tested.
## Откат
Восстановить согласованный VM snapshot. Alpha 6 ожидает миграцию 0003; простая переустановка старого .run поверх 0005 не является откатом. Не выполнять destructive downgrade. При восстановлении раздельно: остановить web/receiver/worker, сохранить текущие дампы/архивы и state, восстановить согласованный portal DB dump, ingest DB dump и spool snapshot, quarantine snapshot соответствующей ревизии и предыдущие файлы/образы. Проверить SHA и владельцев. Не смешивать WAL/DB разных снимков.
