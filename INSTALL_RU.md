# Установка, обновление и удаление Dornix Dashboard (редакция для Python 2.7)

[English](INSTALL.md)

Всё ставится в домашнюю папку и не требует sudo. Из дистрибутива берутся
только системные пакеты из шага 1.

- [1. Что нужно системе](#1-что-нужно-системе)
- [2. Установка через install.sh (рекомендуется)](#2-установка-через-installsh-рекомендуется)
- [3. Другие способы: setup.py --user, pip --user, без установки](#3-другие-способы-setuppy---user-pip---user-без-установки)
- [4. Первый запуск и настройки старой версии](#4-первый-запуск-и-настройки-старой-версии)
- [5. Обновление](#5-обновление)
- [6. Полное удаление](#6-полное-удаление)
- [Где что лежит](#где-что-лежит)
- [Почему нет установки через pipx](#почему-нет-установки-через-pipx)

## 1. Что нужно системе

Для Ubuntu 12.04, Linux Mint 13 и других систем того времени:

```bash
sudo apt-get install python2.7 python-tk vlc
# необязательно:
sudo apt-get install python-imaging python-imaging-tk sox xbindkeys curl
```

| Пакет | С какой версией проверено | Для чего |
|---|---|---|
| Python 2.7 с Tk | 2.7.3 (и 2.7.18) | всё |
| VLC / libVLC | 2.0.8 | звук и видео |
| PIL (`python-imaging`) или Pillow | PIL 1.1.7 / Pillow 6.2 | постеры, фото (необязательно) |
| sox, xbindkeys, curl | любые | звук таймеров, глобальные клавиши, запасной HTTPS (необязательно) |

Только здесь нужен sudo, и только потому, что это системные пакеты. Если
sudo у вас нет, попросите администратора компьютера.

Репозитории Ubuntu 12.04 и Mint 13 перенесены в архив; если `apt-get` не
находит пакеты, укажите в `/etc/apt/sources.list` адрес
`http://old-releases.ubuntu.com/ubuntu/`.

## 2. Установка через install.sh (рекомендуется)

Скачайте и распакуйте выпуск (или текущий код) и запустите установщик из
распакованной папки:

```bash
wget -O dornix-dashboard-py27.tar.gz https://github.com/mapletale/dornix-dashboard/archive/refs/heads/py27.tar.gz
tar xzf dornix-dashboard-py27.tar.gz
cd dornix-dashboard-py27
./install.sh
```

(`wget` на таких системах может не справиться с TLS GitHub; тогда скачайте
архив на другом компьютере или через `curl -L -o ...` и перенесите.)

`install.sh` нужны только Python 2.7 и `sh`: без pip, setuptools и сети.
Он

- находит Python 2.7 (выбрать другой: `--python /путь/к/python2.7`),
- предупреждает о недостающих системных пакетах (Tk, VLC, PIL), но не
  останавливается,
- копирует программу в `~/.local/lib/dornix-dashboard/` (обновление
  заменяет её за один шаг),
- создаёт команды `dornix-dashboard`, `dornix-dashboard-recipes`,
  `dornix-dashboard-convert-recipes`, `dornix-dashboard-selftest` в
  `~/.local/bin/`,
- копирует настройки старой распакованной версии, если находит её (см.
  шаг 4).

Параметры:

```bash
./install.sh --menu                    # ещё и добавить в меню приложений
./install.sh --autostart               # ещё и запускать при входе в систему
./install.sh --import ~/старая-папка   # взять настройки из этой старой папки
./install.sh --prefix ~/apps           # ставить в ~/apps вместо ~/.local
```

В Ubuntu 12.04 / Mint 13 папки `~/.local/bin` по умолчанию нет в `PATH`.
Либо запускайте `~/.local/bin/dornix-dashboard`, либо добавьте эту строку
в `~/.profile` и войдите в систему заново:

```bash
PATH="$HOME/.local/bin:$PATH"
```

Проверка:

```bash
~/.local/bin/dornix-dashboard --version
~/.local/bin/dornix-dashboard-selftest     # проверка логики, дисплей не нужен
~/.local/bin/dornix-dashboard --windowed   # первый запуск в окне
```

## 3. Другие способы: setup.py --user, pip --user, без установки

**`setup.py install --user`** работает с тем, что уже есть в системе:
setuptools/distribute любого возраста или просто distutils, если
setuptools нет вовсе:

```bash
python2 setup.py install --user --record ~/.local/share/dornix-dashboard-files.txt
```

Команды попадут в `~/.local/bin`, программа в
`~/.local/lib/python2.7/site-packages/dornix_dashboard`. Сохраните файл
`--record`: в нём список того, что удалять.

**`pip install --user`** с любым pip, который работает на Python 2.7 (с
версии 1.0; ничего не скачивается, программе ничего не нужно из PyPI):

```bash
python2 -m pip install --user .        # pip 1.x: pip install --user .
```

**Без установки:**

```bash
python2 run.py --windowed
```

`run.py` использует те же настройки и файлы, что и установленная копия, и
по-прежнему читает `config_local.py` рядом с собой (как до версии 3.0).

## 4. Первый запуск и настройки старой версии

Первый запуск создаёт `~/.config/dornix-dashboard/config.py`, где все
настройки перечислены, объяснены и закомментированы. Меняйте их на экране
**Настройки** или в любом редакторе; действуют только строки без `#`.

**Переход с версии до 3.0** (программа распакована в папку, запуск через
`python run.py`, настройки в `config_local.py`): `install.sh` ищет
`config_local.py` в папке, откуда его запустили, и в
`~/smart_dashboard_py27`, `~/smart_dashboard`, `~/smart-dashboard` и
`~/dashboard`, и копирует его, если файла настроек ещё нет. Для любой
другой папки:

```bash
dornix-dashboard --import ~/путь/к/старой-папке
```

Команда копирует `config_local.py` в `~/.config/dornix-dashboard/config.py`
(пути относительно старой папки становятся полными), а также старые
`data/` и `library.db` из этой папки. Старая папка не меняется; удалите
её, когда убедитесь, что новая версия работает. Если файл настроек уже
есть, `--import` останавливается; `--import ... --force` заменяет его и
сохраняет прежний как `config.py.bak`.

Версии до 3.0 назывались Smart Dashboard. Их папки
(`~/.config/smart-dashboard`, `~/.local/share/smart-dashboard` и другие)
при первом запуске переименовываются в `dornix-dashboard`, а файлы,
которые они держали в `~/.local/share/smart-dashboard`
(база фильмотеки, таймеры, история, миниатюры, журнал), при первом
запуске переезжают на новые места; в журнале будет «Moved ... -> ...».
Файл, который переместить не удалось, продолжает использоваться там, где
лежит.

## 5. Обновление

Распакуйте новую версию и снова запустите её `install.sh` (с теми же
параметрами, что и раньше). Он заменяет только программу в
`~/.local/lib/dornix-dashboard` и команды; настройки и данные лежат в
других местах и не трогаются.

- Через `setup.py`: `python2 setup.py install --user --record ...` в новой папке.
- Через `pip`: `python2 -m pip install --user --upgrade .` в новой папке.

При первом запуске новой версии добавленные ею настройки дописываются в
конец вашего файла, закомментированными и со значениями по умолчанию, под
заголовком вида `# --- Added by dornix-dashboard 3.1.0 on 2027-01-15 ---`.
Ничего из написанного вами не меняется, а файл в прежнем виде сохраняется
как `config.py.bak-3.1.0`. Отключить: `CONFIG_AUTO_UPGRADE = False` (или
`--no-config-upgrade`).

## 6. Полное удаление

**1. Программа**, установленная через `install.sh`:

```bash
~/.local/lib/dornix-dashboard/uninstall.sh
```

Он удаляет программу, четыре команды, пункты меню и автозапуска, папку
флагов и `~/.dashboard_xbindkeysrc` от старых версий, сначала
останавливает запущенную панель и перечисляет, что оставил. Ставили с
`--prefix DIR`? Добавьте `--prefix DIR`.

Установленная через `setup.py`:

```bash
dornix-dashboard --remove-autostart; dornix-dashboard --remove-menu-entry
xargs -d '\n' rm -f < ~/.local/share/dornix-dashboard-files.txt
rm -rf ~/.local/lib/python2.7/site-packages/dornix_dashboard \
       ~/.local/share/dornix-dashboard-files.txt
```

Установленная через pip:

```bash
dornix-dashboard --remove-autostart; dornix-dashboard --remove-menu-entry
python2 -m pip uninstall dornix-dashboard-py27
rm -rf ~/.local/lib/python2.7/site-packages/dornix_dashboard   # файлы .pyc, которые pip может оставить
```

**2. Ваши настройки и данные** (только если хотите удалить и их:
настройки, рецепты, избранное, список покупок, история просмотра, журнал):

```bash
~/.local/lib/dornix-dashboard/uninstall.sh --purge     # для install.sh; сначала спросит
# или вручную, для любого способа:
rm -rf ~/.config/dornix-dashboard ~/.local/share/dornix-dashboard \
       ~/.local/state/dornix-dashboard ~/.cache/dornix-dashboard
```

Если заданы `XDG_*_HOME`, папки лежат там; `dornix-dashboard --paths` (до
удаления) выводит точный список. Папки, которые вы сами указали в
настройках (`DATA_DIR`, `RECIPES_DIR`...), не трогаются.

**3. Остатки старых версий:** папка, куда была распакована старая версия
(например, `~/smart_dashboard_py27`), если она больше не нужна.

Ваши фильмы, музыка и фото никогда не трогаются.

## Где что лежит

`dornix-dashboard --paths` выводит настоящие пути на вашем компьютере.

| Путь | Что | Кто создаёт | Кто удаляет |
|---|---|---|---|
| `~/.local/lib/dornix-dashboard/` | программа, `uninstall.sh`, `commands.txt` | `install.sh` | `uninstall.sh` |
| `~/.local/lib/python2.7/site-packages/dornix_dashboard*` | программа (способы setup.py и pip) | setup.py / pip | см. шаг 6 |
| `~/.local/bin/dornix-dashboard`, `dornix-dashboard-recipes`, `dornix-dashboard-convert-recipes`, `dornix-dashboard-selftest` | команды | установщик | `uninstall.sh` / pip / файл record |
| `~/.config/dornix-dashboard/config.py` | ваши настройки (`config.py.bak-*`: копии, сделанные обновлениями) | первый запуск, экран «Настройки» | вы |
| `~/.local/share/dornix-dashboard/` | ваши данные: `recipes/`, `announces/`, `plugins/`, `favorites.json`, `shopping.json` | программа | вы или `uninstall.sh --purge` |
| `~/.local/state/dornix-dashboard/` | состояние программы: `library.db`, `timers.json`, `alarms.json`, `streams.json`, `music.json`, `radio.json`, `recipe_samples.json`, `xbindkeysrc`, `dashboard.log` | программа | вы или `uninstall.sh --purge` |
| `~/.cache/dornix-dashboard/thumbs/` | миниатюры постеров (можно удалять) | программа | вы или `uninstall.sh --purge` |
| `$XDG_RUNTIME_DIR/dornix-dashboard/` или `/tmp/dornix-dashboard-USER` | файлы-флаги глобальных клавиш во время работы | программа | выход из сеанса / `uninstall.sh` |
| `~/.config/autostart/dornix-dashboard.desktop` | автозапуск | `--install-autostart`, `install.sh --autostart` | `--remove-autostart`, `uninstall.sh` |
| `~/.local/share/applications/dornix-dashboard.desktop` | пункт меню | `--install-menu-entry`, `install.sh --menu` | `--remove-menu-entry`, `uninstall.sh` |

Ничего не пишется за пределы домашней папки, кроме маленькой папки
флагов `/tmp/dornix-dashboard-USER`, когда не задан `XDG_RUNTIME_DIR`
(Ubuntu 12.04 его задаёт).

## Почему нет установки через pipx

pipx сам написан на Python 3 и создаёт виртуальные окружения Python 3,
поэтому установить программу для Python 2.7 он не может. Через pipx
ставится [редакция для Python 3](https://github.com/mapletale/dornix-dashboard).
Для этой редакции ту же работу делает `install.sh`: программа в отдельной
папке в домашнем каталоге, команды в `~/.local/bin`, чистое удаление.
`pyproject.toml` здесь нет намеренно: версий pip и setuptools, которые его
понимают, для систем с Python 2.7.3 не существует, а обычный `setup.py`
работает со всеми.
