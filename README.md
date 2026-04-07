# EC330-G5u Flasher — OpenWrt 24.10.0

> Портативный GUI-инструмент для установки OpenWrt на **TP-Link EC330-G5u v1**
> через загрузчик Breed. Никакого паяльника, никаких UART-адаптеров —
> только кабель Ethernet, Python и две команды.

![Python](https://img.shields.io/badge/Python-3.11-blue?logo=python)
![Platform](https://img.shields.io/badge/Platform-Windows%2010%2F11-blue?logo=windows)
![OpenWrt](https://img.shields.io/badge/OpenWrt-24.10.0-success?logo=openwrt)
![License](https://img.shields.io/badge/License-MIT-green)

---

## Содержание

- [Характеристики устройства](#характеристики-устройства)
- [Предварительные требования](#предварительные-требования)
- [Структура проекта](#структура-проекта)
- [Быстрый старт](#быстрый-старт)
- [Как работает GUI](#как-работает-gui)
- [Топология сети](#топология-сети)
- [Пошаговое руководство](#пошаговое-руководство)
- [NAND-разметка](#nand-разметка)
- [Особенности реализации](#особенности-реализации)
- [Восстановление](#восстановление)
- [Известные ограничения](#известные-ограничения)
- [Лицензия](#лицензия)

---

## Характеристики устройства

| Параметр | Значение |
|---|---|
| Модель | TP-Link EC330-G5u v1 |
| CPU | MediaTek MT7621A, MIPS 1004Kc, 2 ядра @ 880 MHz |
| RAM | 128 MB DDR3 (Nanya NT5CC64M16GP-DI) |
| Flash | 128 MB NAND |
| Ethernet | 5× 1 Gbit (коммутатор MT7530) |
| Wi-Fi | 2× MediaTek MT7615N — 2.4 GHz (b/g/n, 4×4) + 5 GHz (a/n/ac, 4×4) |
| Стандарт Wi-Fi | AC1900 Dual Band |
| Загрузчик | U-Boot (заменяется на Breed до прошивки) |
| OpenWrt target | `ramips / mt7621` |
| OpenWrt поддержка | с 23.05.0, актуальная: **24.10.0** |

---

## Предварительные требования

| Требование | Описание |
|---|---|
| ОС | Windows 10 / 11 x64 |
| Breed | Уже установлен на роутере (вместо стокового U-Boot) |
| Ethernet | ПК подключён к LAN-порту роутера кабелем |
| Интернет | Нужен только при первом запуске (установка Python) |
| OpenSSH | Встроен в Windows 10+; нужен для Шага 2 (`ssh` в PATH) |
| Файлы прошивки | `initramfs-kernel.bin` и `sysupgrade.bin` (скачать отдельно) |

### Где скачать файлы прошивки

```
https://downloads.openwrt.org/releases/24.10.0/targets/ramips/mt7621/
```

Нужны два файла:
- `openwrt-24.10.0-ramips-mt7621-tplink_ec330-g5u-v1-initramfs-kernel.bin`
- `openwrt-24.10.0-ramips-mt7621-tplink_ec330-g5u-v1-squashfs-sysupgrade.bin`

Положите их в папку `firmware/` рядом с `launcher.bat`.

---

## Структура проекта

```
EC330-Flasher/
├── launcher.bat                    ← точка входа (двойной клик)
├── gui.py                          ← GUI-приложение (tkinter, ~1400 строк)
├── breed_flash_with_bootargs.py    ← Шаг 1: прошивка initramfs через Breed
├── manual_flash.py                 ← Шаг 2: постоянная установка OpenWrt по SSH
├── settings.json                   ← сохранённые настройки (создаётся автоматически)
│
├── firmware/                       ← папка для образов прошивки
│   ├── initramfs-kernel.bin        ← положить сюда (скачать с openwrt.org)
│   ├── sysupgrade.bin              ← положить сюда (скачать с openwrt.org)
│   └── full.bin                    ← полный бэкап NAND (сделать в Breed)
│
├── logs/                           ← автоматические логи каждого запуска
│   └── flasher_YYYY-MM-DD_HH-MM.log
│
└── python/                         ← portable Python 3.11 (скачивается автоматически)
    └── python.exe
```

---

## Быстрый старт

```
1. Скачайте или клонируйте репозиторий
2. Положите initramfs-kernel.bin и sysupgrade.bin в папку firmware/
3. Дважды кликните launcher.bat
   └── При первом запуске: автоустановка Python 3.11 Embeddable (~8 МБ)
4. Следуйте инструкциям в GUI
```

`launcher.bat` при первом запуске автоматически:
1. Скачивает Python 3.11.9 Embeddable (Windows x64)
2. Распаковывает в `python/`
3. Включает `import site` в `._pth` (необходимо для pip)
4. Устанавливает pip + зависимости
5. Запускает `gui.py`

При повторных запусках — сразу открывает GUI.

---

## Как работает GUI

Приложение построено на **tkinter** с тёмной темой [Catppuccin Mocha](https://github.com/catppuccin/catppuccin).

### Архитектура

```
gui.py
 ├── Боковая панель (5 вкладок)
 ├── Основная область (контент активной вкладки)
 └── Консоль (200px, ScrolledText, авто-скролл)
```

Запуск внешних скриптов реализован без блокировки UI:
- GUI патчит константы в скриптах значениями из формы → сохраняет временную копию
- `subprocess.Popen` запускает скрипт с захватом `stdout`
- Отдельный поток читает вывод построчно → кладёт в `queue.Queue`
- `root.after(100, ...)` опрашивает очередь и обновляет консоль + индикаторы шагов

### Вкладки

| Вкладка | Назначение |
|---|---|
| 🔧 Настройки | IP-адреса, пути к файлам, NAND-смещения, bootargs |
| 📦 Шаг 1: initramfs | Прошивка initramfs через Breed Telnet |
| 💾 Шаг 2: OpenWrt | Постоянная установка через SSH |
| 🔄 Восстановление | Диагностика, бэкап, восстановление |
| 📋 О программе | Информация, ссылки |

### Параметризация скриптов

Перед запуском GUI автоматически:
1. Читает `breed_flash_with_bootargs.py` / `manual_flash.py`
2. Заменяет константы в начале файла (`HOST`, `PC_IP`, `INITRAMFS`, etc.) значениями из формы
3. Сохраняет патченую копию в `temp_breed_script.py` / `temp_manual_script.py`
4. Запускает временный скрипт через portable Python

Таким образом оригинальные скрипты **никогда не изменяются**.

---

## Топология сети

```
[Интернет]
    │
[Домашний роутер]  192.168.1.1
    │  (LAN-порт домашнего роутера)
    │
[EC330-G5u — LAN-порт] ←── Ethernet ──► [ПК]
  в режиме Breed: 192.168.1.1              192.168.1.2  ← основной IP
  после Шага 2:   192.168.2.1              192.168.2.2  ← добавить после прошивки
```

> **Важно:** кабель подключать в **LAN-порт** EC330-G5u (LAN1–LAN4), не в WAN.

### Добавить вторичный IP для доступа к роутеру после прошивки

```cmd
netsh interface ip add address "Ethernet" 192.168.2.2 255.255.255.0
```

Удалить, когда больше не нужен:
```cmd
netsh interface ip delete address "Ethernet" 192.168.2.2
```

---

## Пошаговое руководство

### Шаг 0 — Подготовка

1. Убедитесь что на роутере установлен Breed (не стоковый U-Boot)
2. Сделайте **Full Backup** через Breed Web UI (`http://192.168.1.1` → Backup)
3. Сохраните `full.bin` в папку `firmware/`

### Шаг 1 — Прошивка initramfs

1. Выключите роутер
2. Зажмите кнопку **Reset**
3. Включите питание, держите Reset ~5 секунд
4. Отпустите — роутер перейдёт в режим Breed
5. В GUI: вкладка **"Шаг 1"** → нажмите **"⟳ Проверить Breed"** (должно быть зелёное)
6. Нажмите **"▶ Запустить Шаг 1"**

Скрипт `breed_flash_with_bootargs.py` выполнит:
1. Поднимает HTTP-сервер (PC `192.168.1.2:8080`) для раздачи initramfs
2. Подключается к Breed по Telnet (порт 23)
3. Записывает `bootargs` в Breed env и сохраняет (`env save`)
4. Стирает UBI-раздел (44 МБ) — **~3 минуты**
5. Стирает kernel-раздел (4 МБ)
6. Скачивает initramfs в RAM роутера через `wget`
7. Записывает в NAND, загружает
8. Ожидает SSH на `192.168.1.1` (до 3 минут)

**Успех:** `=== SUCCESS: initramfs OpenWrt is running! ===`

### Шаг 2 — Постоянная установка

В GUI: вкладка **"Шаг 2"** → **"⟳ Проверить SSH"** → **"▶ Запустить Шаг 2"**

Скрипт `manual_flash.py` выполнит по SSH:
1. Читает `/proc/mtd` и определяет MTD-устройства
2. Загружает `sysupgrade.bin` в `/tmp/` роутера через stdin pipe
3. Извлекает `kernel` и `root.squashfs` из TAR-архива
4. Определяет вложенный uImage (двойная обёртка `FIRMWARE → KERNEL`)
5. Записывает kernel в MTD5 через `mtd write`
6. Форматирует UBI на MTD12, монтирует
7. Создаёт volume `rootfs` (static, squashfs), записывает образ
8. Создаёт volume `rootfs_data` (dynamic, UBIFS) — overlay
9. Пишет в overlay первый скрипт запуска (`/etc/uci-defaults/99-ec330-setup`)
10. Перезагружает роутер
11. Ожидает SSH на `192.168.2.1` (до 3 минут)

**После первой загрузки** `uci-defaults` автоматически:
- Устанавливает LAN IP = `192.168.2.1`
- Открывает firewall INPUT (ACCEPT) — SSH работает
- Устанавливает пароль root = `openwrt`

**Успех:** `=== OpenWrt permanently installed on EC330-G5u! ===`

### Подключение после установки

```cmd
ssh -b 192.168.2.2 root@192.168.2.1
```

> Флаг `-b 192.168.2.2` обязателен на Windows — без него трафик может пойти через Wi-Fi на домашний роутер.

Веб-интерфейс LuCI: `http://192.168.2.1`

### Действия после установки

```bash
# Обязательно сменить пароль!
passwd root

# Ужесточить firewall после настройки
uci set firewall.@defaults[0].input='REJECT'
uci commit firewall
/etc/init.d/firewall restart

# Обновить список пакетов
opkg update
```

---

## NAND-разметка

EC330-G5u использует **128 МБ NAND Flash**. При наличии Breed разметка выглядит так:

| MTD | Имя | Адрес | Размер | Назначение |
|-----|-----|-------|--------|------------|
| mtd0 | spi0.0 | — | 128 МБ | Весь чип |
| mtd1 | u-boot | 0x000000 | 512 КБ | Загрузчик (Breed) |
| mtd2 | u-boot-extra | — | 512 КБ | Резерв загрузчика |
| mtd3 | factory | — | 128 КБ | Wi-Fi калибровка (EEPROM) |
| mtd4 | config | — | 128 КБ | Конфигурация |
| **mtd5** | **kernel** | **0x400000** | **4 МБ** | **Ядро Linux** |
| mtd6 | ubi-os0 | 0x800000 | 44 МБ | UBI раздел 1 |
| mtd7 | ubi-os1 | — | 44 МБ | UBI раздел 2 (зеркало) |
| mtd8 | userfs | — | 16 МБ | Пользовательское хранилище |
| mtd9 | u-boot-env | — | 4 МБ | Переменные U-Boot |
| **mtd12** | **ubi** | — | **60 МБ** | **Конкатенация: ubi-os0 + userfs** |

> `mtd12` — виртуальное устройство, конкатенация mtd6 + mtd8.
> OpenWrt монтирует через параметр ядра `ubi.mtd=ubi` → `/dev/mtd12`.

**UBI volumes после установки OpenWrt:**

| Volume | Тип | Размер | Назначение |
|--------|-----|--------|------------|
| `ubi0_0` (rootfs) | static | ~4.5 МБ | Squashfs rootfs |
| `ubi0_1` (rootfs_data) | dynamic | ~55 МБ | UBIFS overlay (записываемые файлы) |

---

## Особенности реализации

### Двойная обёртка uImage

Kernel в `sysupgrade.bin` упакован в двойной uImage:

```
[outer: FIRMWARE uImage, type=5]
  [inner: KERNEL  uImage, type=1]  ← offset +64 bytes
    [сжатое ядро Linux]
```

Запись outer-образа напрямую в MTD вызывает kernel panic при загрузке.
`manual_flash.py` обнаруживает вложенность по magic `27051956` на offset +64
и автоматически извлекает inner-образ:

```bash
dd if=/tmp/kernel bs=1 skip=64 of=/tmp/kernel_inner
```

### OverlayFS структура (OpenWrt 24.10)

OpenWrt использует fstools для монтирования:

```
/dev/ubi0_1   →  /overlay          (UBIFS, rwfs)
overlayfs     →  /                 (lowerdir=squashfs, upperdir=/overlay/upper, workdir=/overlay/work)
```

Чтобы файлы появились в живой системе, они должны быть в `/overlay/upper/`, а не в `/overlay/`.
При записи из initramfs: `/mnt/overlay/upper/etc/...`

### ARP-конфликт

Если EC330 и домашний роутер оба на `192.168.1.1` — ARP-кэш Windows определяет, к кому придёт соединение. SSH может попасть не на тот хост.

**Решение:** скрипт по умолчанию переводит EC330 на `192.168.2.1`, а ПК обращается к нему через вторичный IP `192.168.2.2`.

### HTTP-сервер для Breed

`breed_flash_with_bootargs.py` поднимает простой HTTP-сервер на порту 8080. Обработчик возвращает содержимое `initramfs-kernel.bin` на **любой** GET-запрос — имя файла в URL не имеет значения.

---

## Восстановление

### Если OpenWrt не загружается — вернуться в Breed

1. Выключить роутер
2. Зажать Reset, включить питание, держать ~5 секунд
3. Открыть `http://192.168.1.1` → Breed Web UI
4. **Firmware Update** → загрузить `full.bin` (предварительно сохранённый бэкап)

### Проверить, жив ли роутер

```python
# Порт 23 открыт = роутер в Breed
python -c "import socket; s=socket.socket(); s.settimeout(3); print('BREED' if not s.connect_ex(('192.168.1.1',23)) else 'OFFLINE')"
```

### Повторить прошивку

Если Breed доступен — просто запустите Шаг 1 и Шаг 2 заново через GUI.

---

## Известные ограничения

| Ограничение | Описание |
|---|---|
| Windows only | Скрипты используют `ipconfig`, `ping -n`, `netsh` — Linux/macOS не поддерживаются |
| Требует system `ssh` | `manual_flash.py` вызывает системный бинарник `ssh`; Windows 10+ включает OpenSSH по умолчанию |
| Breed обязателен | Стоковый U-Boot TP-Link не имеет Telnet-консоли; замена на Breed описана в [Keenetic Ported Wiki](https://keen-prt.github.io/wiki/guides/TP-Link-EC330-G5u) |
| `TAR_PREFIX` захардкожен | Имя файла внутри sysupgrade TAR (`sysupgrade-tplink_ec330-g5u-v1`) не параметризируется из GUI |
| Один активный процесс | GUI позволяет запускать только один шаг одновременно |

---

## Зависимости

| Компонент | Версия | Назначение |
|---|---|---|
| Python | 3.11.9 | Portable embeddable (скачивается автоматически) |
| tkinter | встроен | GUI |
| paramiko | latest | SSH (устанавливается launcher.bat; в текущей версии скриптов не используется — зарезервировано) |

> **Примечание:** `manual_flash.py` использует системный бинарник `ssh` (subprocess),
> а не paramiko. Зависимость paramiko сохранена для возможного расширения.

---

## Ссылки

- [OpenWrt Wiki: TP-Link EC330-G5u v1](https://openwrt.org/toh/tp-link/ec330-g5u)
- [OpenWrt Downloads: ramips/mt7621](https://downloads.openwrt.org/releases/24.10.0/targets/ramips/mt7621/)
- [Breed Bootloader](https://breed.hackpascal.net/)
- [Keenetic Ported Wiki: EC330-G5u](https://keen-prt.github.io/wiki/guides/TP-Link-EC330-G5u)

---

## Лицензия

MIT License — используйте, изменяйте, распространяйте свободно.

> **Предупреждение:** прошивка роутера сопряжена с риском потери данных и превращения
> устройства в "кирпич". Авторы не несут ответственности за ущерб, вызванный использованием
> данного инструмента. Всегда делайте полный бэкап через Breed перед любыми изменениями.
