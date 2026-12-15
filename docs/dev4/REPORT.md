# Alpha 8-dev.4 — промежуточный результат, задание не завершено

База Alpha 8-dev.3 из Final-Implementation-and-Testing-Package. Продолжено в одном дереве.
Добавлены обработка многосервисного Compose, именованные persistent volumes, pinned
локальные image IDs каждого сервиса, UI start/stop/restart/history/status и возврат
сохранённой конфигурации с явным подтверждением совместимости схемы. Сохраняются
ограничения privileged/host mounts/namespaces. YAML aliases и неподдержанные поля
отклоняются с конкретным field error. Root imports используют установленную venv с PyYAML.
Исправлены отдельный thread queue, per-thread SQLite connections, лимит логов/timeout
subprocess с остановкой process group, проверки RAM/disk перед сборкой. Есть real Docker
harness scripts/smoke-project-portal.py и synthetic HTTP Dockerfile project.

Локальная регрессия до заключительной правки limits: 54 tests, 52 PASS, 2 skips.
После правки: 4 targeted project-runtime tests PASS. Syntax/line limits PASS.
Real Docker/Compose build/deploy/HTTP200/volume persistence/rollback: NOT_RUN — Docker
отсутствует в среде. Не выдавать SQLite/mock tests за реальные испытания.

НЕ ЗАВЕРШЕНО: .env import и generic runtime secrets, Git/Forgejo/OCI/runner,
BuildKit cgroup admission по архитектуре, DB migration backup rollback/rehearsal,
полная матрица остальных разделов, installer VM E2E, browser E2E и полный сценарий.
Показатель stage complete: false. Это не RC1 и не готовый результат всего задания.
Запускать только в изоляции. Совместимый rollback возвращает образы/config, volumes
не удаляются и БД не восстанавливается. Несовместимый rollback не поддержан.

Проверка synthetic проекта на отдельной VM:
`PYTHONPATH=. python3 scripts/smoke-project-portal.py --portal http://VM:8501 --port 18080 --application http://VM:18080`.
Пароль и OTP вводятся скрыто, не в CLI. Проект сохраняется для осмотра.
