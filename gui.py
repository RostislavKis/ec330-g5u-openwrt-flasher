# -*- coding: utf-8 -*-
"""
EC330-G5u Flasher GUI — OpenWrt 24.10.0
Портативное приложение для прошивки TP-Link EC330-G5u v1
"""
import tkinter as tk
from tkinter import ttk, filedialog, scrolledtext, messagebox
import threading
import queue
import subprocess
import socket
import json
import sys
import os
import re
import time
import webbrowser
import datetime
import pathlib

# ─── Пути ──────────────────────────────────────────────────────────────────────
BASE_DIR = pathlib.Path(__file__).resolve().parent
SETTINGS_FILE = BASE_DIR / "settings.json"
FIRMWARE_DIR = BASE_DIR / "firmware"
LOGS_DIR = BASE_DIR / "logs"

# Создаём директории при запуске
FIRMWARE_DIR.mkdir(exist_ok=True)
LOGS_DIR.mkdir(exist_ok=True)

# Python-интерпретатор
_embedded_py = BASE_DIR / "python" / "python.exe"
PYTHON_EXE = str(_embedded_py) if _embedded_py.exists() else sys.executable

# ─── Цветовая схема Catppuccin Mocha ───────────────────────────────────────────
C = {
    "bg":        "#1e1e2e",
    "bg2":       "#181825",
    "bg3":       "#313244",
    "fg":        "#cdd6f4",
    "fg2":       "#a6adc8",
    "accent":    "#89b4fa",
    "green":     "#a6e3a1",
    "red":       "#f38ba8",
    "yellow":    "#f9e2af",
    "surface0":  "#313244",
    "surface1":  "#45475a",
    "mantle":    "#181825",
    "overlay0":  "#6c7086",
    "console_bg":"#11111b",
}

# ─── Подсказки ─────────────────────────────────────────────────────────────────
TOOLTIPS = {
    "router_ip":   "IP-адрес роутера в режиме Breed.\nПо умолчанию: 192.168.1.1\nПроверить: ping 192.168.1.1 в cmd",
    "pc_ip":       "IP вашего ПК подключённого кабелем к роутеру.\nДолжен быть в подсети 192.168.1.x\nНайти: ipconfig в командной строке",
    "http_port":   "Порт HTTP-сервера для раздачи initramfs роутеру.\nПо умолчанию 8080. Менять если порт занят.",
    "new_lan_ip":  "LAN IP роутера после установки OpenWrt.\n192.168.2.1 чтобы не конфликтовать с домашним роутером на 192.168.1.1",
    "pc_lan_ip2":  "Второй IP вашего ПК для доступа к роутеру после прошивки.\nДолжен быть в подсети нового LAN роутера (192.168.2.x)",
    "initramfs":   "Временный образ ОС для подготовки NAND.\nФайл: openwrt-24.10.0-...-initramfs-kernel.bin\nСкачать с: downloads.openwrt.org",
    "sysupgrade":  "Финальный образ OpenWrt.\nФайл: openwrt-24.10.0-...-squashfs-sysupgrade.bin",
    "backup":      "Полный дамп NAND-памяти роутера.\nРекомендуется сделать перед прошивкой.",
    "bootargs":    "Параметры ядра Linux.\nНЕ МЕНЯТЬ без необходимости.",
    "root_pass":   (
        "Пароль root после установки OpenWrt.\n"
        "ОБЯЗАТЕЛЬНО смените после первой загрузки!\n"
        "Допустимые символы: буквы, цифры, дефис, подчёркивание.\n"
        "Одинарные кавычки ' в пароле НЕ поддерживаются."
    ),
}

# ─── Настройки по умолчанию ────────────────────────────────────────────────────
DEFAULT_SETTINGS = {
    "router_ip":    "192.168.1.1",
    "pc_ip":        "192.168.1.2",
    "http_port":    "8080",
    "new_lan_ip":   "192.168.2.1",
    "pc_lan_ip2":   "192.168.2.2",
    "initramfs":    str(FIRMWARE_DIR / "initramfs-kernel.bin"),
    "sysupgrade":   str(FIRMWARE_DIR / "sysupgrade.bin"),
    "backup":       str(FIRMWARE_DIR / "full.bin"),
    "nand_kernel_addr":  "0x400000",
    "nand_kernel_size":  "0x400000",
    "nand_ubi_addr":     "0x800000",
    "nand_ubi_size":     "0x2C00000",
    "bootargs":          "console=ttyS0,115200 ubi.mtd=ubi root=/dev/ubiblock0_0 rootfstype=squashfs rootwait",
    "tar_prefix":        "sysupgrade-tplink_ec330-g5u-v1",
    "root_pass":         "openwrt",
}


# ═══════════════════════════════════════════════════════════════════════════════
# Вспомогательные виджеты
# ═══════════════════════════════════════════════════════════════════════════════

class Tooltip:
    """Всплывающая подсказка для кнопки [?]."""
    def __init__(self, widget, text):
        self.widget = widget
        self.text = text
        self.tip_window = None
        widget.bind("<Enter>", self.show)
        widget.bind("<Leave>", self.hide)

    def show(self, event=None):
        if self.tip_window:
            return
        x = self.widget.winfo_rootx() + 28
        y = self.widget.winfo_rooty() + self.widget.winfo_height() + 4
        self.tip_window = tw = tk.Toplevel(self.widget)
        tw.wm_overrideredirect(True)
        tw.wm_geometry(f"+{x}+{y}")
        tw.attributes("-topmost", True)
        lbl = tk.Label(
            tw, text=self.text, justify="left",
            background="#2a2a3c", foreground=C["fg"],
            relief="solid", borderwidth=1,
            font=("Segoe UI", 9), padx=8, pady=6,
            wraplength=300,
        )
        lbl.pack()

    def hide(self, event=None):
        if self.tip_window:
            self.tip_window.destroy()
            self.tip_window = None


class CollapsibleFrame(tk.Frame):
    """Сворачиваемый фрейм с кнопкой-заголовком."""
    def __init__(self, parent, title, **kwargs):
        super().__init__(parent, bg=C["bg"], **kwargs)
        self._expanded = False

        self.toggle_btn = tk.Button(
            self, text=f"▶ {title}",
            bg=C["surface0"], fg=C["fg2"],
            activebackground=C["surface1"], activeforeground=C["fg"],
            relief="flat", anchor="w",
            font=("Segoe UI", 9, "bold"),
            cursor="hand2",
            command=self._toggle,
        )
        self.toggle_btn.pack(fill="x", pady=(4, 0))

        self.inner = tk.Frame(self, bg=C["bg"])

    def _toggle(self):
        self._expanded = not self._expanded
        title = self.toggle_btn.cget("text")[2:]  # убираем ▶/▼
        if self._expanded:
            self.toggle_btn.config(text=f"▼ {title}")
            self.inner.pack(fill="x", padx=4)
        else:
            self.toggle_btn.config(text=f"▶ {title}")
            self.inner.pack_forget()


def make_label_entry(parent, label_text, default="", width=40, row=0, col=0):
    """Возвращает (Label, StringVar, Entry) в сетке."""
    lbl = tk.Label(parent, text=label_text, bg=C["bg"], fg=C["fg2"],
                   font=("Segoe UI", 9), anchor="w")
    lbl.grid(row=row, column=col, sticky="w", padx=(0, 8), pady=3)
    var = tk.StringVar(value=default)
    entry = tk.Entry(parent, textvariable=var, width=width,
                     bg=C["surface0"], fg=C["fg"], insertbackground=C["fg"],
                     relief="flat", font=("Segoe UI", 9))
    entry.grid(row=row, column=col + 1, sticky="ew", pady=3)
    return lbl, var, entry


def tip_button(parent, key):
    """Маленькая кнопка [?] с подсказкой."""
    btn = tk.Button(parent, text="?", width=2,
                    bg=C["surface1"], fg=C["overlay0"],
                    activebackground=C["surface1"], activeforeground=C["accent"],
                    relief="flat", font=("Segoe UI", 8), cursor="hand2")
    Tooltip(btn, TOOLTIPS.get(key, ""))
    return btn


def section_label(parent, text):
    lbl = tk.Label(parent, text=text, bg=C["bg"], fg=C["accent"],
                   font=("Segoe UI", 10, "bold"), anchor="w")
    lbl.pack(fill="x", pady=(10, 4))
    return lbl


