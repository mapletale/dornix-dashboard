# Установка, обновление и удаление Dornix Dashboard

[English](INSTALL.md)

Dornix Dashboard ставится как любая программа командной строки: в
домашнюю папку, без sudo. Из пакетов дистрибутива берутся только
системные части, которыми она пользуется: Tk и проигрыватель VLC.

- [1. Что нужно системе](#1-что-нужно-системе)
- [2. Установка через pipx (рекомендуется)](#2-установка-через-pipx-рекомендуется)
- [3. Другие способы](#3-другие-способы)
- [4. Первый запуск и настройки старой версии](#4-первый-запуск-и-настройки-старой-версии)
- [5. Обновление](#5-обновление)
- [6. Полное удаление](#6-полное-удаление)
- [Где что лежит](#где-что-лежит)

## 1. Что нужно системе

| | Debian, Ubuntu, Mint, Raspberry Pi OS | Fedora | Windows | macOS |
|---|---|---|---|---|
| Python 3.9+ с Tk | `sudo apt install python3 python3-tk` | `sudo dnf install python3-tkinter` | [python.org](https://www.python.org/downloads/) (Tk внутри) | установщик с python.org или `brew install python-tk` |
| VLC 3.x | `sudo apt install vlc` | `sudo dnf install vlc` (на старых Fedora из RPM Fusion) | [videolan.org](https://www.videolan.org/vlc/), той же разрядности, что Python | videolan.org |
| pipx | `sudo apt install pipx` | `sudo dnf install pipx` | `py -m pip install --user pipx` | `brew install pipx` |
| по желанию | `sudo apt install ffmpeg sox xbindkeys` | `sudo dnf install ffmpeg sox xbindkeys` | | `brew install ffmpeg sox` |

Только здесь нужен sudo, и только потому, что ставятся системные пакеты.
Если sudo у вас нет, попросите администратора поставить `python3-tk` и
`vlc`; самой программе он не нужен никогда.

После установки pipx один раз выполните `pipx ensurepath` и откройте
новый терминал, чтобы `~/.local/bin` попал в `PATH`.

## 2. Установка через pipx (рекомендуется)

pipx ставит программу в отдельное виртуальное окружение в домашней папке,
а команды кладёт в `~/.local/bin`. Системный Python он не трогает.

С GitHub:

```bash
pipx install git+https://github.com/mapletale/dornix-dashboard.git
```

Из скачанной копии (архив релиза или `git clone`):

```bash
cd dornix-dashboard
pipx install .
```

С дополнительными частями (постеры и фото, календарь, мультимедийные
клавиши):

```bash
pipx install ".[all]"                    # из скачанной копии
pipx inject dornix-dashboard Pillow        # или добавить потом
```

Проверка:

```bash
dornix-dashboard --version
dornix-dashboard-selftest     # проверка логики, экран не нужен
dornix-dashboard --windowed   # первый запуск, в окне
```

Какие команды появятся:

| Команда | Что делает |
|---|---|
| `dornix-dashboard` | сама программа (`--help` покажет ключи) |
| `dornix-dashboard-recipes` | редактор рецептов в терминале, удобно по SSH |
| `dornix-dashboard-convert-recipes` | переводит старые текстовые рецепты в JSON |
| `dornix-dashboard-selftest` | проверяет установку без экрана |

Встраивание в рабочий стол (оба файла в домашней папке):

```bash
dornix-dashboard --install-menu-entry   # меню приложений
dornix-dashboard --install-autostart    # запуск при входе в систему
```

## 3. Другие способы

**pip в виртуальное окружение** (без pipx):

```bash
python3 -m venv ~/.local/share/dornix-dashboard-venv
~/.local/share/dornix-dashboard-venv/bin/pip install "dornix-dashboard[images] @ git+https://github.com/mapletale/dornix-dashboard.git"
~/.local/share/dornix-dashboard-venv/bin/dornix-dashboard
```

В Linux окружение создавайте из системного Python (того, где есть Tk).

**pip --user** работает там, где дистрибутив это разрешает (новые Debian
и Ubuntu отвечают «externally-managed-environment»; там используйте pipx):

```bash
python3 -m pip install --user .
```

**Без установки** (попробовать или для разработки):

```bash
git clone https://github.com/mapletale/dornix-dashboard.git
cd dornix-dashboard
python3 run.py --windowed
```

`run.py` читает те же настройки и хранит файлы там же, где установленная
копия; кроме того, он по-прежнему читает `config_local.py` рядом с собой,
как версии до 3.0.

**Windows**: поставьте Python с python.org (галочка «Add to PATH») и VLC
(64-битный), затем в терминале `py -m pip install --user pipx`,
`py -m pipx ensurepath`, откройте новый терминал и выполните
`pipx install .` в распакованной папке. Если VLC не установлен, распакуйте
его сборку «zip» в `%LOCALAPPDATA%\dornix-dashboard\vlc`, чтобы появился
файл `vlc\libvlc.dll`.

## 4. Первый запуск и настройки старой версии

Первый запуск создаёт файл настроек `~/.config/dornix-dashboard/config.py`
со всеми настройками, пояснениями, закомментированными. Меняйте их на
экране **«Настройки»** или в любом редакторе; учитываются только строки
без `#`.

**Если у вас версия до 3.0** (распакована в папку, запускается
`python run.py`, настройки в `config_local.py`):

```bash
dornix-dashboard --import ~/smart_dashboard
```

Команда копирует `config_local.py` в `~/.config/dornix-dashboard/config.py`
(пути, заданные относительно старой папки, становятся полными) и копирует
из этой папки старые `data/` и `library.db`. В старой папке ничего не
меняется; удалите её сами, когда новая версия заработает. Если файл
настроек уже есть, `--import` остановится и скажет об этом;
`--import ... --force` заменит его, а прежний сохранит как `config.py.bak`.

Версии до 3.0 назывались Smart Dashboard. Их папки
(`~/.config/smart-dashboard`, `~/.local/share/smart-dashboard` и другие)
при первом запуске переименовываются в `dornix-dashboard`, а файлы,
которые они держали в `~/.local/share/smart-dashboard`
(база видеотеки, таймеры, история, миниатюры, журнал), при первом запуске
сами переезжают на новые места; строка журнала «Moved ... -> ...»
говорит, что перенесено. Если перенести нельзя (другой диск, нет прав),
файл остаётся и используется на старом месте.

## 5. Обновление

```bash
pipx upgrade dornix-dashboard                 # если ставили с GitHub
pipx install --force .                       # если из скачанной копии: в папке новой копии
pipx install --force git+https://github.com/mapletale/dornix-dashboard.git@v3.1.0   # конкретная версия
```

Настройки, рецепты, избранное, видеотека и журнал лежат вне папки
программы, поэтому обновление их не трогает. При первом запуске новой
версии:

- настройки, которые она добавила, дописываются в конец вашего файла
  закомментированными, со значениями по умолчанию, под заголовком вида
  `# --- Added by dornix-dashboard 3.1.0 on 2027-01-15 ---`; ваши строки не
  меняются;
- копия файла до изменения сохраняется как `config.py.bak-3.1.0`;
- `CONFIG_AUTO_UPGRADE = False` в файле (или ключ `--no-config-upgrade`)
  это отключает.

Копия из git обновляется `git pull`.

## 6. Полное удаление

**1. Программа и её команды:**

```bash
dornix-dashboard --remove-autostart       # если устанавливали
dornix-dashboard --remove-menu-entry
pipx uninstall dornix-dashboard
```

**2. Ваши настройки и данные** (только если они тоже не нужны: удалятся
настройки, рецепты, избранное, список покупок, история просмотра и журнал):

```bash
rm -rf ~/.config/dornix-dashboard \
       ~/.local/share/dornix-dashboard \
       ~/.local/state/dornix-dashboard \
       ~/.cache/dornix-dashboard
```

Если у вас заданы `XDG_CONFIG_HOME`, `XDG_DATA_HOME`, `XDG_STATE_HOME`
или `XDG_CACHE_HOME`, папки лежат там; точный список печатает
`dornix-dashboard --paths` (запустите до удаления). Папки, которые вы
сами указали в настройках (`DATA_DIR`, `RECIPES_DIR`...), ваши, и в
список они не входят.

**3. Остатки старых версий** (если были):

```bash
rm -f ~/.dashboard_xbindkeysrc                 # глобальные клавиши, версии до 3.0
rm -rf ~/smart_dashboard                       # папка, куда была распакована старая версия
```

Ваши фильмы, музыку и фотографии ничто из этого не трогает.

## Где что лежит

Linux и другие системы с XDG (`dornix-dashboard --paths` печатает
настоящие пути на вашей машине):

| Путь | Что там | Кто создаёт | Кто удаляет |
|---|---|---|---|
| `~/.local/share/pipx/venvs/dornix-dashboard/` | программа и её окружение Python (pipx до 1.3: `~/.local/pipx/venvs/`) | pipx | `pipx uninstall` |
| `~/.local/bin/dornix-dashboard`, `dornix-dashboard-recipes`, `dornix-dashboard-convert-recipes`, `dornix-dashboard-selftest` | команды | pipx | `pipx uninstall` |
| `~/.config/dornix-dashboard/config.py` | ваши настройки (`config.py.bak-*`: копии перед обновлениями) | первый запуск, экран «Настройки» | вы |
| `~/.local/share/dornix-dashboard/` | ваши данные: `recipes/`, `announces/`, `plugins/`, `favorites.json`, `shopping.json`, по желанию `vlc/` | программа | вы |
| `~/.local/state/dornix-dashboard/` | состояние программы: `library.db` (видеотека и история просмотра), `timers.json`, `alarms.json`, `streams.json`, `music.json`, `radio.json`, `recipe_samples.json`, `media_servers.json`, `xbindkeysrc`, `dashboard.log` | программа | вы |
| `~/.cache/dornix-dashboard/thumbs/` | миниатюры постеров, создаются заново | программа | вы (можно удалить в любой момент) |
| `$XDG_RUNTIME_DIR/dornix-dashboard/` (или `/tmp/dornix-dashboard-ИМЯ`) | файлы-флажки глобальных клавиш, пока программа работает | программа | система при выходе |
| `~/.config/autostart/dornix-dashboard.desktop` | автозапуск | `--install-autostart` | `--remove-autostart` |
| `~/.local/share/applications/dornix-dashboard.desktop` | пункт меню приложений | `--install-menu-entry` | `--remove-menu-entry` |
| `~/.local/state/pipx/`, `~/.cache/pipx/` | журнал и кэш самого pipx | pipx | pipx или вы |

Windows: настройки в `%APPDATA%\dornix-dashboard\`, данные в
`%LOCALAPPDATA%\dornix-dashboard\` (состояние в его `state\`, миниатюры в
`cache\`), автозапуск в папке «Автозагрузка» (`dornix-dashboard.cmd`).
macOS: `~/Library/Application Support/dornix-dashboard/` (состояние в
`state/`), миниатюры в `~/Library/Caches/dornix-dashboard/`, автозапуск в
`~/Library/LaunchAgents/org.dornix-dashboard.plist`.

За пределы домашней папки ничего не пишется, кроме временных файлов, которые
pip использует при сборке пакета (во временной папке системы, удаляются
после), и, если `XDG_RUNTIME_DIR` не задан, маленькой папки флажков
`/tmp/dornix-dashboard-ИМЯ`.
