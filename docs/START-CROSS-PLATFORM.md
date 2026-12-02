# Запуск RubleGuard на Windows, Linux и macOS

Для демо используйте `python launch.py --demo` (в Windows `py -3 launch.py --demo`). Временные сделки сохраняются только до остановки демо. Для постоянного хранения все три ОС используют PostgreSQL. Это локальная песочница без настоящих денежных переводов.

## Что установить один раз

- Python 3.12 (рекомендуемая версия), Git, Docker с Compose v2.
- Windows 10/11: [Python](https://www.python.org/downloads/windows/) (добавить в PATH), [Git for Windows](https://git-scm.com/download/win), [Docker Desktop](https://www.docker.com/products/docker-desktop/) с WSL 2; открыть Docker Desktop и дождаться запуска.
- Linux: Python 3.12 или совместимый Python 3.11+, пакет venv для своей версии Python, Git и Docker Engine с Compose v2. На Debian/Ubuntu `sudo apt install python3 python3-venv git` устанавливает системную версию Python; Docker устанавливается отдельно по [официальной инструкции](https://docs.docker.com/engine/install/). У пользователя должен быть разрешён доступ к Docker daemon. Не запускайте весь проект от root.
- macOS: Python 3.12, Git, Docker Desktop.
- Если уже имеется отдельная PostgreSQL, можно задать переменную окружения `DATABASE_URL`, и Docker не потребуется.

## Windows (PowerShell)

```powershell
git clone git@github.com:Vyacheslav08G/RubleGuard.git
cd RubleGuard
.\start-windows.cmd
```

Для архива вместо `git clone` распакуйте ZIP и перейдите в каталог RubleGuard. Для запуска также можно дважды нажать `start-windows.cmd` (если возникнет ошибка, запускайте из терминала, чтобы видеть вывод). Не нужно менять ExecutionPolicy PowerShell. Если SSH не настроен, используйте HTTPS с Git Credential Manager, не пароль GitHub.

Для GigaChat: `.\start-windows.cmd --gigachat --workers 2`. Для проверки подключений: `.\start-windows.cmd --check --gigachat`.

## Linux и macOS (терминал)

```sh
git clone git@github.com:Vyacheslav08G/RubleGuard.git
cd RubleGuard
sh start-linux.sh
```

Для GigaChat: `sh start-linux.sh --gigachat --workers 2`. Для проверки: `sh start-linux.sh --check --gigachat`.

## Первый и повторные запуски

Загрузчик создаёт `.venv`, устанавливает зависимости (первый запуск требует интернета), проверяет Docker и поднимает PostgreSQL 16, если не задан DATABASE_URL. Введите выбранный пароль базы (при первом создании) и сохраните его у себя в менеджере паролей. На следующих запусках вводите тот же пароль; пароль существующей базы не изменяется командой Compose. Пароль не виден при вводе и не записывается загрузчиком в файлы. Каждый участник может иметь свою локальную БД. Не используйте пароли личных аккаунтов.

При `--gigachat` введите собственный Authorization Key, не Access Token. Укажите `GIGACHAT_CA_FILE` на доверенный CA при необходимости (PowerShell: `$env:GIGACHAT_CA_FILE = 'C:\certs\trusted-ca.crt'`; Unix: `export GIGACHAT_CA_FILE="$HOME/.rubleguard/russian_trusted_root_ca_pem.crt"`). Сертификат получите из доверенного официального источника, не отключайте TLS. Проверка API и Function Calling при ошибке останавливает запуск; без флага можно работать в детерминированном режиме без LLM. Если GigaChat уже задан через окружение, приложение может использовать его и без флага.

Откройте http://127.0.0.1:8250/ . По умолчанию два worker, опция `--workers 1`–`--workers 4`. Ctrl+C останавливает локальный супервизор; закрытие браузера не останавливает агента. База продолжает работать в Docker, чтобы сохранить данные; остановить её без удаления тома можно `docker compose -f compose.local.yaml stop` (при необходимости сначала задать прежний POSTGRES_PASSWORD). Не используйте `down -v`, если хотите сохранить данные. Если меняете каталог/имя проекта Compose или порт 5433 уже занят, переиспользуйте прежнюю БД через DATABASE_URL, не создавайте дубликат и не удаляйте том.

## Тесты

Windows PowerShell:

```powershell
.\.venv\Scripts\python.exe -X utf8 -m pytest -q
.\.venv\Scripts\python.exe -X utf8 competition.py --require-targets
```

Linux/macOS:

```sh
.venv/bin/python -X utf8 -m pytest -q
.venv/bin/python -X utf8 competition.py --require-targets
```

Для PostgreSQL тестов задайте TEST_DATABASE_URL отдельной тестовой БД. В CI Quality CI проверяет PostgreSQL на Linux; новый Cross-platform Python CI проверяет переносимое ядро, запуск и локальных worker на Windows, Linux, macOS. POSIX-испытание supervisor_smoke.py остаётся Linux/macOS, поскольку использует SIGKILL и группы процессов. Реальный Windows Docker/GigaChat запуск необходимо подтвердить на машине участника; CI ещё не выполнялся. Сайт слушает только loopback: доступ комиссии по интернету требует отдельного безопасного развёртывания.

## Голосовой ввод

В интервью или в лаборатории нажмите **Диктовать**, разрешите доступ к микрофону и скажите «Поставка на сто пятьдесят тысяч рублей, возврат через семь дней». Нажмите **Остановить**, проверьте сумму и срок в поле и отправьте сообщение. Для диктовки ключ GigaChat не требуется. Служба распознавания браузера может использовать сеть.

Для доступа к микрофону откройте RubleGuard в браузере на самом устройстве через HTTPS или по локальному адресу, который напечатал запуск. Если доступ ранее отклонён, проверьте разрешения сайта и микрофона для браузера в настройках устройства. В меню **Другой способ диктовки → Системная диктовка** поле получит фокус. На Mac включите диктовку в системных настройках клавиатуры и выберите **Правка → Начать диктовку**.

При работе через облачный браузер его микрофон может отличаться от микрофона вашего компьютера. Выберите **Скачать голосовой блокнот**, откройте полученный HTML на своём устройстве, надиктуйте текст, нажмите **Скопировать текст** и вставьте его в сделку. В блокноте также доступна системная диктовка.