def sep(parent):
    f = tk.Frame(parent, bg=C["surface0"], height=1)
    f.pack(fill="x", pady=4)


def styled_button(parent, text, command=None, width=None, color=None):
    kw = dict(
        text=text,
        bg=color or C["accent"],
        fg=C["bg"],
        activebackground=C["surface1"],
        activeforeground=C["fg"],
        relief="flat",
        font=("Segoe UI", 9, "bold"),
        cursor="hand2",
        padx=10, pady=4,
    )
    if width:
        kw["width"] = width
    if command:
        kw["command"] = command
    return tk.Button(parent, **kw)


# ═══════════════════════════════════════════════════════════════════════════════
# Шаги прогресса
# ═══════════════════════════════════════════════════════════════════════════════

STEP_PENDING = "⬜"
STEP_RUNNING = "🔄"
STEP_DONE    = "✅"
STEP_ERROR   = "❌"

STEP1_LABELS = [
    "Запуск HTTP-сервера",
    "Подключение к Breed (Telnet)",
    "Запись bootargs в Breed env",
    "Стирание ubi-os0 (~3 мин)",
    "Стирание kernel-раздела",
    "Загрузка initramfs в память роутера",
    "Запись initramfs в NAND",
    "Загрузка initramfs",
    "Ожидание SSH (до 3 мин)",
]

STEP2_LABELS = [
    "Подключение по SSH к initramfs",
    "Загрузка sysupgrade.bin на роутер",
    "Извлечение kernel и rootfs",
    "Определение вложенного uImage",
    "Запись kernel в MTD5",
    "Форматирование UBI на MTD12",
    "Создание UBI volume rootfs",
    "Запись rootfs squashfs",
    "Создание rootfs_data overlay",
    "Запись настроек сети (192.168.2.1)",
    "Перезагрузка роутера",
    "Ожидание SSH на 192.168.2.1",
]


class StepWidget(tk.Frame):
    """Строка шага с иконкой и текстом."""
    def __init__(self, parent, text):
        super().__init__(parent, bg=C["bg"])
        self.icon_var = tk.StringVar(value=STEP_PENDING)
        self.icon_lbl = tk.Label(self, textvariable=self.icon_var,
                                 bg=C["bg"], fg=C["fg"], font=("Segoe UI", 10), width=2)
        self.icon_lbl.pack(side="left")
        self.text_lbl = tk.Label(self, text=text,
                                 bg=C["bg"], fg=C["fg2"], font=("Segoe UI", 9), anchor="w")
        self.text_lbl.pack(side="left", fill="x", expand=True, padx=(4, 0))
        self.pack(fill="x", pady=1)

    def set_state(self, state):
        icons = {
            "pending": (STEP_PENDING, C["fg2"]),
            "running": (STEP_RUNNING, C["yellow"]),
            "done":    (STEP_DONE,    C["green"]),
            "error":   (STEP_ERROR,   C["red"]),
        }
        icon, color = icons.get(state, (STEP_PENDING, C["fg2"]))
        self.icon_var.set(icon)
        self.text_lbl.config(fg=color)


# ═══════════════════════════════════════════════════════════════════════════════
# Главное приложение
# ═══════════════════════════════════════════════════════════════════════════════

