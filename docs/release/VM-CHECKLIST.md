# Чек-лист отдельной Linux ВМ (не production)
- [ ] Проверить SHA архива, свободное место, Python 3.12, Docker Compose и отдельную тестовую БД. Не использовать пилоты.
- [ ] Сохранить дамп MariaDB и конфиг/секреты Alpha 2; зафиксировать образ, volume и compose project name; SQLite snapshot делать после остановки приложения.
- [ ] Подготовить образ и offline bundle на online хосте scripts/prepare-offline.sh. На VM scripts/install-test.sh --offline. Не удалять volumes. При обновлении использовать прежний .env/секреты и имя проекта; мигратор upgrade head до старта web.
- [ ] Проверить /ready, сохранение UUID/карточек, вход.
- [ ] Создать выделенную IPC группу; согласовать host UID/GID web. Установить агент по docs/agent/README.md, подключить compose overlay. Проверить отсутствие docker.sock у web.
- [ ] Создать синтетическую Compose группу отдельно от платформы, не реальные проекты.
- [ ] Запустить python -m unittest discover -s tests -t . -v; UDS tests должны PASS без skip.
- [ ] Проверить socket 0660, неверный UID, GID, перезапуск сервиса, loss of reply, истечение, конкуренцию, недоступность Docker.
- [ ] Проверить discovery, conflict, адопт существующей карточки, неизменность labels/containers; результат only after succeeded.
- [ ] Проверить reader/operator: read, запрет adopt/discovery/logs/host; CSRF, XSS, выход, session revoke.
- [ ] Проверить графики 1h/24h/7d/30d, пропуски, reset counters, нагрузку, logs truncation/redaction.
- [ ] Запустить browser smoke, затем вручную catalogue/card/discovery/light/dark/mobile и сделать новые screenshots.
- [ ] Измерить RAM/CPU/disk/latency, проверить limits, Docker и MariaDB реально.
- [ ] Gate 0A-1 полностью повторить; 0A-2 отдельно. MFA/scoped grants и остальные открытые пункты отчета блокируют production.
## Откат
Остановить только новую тестовую web-службу и агент. Не использовать down -v. Вернуть исходный Alpha 2 image/compose и восстановить проверенный предмиграционный дамп в отдельный тестовый экземпляр или по согласованному runbook; не downgrade in-place. Сохранить копию новых БД и журнала агента для разбора; не смешивать registry разных окружений. Проверить ready, пользователи и карточки до восстановления доступа.
