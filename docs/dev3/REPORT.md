# Alpha 8-dev.3 — незавершённая контрольная точка

Работа продолжена на исходниках Alpha 8-dev.2. Добавлены API execution/deploy,
очередь SQLite агента, безопасная распаковка полного снимка, Docker build и запуск
односервисного Compose с image ID, кнопка UI и polling операции. Runtime агент
не передаёт Docker socket вебу. Снято требование собственного manifest для обычного
Dockerfile проекта. Нет ручного approved.sha256 для этого пути.

Это НЕ завершённое задание CHKPZ-Final-Implementation-Task. Полный сценарий не проверен.
Docker в рабочем окружении отсутствует. Compose проектов, .env import, Forgejo/registry,
проверяемый rollback, runtime secrets и полноценный resource admission не завершены.
Нельзя использовать на рабочей VM. Обычный Dockerfile пользователя является исполняемым
кодом; текущий build path ещё не обеспечивает все ограничения утверждённой архитектуры.
Отдельные проверки распаковки и durable queue прошли локально; полная регрессия в процессе.