class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("EC330-G5u Flasher — OpenWrt 24.10.0")
        self.geometry("900x700")
        self.minsize(900, 700)
        self.configure(bg=C["bg"])

        # Лог-файл
        ts = datetime.datetime.now().strftime("%Y-%m-%d_%H-%M")
        self.log_file = LOGS_DIR / f"flasher_{ts}.log"

        # Очереди вывода
        self.out_queue: queue.Queue = queue.Queue()

        # Процессы
        self.active_proc = None
        self.active_thread = None

        # Переменные настроек
        self._build_vars()

        # UI
        self._build_ui()

        # Загрузка настроек
        self._load_settings()

        # Опрос очереди
        self._poll_output()

    # ─── Переменные ────────────────────────────────────────────────────────────
    def _build_vars(self):
        d = DEFAULT_SETTINGS
        self.v_router_ip   = tk.StringVar(value=d["router_ip"])
        self.v_pc_ip       = tk.StringVar(value=d["pc_ip"])
        self.v_http_port   = tk.StringVar(value=d["http_port"])
        self.v_new_lan_ip  = tk.StringVar(value=d["new_lan_ip"])
        self.v_pc_lan_ip2  = tk.StringVar(value=d["pc_lan_ip2"])
        self.v_initramfs   = tk.StringVar(value=d["initramfs"])
        self.v_sysupgrade  = tk.StringVar(value=d["sysupgrade"])
        self.v_backup      = tk.StringVar(value=d["backup"])
        self.v_nand_kaddr  = tk.StringVar(value=d["nand_kernel_addr"])
        self.v_nand_ksize  = tk.StringVar(value=d["nand_kernel_size"])
        self.v_nand_uaddr  = tk.StringVar(value=d["nand_ubi_addr"])
        self.v_nand_usize  = tk.StringVar(value=d["nand_ubi_size"])
        self.v_bootargs    = tk.StringVar(value=d["bootargs"])
        self.v_tar_prefix  = tk.StringVar(value=d["tar_prefix"])
        self.v_root_pass   = tk.StringVar(value=d["root_pass"])

    # ─── Построение UI ─────────────────────────────────────────────────────────
    def _build_ui(self):
        # Основной контейнер
        main = tk.Frame(self, bg=C["bg"])
        main.pack(fill="both", expand=True)

        # Левая панель (табы)
        sidebar = tk.Frame(main, bg=C["mantle"], width=180)
        sidebar.pack(side="left", fill="y")
        sidebar.pack_propagate(False)

        tk.Label(sidebar, text="EC330-G5u\nFlasher",
                 bg=C["mantle"], fg=C["accent"],
                 font=("Segoe UI", 11, "bold")).pack(pady=(16, 8))
        sep_f = tk.Frame(sidebar, bg=C["surface0"], height=1)
        sep_f.pack(fill="x", padx=10, pady=4)

        # Правая область
        self.content = tk.Frame(main, bg=C["bg"])
        self.content.pack(side="left", fill="both", expand=True)

        # Консоль внизу
        self._build_console()

        # Вкладки
        self.tab_frames: dict[str, tk.Frame] = {}
        self.tab_btns: dict[str, tk.Button] = {}
        tabs = [
            ("settings",  "🔧 Настройки"),
            ("step1",     "📦 Шаг 1: initramfs"),
            ("step2",     "💾 Шаг 2: OpenWrt"),
            ("recovery",  "🔄 Восстановление"),
            ("about",     "📋 О программе"),
        ]
        for key, label in tabs:
            btn = tk.Button(
                sidebar, text=label, anchor="w",
                bg=C["mantle"], fg=C["fg2"],
                activebackground=C["surface0"], activeforeground=C["fg"],
                relief="flat", font=("Segoe UI", 9),
                padx=12, pady=8, cursor="hand2",
                command=lambda k=key: self._show_tab(k),
            )
            btn.pack(fill="x")
            self.tab_btns[key] = btn

            frame = tk.Frame(self.content, bg=C["bg"])
            self.tab_frames[key] = frame

        # Строим вкладки
        self._build_tab_settings()
        self._build_tab_step1()
        self._build_tab_step2()
        self._build_tab_recovery()
        self._build_tab_about()

        # Показываем первую вкладку
        self._show_tab("settings")

    def _show_tab(self, key):
        for k, f in self.tab_frames.items():
            f.pack_forget()
        for k, b in self.tab_btns.items():
            b.config(bg=C["mantle"], fg=C["fg2"])
        self.tab_frames[key].pack(fill="both", expand=True, padx=16, pady=12)
        self.tab_btns[key].config(bg=C["surface0"], fg=C["accent"])

    # ─── Консоль ────────────────────────────────────────────────────────────────
    def _build_console(self):
        frame = tk.Frame(self.content, bg=C["bg2"], height=200)
        frame.pack(side="bottom", fill="x")
        frame.pack_propagate(False)

        hdr = tk.Frame(frame, bg=C["bg2"])
        hdr.pack(fill="x", padx=8, pady=(4, 0))
        tk.Label(hdr, text="Консоль", bg=C["bg2"], fg=C["accent"],
                 font=("Segoe UI", 9, "bold")).pack(side="left")
        tk.Button(hdr, text="Очистить", bg=C["surface0"], fg=C["fg2"],
                  relief="flat", font=("Segoe UI", 8), cursor="hand2",
                  command=self._clear_console).pack(side="right")

        self.console = scrolledtext.ScrolledText(
            frame, height=10, wrap="word",
            bg=C["console_bg"], fg=C["green"],
            insertbackground=C["green"],
            font=("Cascadia Code", 9) if self._font_exists("Cascadia Code") else ("Consolas", 9),
            relief="flat", padx=6, pady=4,
            state="disabled",
        )
        self.console.pack(fill="both", expand=True, padx=8, pady=(2, 6))

    def _font_exists(self, name):
        try:
            import tkinter.font as tkfont
            return name in tkfont.families()
        except Exception:
            return False

    def _clear_console(self):
        self.console.config(state="normal")
        self.console.delete("1.0", "end")
        self.console.config(state="disabled")

    def _append_console(self, text, color=None):
        self.console.config(state="normal")
        if color:
            tag = f"col_{color.replace('#','')}"
            self.console.tag_configure(tag, foreground=color)
            self.console.insert("end", text, tag)
        else:
            self.console.insert("end", text)
        self.console.see("end")
        self.console.config(state="disabled")
        # Лог в файл
        try:
            with open(self.log_file, "a", encoding="utf-8") as f:
                f.write(text)
        except Exception:
            pass

    # ─── TAB: Настройки ─────────────────────────────────────────────────────────
    def _build_tab_settings(self):
        tab = self.tab_frames["settings"]
        canvas = tk.Canvas(tab, bg=C["bg"], highlightthickness=0)
        vsb = tk.Scrollbar(tab, orient="vertical", command=canvas.yview,
                           bg=C["surface0"])
        vsb.pack(side="right", fill="y")
        canvas.pack(fill="both", expand=True)
        canvas.configure(yscrollcommand=vsb.set)

        inner = tk.Frame(canvas, bg=C["bg"])
        win_id = canvas.create_window((0, 0), window=inner, anchor="nw")

        def _on_configure(e):
            canvas.configure(scrollregion=canvas.bbox("all"))
        def _on_canvas_resize(e):
            canvas.itemconfig(win_id, width=e.width)
        inner.bind("<Configure>", _on_configure)
        canvas.bind("<Configure>", _on_canvas_resize)

        # Сетевые адреса
        section_label(inner, "Сетевые адреса")
        net_grid = tk.Frame(inner, bg=C["bg"])
        net_grid.pack(fill="x")
        net_grid.columnconfigure(1, weight=1)

        rows = [
            ("IP роутера / Breed:",    self.v_router_ip,  "router_ip",  False),
            ("IP этого ПК:",           self.v_pc_ip,      "pc_ip",      True),
            ("HTTP порт:",             self.v_http_port,  "http_port",  False),
            ("IP OpenWrt после прошивки:", self.v_new_lan_ip, "new_lan_ip", False),
            ("IP ПК для нового subnet:", self.v_pc_lan_ip2, "pc_lan_ip2", False),
        ]
        for i, (label, var, tip_key, has_find) in enumerate(rows):
            tk.Label(net_grid, text=label, bg=C["bg"], fg=C["fg2"],
                     font=("Segoe UI", 9), anchor="w").grid(
                         row=i, column=0, sticky="w", padx=(0, 6), pady=3)
            ent = tk.Entry(net_grid, textvariable=var, width=22,
                           bg=C["surface0"], fg=C["fg"], insertbackground=C["fg"],
                           relief="flat", font=("Segoe UI", 9))
            ent.grid(row=i, column=1, sticky="ew", pady=3)
            tip_button(net_grid, tip_key).grid(row=i, column=2, padx=(4, 0))
            if has_find:
                tk.Button(net_grid, text="Найти", bg=C["surface0"], fg=C["accent"],
                          relief="flat", font=("Segoe UI", 8), cursor="hand2",
                          command=self._find_pc_ip).grid(row=i, column=3, padx=(4, 0))

        sep(inner)

        # Файлы прошивки
        section_label(inner, "Файлы прошивки")
        fw_grid = tk.Frame(inner, bg=C["bg"])
        fw_grid.pack(fill="x")
        fw_grid.columnconfigure(1, weight=1)

        fw_rows = [
            ("initramfs-kernel.bin:", self.v_initramfs,  "initramfs",  "*.bin"),
            ("sysupgrade.bin:",       self.v_sysupgrade, "sysupgrade", "*.bin"),
            ("Резервная копия (full.bin):", self.v_backup, "backup",   "*.bin"),
        ]
        for i, (label, var, tip_key, ftype) in enumerate(fw_rows):
            tk.Label(fw_grid, text=label, bg=C["bg"], fg=C["fg2"],
                     font=("Segoe UI", 9), anchor="w").grid(
                         row=i, column=0, sticky="w", padx=(0, 6), pady=3)
            ent = tk.Entry(fw_grid, textvariable=var, width=40,
                           bg=C["surface0"], fg=C["fg"], insertbackground=C["fg"],
                           relief="flat", font=("Segoe UI", 9))
            ent.grid(row=i, column=1, sticky="ew", pady=3)
            tip_button(fw_grid, tip_key).grid(row=i, column=2, padx=(4, 0))
            tk.Button(fw_grid, text="Обзор", bg=C["surface0"], fg=C["accent"],
                      relief="flat", font=("Segoe UI", 8), cursor="hand2",
                      command=lambda v=var, ft=ftype: self._browse_file(v, ft)
                      ).grid(row=i, column=3, padx=(4, 0))

        sep(inner)

        # NAND смещения (collapsible)
        coll = CollapsibleFrame(inner, "NAND-смещения (для опытных)")
        coll.pack(fill="x", pady=(0, 4))
        ng = coll.inner
        ng.columnconfigure(1, weight=1)

        nand_rows = [
            ("Адрес kernel:",   self.v_nand_kaddr),
            ("Размер kernel:",  self.v_nand_ksize),
            ("Адрес ubi-os0:",  self.v_nand_uaddr),
            ("Размер ubi-os0:", self.v_nand_usize),
        ]
        for i, (label, var) in enumerate(nand_rows):
            tk.Label(ng, text=label, bg=C["bg"], fg=C["fg2"],
                     font=("Segoe UI", 9)).grid(row=i, column=0, sticky="w", padx=(0, 6), pady=2)
            tk.Entry(ng, textvariable=var, width=16,
                     bg=C["surface0"], fg=C["fg"], insertbackground=C["fg"],
                     relief="flat", font=("Segoe UI", 9)).grid(row=i, column=1, sticky="ew", pady=2)

        tk.Label(ng, text="Bootargs:", bg=C["bg"], fg=C["fg2"],
                 font=("Segoe UI", 9)).grid(row=4, column=0, sticky="w", padx=(0, 6), pady=2)
        ba_frame = tk.Frame(ng, bg=C["bg"])
        ba_frame.grid(row=4, column=1, sticky="ew")
        ba_entry = tk.Entry(ba_frame, textvariable=self.v_bootargs,
                            bg=C["surface0"], fg=C["fg"], insertbackground=C["fg"],
                            relief="flat", font=("Segoe UI", 9))
        ba_entry.pack(side="left", fill="x", expand=True)
        tip_button(ba_frame, "bootargs").pack(side="left", padx=(4, 0))

        sep(inner)

        # Секция: расширенные параметры sysupgrade
        section_label(inner, "Расширенные параметры sysupgrade")
        tar_frame = tk.Frame(inner, bg=C["bg"])
        tar_frame.pack(fill="x", pady=2)
        tk.Label(tar_frame, text="TAR prefix (внутри sysupgrade.bin):",
                 bg=C["bg"], fg=C["fg2"], font=("Segoe UI", 9), anchor="w"
                 ).pack(side="left", padx=(0, 8))
        tk.Entry(tar_frame, textvariable=self.v_tar_prefix, width=45,
                 bg=C["surface0"], fg=C["fg"], insertbackground=C["fg"],
                 relief="flat", font=("Segoe UI", 9)
                 ).pack(side="left", fill="x", expand=True)
        TOOLTIPS["tar_prefix"] = (
            "Имя папки внутри TAR-архива sysupgrade.bin.\n"
            "Для EC330-G5u v1: sysupgrade-tplink_ec330-g5u-v1\n"
            "Изменять только если OpenWrt выдаёт ошибку 'not found in archive'."
        )
        tip_button(tar_frame, "tar_prefix").pack(side="left", padx=(4, 0))

        pass_frame = tk.Frame(inner, bg=C["bg"])
        pass_frame.pack(fill="x", pady=2)
        tk.Label(pass_frame, text="Пароль root (после прошивки):",
                 bg=C["bg"], fg=C["fg2"], font=("Segoe UI", 9), anchor="w"
                 ).pack(side="left", padx=(0, 8))
        show_var = tk.BooleanVar(value=False)
        pass_entry = tk.Entry(pass_frame, textvariable=self.v_root_pass,
                              show="*", width=30,
                              bg=C["surface0"], fg=C["fg"], insertbackground=C["fg"],
                              relief="flat", font=("Segoe UI", 9))
        pass_entry.pack(side="left")
        def _toggle_show():
            pass_entry.config(show="" if show_var.get() else "*")
        tk.Checkbutton(pass_frame, text="Показать",
                       variable=show_var, command=_toggle_show,
                       bg=C["bg"], fg=C["fg2"],
                       activebackground=C["bg"],
                       selectcolor=C["surface0"]).pack(side="left", padx=(4, 0))
        tip_button(pass_frame, "root_pass").pack(side="left", padx=(4, 0))

        sep(inner)

        styled_button(inner, "💾  Сохранить настройки",
                      command=self._save_settings,
                      color=C["accent"]).pack(pady=8)

    # ─── TAB: Шаг 1 ─────────────────────────────────────────────────────────────
    def _build_tab_step1(self):
        tab = self.tab_frames["step1"]

        tk.Label(tab, text="Шаг 1: Прошивка initramfs через Breed",
                 bg=C["bg"], fg=C["accent"], font=("Segoe UI", 12, "bold")).pack(anchor="w")
        sep(tab)

        instr = (
            "Перед запуском:\n"
            "  1. Выключите роутер\n"
            "  2. Зажмите кнопку Reset\n"
            "  3. Включите питание — держите Reset ~5 секунд\n"
            "  4. Отпустите — роутер перейдёт в режим Breed\n"
            "  5. Нажмите «Проверить Breed» ниже"
        )
        inst_frame = tk.Frame(tab, bg=C["surface0"], padx=12, pady=8)
        inst_frame.pack(fill="x", pady=(0, 8))
        tk.Label(inst_frame, text=instr, bg=C["surface0"], fg=C["fg2"],
                 font=("Segoe UI", 9), justify="left").pack(anchor="w")

        # Проверка Breed
        chk_frame = tk.Frame(tab, bg=C["bg"])
        chk_frame.pack(fill="x", pady=(0, 8))
        self.breed_indicator = tk.Label(chk_frame, text="●", font=("Segoe UI", 14),
                                        bg=C["bg"], fg=C["overlay0"])
        self.breed_indicator.pack(side="left")
        styled_button(chk_frame, "⟳ Проверить Breed",
                      command=self._check_breed,
                      color=C["surface1"]).pack(side="left", padx=8)
        self.breed_status_lbl = tk.Label(chk_frame, text="Не проверено",
                                         bg=C["bg"], fg=C["fg2"], font=("Segoe UI", 9))
        self.breed_status_lbl.pack(side="left")

        sep(tab)

        # Шаги
        tk.Label(tab, text="Прогресс:", bg=C["bg"], fg=C["fg2"],
                 font=("Segoe UI", 9, "bold")).pack(anchor="w", pady=(0, 4))
        self.step1_widgets: list[StepWidget] = []
        steps_frame = tk.Frame(tab, bg=C["bg"])
        steps_frame.pack(fill="x")
        for label in STEP1_LABELS:
            sw = StepWidget(steps_frame, label)
            self.step1_widgets.append(sw)

        sep(tab)

        # Кнопки управления
        btn_frame = tk.Frame(tab, bg=C["bg"])
        btn_frame.pack(pady=8)
        self.btn_start1 = styled_button(btn_frame, "▶  Запустить Шаг 1",
                                        command=self._run_step1, color=C["green"])
        self.btn_start1.pack(side="left", padx=4)
        self.btn_stop1 = styled_button(btn_frame, "■  Стоп",
                                       command=self._stop_process, color=C["red"])
        self.btn_stop1.pack(side="left", padx=4)
        self.btn_stop1.config(state="disabled")

    # ─── TAB: Шаг 2 ─────────────────────────────────────────────────────────────
    def _build_tab_step2(self):
        tab = self.tab_frames["step2"]

        tk.Label(tab, text="Шаг 2: Установка постоянного OpenWrt",
                 bg=C["bg"], fg=C["accent"], font=("Segoe UI", 12, "bold")).pack(anchor="w")
        sep(tab)

        instr = (
            "Шаг 2 запускается ПОСЛЕ успешного Шага 1.\n"
            "Роутер должен быть загружен в initramfs OpenWrt."
        )
        inst_frame = tk.Frame(tab, bg=C["surface0"], padx=12, pady=8)
        inst_frame.pack(fill="x", pady=(0, 8))
        tk.Label(inst_frame, text=instr, bg=C["surface0"], fg=C["fg2"],
                 font=("Segoe UI", 9), justify="left").pack(anchor="w")

        # Проверка SSH
        chk_frame = tk.Frame(tab, bg=C["bg"])
        chk_frame.pack(fill="x", pady=(0, 8))
        self.ssh_indicator = tk.Label(chk_frame, text="●", font=("Segoe UI", 14),
                                      bg=C["bg"], fg=C["overlay0"])
        self.ssh_indicator.pack(side="left")
        styled_button(chk_frame, "⟳ Проверить SSH initramfs",
                      command=self._check_ssh_initramfs,
                      color=C["surface1"]).pack(side="left", padx=8)
        self.ssh_status_lbl = tk.Label(chk_frame, text="Не проверено",
                                       bg=C["bg"], fg=C["fg2"], font=("Segoe UI", 9))
        self.ssh_status_lbl.pack(side="left")

        sep(tab)

        tk.Label(tab, text="Прогресс:", bg=C["bg"], fg=C["fg2"],
                 font=("Segoe UI", 9, "bold")).pack(anchor="w", pady=(0, 4))
        self.step2_widgets: list[StepWidget] = []
        steps_frame = tk.Frame(tab, bg=C["bg"])
        steps_frame.pack(fill="x")
        for label in STEP2_LABELS:
            sw = StepWidget(steps_frame, label)
            self.step2_widgets.append(sw)

        sep(tab)

        btn_frame = tk.Frame(tab, bg=C["bg"])
        btn_frame.pack(pady=8)
        self.btn_start2 = styled_button(btn_frame, "▶  Запустить Шаг 2",
                                        command=self._run_step2, color=C["green"])
        self.btn_start2.pack(side="left", padx=4)
        self.btn_stop2 = styled_button(btn_frame, "■  Стоп",
                                       command=self._stop_process, color=C["red"])
        self.btn_stop2.pack(side="left", padx=4)
        self.btn_stop2.config(state="disabled")

    # ─── TAB: Восстановление ────────────────────────────────────────────────────
    def _build_tab_recovery(self):
        tab = self.tab_frames["recovery"]

        tk.Label(tab, text="Восстановление и диагностика",
                 bg=C["bg"], fg=C["accent"], font=("Segoe UI", 12, "bold")).pack(anchor="w")
        sep(tab)

        # Карточка 1 — Резервная копия
        c1 = tk.LabelFrame(tab, text=" 💾 Резервная копия через Breed ",
                           bg=C["bg"], fg=C["accent"],
                           font=("Segoe UI", 9, "bold"),
                           relief="solid", bd=1)
        c1.pack(fill="x", pady=(0, 8))
        tk.Label(c1, bg=C["bg"], fg=C["fg2"], font=("Segoe UI", 9),
                 justify="left",
                 text=(
                     "Сделайте полный бэкап NAND-памяти роутера перед прошивкой.\n"
                     "1. Переведите роутер в режим Breed (Reset при включении)\n"
                     "2. Откройте веб-интерфейс Breed → Backup и сохраните full.bin"
                 )).pack(anchor="w", padx=10, pady=(6, 4))
        bf = tk.Frame(c1, bg=C["bg"])
        bf.pack(fill="x", padx=10, pady=(0, 8))
        tk.Label(bf, text="Путь сохранения:", bg=C["bg"], fg=C["fg2"],
                 font=("Segoe UI", 9)).pack(side="left")
        tk.Entry(bf, textvariable=self.v_backup, width=36,
                 bg=C["surface0"], fg=C["fg"], insertbackground=C["fg"],
                 relief="flat", font=("Segoe UI", 9)).pack(side="left", padx=6, fill="x", expand=True)
        tk.Button(bf, text="Обзор", bg=C["surface0"], fg=C["accent"],
                  relief="flat", font=("Segoe UI", 8), cursor="hand2",
                  command=lambda: self._browse_save(self.v_backup, "*.bin")).pack(side="left")
        styled_button(c1, "🌐 Открыть Breed Web UI",
                      command=self._open_breed_web, color=C["surface1"]).pack(padx=10, pady=(0, 8))

        # Карточка 2 — Восстановление
        c2 = tk.LabelFrame(tab, text=" 🔄 Восстановление из бэкапа ",
                           bg=C["bg"], fg=C["yellow"],
                           font=("Segoe UI", 9, "bold"),
                           relief="solid", bd=1)
        c2.pack(fill="x", pady=(0, 8))
        tk.Label(c2, bg=C["bg"], fg=C["fg2"], font=("Segoe UI", 9),
                 justify="left",
                 text=(
                     "Восстановление из ранее сохранённого full.bin через веб-интерфейс Breed.\n"
                     "Переведите роутер в режим Breed, затем используйте Breed Web UI → Restore."
                 )).pack(anchor="w", padx=10, pady=(6, 4))
        rf = tk.Frame(c2, bg=C["bg"])
        rf.pack(fill="x", padx=10, pady=(0, 4))
        tk.Label(rf, text="Файл бэкапа:", bg=C["bg"], fg=C["fg2"],
                 font=("Segoe UI", 9)).pack(side="left")
        tk.Entry(rf, textvariable=self.v_backup, width=36,
                 bg=C["surface0"], fg=C["fg"], insertbackground=C["fg"],
                 relief="flat", font=("Segoe UI", 9)).pack(side="left", padx=6, fill="x", expand=True)
        tk.Button(rf, text="Обзор", bg=C["surface0"], fg=C["accent"],
                  relief="flat", font=("Segoe UI", 8), cursor="hand2",
                  command=lambda: self._browse_file(self.v_backup, "*.bin")).pack(side="left")
        styled_button(c2, "🌐 Открыть Breed Web UI",
                      command=self._open_breed_web, color=C["surface1"]).pack(padx=10, pady=(4, 8))

        # Карточка 3 — Диагностика
        c3 = tk.LabelFrame(tab, text=" 🔍 Диагностика ",
                           bg=C["bg"], fg=C["green"],
                           font=("Segoe UI", 9, "bold"),
                           relief="solid", bd=1)
        c3.pack(fill="x", pady=(0, 8))
        grid = tk.Frame(c3, bg=C["bg"])
        grid.pack(padx=10, pady=8)

        diag_buttons = [
            ("Ping роутера",              self._diag_ping),
            ("Проверить Breed :23",       self._check_breed),
            ("Проверить SSH :22",         self._check_ssh_initramfs),
            ("ipconfig /all",             self._diag_ipconfig),
            ("Открыть Breed в браузере",  self._open_breed_web),
            ("Открыть LuCI в браузере",   self._open_luci_web),
        ]
        for i, (text, cmd) in enumerate(diag_buttons):
            r, c = divmod(i, 3)
            styled_button(grid, text, command=cmd,
                          color=C["surface0"]).grid(row=r, column=c, padx=4, pady=4, sticky="ew")
        for col in range(3):
            grid.columnconfigure(col, weight=1)

    # ─── TAB: О программе ───────────────────────────────────────────────────────
    def _build_tab_about(self):
        tab = self.tab_frames["about"]

        tk.Label(tab, text="EC330-G5u Flasher — OpenWrt 24.10.0",
                 bg=C["bg"], fg=C["accent"], font=("Segoe UI", 13, "bold")).pack(anchor="w")
        sep(tab)

        info = (
            "Портативный инструмент для прошивки TP-Link EC330-G5u v1 прошивкой OpenWrt 24.10.0.\n\n"
            "Характеристики роутера:\n"
            "  • Модель:     TP-Link EC330-G5u v1\n"
            "  • CPU:        MediaTek MT7621A (MIPS 1004Kc), 2 ядра @ 880 MHz\n"
            "  • RAM:        128 MB DDR3 (Nanya NT5CC64M16GP-DI)\n"
            "  • NAND Flash: 128 MB\n"
            "  • WiFi:       2.4 GHz MT7615N (b/g/n, 4×4) + 5 GHz MT7615N (a/n/ac, 4×4)\n"
            "  • Порты:      4× 1 GbE LAN + 1× 1 GbE WAN\n\n"
            "Разметка NAND:\n"
            "  • 0x000000 — 0x3FFFFF  (4 MB)   bootloader (Breed)\n"
            "  • 0x400000 — 0x7FFFFF  (4 MB)   kernel\n"
            "  • 0x800000 — 0x33FFFFF (44 MB)  ubi-os0\n"
            "  • 0x3400000 — конец    (~76 MB) userfs / UBI concat\n\n"
            "Последовательность прошивки:\n"
            "  1. Breed → HTTP → Telnet → записать bootargs → стереть NAND\n"
            "  2. Загрузить initramfs → SSH → sysupgrade → перезагрузка\n"
        )
        tk.Label(tab, text=info, bg=C["bg"], fg=C["fg2"],
                 font=("Segoe UI", 9), justify="left").pack(anchor="w")

        sep(tab)
        tk.Label(tab, text="Ссылки:", bg=C["bg"], fg=C["accent"],
                 font=("Segoe UI", 9, "bold")).pack(anchor="w")
        links = [
            ("OpenWrt wiki: TP-Link EC330-G5u",
             "https://openwrt.org/toh/tp-link/ec330-g5u"),
            ("Скачать прошивки OpenWrt 24.10.0",
             "https://downloads.openwrt.org/releases/24.10.0/targets/ramips/mt7621/"),
        ]
        for text, url in links:
            lbl = tk.Label(tab, text=f"  🔗 {text}", bg=C["bg"], fg=C["accent"],
                           font=("Segoe UI", 9, "underline"), cursor="hand2")
            lbl.pack(anchor="w")
            lbl.bind("<Button-1>", lambda e, u=url: webbrowser.open(u))

    # ═══════════════════════════════════════════════════════════════════════════
    # Настройки: сохранение / загрузка
    # ═══════════════════════════════════════════════════════════════════════════

    def _collect_settings(self) -> dict:
        return {
            "router_ip":       self.v_router_ip.get(),
            "pc_ip":           self.v_pc_ip.get(),
            "http_port":       self.v_http_port.get(),
            "new_lan_ip":      self.v_new_lan_ip.get(),
            "pc_lan_ip2":      self.v_pc_lan_ip2.get(),
            "initramfs":       self.v_initramfs.get(),
            "sysupgrade":      self.v_sysupgrade.get(),
            "backup":          self.v_backup.get(),
            "nand_kernel_addr": self.v_nand_kaddr.get(),
            "nand_kernel_size": self.v_nand_ksize.get(),
            "nand_ubi_addr":   self.v_nand_uaddr.get(),
            "nand_ubi_size":   self.v_nand_usize.get(),
            "bootargs":        self.v_bootargs.get(),
            "tar_prefix":      self.v_tar_prefix.get(),
            "root_pass":       self.v_root_pass.get(),
        }

    def _save_settings(self):
        s = self._collect_settings()
        try:
            with open(SETTINGS_FILE, "w", encoding="utf-8") as f:
                json.dump(s, f, ensure_ascii=False, indent=2)
            self._append_console("[Настройки сохранены]\n", C["green"])
        except Exception as e:
            messagebox.showerror("Ошибка", f"Не удалось сохранить настройки:\n{e}")

    def _load_settings(self):
        if not SETTINGS_FILE.exists():
            return
        try:
            with open(SETTINGS_FILE, "r", encoding="utf-8") as f:
                s = json.load(f)
            mapping = {
                "router_ip":        self.v_router_ip,
                "pc_ip":            self.v_pc_ip,
                "http_port":        self.v_http_port,
                "new_lan_ip":       self.v_new_lan_ip,
                "pc_lan_ip2":       self.v_pc_lan_ip2,
                "initramfs":        self.v_initramfs,
                "sysupgrade":       self.v_sysupgrade,
                "backup":           self.v_backup,
                "nand_kernel_addr": self.v_nand_kaddr,
                "nand_kernel_size": self.v_nand_ksize,
                "nand_ubi_addr":    self.v_nand_uaddr,
                "nand_ubi_size":    self.v_nand_usize,
                "bootargs":         self.v_bootargs,
                "tar_prefix":       self.v_tar_prefix,
                "root_pass":        self.v_root_pass,
            }
            for key, var in mapping.items():
                if key in s:
                    var.set(s[key])
        except Exception as e:
            self._append_console(f"[ПРЕДУПРЕЖДЕНИЕ] Не удалось загрузить settings.json: {e}\n",
                                  C["yellow"])

    # ═══════════════════════════════════════════════════════════════════════════
    # Вспомогательные действия
    # ═══════════════════════════════════════════════════════════════════════════

    def _browse_file(self, var, ftype="*.bin"):
        path = filedialog.askopenfilename(
            initialdir=str(FIRMWARE_DIR),
            filetypes=[("Bin files", ftype), ("All files", "*.*")],
        )
        if path:
            var.set(path)

    def _browse_save(self, var, ftype="*.bin"):
        path = filedialog.asksaveasfilename(
            initialdir=str(FIRMWARE_DIR),
            filetypes=[("Bin files", ftype), ("All files", "*.*")],
            defaultextension=".bin",
        )
        if path:
            var.set(path)

    def _find_pc_ip(self):
        """Запускает ipconfig и ищет IP в адаптере Ethernet."""
        try:
            result = subprocess.run(
                ["ipconfig", "/all"], capture_output=True, text=True,
                encoding="cp866", errors="replace"
            )
            output = result.stdout
            # Ищем секцию Ethernet (не VirtualBox, не loopback, не Wi-Fi)
            adapter_pattern = re.compile(
                r"(Ethernet adapter|Адаптер Ethernet)[^\n]*\n"
                r"((?:(?!Ethernet adapter|Адаптер Ethernet|Wireless|Wi-Fi|PPP|Loopback).)*?)"
                r"(?=Ethernet adapter|Адаптер Ethernet|Wireless|Wi-Fi|PPP|Loopback|\Z)",
                re.DOTALL | re.IGNORECASE
            )
            ipv4_pattern = re.compile(
                r"IPv4[^\:]*:\s*(\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3})",
                re.IGNORECASE
            )
            found_ips = []
            for m in adapter_pattern.finditer(output):
                adapter_block = m.group(0)
                for ip_m in ipv4_pattern.finditer(adapter_block):
                    ip = ip_m.group(1)
                    # Исключаем autoconf-адреса
                    if not ip.startswith("169.254"):
                        found_ips.append(ip)

            if found_ips:
                self.v_pc_ip.set(found_ips[0])
                self._append_console(f"[Найден IP ПК]: {found_ips[0]}\n", C["green"])
                if len(found_ips) > 1:
                    self._append_console(
                        f"  Другие Ethernet IP: {', '.join(found_ips[1:])}\n", C["fg2"])
            else:
                messagebox.showinfo(
                    "Поиск IP",
                    "Ethernet IP не найден.\nПроверьте подключение кабеля к роутеру."
                )
        except Exception as e:
            messagebox.showerror("Ошибка", f"Ошибка запуска ipconfig:\n{e}")

    def _check_breed(self):
        host = self.v_router_ip.get()
        port = 23
        self._append_console(f"[Проверка Breed] {host}:{port}...\n")
        def _check():
            try:
                s = socket.socket()
                s.settimeout(3)
                s.connect((host, port))
                s.close()
                self.out_queue.put(("breed_ok", None))
            except Exception as e:
                self.out_queue.put(("breed_fail", str(e)))
        threading.Thread(target=_check, daemon=True).start()

    def _check_ssh_initramfs(self):
        host = self.v_router_ip.get()
        port = 22
        self._append_console(f"[Проверка SSH] {host}:{port}...\n")
        def _check():
            try:
                s = socket.socket()
                s.settimeout(5)
                s.connect((host, port))
                banner = s.recv(64)
                s.close()
                self.out_queue.put(("ssh_ok", banner.decode("utf-8", errors="replace").strip()))
            except Exception as e:
                self.out_queue.put(("ssh_fail", str(e)))
        threading.Thread(target=_check, daemon=True).start()

    def _diag_ping(self):
        host = self.v_router_ip.get()
        self._append_console(f"[Ping] ping {host} -n 4\n")
        def _run():
            try:
                r = subprocess.run(
                    ["ping", host, "-n", "4"],
                    capture_output=True, text=True,
                    encoding="cp866", errors="replace"
                )
                self.out_queue.put(("console", r.stdout + r.stderr))
            except Exception as e:
                self.out_queue.put(("console", f"Ошибка: {e}\n"))
        threading.Thread(target=_run, daemon=True).start()

    def _diag_ipconfig(self):
        self._append_console("[ipconfig /all]\n")
        def _run():
            try:
                r = subprocess.run(
                    ["ipconfig", "/all"],
                    capture_output=True, text=True,
                    encoding="cp866", errors="replace"
                )
                self.out_queue.put(("console", r.stdout))
            except Exception as e:
                self.out_queue.put(("console", f"Ошибка: {e}\n"))
        threading.Thread(target=_run, daemon=True).start()

    def _open_breed_web(self):
        host = self.v_router_ip.get()
        url = f"http://{host}"
        webbrowser.open(url)
        self._append_console(f"[Браузер] {url}\n", C["accent"])

    def _open_luci_web(self):
        ip = self.v_new_lan_ip.get()
        url = f"http://{ip}"
        webbrowser.open(url)
        self._append_console(f"[Браузер] {url}\n", C["accent"])

    # ═══════════════════════════════════════════════════════════════════════════
    # Генерация временных скриптов
    # ═══════════════════════════════════════════════════════════════════════════

    def _make_temp_script1(self) -> pathlib.Path:
        """Читает breed_flash_with_bootargs.py, подставляет настройки, сохраняет temp."""
        src_path = BASE_DIR / "breed_flash_with_bootargs.py"
        if not src_path.exists():
            raise FileNotFoundError(f"Не найден скрипт: {src_path}")

        content = src_path.read_text(encoding="utf-8", errors="replace")

        s = self._collect_settings()
        http_port = int(s["http_port"])
        initramfs_path = s["initramfs"].replace("\\", "/")

        lines = content.splitlines()
        new_lines = []
        for line in lines:
            new_line = line
            # Прямая замена констант в начале строки
            stripped = line.strip()
            if stripped.startswith("HOST =") or stripped.startswith("HOST="):
                new_line = f"HOST = '{s['router_ip']}'"
            elif stripped.startswith("PC_IP =") or stripped.startswith("PC_IP="):
                new_line = f"PC_IP = '{s['pc_ip']}'"
            elif stripped.startswith("INITRAMFS =") or stripped.startswith("INITRAMFS="):
                new_line = f"INITRAMFS = r'{initramfs_path}'"
            elif stripped.startswith("OPENWRT_BOOTARGS ="):
                new_line = f"OPENWRT_BOOTARGS = '{s['bootargs']}'"
            elif "HTTPServer((PC_IP," in line:
                new_line = re.sub(r"HTTPServer\(\(PC_IP,\s*\d+\)",
                                  f"HTTPServer((PC_IP, {http_port})", line)
            elif "Ready on port" in line:
                new_line = re.sub(r"Ready on port \d+",
                                  f"Ready on port {http_port}", line)
            elif re.match(r"\s*cmd\(.*nand erase 0x\w+ 0x\w+.*timeout=300", line):
                # Это стирание UBI (большой раздел, timeout=300)
                new_line = re.sub(
                    r"nand erase 0x[0-9a-fA-F]+ 0x[0-9a-fA-F]+",
                    f"nand erase {s['nand_ubi_addr']} {s['nand_ubi_size']}", line)
            elif re.match(r"\s*cmd\(.*nand erase 0x\w+ 0x\w+.*timeout=60", line):
                # Это стирание kernel (маленький раздел, timeout=60)
                new_line = re.sub(
                    r"nand erase 0x[0-9a-fA-F]+ 0x[0-9a-fA-F]+",
                    f"nand erase {s['nand_kernel_addr']} {s['nand_kernel_size']}", line)
            elif "wget http://{PC_IP}:" in line:
                new_line = re.sub(r":\d+/initramfs",
                                  f":{http_port}/initramfs", line)
            elif re.match(r"\s*cmd\(f'nand write 0x\w+ 0x[0-9a-fA-F]+", line):
                new_line = re.sub(
                    r"(nand write 0x[0-9a-fA-F]+\s+)0x[0-9a-fA-F]+",
                    rf"\g<1>{s['nand_kernel_addr']}",
                    line)
            elif re.match(r"\s*cmd\(f'nand read 0x\w+ 0x[0-9a-fA-F]+", line):
                new_line = re.sub(
                    r"(nand read 0x[0-9a-fA-F]+\s+)0x[0-9a-fA-F]+",
                    rf"\g<1>{s['nand_kernel_addr']}",
                    line)
            elif "boot flash 0x" in line:
                new_line = re.sub(
                    r"boot flash 0x[0-9a-fA-F]+",
                    f"boot flash {s['nand_kernel_addr']}",
                    line)
            elif "'Waiting for SSH" in line or "Waiting for SSH" in line:
                # Убедимся что хост правильный
                pass
            new_lines.append(new_line)

        out_content = "\n".join(new_lines)
        out_path = BASE_DIR / "temp_breed_script.py"
        out_path.write_text(out_content, encoding="utf-8")
        return out_path

    def _make_temp_script2(self) -> pathlib.Path:
        """Читает manual_flash.py, подставляет настройки, сохраняет temp."""
        src_path = BASE_DIR / "manual_flash.py"
        if not src_path.exists():
            raise FileNotFoundError(f"Не найден скрипт: {src_path}")

        content = src_path.read_text(encoding="utf-8", errors="replace")
        s = self._collect_settings()
        sysupgrade_path = s["sysupgrade"].replace("\\", "/")

        lines = content.splitlines()
        new_lines = []
        # ВАЖНО: переменные в manual_flash.py выровнены пробелами (PC_IP            = ...)
        # поэтому используем re.match(r'VAR\s*=', stripped) вместо startswith("VAR =")
        for line in lines:
            stripped = line.strip()
            if re.match(r'ROUTER_INITRAMFS\s*=', stripped):
                new_lines.append(f"ROUTER_INITRAMFS = '{s['router_ip']}'")
            elif re.match(r'PC_IP\s*=', stripped):
                new_lines.append(f"PC_IP            = '{s['pc_ip']}'")
            elif re.match(r'SYSUPGRADE\s*=', stripped):
                new_lines.append(f"SYSUPGRADE  = r'{sysupgrade_path}'")
            elif re.match(r'NEW_LAN_IP\s*=', stripped):
                new_lines.append(f"NEW_LAN_IP  = '{s['new_lan_ip']}'")
            elif re.match(r'PC_LAN_IP2\s*=', stripped):
                new_lines.append(f"PC_LAN_IP2  = '{s['pc_lan_ip2']}'")
            elif re.match(r'TAR_PREFIX\s*=', stripped):
                new_lines.append(f"TAR_PREFIX  = '{s['tar_prefix']}'")
            elif re.match(r'ROOT_PASS\s*=', stripped):
                # repr() гарантирует валидный Python для любого содержимого пароля
                new_lines.append(f"ROOT_PASS   = {repr(s['root_pass'])}")
            elif re.match(r'BOOTARGS\s*=', stripped):
                new_lines.append(f"BOOTARGS    = {repr(s['bootargs'])}")
            else:
                new_lines.append(line)

        out_content = "\n".join(new_lines)
        out_path = BASE_DIR / "temp_manual_script.py"
        out_path.write_text(out_content, encoding="utf-8")
        return out_path

    # ═══════════════════════════════════════════════════════════════════════════
    # Запуск скриптов
    # ═══════════════════════════════════════════════════════════════════════════

    def _run_step1(self):
        if self.active_proc and self.active_proc.poll() is None:
            messagebox.showwarning("Занято", "Процесс уже выполняется.")
            return
        # Валидация файла
        fw = pathlib.Path(self.v_initramfs.get())
        if not fw.exists():
            messagebox.showerror(
                "Файл не найден",
                f"initramfs не найден:\n{fw}\n\nУкажите правильный путь в настройках."
            )
            return
        # Валидация HTTP-порта
        try:
            port_val = int(self.v_http_port.get())
            if not (1024 <= port_val <= 65535):
                raise ValueError(f"Порт должен быть от 1024 до 65535, получено: {port_val}")
        except ValueError as e:
            messagebox.showerror(
                "Неверный порт",
                f"HTTP порт задан некорректно:\n{e}\n\nПроверьте настройки."
            )
            return
        try:
            script_path = self._make_temp_script1()
        except Exception as e:
            messagebox.showerror("Ошибка", f"Не удалось подготовить скрипт:\n{e}")
            return

        self._reset_steps(self.step1_widgets)
        self.btn_start1.config(state="disabled")
        self.btn_stop1.config(state="normal")
        self._show_tab("step1")
        self._append_console(f"\n{'='*60}\n[ШАГ 1 ЗАПУЩЕН] {datetime.datetime.now()}\n{'='*60}\n",
                              C["accent"])
        self._start_process(script_path, mode="step1")

    def _run_step2(self):
        if self.active_proc and self.active_proc.poll() is None:
            messagebox.showwarning("Занято", "Процесс уже выполняется.")
            return
        fw = pathlib.Path(self.v_sysupgrade.get())
        if not fw.exists():
            messagebox.showerror(
                "Файл не найден",
                f"sysupgrade.bin не найден:\n{fw}\n\nУкажите правильный путь в настройках."
            )
            return
        try:
            script_path = self._make_temp_script2()
        except Exception as e:
            messagebox.showerror("Ошибка", f"Не удалось подготовить скрипт:\n{e}")
            return

        self._reset_steps(self.step2_widgets)
        self.btn_start2.config(state="disabled")
        self.btn_stop2.config(state="normal")
        self._show_tab("step2")
        self._append_console(f"\n{'='*60}\n[ШАГ 2 ЗАПУЩЕН] {datetime.datetime.now()}\n{'='*60}\n",
                              C["accent"])
        self._start_process(script_path, mode="step2")

    def _start_process(self, script_path: pathlib.Path, mode: str):
        """Запускает подпроцесс и читает вывод в поток."""
        try:
            proc = subprocess.Popen(
                [PYTHON_EXE, str(script_path)],
                stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                text=True, encoding="utf-8", errors="replace",
                bufsize=1,
            )
            self.active_proc = proc
            self.active_mode = mode

            def reader():
                try:
                    for line in proc.stdout:
                        self.out_queue.put(("output", (line, mode)))
                    proc.wait()
                    self.out_queue.put(("process_done", (proc.returncode, mode)))
                except Exception as e:
                    self.out_queue.put(("console", f"[Ошибка чтения вывода]: {e}\n"))
                    self.out_queue.put(("process_done", (-1, mode)))

            self.active_thread = threading.Thread(target=reader, daemon=True)
            self.active_thread.start()
        except Exception as e:
            messagebox.showerror("Ошибка запуска", f"Не удалось запустить скрипт:\n{e}")
            self._on_process_done(-1, mode)

    def _stop_process(self):
        if self.active_proc and self.active_proc.poll() is None:
            try:
                self.active_proc.terminate()
                self._append_console("\n[ОСТАНОВЛЕНО пользователем]\n", C["red"])
            except Exception:
                pass
        self._on_process_done(-999, getattr(self, "active_mode", ""))

    def _on_process_done(self, returncode, mode):
        if mode == "step1":
            self.btn_start1.config(state="normal")
            self.btn_stop1.config(state="disabled")
        elif mode == "step2":
            self.btn_start2.config(state="normal")
            self.btn_stop2.config(state="disabled")
        if returncode == 0:
            self._append_console("\n[ЗАВЕРШЕНО УСПЕШНО]\n", C["green"])
        elif returncode == -999:
            pass  # остановлено вручную
        else:
            self._append_console(f"\n[ЗАВЕРШЕНО С ОШИБКОЙ: код {returncode}]\n", C["red"])

    def _reset_steps(self, widgets: list[StepWidget]):
        for w in widgets:
            w.set_state("pending")

    # ═══════════════════════════════════════════════════════════════════════════
    # Опрос очереди + парсинг прогресса
    # ═══════════════════════════════════════════════════════════════════════════

    def _poll_output(self):
        try:
            while True:
                item = self.out_queue.get_nowait()
                kind = item[0]
                data = item[1] if len(item) > 1 else None

                if kind == "output":
                    line, mode = data
                    # Цвет по содержимому
                    color = None
                    lo = line.lower()
                    if "error" in lo or "traceback" in lo or "fail" in lo or "abort" in lo:
                        color = C["red"]
                    elif "[ok]" in lo or "success" in lo:
                        color = C["green"]
                    elif "warning" in lo or "warn" in lo:
                        color = C["yellow"]
                    self._append_console(line, color)
                    # Обновление шагов
                    if mode == "step1":
                        self._parse_step1(line)
                    elif mode == "step2":
                        self._parse_step2(line)

                elif kind == "process_done":
                    returncode, mode = data
                    self._on_process_done(returncode, mode)

                elif kind == "console":
                    self._append_console(data)

                elif kind == "breed_ok":
                    self.breed_indicator.config(fg=C["green"])
                    self.breed_status_lbl.config(text="Breed доступен ✓", fg=C["green"])
                    self._append_console(
                        f"[Breed] Порт 23 доступен на {self.v_router_ip.get()}\n", C["green"])

                elif kind == "breed_fail":
                    self.breed_indicator.config(fg=C["red"])
                    self.breed_status_lbl.config(text=f"Недоступен: {data}", fg=C["red"])
                    self._append_console(
                        f"[Breed] Порт 23 недоступен: {data}\n", C["red"])

                elif kind == "ssh_ok":
                    self.ssh_indicator.config(fg=C["green"])
                    self.ssh_status_lbl.config(text=f"SSH доступен ✓  {data}", fg=C["green"])
                    self._append_console(
                        f"[SSH] Порт 22 доступен. Баннер: {data}\n", C["green"])

                elif kind == "ssh_fail":
                    self.ssh_indicator.config(fg=C["red"])
                    self.ssh_status_lbl.config(text=f"SSH недоступен: {data}", fg=C["red"])
                    self._append_console(
                        f"[SSH] Порт 22 недоступен: {data}\n", C["red"])

        except queue.Empty:
            pass
        self.after(100, self._poll_output)

    # ─── Парсинг прогресса Шаг 1 ────────────────────────────────────────────────
    def _parse_step1(self, line: str):
        lo = line.lower()
        steps = self.step1_widgets

        def mark(idx, state):
            if 0 <= idx < len(steps):
                steps[idx].set_state(state)

        # Определение текущего шага по ключевым словам
        if "ready on port" in lo or "[http]" in lo:
            mark(0, "done")
        elif "=== connecting" in lo or "connecting to breed" in lo:
            mark(0, "done")
            mark(1, "running")
        elif "connected!" in lo:
            mark(1, "done")
        elif "step 0b" in lo or "setting bootargs" in lo:
            mark(1, "done")
            mark(2, "running")
        elif "breed bootargs saved" in lo or "[ok] breed" in lo:
            mark(2, "done")
        elif "step 1" in lo and "erase ubi" in lo:
            mark(2, "done")
            mark(3, "running")
        elif "step 2" in lo and "erase kernel" in lo:
            mark(3, "done")
            mark(4, "running")
        elif "step 3" in lo and "download" in lo:
            mark(4, "done")
            mark(5, "running")
        elif "step 4" in lo and "write" in lo:
            mark(5, "done")
            mark(6, "running")
        elif "kernel in nand verified" in lo:
            mark(6, "done")
        elif "step 5" in lo and "boot" in lo:
            mark(6, "done")
            mark(7, "running")
        elif "kernel took over" in lo or "kernel handed off" in lo:
            mark(7, "done")
            mark(8, "running")
        elif "waiting for ssh" in lo:
            mark(7, "done")
            mark(8, "running")
        elif "ssh up" in lo:
            mark(8, "done")
        elif "=== success" in lo:
            for i in range(len(steps)):
                if steps[i].icon_var.get() not in (STEP_DONE, STEP_ERROR):
                    mark(i, "done")
            messagebox.showinfo("Шаг 1 завершён!",
                                "Initramfs OpenWrt успешно загружен!\n\n"
                                "Теперь перейдите на вкладку «Шаг 2: OpenWrt».")
        elif "error" in lo or "traceback" in lo or "fail" in lo:
            # Отмечаем текущий запущенный шаг как ошибку
            for i, w in enumerate(steps):
                if w.icon_var.get() == STEP_RUNNING:
                    mark(i, "error")
                    break

    # ─── Парсинг прогресса Шаг 2 ────────────────────────────────────────────────
    def _parse_step2(self, line: str):
        lo = line.lower()
        steps = self.step2_widgets

        def mark(idx, state):
            if 0 <= idx < len(steps):
                steps[idx].set_state(state)

        if ("waiting for ssh" in lo) or ("ssh up" in lo and "0s" in lo):
            mark(0, "running")
        elif "[ssh]" in lo and "ssh up at" not in lo:
            mark(0, "done")
        elif ("uploading sysupgrade" in lo) or ("uploading" in lo and "sysupgrade" in lo):
            mark(0, "done")
            mark(1, "running")
        elif "ls -la /tmp/sysupgrade" in lo:
            mark(1, "done")
        elif "extracting kernel and rootfs" in lo:
            mark(1, "done")
            mark(2, "running")
        elif "checking kernel uimage" in lo:
            mark(2, "done")
            mark(3, "running")
        elif "nested uimage" in lo or "single uimage" in lo:
            mark(3, "done")
        elif "writing kernel to mtd5" in lo:
            mark(3, "done")
            mark(4, "running")
        elif "formatting ubi" in lo:
            mark(4, "done")
            mark(5, "running")
        elif "creating rootfs volume" in lo:
            mark(5, "done")
            mark(6, "running")
        elif "writing rootfs squashfs" in lo:
            mark(6, "done")
            mark(7, "running")
        elif "creating rootfs_data overlay" in lo:
            mark(7, "done")
            mark(8, "running")
        elif "overlay done" in lo or "[ok] overlay" in lo:
            mark(8, "done")
            mark(9, "running")
        elif "rebooting into permanent openwrt" in lo:
            mark(9, "done")
            mark(10, "running")
        elif "polling ssh" in lo or "waiting 90s" in lo:
            mark(10, "done")
            mark(11, "running")
        elif "ssh up at" in lo:
            mark(11, "done")
        elif "openwrt permanently installed" in lo:
            for i in range(len(steps)):
                if steps[i].icon_var.get() not in (STEP_DONE, STEP_ERROR):
                    mark(i, "done")
            messagebox.showinfo(
                "Шаг 2 завершён!",
                f"OpenWrt успешно установлен!\n\n"
                f"Роутер перезагрузился.\n"
                f"SSH: ssh root@{self.v_new_lan_ip.get()}\n"
                f"Web: http://{self.v_new_lan_ip.get()}\n"
                f"Пароль: openwrt"
            )
        elif "error" in lo or "traceback" in lo or "fail" in lo or "abort" in lo:
            for i, w in enumerate(steps):
                if w.icon_var.get() == STEP_RUNNING:
                    mark(i, "error")
                    break


# ═══════════════════════════════════════════════════════════════════════════════
# Точка входа
# ═══════════════════════════════════════════════════════════════════════════════

if __name__ == "__main__":
    app = App()
    app.mainloop()
