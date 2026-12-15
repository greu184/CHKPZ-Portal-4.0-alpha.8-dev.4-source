# Установка контрольной точки 1

Сборка неполная; только изолированная проверка. Не подключать рабочие проекты.

1. Сверить SHA-256 из отдельного доверенного источника.
2. `bash CHKPZ-Portal-4.0-alpha.8-dev.1-linux-amd64.run --check`.
3. Для изучения: `bash CHKPZ-Portal-4.0-alpha.8-dev.1-linux-amd64.run --extract /tmp/chkpz-checkpoint`.
4. На отдельной Ubuntu 24.04 amd64: `sudo bash CHKPZ-Portal-4.0-alpha.8-dev.1-linux-amd64.run`.
   Это online workflow. Он использует Docker, Compose и host systemd.
   Перед обновлением нужен внешний проверенный backup. Не использовать рабочую ВМ
   для первого испытания этой промежуточной версии.
5. Установщик сохраняет .env, secrets, volumes, ingest state/quarantine, выполняет
   additive migrations 0006_security и 0007_wiki. Схема 0001–0005 не изменена.
6. Vault остаётся без ключа. Создать 32-byte key во внешнем корпоративном сейфе,
   проверить escrow и резервного хранителя. Не хранить key рядом с backup или .env.
7. На хосте с tmpfs /run загрузить ключ безопасным вводом:
   `sudo env PYTHONPATH=/opt/chkpz-vault /opt/chkpz-vault/venv/bin/python /opt/chkpz-portal/scripts/vault-key.py --version 1 --escrow-confirmed`.
   Команда не выводит key и не принимает его через CLI/env.
   Ключ исчезает после reboot. Восстановить его из сейфа перед TOTP операциями.
8. Войти текущим администратором, открыть Безопасность, настроить TOTP,
   завершить кодом и сохранить recovery-коды во внешнем сейфе.
   Создание пользователей и блокировка теперь требуют недавнюю MFA.
9. Настройки и импорт Alpha 7 сохранены; реальные build/deploy по-прежнему закрыты.

## Проверки после установки

- /health и /ready; версия в /openapi.json; миграция 0007_wiki.
- `systemctl status chkpz-vault chkpz-agent` и права UDS/key.
- Без key enrollment должен вернуть 503; recovery-вход требует сохранённый код.
- Web UID не может читать /run/chkpz/keys и вызвать vault open.
- Ошибочный TOTP/replay запрещён; смена роли отзывает сессии.
- Вики: сохранить, изменить, увидеть историю; чужой scope запрещён.
- Events read account имеет только SELECT на chkpz_ingest.events.
- Не считать локальные TestClient проверки доказательством реального UDS.

## Ограничения установки

Настоящая установка, update/backups/restore и установка host service здесь NOT_RUN.
Унаследованный alpha installer сохраняет служебные DB credentials на диске;
полная миграция платформенных секретов в vault ещё не сделана.
Полный offline bundle готовится scripts/prepare-offline.sh на отдельном Docker host;
его отсутствие должно приводить к отказу offline установки, а не скачиванию.
