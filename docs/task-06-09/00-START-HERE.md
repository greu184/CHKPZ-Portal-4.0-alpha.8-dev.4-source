# CHKPZ Portal 4.0 — финальный пул этапов 6–9
14.12.2026. Один чат, один исполнитель, одна кодовая база. Координатор — предыдущий чат.
База CHKPZ-Portal-4.0-core-alpha.7.zip; SHA256 170e721be1f6d751658beb953528568a2a6e24c5b5c60b1e3a55d40567fe485d.

## Цель
Довести платформу до функционально полной тестовой версии, поэтапно закрыть незавершённые части 4–5, реализовать 6–9. Не ограничиваться планами, заглушками или метаданными. Пользователь сообщил, что этапы 4–5 выполнены, но приложенный отчёт Alpha 7 фиксирует частичную реализацию: ряд функций вообще не реализован. Не переносить их в production как готовые и не обходить блокировки. Это задание разрешает разработку на изолированной среде, не изменение реальных пилотов.

## Порядок
1. Проверить SHA256SUMS, распаковать Alpha 7, прочитать AGENTS.md, README, docs/input/CHKPZ-Architecture-MVP.md, CHKPZ-Technical-Design.md, CHKPZ-Project-Integration.md, актуальные docs/contract-delta-v1.4.md и docs/acceptance-v1.4.md (приоритет над историческими). Изучить CHKPZ-04/05/45-REPORT.md, CHECKLIST-45.md, CHKPZ-0A2-REPORT.md и CHECKLIST-0A2 внутри базы.
2. Выполнить PRE-GATE-45.md — обязательный незавершённый runtime фундамент; локальные/изолированные тесты, живые интеграции при наличии среды. Не разрешать опасные операции до допуска. Если VM недоступна, завершить код и оставить реальные gate NOT_RUN.
3. TASK-06.md — деплой и rollback, на синтетических проектах. После проверенного отката первого пилота — расширения write SQL/roles, не раньше; реальный пилот только после допуска.
4. TASK-07.md — события, задачи, расписания, уведомления. TASK-08.md — полный UX, доступы, wiki/mobile. TASK-09.md — восстановление, self-update, адаптация и подключение пилотов по очереди.
5. Выпускать промежуточные контрольные точки: Alpha 8 (runtime 4–5 + 6), Alpha 9 (7–8), затем 4.0 RC1 (9). Если один проход позволяет, возвратить единую финальную сборку с отчётами всех стадий. Не называть её production-ready при открытых gate. Не терять промежуточные результаты.

## Ограничения
- Ubuntu 24.04 /opt/chkpz-portal, 8 ГиБ RAM, 4 vCPU, 80 GB SSD. MariaDB, FastAPI/SQLAlchemy/Alembic, Python 3.12, Jinja/HTML/CSS/JS, systemd, Docker Compose, Forgejo/Runner/registry. Локальные assets, утверждённый дизайн, мониторинг Alpha 5+ сохранить.
- Канонические ingest/tasks API v1.2.0 и app/domain/states.py/canonical.py — единый источник, не меняются без RFC. Миграции 0001–0005 не редактировать, новые additive. Не дублировать модели, API и дизайн.
- Только host-agent имеет Docker control. Строгие типизированные команды, проверка registry, peer credentials UDS, durable journal, idempotency, bounded subprocess shell=False. Web/receiver/worker не получают Docker socket. Нельзя обходить MFA, scoped RBAC, разрешённые roots, schema grants и admission.
- Обновление сохраняет users/projects, .env, настройки, secrets, DB volumes, agent/spool/ledger, metrics, Git/registry/blobs, quarantine, rollback sets и прежние IP/порты. Запрещено автоматически удалять рабочие контейнеры, тома, БД или менять их сетевое состояние. Все реальные операции пользователя — отдельно подтверждённые, с проверенными комплектами восстановления.
- AGENTS.md <=300 строк, остальные Markdown <=500, остальные текстовые файлы <=1000. Не минифицировать рукописный код; бинарные файлы измеряются байтами. Обязательная автоматическая проверка scripts/check-file-limits.py.
- Только синтетические данные в тестах. Ни одного секрета в логах, Git, Docker inspect, архивах, command line/CI output. Не включать реально полученные данные 1С в fixtures.
- PASS/FAIL/NOT_RUN с командами, версиями, exit codes, хешами evidence. Реальная MariaDB/Docker/1C/Forgejo/offline/VM, browser и soak отдельно от mock. FAIL/NOT_RUN не означают допуск; 0A-2, P1/P2 — по журналу v1.4. Waiver — только письменное согласование координатора. RPO/RTO только измеренные.

## Результаты
Полный архив CHKPZ-Portal-4.0-rc.1-source.zip и единый CHKPZ-Portal-4.0-rc.1-linux-amd64.run с --check/--extract, install/update, offline workflow и отдельным offline bundle при реально доступных pinned artifacts; SHA256SUMS, RELEASE-REPORT.md, CHECKLIST-FINAL.md, INSTALL-RC1.md, runbooks, отчёты PRE-GATE/06/07/08/09, machine-readable gate evidence и список diff. Промежуточные сборки не выбрасывать. Развёртывание и тесты на рабочем сервере выполняет пользователь. Финальный допуск принимает координатор.
