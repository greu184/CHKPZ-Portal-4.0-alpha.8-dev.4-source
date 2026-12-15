# Alpha 4 — установщик
Scope: A02-11, автоматическая подготовка хоста Ubuntu 24.04. Исходная база Alpha 3, без изменения IPC/миграций/API кроме версии. Установка платформы 1С из загруженного архива и все варианты баз — согласованный следующий этап, не реализованы. Агент остаётся read-only.

## Проверки
- python -m unittest discover -s tests -t . -v: exit 0, 12 total, 10 PASS, 2 NOT_RUN (Unix socket denied by executor).
- bash -n каждого install.sh/scripts/*.sh: PASS.
- python -m compileall -q app agent migrations: PASS.
- requirements.lock установлены в среде тестирования. Docker CLI/daemon, реальный apt на Ubuntu, systemd, MariaDB, backup/upgrade на ВМ: NOT_RUN (нет целевой ВМ).
- Fake tests: online clean/existing, offline installed/missing, checksum/no pulls, archive excludes secrets.
- Исторический Gate 0A-1: Alpha 3 PASS 11/11, канонические контракты не изменены; полный gate заново не запускался.
- Online installer использует Ubuntu packages; версия пакетов зависит от репозитория. Offline mode требует предустановленных host packages и подготовленных images. Не готовый air gap.
- Не добавляет права на Docker web-контейнеру; только ограниченная IPC-группа. Root-owned host-agent files, dedicated GID, systemd restart. Установка 1С, PostgreSQL и внешние базы не входят в этот выпуск: нужен отдельный контракт privileged operations. 
- Открытые задачи этапов 2/3 остаются в исторических отчётах. Не production-ready.
