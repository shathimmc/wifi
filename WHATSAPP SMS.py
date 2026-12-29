"""TUBROSE Messenger v3.1b — Unique Edition + Bulletproof Bulk Sender + Due-preview fix.
Fixes:
  - render_message() now auto-replaces hardcoded due numbers (1635.00 → 2243.00)
  - bubble preview refreshes whenever a customer is selected
  - bulk send pacing, skip invalid phones, auto-advance, live log
"""
import base64
import csv
import hashlib
import json
import math
import mimetypes
import os
import random
import re
import shutil
import sqlite3
import sys
import threading
import time
import urllib.parse
import urllib.request
import webbrowser
from datetime import datetime, timedelta
import tkinter as tk
from tkinter import ttk, messagebox, filedialog

try:
    import winsound
    HAS_SOUND = True
except ImportError:
    HAS_SOUND = False

VERSION = "3.1b"
APP_DIR = os.path.dirname(os.path.abspath(__file__))
DB_FILE = os.path.join(APP_DIR, "tubrose_messenger.db")
DEFAULT_INVENTORY_DB = os.path.join(os.path.dirname(APP_DIR), "INVENTORY", "inventory_app.db")
IS_WIN = sys.platform.startswith("win")
UI_FONT = "Nirmala UI" if IS_WIN else "Segoe UI"

BASE_DARK = dict(bg="#0b1220", sidebar="#0f172a", card="#151f32", panel="#1b2740",
                 input="#0f1a2e", border="#243350", text="#eef2ff", muted="#8ea0c2",
                 green="#22c55e", green_hover="#16a34a",
                 red="#ef4444", red_hover="#dc2626", amber="#f59e0b", purple="#8b5cf6",
                 row_alt="#111a2c")
BASE_LIGHT = dict(bg="#eef2f7", sidebar="#ffffff", card="#ffffff", panel="#f1f5f9",
                  input="#ffffff", border="#d8e1ee", text="#0f172a", muted="#64748b",
                  green="#16a34a", green_hover="#15803d",
                  red="#dc2626", red_hover="#b91c1c", amber="#d97706", purple="#7c3aed",
                  row_alt="#f2f6fb")
ACCENTS = {
    "blue":   ("#3b82f6", "#2563eb"),
    "green":  ("#10b981", "#059669"),
    "purple": ("#8b5cf6", "#7c3aed"),
    "orange": ("#f97316", "#ea580c"),
    "pink":   ("#ec4899", "#db2777"),
}
THEMES = {"dark": dict(BASE_DARK), "light": dict(BASE_LIGHT)}


def F(size, weight=""):
    return (UI_FONT, size, weight) if weight else (UI_FONT, size)


def hash_color(name):
    h = hashlib.md5((name or "?").encode()).hexdigest()
    palette = ["#3b82f6", "#10b981", "#8b5cf6", "#f59e0b", "#ec4899",
               "#06b6d4", "#f97316", "#84cc16"]
    return palette[int(h[:8], 16) % len(palette)]


def initials(name):
    parts = (name or "?").split()
    return (parts[0][0] if parts else "?").upper() + ((parts[1][0] if len(parts) > 1 else "") or "").upper()


def greeting():
    h = datetime.now().hour
    if h < 5:  return "Working late?"
    if h < 12: return "Good morning"
    if h < 17: return "Good afternoon"
    if h < 21: return "Good evening"
    return "Good night"


class Btn(tk.Frame):
    def __init__(self, master, text, command=None, bg="#2563eb", hover=None, fg="#ffffff",
                 size=10, weight="bold", padx=14, pady=8):
        super().__init__(master, bg=bg, highlightthickness=0, bd=0)
        self.normal, self.hover = bg, hover or bg
        self.command = command
        self.lbl = tk.Label(self, text=text, bg=bg, fg=fg, font=F(size, weight),
                            padx=padx, pady=pady, cursor="hand2")
        self.lbl.pack(fill="both", expand=True)
        for w in (self, self.lbl):
            w.bind("<Enter>", lambda e: self._paint(self.hover))
            w.bind("<Leave>", lambda e: self._paint(self.normal))
            if command:
                w.bind("<Button-1>", lambda e: command())

    def _paint(self, c):
        self.config(bg=c); self.lbl.config(bg=c)

    def set(self, text=None, bg=None, hover=None):
        if text is not None: self.lbl.config(text=text)
        if bg is not None: self.normal = bg
        if hover is not None: self.hover = hover
        self._paint(self.normal)


class SidebarBtn(tk.Frame):
    def __init__(self, master, app, key, icon, text):
        super().__init__(master, bg=app.A["sidebar"], highlightthickness=0, bd=0)
        self.app, self.key = app, key
        self.bar = tk.Frame(self, width=4, bg=app.A["sidebar"])
        self.bar.pack(side="left", fill="y")
        self.lbl = tk.Label(self, text=f"   {icon}   {text}", bg=app.A["sidebar"],
                            fg=app.A["muted"], font=F(11), anchor="w", padx=8, pady=12,
                            cursor="hand2")
        self.lbl.pack(side="left", fill="x", expand=True)
        for w in (self, self.bar, self.lbl):
            w.bind("<Button-1>", lambda e: app.navigate(key))
            w.bind("<Enter>", lambda e: self._hover(True))
            w.bind("<Leave>", lambda e: self._hover(False))

    def _hover(self, on):
        if self.app.current == self.key: return
        c = self.app.A["panel"] if on else self.app.A["sidebar"]
        self.config(bg=c); self.lbl.config(bg=c)

    def set_active(self, active):
        a = self.app.A
        bg = a["panel"] if active else a["sidebar"]
        fg = a["text"] if active else a["muted"]
        self.config(bg=bg); self.lbl.config(bg=bg, fg=fg)
        self.bar.config(bg=a["accent"] if active else a["sidebar"])


class StatCard(tk.Frame):
    def __init__(self, master, app, label, value, sub="", color="#3b82f6"):
        a = app.A
        super().__init__(master, bg=a["card"], highlightthickness=0, bd=0, padx=18, pady=14)
        tk.Label(self, text=label, bg=a["card"], fg=a["muted"], font=F(10)).pack(anchor="w")
        tk.Label(self, text=value, bg=a["card"], fg=color, font=F(23, "bold")).pack(anchor="w", pady=(4, 0))
        if sub:
            tk.Label(self, text=sub, bg=a["card"], fg=a["muted"], font=F(9)).pack(anchor="w")


class Toast(tk.Toplevel):
    def __init__(self, root, msg, ok=True, on_undo=None):
        super().__init__(root)
        self.overrideredirect(True)
        self.attributes("-topmost", True)
        bg = "#15803d" if ok else "#b91c1c"
        frame = tk.Frame(self, bg=bg)
        frame.pack()
        tk.Label(frame, text=("   OK  " if ok else "   !  ") + msg, bg=bg, fg="white",
                 font=F(10, "bold"), padx=18, pady=10).pack(side="left")
        if on_undo:
            tk.Button(frame, text="UNDO", command=lambda: (on_undo(), self.destroy()),
                      bg=bg, fg="#fde68a", bd=0, padx=12, pady=10,
                      font=F(10, "bold"), cursor="hand2").pack(side="left")
        self.update_idletasks()
        x = root.winfo_rootx() + root.winfo_width() - self.winfo_width() - 24
        y = root.winfo_rooty() + root.winfo_height() - self.winfo_height() - 60
        self.geometry(f"+{max(x, 0)}+{max(y, 0)}")
        self.after(4500 if on_undo else 2600, self.destroy)


class Confetti(tk.Toplevel):
    def __init__(self, root):
        super().__init__(root)
        self.overrideredirect(True)
        self.attributes("-topmost", True)
        w, h = root.winfo_width(), root.winfo_height()
        self.geometry(f"{w}x{h}+{root.winfo_rootx()}+{root.winfo_rooty()}")
        self.canvas = tk.Canvas(self, bg="#000000", highlightthickness=0)
        self.canvas.pack(fill="both", expand=True)
        self.attributes("-transparentcolor", "#000000")
        self.particles = []
        for _ in range(80):
            x = w // 2 + random.randint(-60, 60)
            y = h // 2
            vx = random.uniform(-9, 9)
            vy = random.uniform(-14, -4)
            color = random.choice(["#3b82f6", "#10b981", "#f59e0b", "#ec4899", "#8b5cf6", "#f97316"])
            size = random.randint(4, 9)
            pid = self.canvas.create_rectangle(x, y, x + size, y + size, fill=color, outline="")
            self.particles.append((pid, vx, vy, size))
        self._tick()

    def _tick(self):
        alive = []
        for pid, vx, vy, size in self.particles:
            vy += 0.6
            self.canvas.move(pid, vx, vy)
            coords = self.canvas.coords(pid)
            if coords and coords[1] < self.winfo_height():
                alive.append((pid, vx, vy, size))
            else:
                self.canvas.delete(pid)
        self.particles = alive
        if alive:
            self.after(30, self._tick)
        else:
            self.destroy()


class CommandPalette(tk.Toplevel):
    def __init__(self, app, actions):
        super().__init__(app)
        self.app = app
        self.actions = actions
        self.overrideredirect(True)
        self.attributes("-topmost", True)
        self.configure(bg=app.A["border"])
        w, h = 560, 420
        x = app.winfo_rootx() + (app.winfo_width() - w) // 2
        y = app.winfo_rooty() + 120
        self.geometry(f"{w}x{h}+{x}+{y}")
        a = app.A
        outer = tk.Frame(self, bg=a["card"])
        outer.pack(fill="both", expand=True, padx=1, pady=1)
        tk.Label(outer, text="⌘  Command Palette", bg=a["card"], fg=a["muted"],
                 font=F(9, "bold")).pack(anchor="w", padx=14, pady=(10, 2))
        entry_wrap = tk.Frame(outer, bg=a["input"])
        entry_wrap.pack(fill="x", padx=14, pady=(0, 8))
        self.var = tk.StringVar()
        self.entry = tk.Entry(entry_wrap, textvariable=self.var, bg=a["input"], fg=a["text"],
                              insertbackground=a["text"], relief="flat", font=F(13))
        self.entry.pack(fill="x", ipady=10, padx=10)
        self.entry.bind("<KeyRelease>", lambda _e: self._filter())
        self.entry.bind("<Return>", lambda _e: self._run_first())
        self.entry.bind("<Escape>", lambda _e: self.destroy())
        self.listbox = tk.Listbox(outer, bg=a["card"], fg=a["text"], bd=0,
                                  highlightthickness=0, font=F(11),
                                  selectbackground=a["accent"], activestyle="none")
        self.listbox.pack(fill="both", expand=True, padx=14, pady=(0, 14))
        self.listbox.bind("<Double-1>", lambda _e: self._run_selected())
        self.filtered = []
        self._filter()
        self.entry.focus_set()
        self.bind("<FocusOut>", lambda _e: self.after(80, self._maybe_close))
        self.grab_set()

    def _maybe_close(self):
        try:
            if not self.focus_displayof():
                self.destroy()
        except tk.TclError:
            pass

    def _filter(self):
        q = self.var.get().lower().strip()
        self.filtered = [a for a in self.actions if q in a[0].lower()] if q else self.actions
        self.listbox.delete(0, "end")
        for label, _cmd in self.filtered:
            self.listbox.insert("end", "  " + label)
        if self.filtered:
            self.listbox.selection_set(0)

    def _run_first(self):
        if self.filtered:
            self.filtered[0][1]()
            self.destroy()

    def _run_selected(self):
        sel = self.listbox.curselection()
        if sel:
            self.filtered[sel[0]][1]()
            self.destroy()


class MessengerApp(tk.Tk):
    NAV = [("dashboard", "📊", "Dashboard"), ("customers", "👥", "Customers"),
           ("templates", "📝", "Templates"), ("send", "📤", "Send Center"),
           ("history", "🕘", "History"), ("settings", "⚙️", "Settings")]

    def __init__(self):
        super().__init__()
        self.title(f"TUBROSE Messenger v{VERSION}")
        self.geometry("1360x820")
        self.minsize(1160, 720)
        self.current = "dashboard"
        self.last_sync = "never"
        self.search_entries = {}
        self.nav_btns = {}
        self._undo_stack = []
        self._init_db()
        self.A = self._load_palette()
        self._style()
        self._layout()
        self._bind_shortcuts()
        self.navigate("dashboard")
        self.after(400, self.auto_sync_inventory)
        self._tick_clock()
        self.toast(f"TUBROSE Messenger v{VERSION} ready")

    def _load_palette(self):
        theme = self.setting("theme", "dark")
        accent = self.setting("accent", "blue")
        pal = dict(THEMES.get(theme, THEMES["dark"]))
        pal["accent"], pal["accent_hover"] = ACCENTS.get(accent, ACCENTS["blue"])
        return pal

    def db(self):
        con = sqlite3.connect(DB_FILE)
        con.row_factory = sqlite3.Row
        return con

    def _init_db(self):
        with self.db() as con:
            con.executescript("""
            CREATE TABLE IF NOT EXISTS customers (
                id INTEGER PRIMARY KEY, name TEXT NOT NULL, phone TEXT NOT NULL UNIQUE,
                due_amount REAL DEFAULT 0, email TEXT DEFAULT '', address TEXT DEFAULT '', created_at TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS templates (
                id INTEGER PRIMARY KEY, title TEXT NOT NULL, category TEXT NOT NULL,
                message TEXT NOT NULL, created_at TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS messages (
                id INTEGER PRIMARY KEY, customer_id INTEGER, template_id INTEGER,
                message TEXT, channel TEXT, status TEXT, created_at TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT);
            """)
            cols = [r[1] for r in con.execute("PRAGMA table_info(customers)")]
            if "inventory_contact_id" not in cols:
                con.execute("ALTER TABLE customers ADD COLUMN inventory_contact_id INTEGER")
            con.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_cust_inv ON customers(inventory_contact_id)")

    def setting(self, key, default=""):
        with self.db() as con:
            row = con.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
        return row[0] if row else default

    def set_setting(self, key, value):
        with self.db() as con:
            con.execute("INSERT OR REPLACE INTO settings(key,value) VALUES(?,?)", (key, value))

    def toast(self, msg, ok=True, on_undo=None):
        Toast(self, msg, ok, on_undo)

    def play_sound(self, kind="ok"):
        if not HAS_SOUND or self.setting("sound", "1") != "1":
            return
        try:
            winsound.MessageBeep(winsound.MB_OK if kind == "ok" else winsound.MB_ICONHAND)
        except Exception:
            pass

    def confetti(self):
        try:
            Confetti(self)
        except Exception:
            pass

    def _style(self):
        a = self.A
        s = ttk.Style(self)
        try:
            s.theme_use("clam")
        except tk.TclError:
            pass
        s.configure("Treeview", background=a["card"], fieldbackground=a["card"],
                    foreground=a["text"], rowheight=32, borderwidth=0, font=F(10))
        s.configure("Treeview.Heading", background=a["panel"], foreground=a["muted"],
                    font=F(9, "bold"), borderwidth=0, padding=(6, 8))
        s.map("Treeview", background=[("selected", a["accent"])],
              foreground=[("selected", "#ffffff")])
        s.configure("TCombobox", fieldbackground=a["input"], background=a["input"],
                    foreground=a["text"], arrowcolor=a["muted"], padding=6)

    def _layout(self):
        a = self.A
        self.configure(bg=a["bg"])
        self.search_entries = {}
        self.nav_btns = {}
        side = tk.Canvas(self, width=244, highlightthickness=0, bd=0)
        side.pack(side="left", fill="y")
        self._draw_gradient(side, a["sidebar"], a["bg"])
        brand_frame = tk.Frame(side, bg=a["sidebar"])
        side.create_window(0, 0, anchor="nw", window=brand_frame, width=244, height=118)
        tk.Label(brand_frame, text="TUBROSE", bg=a["sidebar"], fg=a["text"],
                 font=F(21, "bold")).pack(anchor="w", padx=20, pady=(26, 0))
        tk.Label(brand_frame, text="MESSENGER  v" + VERSION, bg=a["sidebar"], fg=a["accent"],
                 font=F(9, "bold")).pack(anchor="w", padx=20)
        self.clock_lbl = tk.Label(brand_frame, text="", bg=a["sidebar"], fg=a["muted"], font=F(10))
        self.clock_lbl.pack(anchor="w", padx=20, pady=(6, 0))
        nav_frame = tk.Frame(side, bg=a["sidebar"])
        side.create_window(0, 118, anchor="nw", window=nav_frame, width=244, height=340)
        for key, icon, text in self.NAV:
            b = SidebarBtn(nav_frame, self, key, icon, text)
            b.pack(fill="x", pady=1, padx=(0, 10))
            self.nav_btns[key] = b
        bottom = tk.Frame(side, bg=a["sidebar"])
        side.create_window(0, 540, anchor="nw", window=bottom, width=244, height=200)
        theme_text = "🌙  Dark mode" if self.setting("theme") == "light" else "☀️  Light mode"
        Btn(bottom, theme_text, command=self.toggle_theme, bg=a["panel"], hover=a["border"],
            fg=a["text"], size=9, padx=10, pady=9).pack(fill="x", padx=16, pady=(8, 4))
        Btn(bottom, "🎨  Accent color", command=self.accent_dialog, bg=a["panel"], hover=a["border"],
            fg=a["text"], size=9, padx=10, pady=9).pack(fill="x", padx=16)
        tk.Label(bottom, text=f"{greeting()}!", justify="left",
                 bg=a["sidebar"], fg=a["muted"], font=F(9)).pack(anchor="w", padx=20, pady=(14, 0))
        tk.Label(bottom, text="WhatsApp Desktop drafts\nready to send", justify="left",
                 bg=a["sidebar"], fg=a["muted"], font=F(8)).pack(anchor="w", padx=20, pady=(6, 0))
        main = tk.Frame(self, bg=a["bg"])
        main.pack(side="left", fill="both", expand=True)
        self.content = tk.Frame(main, bg=a["bg"])
        self.content.pack(fill="both", expand=True, padx=22, pady=(16, 4))
        sb = tk.Frame(main, bg=a["panel"])
        sb.pack(fill="x", side="bottom")
        self.st_left = tk.Label(sb, text="", bg=a["panel"], fg=a["muted"], font=F(9))
        self.st_left.pack(side="left", padx=14, pady=5)
        self.st_right = tk.Label(sb, text="", bg=a["panel"], fg=a["muted"], font=F(9))
        self.st_right.pack(side="right", padx=14, pady=5)
        self._update_status()
        self.fab = tk.Frame(self, bg=a["accent"], highlightthickness=0, bd=0)
        self.fab_lbl = tk.Label(self.fab, text="＋", bg=a["accent"], fg="white",
                                font=F(20, "bold"), width=2, height=1, cursor="hand2")
        self.fab_lbl.pack()
        self.fab.place(relx=1.0, rely=1.0, anchor="se", x=-30, y=-70)
        for w in (self.fab, self.fab_lbl):
            w.bind("<Button-1>", lambda _e: self._quick_new())
            w.bind("<Enter>", lambda _e: (self.fab.config(bg=a["accent_hover"]),
                                          self.fab_lbl.config(bg=a["accent_hover"])))
            w.bind("<Leave>", lambda _e: (self.fab.config(bg=a["accent"]),
                                          self.fab_lbl.config(bg=a["accent"])))

    def _draw_gradient(self, canvas, top, bottom):
        canvas.update_idletasks()
        h = 820
        r1, g1, b1 = self._hex_rgb(top)
        r2, g2, b2 = self._hex_rgb(bottom)
        for y in range(h):
            t = y / h
            r = int(r1 + (r2 - r1) * t)
            g = int(g1 + (g2 - g1) * t)
            b = int(b1 + (b2 - b1) * t)
            canvas.create_line(0, y, 244, y, fill=f"#{r:02x}{g:02x}{b:02x}")

    @staticmethod
    def _hex_rgb(h):
        h = h.lstrip("#")
        return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)

    def _tick_clock(self):
        try:
            now = datetime.now()
            self.clock_lbl.config(text=now.strftime("🕒 %I:%M %p  ·  %d %b %Y"))
        except Exception:
            pass
        self.after(1000, self._tick_clock)

    def _update_status(self):
        try:
            with self.db() as con:
                n = con.execute("SELECT COUNT(*) FROM customers").fetchone()[0]
                m = con.execute("SELECT COUNT(*) FROM messages").fetchone()[0]
            self.st_left.config(text=f"👥  {n} customers      💬  {m} messages")
            self.st_right.config(text=f"Sync: {self.last_sync}      v{VERSION}")
        except Exception:
            pass

    def toggle_theme(self):
        new = "light" if self.setting("theme", "dark") == "dark" else "dark"
        self.set_setting("theme", new)
        self._rebuild_ui()

    def accent_dialog(self):
        a = self.A
        win = tk.Toplevel(self)
        win.title("Accent color")
        win.configure(bg=a["card"])
        win.transient(self); win.grab_set()
        win.resizable(False, False)
        tk.Label(win, text="Pick an accent color", bg=a["card"], fg=a["text"],
                 font=F(13, "bold")).pack(padx=24, pady=(20, 12))
        row = tk.Frame(win, bg=a["card"])
        row.pack(padx=24, pady=8)
        for name, (c1, c2) in ACCENTS.items():
            b = tk.Frame(row, bg=c1, width=46, height=46, cursor="hand2")
            b.pack(side="left", padx=6)
            b.pack_propagate(False)
            lbl = tk.Label(b, text="✓" if self.setting("accent", "blue") == name else "",
                           bg=c1, fg="white", font=F(14, "bold"), cursor="hand2")
            lbl.pack(expand=True)
            for w in (b, lbl):
                w.bind("<Button-1>", lambda _e, n=name: (self.set_setting("accent", n),
                                                          win.destroy(), self._rebuild_ui()))
        Btn(win, "Cancel", win.destroy, bg=a["panel"], hover=a["border"],
            fg=a["text"]).pack(pady=16)

    def _rebuild_ui(self):
        self.A = self._load_palette()
        for w in self.winfo_children():
            w.destroy()
        self._style()
        self._layout()
        self.navigate(self.current)

    def navigate(self, key):
        self.current = key
        for k, b in self.nav_btns.items():
            b.set_active(k == key)
        for w in self.content.winfo_children():
            w.destroy()
        self.search_entries = {}
        getattr(self, "page_" + key)()
        self._update_status()

    def header(self, title, subtitle=""):
        a = self.A
        top = tk.Frame(self.content, bg=a["bg"])
        top.pack(fill="x", pady=(0, 16))
        tk.Label(top, text=title, bg=a["bg"], fg=a["text"], font=F(21, "bold")).pack(anchor="w")
        if subtitle:
            tk.Label(top, text=subtitle, bg=a["bg"], fg=a["muted"], font=F(10)).pack(anchor="w", pady=(2, 0))
        return top

    def search_entry(self, parent, var, on_change, width=30):
        a = self.A
        wrap = tk.Frame(parent, bg=a["input"], highlightthickness=1, highlightbackground=a["border"])
        tk.Label(wrap, text="🔎", bg=a["input"], fg=a["muted"]).pack(side="left", padx=(10, 4))
        e = tk.Entry(wrap, textvariable=var, width=width, bg=a["input"], fg=a["text"],
                     insertbackground=a["text"], font=F(10), relief="flat", bd=0)
        e.pack(side="left", fill="x", expand=True, ipady=7, pady=2, padx=(0, 8))
        e.bind("<KeyRelease>", lambda _event: on_change())
        return wrap, e

    def _bind_shortcuts(self):
        for i, item in enumerate(self.NAV, 1):
            key = item[0]
            self.bind(f"<Control-Key-{i}>", lambda _e, k=key: self.navigate(k))
        self.bind("<F5>", lambda _e: self.sync_inventory())
        self.bind("<Control-f>", lambda _e: self._focus_search())
        self.bind("<Control-n>", lambda _e: self._quick_new())
        self.bind("<Control-k>", lambda _e: self.open_command_palette())

    def open_command_palette(self):
        actions = [
            ("Go to Dashboard", lambda: self.navigate("dashboard")),
            ("Go to Customers", lambda: self.navigate("customers")),
            ("Go to Templates", lambda: self.navigate("templates")),
            ("Go to Send Center", lambda: self.navigate("send")),
            ("Go to History", lambda: self.navigate("history")),
            ("Go to Settings", lambda: self.navigate("settings")),
            ("Add new customer", self._quick_new),
            ("Sync inventory now", self.sync_inventory),
            ("Toggle theme", self.toggle_theme),
            ("Backup database", self.backup_database),
            ("Send due reminder to ALL", lambda: self.send_reminder(
                [r["id"] for r in self._all_due_customers()])),
        ]
        CommandPalette(self, actions)

    def _all_due_customers(self):
        with self.db() as con:
            return con.execute("SELECT id FROM customers WHERE due_amount>0").fetchall()

    def _focus_search(self):
        e = self.search_entries.get(self.current)
        if e:
            e.focus_set(); e.select_range(0, "end")

    def _quick_new(self):
        if self.current == "customers":
            self.customer_dialog()
        elif self.current == "templates":
            self.template_dialog()
        else:
            self.navigate("customers")
            self.customer_dialog()

    def open_whatsapp_desktop(self, url):
        try:
            os.startfile(url)
        except (AttributeError, OSError):
            webbrowser.open(url)

    def whatsapp_phone(self, phone):
        digits = "".join(ch for ch in str(phone) if ch.isdigit())
        country = "".join(ch for ch in self.setting("whatsapp_country_code", "880") if ch.isdigit())
        if digits.startswith("00"): digits = digits[2:]
        elif digits.startswith("0"): digits = country + digits[1:]
        elif country and not digits.startswith(country) and len(digits) <= 11:
            digits = country + digits
        return digits if len(digits) >= 8 else ""

    @staticmethod
    def _safe_amount(value):
        if value is None: return 0.0
        if isinstance(value, (int, float)): return float(value)
        try: return float(str(value).strip().replace(",", ""))
        except ValueError: return 0.0

    def render_message(self, text, c):
        """Render message with customer name, due, date. Also replaces hardcoded due numbers."""
        due = float(c["due_amount"] or 0)
        due_str = f"{due:,.2f}"
        date_str = datetime.now().strftime("%d-%m-%Y")
        rendered = text.replace("{NAME}", c["name"] or "").replace("{DATE}", date_str)
        for ph in ("{DUE_AMOUNT}", "{টাকার পরিমাণ}", "{টাকার পরিমান}", "টাকার পরিমাণ", "টাকার পরিমান"):
            rendered = rendered.replace(ph, due_str)
        # Replace hardcoded due amounts like "balance of 1635.00 TK"
        legacy_due_patterns = (
            r"(?i)(\b(?:your\s+)?(?:invoice\s+)?balance\s+(?:of|is)\s*)(?:tk\.?\s*|৳\s*)?[\d,]+(?:\.\d{1,2})?",
            r"(?i)(\b(?:your\s+)?due(?:\s+(?:amount|balance))?\s*(?:is|:|of)\s*)(?:tk\.?\s*|৳\s*)?[\d,]+(?:\.\d{1,2})?",
            r"(বকেয়া(?:\s+টাকার)?\s*(?:পরিমাণ)?\s*[:ঃ]?\s*)(?:৳\s*|টাকা\s*)?[\d,]+(?:\.\d{1,2})?",
        )
        for pattern in legacy_due_patterns:
            rendered = re.sub(pattern, lambda m: m.group(1) + due_str, rendered)
        return rendered

    def _draw_ring(self, canvas, pct, size, color, track):
        canvas.delete("ring")
        cx = cy = size / 2
        r = size * 0.40
        canvas.create_oval(cx - r, cy - r, cx + r, cy + r, outline=track, width=12, tags="ring")
        extent = -359.99 * (pct / 100)
        canvas.create_arc(cx - r, cy - r, cx + r, cy + r, start=90, extent=extent,
                          outline=color, width=12, style="arc", tags="ring")
        canvas.create_text(cx, cy, text=f"{int(pct)}%", fill=color, font=F(16, "bold"), tags="ring")

    def _draw_bars(self, canvas, data):
        canvas.delete("all")
        a = self.A
        canvas.update_idletasks()
        w = max(canvas.winfo_width(), 420)
        h = max(canvas.winfo_height(), 170)
        pad_l, pad_b, pad_t = 14, 24, 16
        maxv = max([c for _d, c in data] + [1])
        n = len(data)
        bw = (w - pad_l - 10) / n
        for i, (d, c) in enumerate(data):
            x0 = pad_l + i * bw + bw * 0.20
            x1 = pad_l + i * bw + bw * 0.80
            bh = (h - pad_b - pad_t) * (c / maxv)
            y0 = h - pad_b - bh
            color = a["accent"] if c else a["border"]
            canvas.create_rectangle(x0, y0, x1, h - pad_b, fill=color, outline="")
            canvas.create_text((x0 + x1) / 2, max(y0 - 8, 8), text=str(c), fill=a["text"], font=F(9, "bold"))
            canvas.create_text((x0 + x1) / 2, h - 10,
                               text=datetime.strptime(d, "%Y-%m-%d").strftime("%d %b"),
                               fill=a["muted"], font=F(8))
        canvas.create_line(pad_l, h - pad_b, w - 6, h - pad_b, fill=a["border"])

    def page_dashboard(self):
        a = self.A
        self.header("Dashboard", "Overview of customer messaging and due payments")
        with self.db() as con:
            customers = con.execute("SELECT COUNT(*) FROM customers").fetchone()[0]
            templates = con.execute("SELECT COUNT(*) FROM templates").fetchone()[0]
            today = con.execute("SELECT COUNT(*) FROM messages WHERE date(created_at)=date('now','localtime') AND status IN ('Sent','Draft Opened')").fetchone()[0]
            total_due = con.execute("SELECT COALESCE(SUM(due_amount),0) FROM customers").fetchone()[0]
            recent = con.execute("""SELECT c.name, m.channel, m.status, m.created_at FROM messages m
                                    LEFT JOIN customers c ON c.id=m.customer_id ORDER BY m.id DESC LIMIT 8""").fetchall()
            dues = con.execute("SELECT id, name, due_amount FROM customers WHERE due_amount>0 ORDER BY due_amount DESC LIMIT 7").fetchall()
            rows7 = con.execute("""SELECT date(created_at) d, COUNT(*) c FROM messages
                                     WHERE created_at >= date('now','localtime','-6 day') GROUP BY date(created_at)""").fetchall()
            contacted = con.execute("SELECT COUNT(DISTINCT customer_id) FROM messages").fetchone()[0]
        counts = {r["d"]: r["c"] for r in rows7}
        days = [(datetime.now() - timedelta(days=i)).strftime("%Y-%m-%d") for i in range(6, -1, -1)]
        data = [(d, counts.get(d, 0)) for d in days]

        row = tk.Frame(self.content, bg=a["bg"])
        row.pack(fill="x")
        cards = [("Total Customers", f"{customers:,}", "saved contacts", a["accent"]),
                 ("Today's Messages", f"{today:,}", "sent or opened", a["green"]),
                 ("Templates", f"{templates:,}", "ready to use", a["purple"]),
                 ("Total Due", f"{total_due:,.0f} TK", "across customers", a["amber"])]
        for i, (label, value, sub, color) in enumerate(cards):
            pad = (0, 12) if i < 3 else (0, 0)
            StatCard(row, self, label, value, sub, color).pack(side="left", fill="both", expand=True, padx=pad)

        mid = tk.Frame(self.content, bg=a["bg"])
        mid.pack(fill="both", expand=True, pady=(16, 0))

        ring_card = tk.Frame(mid, bg=a["card"], padx=16, pady=14)
        ring_card.pack(side="left", fill="both", padx=(0, 10))
        tk.Label(ring_card, text="🎯  Contacted", bg=a["card"], fg=a["text"],
                 font=F(12, "bold")).pack(anchor="w")
        ring = tk.Canvas(ring_card, width=140, height=140, bg=a["card"], highlightthickness=0)
        ring.pack(pady=(10, 0))
        pct = (contacted / customers * 100) if customers else 0
        self._draw_ring(ring, pct, 140, a["accent"], a["border"])
        tk.Label(ring_card, text=f"{contacted} of {customers}", bg=a["card"], fg=a["muted"],
                 font=F(9)).pack(pady=(8, 0))

        chart_card = tk.Frame(mid, bg=a["card"], padx=16, pady=14)
        chart_card.pack(side="left", fill="both", expand=True, padx=(0, 10))
        tk.Label(chart_card, text="💬  Messages — last 7 days", bg=a["card"], fg=a["text"],
                 font=F(12, "bold")).pack(anchor="w")
        canvas = tk.Canvas(chart_card, height=190, bg=a["card"], highlightthickness=0)
        canvas.pack(fill="both", expand=True, pady=(10, 0))
        self._draw_bars(canvas, data)
        canvas.bind("<Configure>", lambda _e: self._draw_bars(canvas, data))

        right = tk.Frame(mid, bg=a["card"], padx=16, pady=14)
        right.pack(side="left", fill="both", expand=True)
        head = tk.Frame(right, bg=a["card"])
        head.pack(fill="x")
        tk.Label(head, text="⚠️  Due alerts", bg=a["card"], fg=a["amber"],
                 font=F(12, "bold")).pack(side="left")
        tk.Label(head, text=f"{len(dues)} customer(s)", bg=a["card"], fg=a["muted"],
                 font=F(9)).pack(side="right")
        if dues:
            for d in dues:
                r = tk.Frame(right, bg=a["card"])
                r.pack(fill="x", pady=3)
                avatar_color = hash_color(d["name"])
                av = tk.Label(r, text=initials(d["name"]), bg=avatar_color, fg="white",
                              font=F(9, "bold"), width=2, height=1)
                av.pack(side="left", padx=(0, 8))
                tk.Label(r, text=d["name"], bg=a["card"], fg=a["text"], font=F(10),
                         width=16, anchor="w").pack(side="left")
                tk.Label(r, text=f"{d['due_amount']:,.0f} TK", bg=a["card"], fg=a["amber"],
                         font=F(10, "bold")).pack(side="left", padx=6)
                Btn(r, "Remind", lambda _e=None, i=d["id"]: self.send_reminder([i]),
                    bg=a["amber"], hover="#b45309", fg="#1f2937",
                    size=9, padx=10, pady=3).pack(side="right")
            Btn(right, "💬  Send due reminder to ALL",
                lambda: self.send_reminder([d["id"] for d in dues]),
                bg=a["green"], hover=a["green_hover"], fg="#ffffff",
                size=10, pady=9).pack(fill="x", pady=(12, 0))
        else:
            tk.Label(right, text="🎉  No pending dues", bg=a["card"], fg=a["muted"],
                     font=F(11)).pack(pady=(24, 8))

        bottom = tk.Frame(self.content, bg=a["bg"])
        bottom.pack(fill="x", pady=(14, 0))
        recent_box = tk.Frame(bottom, bg=a["card"], padx=16, pady=12)
        recent_box.pack(fill="both", expand=True)
        tk.Label(recent_box, text="🕘  Recent activity", bg=a["card"], fg=a["text"],
                 font=F(12, "bold")).pack(anchor="w", pady=(0, 8))
        tree = ttk.Treeview(recent_box, columns=("Customer", "Channel", "Status", "Date"),
                            show="headings", height=6)
        for c, w in (("Customer", 230), ("Channel", 170), ("Status", 140), ("Date", 170)):
            tree.heading(c, text=c); tree.column(c, anchor="center", width=w)
        tree.column("Customer", anchor="w")
        tree.tag_configure("odd", background=a["row_alt"])
        for i, r in enumerate(recent):
            tree.insert("", "end", values=(r["name"] or "Deleted customer", r["channel"],
                                            r["status"], r["created_at"]),
                        tags=("odd",) if i % 2 else ())
        tree.pack(fill="both", expand=True)

    def page_customers(self):
        a = self.A
        self.header("Customer Management", "Save, search, import & export customer contacts")
        bar = tk.Frame(self.content, bg=a["bg"])
        bar.pack(fill="x", pady=(0, 12))
        self.cust_q = tk.StringVar()
        wrap, entry = self.search_entry(bar, self.cust_q, self.load_customers)
        wrap.pack(side="left")
        self.search_entries["customers"] = entry
        self.due_only = tk.IntVar(value=0)
        tk.Checkbutton(bar, text="Due only", variable=self.due_only, bg=a["bg"],
                       fg=a["muted"], activebackground=a["bg"], selectcolor=a["input"],
                       command=self.load_customers, font=F(10),
                       cursor="hand2").pack(side="left", padx=12)
        actions = [("＋ Add", lambda: self.customer_dialog(), a["green"], a["green_hover"]),
                   ("✎ Edit", self.edit_customer, a["amber"], "#b45309"),
                   ("🗑 Delete", self.delete_customer, a["red"], a["red_hover"]),
                   ("⇪ Import", self.import_excel, a["accent"], a["accent_hover"]),
                   ("⇩ Export", self.export_excel, a["purple"], "#6d28d9"),
                   ("⟳ Sync", self.refresh_customers, "#0d9488", "#0f766e")]
        right = tk.Frame(bar, bg=a["bg"])
        right.pack(side="right")
        for text, cmd, bg, hv in actions:
            Btn(right, text, cmd, bg=bg, hover=hv, size=10,
                padx=12, pady=8).pack(side="right", padx=(6, 0))

        box = tk.Frame(self.content, bg=a["card"], padx=10, pady=10)
        box.pack(fill="both", expand=True)
        cols = ("ID", "Name", "Phone", "Due", "Email", "Address")
        widths = {"ID": 50, "Name": 230, "Phone": 130, "Due": 110, "Email": 200, "Address": 240}
        self.customer_tree = ttk.Treeview(box, columns=cols, show="headings")
        for c in cols:
            self.customer_tree.heading(c, text=c)
            self.customer_tree.column(c, anchor="center", width=widths[c])
        self.customer_tree.column("Name", anchor="w")
        self.customer_tree.column("Email", anchor="w")
        self.customer_tree.column("Address", anchor="w")
        self.customer_tree.tag_configure("odd", background=a["row_alt"])
        self.customer_tree.pack(fill="both", expand=True)
        self.customer_tree.bind("<Double-1>", self._customer_double_click)
        self.customer_tree.bind("<Button-3>", self._customer_context_menu)
        self.cust_count = tk.Label(box, text="", bg=a["card"], fg=a["muted"], font=F(9))
        self.cust_count.pack(anchor="e", pady=(6, 0))
        self.refresh_customers(silent=True)

    def _customer_double_click(self, event):
        col = self.customer_tree.identify_column(event.x)
        row = self.customer_tree.identify_row(event.y)
        if not row: return
        if col == "#4":
            self._inline_edit_due(row)
        else:
            self.edit_customer()

    def _inline_edit_due(self, row_id):
        values = self.customer_tree.item(row_id, "values")
        cid = values[0]
        bbox = self.customer_tree.bbox(row_id, "#4")
        if not bbox: return
        x, y, w, h = bbox
        a = self.A
        entry = tk.Entry(self.customer_tree, bg=a["input"], fg=a["text"],
                         insertbackground=a["text"], relief="flat", font=F(10), justify="center")
        entry.place(x=x, y=y, width=w, height=h)
        entry.insert(0, values[3])
        entry.select_range(0, "end")
        entry.focus_set()

        def commit(_e=None):
            try:
                new_due = float(entry.get().replace(",", "") or 0)
            except ValueError:
                entry.destroy(); return
            with self.db() as con:
                con.execute("UPDATE customers SET due_amount=? WHERE id=?", (new_due, cid))
            entry.destroy()
            self.load_customers()
            self.toast(f"Due updated to {new_due:,.2f}")

        def cancel(_e=None):
            entry.destroy()

        entry.bind("<Return>", commit)
        entry.bind("<FocusOut>", commit)
        entry.bind("<Escape>", cancel)

    def _customer_context_menu(self, event):
        row = self.customer_tree.identify_row(event.y)
        if not row: return
        self.customer_tree.selection_set(row)
        values = self.customer_tree.item(row, "values")
        cid, name, phone, due = values[0], values[1], values[2], values[3]
        a = self.A
        menu = tk.Menu(self, tearoff=0, bg=a["card"], fg=a["text"],
                       activebackground=a["accent"], activeforeground="white",
                       font=F(10))
        menu.add_command(label="✎  Edit", command=self.edit_customer)
        menu.add_command(label="💬  Send reminder", command=lambda: self.send_reminder([cid]))
        menu.add_command(label=f"📋  Copy phone ({phone})",
                         command=lambda: (self.clipboard_clear(),
                                          self.clipboard_append(phone),
                                          self.toast("Phone copied")))
        menu.add_separator()
        menu.add_command(label="🗑  Delete", command=self.delete_customer)
        try:
            menu.tk_popup(event.x_root, event.y_root)
        finally:
            menu.grab_release()

    def load_customers(self):
        if self.current != "customers" or not hasattr(self, "customer_tree"):
            return
        q = self.cust_q.get().strip()
        sql = "SELECT * FROM customers WHERE (name LIKE ? OR phone LIKE ?)"
        params = [f"%{q}%", f"%{q}%"]
        if self.due_only.get():
            sql += " AND due_amount > 0"
        sql += " ORDER BY name"
        for x in self.customer_tree.get_children():
            self.customer_tree.delete(x)
        with self.db() as con:
            rows = con.execute(sql, params).fetchall()
        for i, r in enumerate(rows):
            self.customer_tree.insert("", "end",
                values=(r["id"], r["name"], r["phone"], f"{r['due_amount']:,.2f}",
                        r["email"], r["address"]),
                tags=("odd",) if i % 2 else ())
        self.cust_count.config(text=f"{len(rows)} customer(s) — double-click a Due cell to edit inline")
        self._update_status()

    def customer_dialog(self, customer=None):
        a = self.A
        win = tk.Toplevel(self)
        win.title("Edit Customer" if customer else "Add Customer")
        win.configure(bg=a["card"]); win.resizable(False, False)
        win.transient(self); win.grab_set()
        fields = [("Name", "name"), ("Phone", "phone"), ("Due Amount", "due_amount"),
                  ("Email", "email"), ("Address", "address")]
        values = {}
        for label, key in fields:
            tk.Label(win, text=label, bg=a["card"], fg=a["muted"],
                     font=F(10)).pack(anchor="w", padx=24, pady=(12, 3))
            default = customer[key] if customer else ("0" if key == "due_amount" else "")
            v = tk.StringVar(value=str(default))
            values[key] = v
            tk.Entry(win, textvariable=v, width=44, bg=a["input"], fg=a["text"],
                     insertbackground=a["text"], relief="flat", highlightthickness=1,
                     highlightbackground=a["border"]).pack(padx=24, ipady=6)
        def save():
            try: due = float(values["due_amount"].get() or 0)
            except ValueError:
                return messagebox.showerror("Invalid amount", "Due must be a number.", parent=win)
            try:
                with self.db() as con:
                    data = (values["name"].get().strip(), values["phone"].get().strip(),
                            due, values["email"].get().strip(), values["address"].get().strip())
                    if not all(data[:2]):
                        raise ValueError("Name and phone are required.")
                    if customer:
                        con.execute("UPDATE customers SET name=?,phone=?,due_amount=?,"
                                    "email=?,address=? WHERE id=?", (*data, customer["id"]))
                    else:
                        con.execute("INSERT INTO customers(name,phone,due_amount,email,"
                                    "address,created_at) VALUES(?,?,?,?,?,?)",
                                    (*data, datetime.now().isoformat(timespec="seconds")))
                win.destroy(); self.load_customers(); self.toast("Customer saved")
            except Exception as exc:
                messagebox.showerror("Could not save", str(exc), parent=win)
        btns = tk.Frame(win, bg=a["card"])
        btns.pack(pady=20)
        Btn(btns, "Cancel", win.destroy, bg=a["panel"], hover=a["border"],
            fg=a["text"]).pack(side="left", padx=6)
        Btn(btns, "💾 Save", save, bg=a["green"],
            hover=a["green_hover"]).pack(side="left", padx=6)

    def selected_customer(self):
        sel = self.customer_tree.selection()
        if not sel:
            messagebox.showwarning("Select customer", "Select a customer first.")
            return None
        with self.db() as con:
            return con.execute("SELECT * FROM customers WHERE id=?",
                               (self.customer_tree.item(sel[0])["values"][0],)).fetchone()

    def edit_customer(self):
        c = self.selected_customer()
        if c: self.customer_dialog(c)

    def delete_customer(self):
        c = self.selected_customer()
        if not c: return
        if not messagebox.askyesno("Delete customer", f"Delete {c['name']}?"): return
        with self.db() as con:
            row = con.execute("SELECT * FROM customers WHERE id=?", (c["id"],)).fetchone()
            con.execute("DELETE FROM customers WHERE id=?", (c["id"],))
        self.load_customers()
        def undo():
            with self.db() as con:
                con.execute("INSERT INTO customers(id,name,phone,due_amount,email,address,"
                            "created_at,inventory_contact_id) VALUES(?,?,?,?,?,?,?,?)",
                            (row["id"], row["name"], row["phone"], row["due_amount"],
                             row["email"], row["address"], row["created_at"],
                             row["inventory_contact_id"]))
            self.load_customers()
            self.toast("Restored", ok=True)
        self.toast(f"Deleted {c['name']}", ok=False, on_undo=undo)

    def import_excel(self):
        path = filedialog.askopenfilename(filetypes=[("Excel/CSV", "*.xlsx *.csv")])
        if not path: return
        try:
            if path.lower().endswith(".xlsx"):
                from openpyxl import load_workbook
                rows = list(load_workbook(path, data_only=True).active.values)
            else:
                with open(path, encoding="utf-8-sig", newline="") as f:
                    rows = list(csv.reader(f))
            if not rows:
                return self.toast("File empty", ok=False)
            header = [str(x or "").strip().lower() for x in rows[0]]
            count = 0
            with self.db() as con:
                for row in rows[1:]:
                    if not row or all(v is None or str(v).strip() == "" for v in row):
                        continue
                    item = dict(zip(header, row))
                    name = str(item.get("name", "") or "").strip()
                    phone = str(item.get("phone", "") or "").strip()
                    if not name or not phone: continue
                    due = self._safe_amount(item.get("due_amount", item.get("due", 0)))
                    con.execute("""INSERT INTO customers(name,phone,due_amount,email,address,created_at)
                                   VALUES(?,?,?,?,?,?)
                                   ON CONFLICT(phone) DO UPDATE SET
                                       name=excluded.name, due_amount=excluded.due_amount,
                                       email=excluded.email, address=excluded.address""",
                                (name, phone, due, str(item.get("email", "") or ""),
                                 str(item.get("address", "") or ""),
                                 datetime.now().isoformat(timespec="seconds")))
                    count += 1
            self.load_customers()
            self.toast(f"{count} row(s) imported")
            self.confetti()
        except Exception as exc:
            messagebox.showerror("Import failed",
                                 f"Use columns: Name, Phone, Due_Amount, Email, Address.\n\n{exc}")

    def export_excel(self):
        path = filedialog.asksaveasfilename(defaultextension=".xlsx",
                                            filetypes=[("Excel", "*.xlsx")])
        if not path: return
        try:
            from openpyxl import Workbook
            with self.db() as con:
                rows = con.execute("SELECT name,phone,due_amount,email,address FROM customers ORDER BY name").fetchall()
            wb = Workbook(); ws = wb.active; ws.title = "Customers"
            ws.append(["Name", "Phone", "Due_Amount", "Email", "Address"])
            for r in rows:
                ws.append([r["name"], r["phone"], r["due_amount"], r["email"], r["address"]])
            wb.save(path)
            self.toast("Exported")
        except Exception as exc:
            messagebox.showerror("Export failed", f"pip install openpyxl\n\n{exc}")

    def auto_sync_inventory(self):
        try:
            self.sync_inventory(silent=True)
        except Exception as e:
            print(f"[auto_sync_inventory] {e}")
        self.after(60000, self.auto_sync_inventory)

    def refresh_customers(self, silent=False):
        added, updated = self.sync_inventory(silent=True)
        self.load_customers()
        if not silent:
            self.toast(f"Refreshed — {added} added, {updated} updated")

    def sync_inventory(self, silent=False):
        source = self.setting("inventory_db_path", DEFAULT_INVENTORY_DB)
        if not os.path.isfile(source):
            if not silent:
                messagebox.showerror("Inventory not found",
                                     f"{source}\n\nSet the path in Settings.")
            return 0, 0
        try:
            uri = "file:///" + urllib.parse.quote(
                os.path.abspath(source).replace("\\", "/"), safe="/:") + "?mode=ro"
            with sqlite3.connect(uri, uri=True) as inv:
                inv.row_factory = sqlite3.Row
                tables = [r[0] for r in inv.execute(
                    "SELECT name FROM sqlite_master WHERE type='table'").fetchall()]
                table = next((t for t in ("contacts", "customers", "customer")
                              if t in tables), None)
                if not table:
                    raise RuntimeError(f"No contacts/customers table. Tables: {tables}")
                cols = [r[1] for r in inv.execute(f"PRAGMA table_info({table})").fetchall()]
                phone_col = next((c for c in ("phone", "mobile", "phone_number", "contact")
                                  if c in cols), None)
                if not phone_col:
                    raise RuntimeError(f"No phone column in {table}. Cols: {cols}")
                where = f"TRIM(COALESCE({phone_col},'')) != ''"
                if "type" in cols:
                    where += " AND type='Customer'"
                def has(*names):
                    for n in names:
                        if n in cols: return n
                    return None
                col_due = has("due_balance", "due_amount", "due", "balance")
                col_created = has("created_at", "created", "date_created")
                col_email = has("email", "mail")
                col_addr = has("address", "addr")
                col_name = has("name", "customer_name", "contact_name")
                select_cols = ", ".join(c for c in
                    ["id", col_name, phone_col, col_email, col_addr,
                     col_due, col_created] if c)
                rows = inv.execute(
                    f"SELECT {select_cols} FROM {table} WHERE {where}").fetchall()

            added = updated = skipped = 0
            with self.db() as con:
                for row in rows:
                    name = str(row[col_name] or "").strip() if col_name else ""
                    phone = str(row[phone_col] or "").strip()
                    if not name or not phone:
                        skipped += 1
                        continue
                    due = self._safe_amount(row[col_due]) if col_due else 0.0
                    email = (row[col_email] or "") if col_email else ""
                    addr = (row[col_addr] or "") if col_addr else ""
                    created = (row[col_created] or datetime.now().isoformat(timespec="seconds")) \
                              if col_created else datetime.now().isoformat(timespec="seconds")
                    data = (name, phone, due, email, addr)
                    existing = con.execute(
                        "SELECT id FROM customers WHERE inventory_contact_id=?",
                        (row["id"],)).fetchone()
                    if not existing:
                        existing = con.execute(
                            "SELECT id FROM customers WHERE phone=?", (phone,)).fetchone()
                    if existing:
                        con.execute("""UPDATE customers SET name=?,phone=?,due_amount=?,
                                       email=?,address=?,inventory_contact_id=? WHERE id=?""",
                                    (*data, row["id"], existing["id"]))
                        updated += 1
                    else:
                        try:
                            con.execute("""INSERT INTO customers(name,phone,due_amount,email,
                                           address,created_at,inventory_contact_id) VALUES(?,?,?,?,?,?,?)""",
                                        (*data, created, row["id"]))
                            added += 1
                        except sqlite3.IntegrityError:
                            skipped += 1
            self.last_sync = datetime.now().strftime("%H:%M:%S")
            if self.current == "customers":
                self.load_customers()
            self._update_status()
            if not silent:
                self.toast(f"Sync: +{added} new · {updated} updated · {skipped} skipped")
            return added, updated
        except Exception as exc:
            if not silent:
                messagebox.showerror("Sync failed", str(exc))
            else:
                print(f"[sync] {exc}")
            return 0, 0

    def send_reminder(self, ids):
        self.navigate("send")
        valid = [str(i) for i in ids if self.send_tree.exists(str(i))]
        if valid:
            self.send_tree.selection_set(valid)
        with self.db() as con:
            t = con.execute("SELECT id, title, message FROM templates WHERE category='Due' ORDER BY id LIMIT 1").fetchone()
        if t:
            self.send_template.set(f"{t['id']} | {t['title']}")
            self._template_raw = t["message"]
            self._refresh_send_preview()
        self.toast(f"{len(valid)} customer(s) selected")

    def page_templates(self):
        a = self.A
        self.header("Message Templates",
                    "Use {NAME}, {DUE_AMOUNT} / {টাকার পরিমাণ} and {DATE}")
        bar = tk.Frame(self.content, bg=a["bg"])
        bar.pack(fill="x", pady=(0, 12))
        self.tpl_q = tk.StringVar()
        wrap, entry = self.search_entry(bar, self.tpl_q, self.load_templates, width=24)
        wrap.pack(side="left")
        self.search_entries["templates"] = entry
        right = tk.Frame(bar, bg=a["bg"]); right.pack(side="right")
        for text, cmd, bg, hv in [("＋ New", lambda: self.template_dialog(), a["green"], a["green_hover"]),
                                  ("✎ Edit", self.edit_template, a["amber"], "#b45309"),
                                  ("🗑 Delete", self.delete_template, a["red"], a["red_hover"])]:
            Btn(right, text, cmd, bg=bg, hover=hv, size=10,
                padx=12, pady=8).pack(side="right", padx=(6, 0))
        box = tk.Frame(self.content, bg=a["card"], padx=10, pady=10)
        box.pack(fill="both", expand=True)
        self.template_tree = ttk.Treeview(box, columns=("ID", "Title", "Category", "Message"),
                                          show="headings")
        for c in ("ID", "Title", "Category", "Message"):
            self.template_tree.heading(c, text=c); self.template_tree.column(c, anchor="center")
        self.template_tree.column("Title", width=200, anchor="w")
        self.template_tree.column("Category", width=110)
        self.template_tree.column("Message", width=620, anchor="w")
        self.template_tree.tag_configure("odd", background=a["row_alt"])
        self.template_tree.pack(fill="both", expand=True)
        self.template_tree.bind("<Double-1>", lambda _e: self.edit_template())
        self.load_templates()

    def load_templates(self):
        if not hasattr(self, "template_tree"): return
        q = self.tpl_q.get().strip() if hasattr(self, "tpl_q") else ""
        for x in self.template_tree.get_children():
            self.template_tree.delete(x)
        with self.db() as con:
            rows = con.execute("SELECT * FROM templates WHERE title LIKE ? OR category LIKE ? ORDER BY title",
                               (f"%{q}%", f"%{q}%")).fetchall()
        for i, r in enumerate(rows):
            self.template_tree.insert("", "end",
                values=(r["id"], r["title"], r["category"], r["message"]),
                tags=("odd",) if i % 2 else ())

    def template_dialog(self, template=None):
        a = self.A
        win = tk.Toplevel(self)
        win.title("Edit Template" if template else "Add Template")
        win.configure(bg=a["card"]); win.transient(self); win.grab_set()
        vals = {"title": tk.StringVar(value=template["title"] if template else ""),
                "category": tk.StringVar(value=template["category"] if template else "Custom")}
        tk.Label(win, text="Template title", bg=a["card"], fg=a["muted"],
                 font=F(10)).pack(anchor="w", padx=24, pady=(16, 3))
        tk.Entry(win, textvariable=vals["title"], width=46, bg=a["input"], fg=a["text"],
                 insertbackground=a["text"], relief="flat", highlightthickness=1,
                 highlightbackground=a["border"]).pack(padx=24, ipady=6)
        tk.Label(win, text="Category", bg=a["card"], fg=a["muted"],
                 font=F(10)).pack(anchor="w", padx=24, pady=(12, 3))
        ttk.Combobox(win, textvariable=vals["category"],
                     values=("Offer", "Due", "Reminder", "Custom"),
                     state="readonly", width=44).pack(padx=24, ipady=3)
        tk.Label(win, text="Message", bg=a["card"], fg=a["muted"],
                 font=F(10)).pack(anchor="w", padx=24, pady=(12, 3))
        msg = tk.Text(win, width=54, height=9, bg=a["input"], fg=a["text"],
                      insertbackground=a["text"], wrap="word", relief="flat",
                      highlightthickness=1, highlightbackground=a["border"])
        msg.pack(padx=24)
        msg.insert("1.0", template["message"] if template else "")
        var_row = tk.Frame(win, bg=a["card"]); var_row.pack(anchor="w", padx=24, pady=(8, 0))
        for v in ("{NAME}", "{DUE_AMOUNT}", "{DATE}"):
            tk.Button(var_row, text=v, command=lambda s=v: msg.insert("insert", s),
                      bg=a["panel"], fg=a["text"], bd=0, padx=8, pady=3,
                      font=F(9), cursor="hand2").pack(side="left", padx=(0, 6))
        def save():
            title, category, body = vals["title"].get().strip(), vals["category"].get(), msg.get("1.0", "end-1c")
            if not title or not body.strip():
                return messagebox.showerror("Missing", "Title and message required.", parent=win)
            try:
                with self.db() as con:
                    if template:
                        con.execute("UPDATE templates SET title=?,category=?,message=? WHERE id=?",
                                    (title, category, body, template["id"]))
                    else:
                        con.execute("INSERT INTO templates(title,category,message,created_at) VALUES(?,?,?,?)",
                                    (title, category, body, datetime.now().isoformat(timespec="seconds")))
                win.destroy(); self.load_templates(); self.toast("Template saved")
            except Exception as exc:
                messagebox.showerror("Save failed", str(exc), parent=win)
        btns = tk.Frame(win, bg=a["card"]); btns.pack(pady=18)
        Btn(btns, "Cancel", win.destroy, bg=a["panel"], hover=a["border"],
            fg=a["text"]).pack(side="left", padx=6)
        Btn(btns, "💾 Save", save, bg=a["green"],
            hover=a["green_hover"]).pack(side="left", padx=6)

    def selected_template(self):
        s = self.template_tree.selection()
        if not s:
            messagebox.showwarning("Select template", "Select a template first.")
            return None
        with self.db() as con:
            return con.execute("SELECT * FROM templates WHERE id=?",
                               (self.template_tree.item(s[0])["values"][0],)).fetchone()

    def edit_template(self):
        t = self.selected_template()
        if t: self.template_dialog(t)

    def delete_template(self):
        t = self.selected_template()
        if t and messagebox.askyesno("Delete template", f"Delete {t['title']}?"):
            with self.db() as con:
                con.execute("DELETE FROM templates WHERE id=?", (t["id"],))
            self.load_templates(); self.toast("Template deleted")

    def page_send(self):
        a = self.A
        self.header("Send Center", "Select customers, pick a template and send")
        top = tk.Frame(self.content, bg=a["bg"])
        top.pack(fill="both", expand=True)
        left = tk.Frame(top, bg=a["card"], padx=14, pady=14)
        left.pack(side="left", fill="both", expand=True, padx=(0, 10))
        lh = tk.Frame(left, bg=a["card"]); lh.pack(fill="x")
        tk.Label(lh, text="Select customers", bg=a["card"], fg=a["text"],
                 font=F(12, "bold")).pack(side="left")
        self.sel_count = tk.Label(lh, text="0 selected", bg=a["card"], fg=a["muted"], font=F(9))
        self.sel_count.pack(side="right")
        sb = tk.Frame(left, bg=a["card"]); sb.pack(fill="x", pady=(10, 0))
        self.send_q = tk.StringVar()
        wrap, entry = self.search_entry(sb, self.send_q, self.load_send_customers, width=22)
        wrap.pack(side="left", fill="x", expand=True)
        self.search_entries["send"] = entry
        Btn(sb, "Select All", lambda: self.send_tree.selection_set(self.send_tree.get_children()),
            bg=a["panel"], hover=a["border"], fg=a["text"],
            size=9, padx=10, pady=6).pack(side="left", padx=6)
        Btn(sb, "Due only", self.select_due_customers, bg=a["amber"],
            hover="#b45309", fg="#1f2937", size=9, padx=10, pady=6).pack(side="left")
        self.send_tree = ttk.Treeview(left, columns=("Name", "Phone", "Due"),
                                      show="headings", selectmode="extended", height=16)
        for c, w in (("Name", 210), ("Phone", 130), ("Due", 100)):
            self.send_tree.heading(c, text=c); self.send_tree.column(c, anchor="center", width=w)
        self.send_tree.column("Name", anchor="w")
        self.send_tree.tag_configure("odd", background=a["row_alt"])
        self.send_tree.pack(fill="both", expand=True, pady=10)

        right = tk.Frame(top, bg=a["card"], padx=16, pady=14)
        right.pack(side="left", fill="both", expand=True)
        with self.db() as con:
            templates = con.execute("SELECT id,title,message FROM templates ORDER BY title").fetchall()
        self.load_send_customers()
        self._template_raw = ""
        self._send_templates_data = templates
        tk.Label(right, text="Template", bg=a["card"], fg=a["muted"], font=F(10)).pack(anchor="w")
        self.send_template = ttk.Combobox(right,
            values=[f"{r['id']} | {r['title']}" for r in templates],
            state="readonly", width=40)
        self.send_template.pack(fill="x", pady=(4, 10))
        self.send_template.bind("<<ComboboxSelected>>",
                                 lambda _e: self._load_send_template(templates))
        mh = tk.Frame(right, bg=a["card"]); mh.pack(fill="x")
        tk.Label(mh, text="Message", bg=a["card"], fg=a["muted"], font=F(10)).pack(side="left")
        self.char_lbl = tk.Label(mh, text="0 characters", bg=a["card"], fg=a["muted"], font=F(9))
        self.char_lbl.pack(side="right")
        self.send_message = tk.Text(right, height=10, bg=a["input"], fg=a["text"],
                                    insertbackground=a["text"], wrap="word", relief="flat",
                                    highlightthickness=1, highlightbackground=a["border"])
        self.send_message.pack(fill="both", expand=True, pady=(4, 6))
        self.send_message.bind("<KeyRelease>", lambda _e: self._update_char_count())
        tk.Label(right,
                 text="Variables: {NAME}   {DUE_AMOUNT} / {টাকার পরিমাণ}   {DATE}",
                 bg=a["card"], fg=a["muted"], font=F(9)).pack(anchor="w")
        tk.Label(right, text="Bubble preview:", bg=a["card"], fg=a["muted"],
                 font=F(9)).pack(anchor="w", pady=(8, 2))
        self.bubble_frame = tk.Frame(right, bg=a["card"])
        self.bubble_frame.pack(fill="x")
        self.bubble = tk.Label(self.bubble_frame, text="", bg="#dcf8c6", fg="#111827",
                               font=F(10), wraplength=340, justify="left",
                               padx=12, pady=8, anchor="w")
        self.bubble.pack(side="left")

        att = tk.Frame(right, bg=a["card"]); att.pack(fill="x", pady=(10, 0))
        self.attachment_path = tk.StringVar()
        Btn(att, "📎 Attach", self.choose_attachment, bg=a["panel"],
            hover=a["border"], fg=a["text"], size=9, padx=10, pady=6).pack(side="left")
        tk.Label(att, textvariable=self.attachment_path, bg=a["card"], fg=a["muted"],
                 anchor="w", font=F(9)).pack(side="left", fill="x", expand=True, padx=8)
        btns = tk.Frame(right, bg=a["card"]); btns.pack(fill="x", pady=(14, 0))
        Btn(btns, "👁 Preview", self.preview_messages, bg=a["purple"],
            hover="#6d28d9", size=10, padx=12, pady=9).pack(side="left")
        Btn(btns, "🚀 Cloud API", self.send_cloud_messages, bg=a["green"],
            hover=a["green_hover"], size=10, padx=12, pady=9).pack(side="left", padx=8)
        Btn(btns, "📱 Send All (Auto)", lambda: self.send_messages("WhatsApp Desktop"),
            bg=a["accent"], hover=a["accent_hover"], size=10,
            padx=12, pady=9).pack(side="left")
        Btn(btns, "☑ One-by-One",
            lambda: self.send_messages_sequential("WhatsApp Desktop"),
            bg="#0d9488", hover="#0f766e", size=10,
            padx=12, pady=9).pack(side="left", padx=8)
        self.send_tree.bind("<<TreeviewSelect>>", self._on_send_select)
        self._update_bubble()

    def _on_send_select(self, _e=None):
        self._refresh_send_preview()
        self._update_sel_count()
        self._update_bubble()

    def _update_bubble(self):
        if not hasattr(self, "bubble"):
            return
        text = self.send_message.get("1.0", "end-1c").strip() if hasattr(self, "send_message") else ""
        if len(text) > 280:
            text = text[:280] + "…"
        self.bubble.config(text=text or "—")

    def _update_sel_count(self):
        if hasattr(self, "sel_count"):
            self.sel_count.config(text=f"{len(self.send_tree.selection())} selected")

    def _update_char_count(self):
        if hasattr(self, "char_lbl"):
            n = len(self.send_message.get("1.0", "end-1c"))
            self.char_lbl.config(text=f"{n} characters")
        self._update_bubble()

    def select_due_customers(self):
        with self.db() as con:
            ids = [str(r[0]) for r in con.execute("SELECT id FROM customers WHERE due_amount>0").fetchall()]
        visible = [i for i in ids if self.send_tree.exists(i)]
        self.send_tree.selection_set(visible)
        self.toast(f"{len(visible)} due customer(s) selected")

    def load_send_customers(self):
        if not hasattr(self, "send_tree"): return
        selected = list(self.send_tree.selection())
        q = self.send_q.get().strip() if hasattr(self, "send_q") else ""
        for item in self.send_tree.get_children():
            self.send_tree.delete(item)
        with self.db() as con:
            rows = con.execute("SELECT * FROM customers WHERE name LIKE ? OR phone LIKE ? ORDER BY name",
                               (f"%{q}%", f"%{q}%")).fetchall()
        for i, row in enumerate(rows):
            self.send_tree.insert("", "end", iid=str(row["id"]),
                                  values=(row["name"], row["phone"], f"{row['due_amount']:,.2f}"),
                                  tags=("odd",) if i % 2 else ())
        keep = [i for i in selected if self.send_tree.exists(i)]
        if keep: self.send_tree.selection_set(keep)
        self._update_sel_count()

    def _selected_template_id(self):
        value = self.send_template.get()
        if not value or " | " not in value: return None
        try: return int(value.split(" | ")[0])
        except ValueError: return None

    def _load_send_template(self, templates):
        tid = self._selected_template_id()
        if tid is None: return
        match = [r for r in templates if r["id"] == tid]
        if not match: return
        self._template_raw = match[0]["message"]
        self._refresh_send_preview()

    def _refresh_send_preview(self):
        try:
            if not getattr(self, "_template_raw", ""):
                self._update_char_count()
                self._update_bubble()
                return
            sel = self.send_tree.selection()
            if not sel:
                self.send_message.delete("1.0", "end")
                self.send_message.insert("1.0", self._template_raw)
                self._update_char_count()
                self._update_bubble()
                return
            try: cid = int(sel[0])
            except (TypeError, ValueError): return
            with self.db() as con:
                customer = con.execute("SELECT * FROM customers WHERE id=?", (cid,)).fetchone()
            if not customer: return
            rendered = self.render_message(self._template_raw, customer)
            self.send_message.delete("1.0", "end")
            self.send_message.insert("1.0", rendered)
            self._update_char_count()
            self._update_bubble()
        except Exception as exc:
            print(f"[preview] {exc}")

    def choose_attachment(self):
        path = filedialog.askopenfilename(title="Choose image or document")
        if path: self.attachment_path.set(os.path.basename(path))

    def preview_messages(self):
        ids = self.send_tree.selection()
        if not ids:
            return messagebox.showwarning("No selection", "Select at least one customer.")
        text = self._template_raw or self.send_message.get("1.0", "end-1c").strip()
        if not text:
            return messagebox.showwarning("No message", "Pick a template or write a message.")
        a = self.A
        with self.db() as con:
            customers = con.execute(f"SELECT * FROM customers WHERE id IN ({','.join('?' * len(ids))})", ids).fetchall()
        win = tk.Toplevel(self); win.title(f"Preview — {len(customers)} customer(s)")
        win.configure(bg=a["card"]); win.geometry("600x650")
        txt = tk.Text(win, bg=a["input"], fg=a["text"], wrap="word", relief="flat",
                      font=F(10), padx=14, pady=12)
        txt.pack(fill="both", expand=True, padx=14, pady=14)
        for c in customers:
            txt.insert("end", f"📱  {c['name']}  ({c['phone']})  — due {c['due_amount']:,.2f} TK\n{'─' * 52}\n")
            txt.insert("end", self.render_message(text, c) + "\n\n\n")
        txt.config(state="disabled")

    def send_messages(self, channel):
        ids = self.send_tree.selection()
        raw = getattr(self, "_template_raw", "")
        text = raw.strip() if raw else self.send_message.get("1.0", "end-1c").strip()
        if not ids or not text:
            return messagebox.showwarning("Missing information", "Select customer(s) and write a message.")
        template_id = self._selected_template_id()
        with self.db() as con:
            customers = con.execute(
                f"SELECT * FROM customers WHERE id IN ({','.join('?' * len(ids))})", ids
            ).fetchall()
        if channel != "WhatsApp Desktop":
            return messagebox.showerror("Unsupported", channel)
        valid, invalid = [], []
        for c in customers:
            phone = self.whatsapp_phone(c["phone"])
            if phone:
                valid.append((c, phone))
            else:
                invalid.append(c)
        if not valid:
            return messagebox.showerror(
                "No valid phones",
                f"All {len(customers)} selected customer(s) have invalid phone numbers.")
        self._bulk_sender(valid, text, template_id, invalid)

    def _bulk_sender(self, valid, text, template_id, invalid):
        a = self.A
        win = tk.Toplevel(self)
        win.title(f"Bulk Send — {len(valid)} customer(s)")
        win.configure(bg=a["card"])
        win.geometry("680x740")
        win.transient(self)
        tk.Label(win, text="📤 Bulk WhatsApp Sender", bg=a["card"], fg=a["text"],
                 font=F(16, "bold")).pack(pady=(18, 2))
        tk.Label(win,
                 text=f"{len(valid)} valid  ·  {len(invalid)} skipped (invalid phone)",
                 bg=a["card"], fg=a["muted"], font=F(9)).pack(pady=(0, 8))
        prog = tk.Frame(win, bg=a["card"])
        prog.pack(fill="x", padx=28, pady=4)
        prog_lbl = tk.Label(prog, text=f"0 / {len(valid)}", bg=a["card"],
                            fg=a["muted"], font=F(10))
        prog_lbl.pack(side="left")
        prog_bar = tk.Frame(prog, bg=a["border"], height=8)
        prog_bar.pack(side="right", fill="x", expand=True, padx=(12, 0))
        prog_fill = tk.Frame(prog_bar, bg=a["green"], height=8, width=0)
        prog_fill.place(x=0, y=0)
        info = tk.Frame(win, bg=a["panel"], padx=14, pady=10)
        info.pack(fill="x", padx=28, pady=8)
        cur_lbl = tk.Label(info, text="Ready to start", bg=a["panel"],
                           fg=a["accent"], font=F(13, "bold"), anchor="w")
        cur_lbl.pack(anchor="w")
        phone_lbl = tk.Label(info, text="", bg=a["panel"], fg=a["muted"], font=F(9))
        phone_lbl.pack(anchor="w")
        opts = tk.Frame(win, bg=a["card"])
        opts.pack(fill="x", padx=28, pady=6)
        pace_var = tk.DoubleVar(value=0.40)
        tk.Label(opts, text="Delay between sends (s):", bg=a["card"],
                 fg=a["muted"], font=F(9)).pack(side="left")
        tk.Spinbox(opts, from_=0.1, to=3.0, increment=0.1, textvariable=pace_var,
                   width=6, bg=a["input"], fg=a["text"],
                   insertbackground=a["text"], relief="flat",
                   highlightthickness=1, highlightbackground=a["border"]).pack(side="left", padx=6)
        tk.Label(opts, text="(0.4 recommended)", bg=a["card"],
                 fg=a["muted"], font=F(8)).pack(side="left")
        auto_var = tk.IntVar(value=1)
        tk.Checkbutton(opts, text="Auto-advance", variable=auto_var,
                       bg=a["card"], fg=a["text"], activebackground=a["card"],
                       selectcolor=a["input"], font=F(9)).pack(side="right")
        tk.Label(win, text="Live log", bg=a["card"], fg=a["muted"],
                 font=F(9)).pack(anchor="w", padx=28, pady=(8, 2))
        log_frame = tk.Frame(win, bg=a["input"], highlightthickness=1,
                             highlightbackground=a["border"])
        log_frame.pack(fill="both", expand=True, padx=28, pady=(0, 10))
        log = tk.Text(log_frame, bg=a["input"], fg=a["text"], wrap="word",
                      relief="flat", font=F(9), padx=10, pady=8)
        log.pack(fill="both", expand=True)
        log.tag_config("ok", foreground=a["green"])
        log.tag_config("skip", foreground=a["amber"])
        log.tag_config("err", foreground=a["red"])
        log.tag_config("done", foreground=a["accent"])
        status = tk.Label(win, text="", bg=a["card"], fg=a["green"], font=F(10, "bold"))
        status.pack(pady=(0, 4))
        state = {"idx": 0, "running": False, "sent": 0, "failed": 0, "cancelled": False}

        def log_msg(msg, tag=None):
            log.insert("end", msg + "\n", tag or "")
            log.see("end")

        def update_progress():
            total = len(valid); cur = state["idx"]
            prog_lbl.config(text=f"{cur} / {total}")
            prog_bar.update_idletasks()
            bw = prog_bar.winfo_width() or 240
            prog_fill.config(width=int((cur / total) * bw) if total else 0)

        def send_one():
            if state["idx"] >= len(valid):
                return finish()
            c, phone = valid[state["idx"]]
            name = c["name"] or "Unknown"
            msg = self.render_message(text, c)
            url = "whatsapp://send?phone=" + phone + "&text=" + urllib.parse.quote(msg)
            cur_lbl.config(text=name)
            phone_lbl.config(text=phone)
            try:
                self.open_whatsapp_desktop(url)
                with self.db() as con:
                    con.execute(
                        "INSERT INTO messages(customer_id,template_id,message,channel,status,created_at) "
                        "VALUES(?,?,?,?,?,?)",
                        (c["id"], template_id, msg, "WhatsApp Desktop",
                         "Draft Opened", datetime.now().isoformat(timespec="seconds")))
                state["sent"] += 1
                log_msg(f"✓  {name}  ({phone})", "ok")
            except Exception as exc:
                state["failed"] += 1
                log_msg(f"✗  {name}  ({phone})  — {exc}", "err")
            state["idx"] += 1
            update_progress()

        def next_send():
            if state["cancelled"]:
                return finish()
            if state["idx"] >= len(valid):
                return finish()
            send_one()
            if state["idx"] < len(valid):
                delay_ms = int(max(0.1, pace_var.get()) * 1000)
                win.after(delay_ms, next_send)
            else:
                win.after(200, finish)

        def start():
            if state["running"]:
                return
            state["running"] = True
            start_btn.lbl.config(state="disabled")
            log_msg(f"▶  Starting {len(valid)} send(s)…", "done")
            win.after(300, next_send)

        def one_click():
            if state["running"] or state["idx"] >= len(valid):
                return
            send_one()
            if state["idx"] >= len(valid):
                finish()

        def skip_one():
            if state["idx"] >= len(valid):
                return
            c, _ = valid[state["idx"]]
            log_msg(f"⏭  Skipped {c['name']}", "skip")
            state["idx"] += 1
            update_progress()
            if state["idx"] < len(valid):
                c2, p2 = valid[state["idx"]]
                cur_lbl.config(text=c2["name"] or "")
                phone_lbl.config(text=p2)
            else:
                finish()

        def finish():
            state["running"] = False
            update_progress()
            prog_fill.config(bg=a["green"])
            cur_lbl.config(text="🎉 All done!")
            phone_lbl.config(text="")
            if invalid:
                log_msg(f"\n⚠ {len(invalid)} customer(s) skipped (invalid phone):", "skip")
                for c in invalid:
                    log_msg(f"    – {c['name']}  ({c['phone']})", "skip")
            status.config(
                text=f"✅ Sent {state['sent']}  ·  Failed {state['failed']}  ·  Skipped {len(invalid)}",
                fg=a["green"] if state["failed"] == 0 else a["amber"])
            close_btn.lbl.config(text="🎉 Close", state="normal")
            manual_btn.lbl.config(state="disabled")
            skip_btn.lbl.config(state="disabled")
            start_btn.lbl.config(state="disabled")
            if hasattr(self, "history_tree"):
                try: self.load_history()
                except Exception: pass
            self._update_status()
            if state["failed"] == 0 and state["sent"] > 0:
                try:
                    self.confetti(); self.play_sound("ok")
                except Exception: pass

        def cancel():
            state["cancelled"] = True
            log_msg("⏹  Cancelled by user", "err")
            finish()

        btns = tk.Frame(win, bg=a["card"])
        btns.pack(pady=12)
        start_btn = Btn(btns, "▶  Send All (auto)", start, bg=a["green"],
                        hover=a["green_hover"], size=11, padx=20, pady=10)
        start_btn.pack(side="left", padx=4)
        manual_btn = Btn(btns, "Open Next", one_click, bg=a["accent"],
                         hover=a["accent_hover"], size=10, padx=16, pady=10)
        manual_btn.pack(side="left", padx=4)
        skip_btn = Btn(btns, "⏭ Skip", skip_one, bg=a["panel"],
                       hover=a["border"], fg=a["text"], size=10, padx=16, pady=10)
        skip_btn.pack(side="left", padx=4)
        stop_btn = Btn(btns, "⏹ Stop", cancel, bg=a["red"],
                       hover=a["red_hover"], size=10, padx=16, pady=10)
        stop_btn.pack(side="left", padx=4)
        close_btn = Btn(btns, "✕ Close", win.destroy, bg=a["panel"],
                        hover=a["border"], fg=a["text"], size=10, padx=16, pady=10)
        close_btn.pack(side="left", padx=4)
        if auto_var.get():
            win.after(500, start)

    def send_messages_sequential(self, channel):
        ids = self.send_tree.selection()
        raw = getattr(self, "_template_raw", "")
        text = raw.strip() if raw else self.send_message.get("1.0", "end-1c").strip()
        if not ids or not text:
            return messagebox.showwarning("Missing information", "Select customer(s) and write a message.")
        template_id = self._selected_template_id()
        with self.db() as con:
            customers = con.execute(
                f"SELECT * FROM customers WHERE id IN ({','.join('?' * len(ids))})", ids
            ).fetchall()
        if channel != "WhatsApp Desktop":
            return messagebox.showerror("Unsupported", channel)
        valid, invalid = [], []
        for c in customers:
            phone = self.whatsapp_phone(c["phone"])
            if phone:
                valid.append((c, phone))
            else:
                invalid.append(c)
        if not valid:
            return messagebox.showerror(
                "No valid phones",
                f"All {len(customers)} selected customer(s) have invalid phone numbers.")
        self._bulk_sender(valid, text, template_id, invalid)

    def send_cloud_messages(self):
        ids = self.send_tree.selection()
        raw = getattr(self, "_template_raw", "")
        text = raw.strip() if raw else self.send_message.get("1.0", "end-1c").strip()
        if not ids or not text:
            return messagebox.showwarning("Missing", "Select customer(s) and write a message.")
        token, phone_id = self.setting("whatsapp_cloud_token"), self.setting("whatsapp_phone_id")
        if not token or not phone_id:
            return messagebox.showwarning("Cloud API settings",
                "Open Settings and enter Access Token + Phone Number ID.")
        template_id = self._selected_template_id()
        with self.db() as con:
            customers = con.execute(f"SELECT * FROM customers WHERE id IN ({','.join('?' * len(ids))})", ids).fetchall()
        attachment = self.attachment_path.get().strip()
        try:
            media_id = self.cloud_upload_media(attachment) if attachment else None
        except Exception as exc:
            return messagebox.showerror("Upload failed", str(exc))
        results = []
        for customer in customers:
            body = self.render_message(text, customer)
            try:
                self.cloud_send_message(self.whatsapp_phone(customer["phone"]),
                                         body, media_id, attachment)
                results.append((customer, body, "Sent"))
            except Exception as exc:
                results.append((customer, body, f"Failed: {str(exc)[:90]}"))
        with self.db() as con:
            for c, body, status in results:
                con.execute("INSERT INTO messages(customer_id,template_id,message,channel,status,created_at) VALUES(?,?,?,?,?,?)",
                            (c["id"], template_id, body, "WhatsApp Cloud API", status,
                             datetime.now().isoformat(timespec="seconds")))
        self._update_status()
        sent = sum(1 for _c, _b, s in results if s == "Sent")
        failed = len(results) - sent
        if sent:
            self.play_sound("ok"); self.confetti()
        messagebox.showinfo("Cloud API result", f"Sent: {sent}\nFailed: {failed}")

    def cloud_url(self, endpoint):
        version = self.setting("whatsapp_api_version", "v23.0")
        return f"https://graph.facebook.com/{version}/{self.setting('whatsapp_phone_id')}/{endpoint}"

    def cloud_upload_media(self, path):
        if not os.path.isfile(path):
            raise ValueError("Attachment not found.")
        boundary = "----TUBROSEBoundary"
        mime = mimetypes.guess_type(path)[0] or "application/octet-stream"
        filename = os.path.basename(path)
        with open(path, "rb") as file:
            content = file.read()
        body = (f"--{boundary}\r\nContent-Disposition: form-data; name=\"messaging_product\"\r\n\r\nwhatsapp\r\n"
                f"--{boundary}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"{filename}\"\r\n"
                f"Content-Type: {mime}\r\n\r\n").encode() + content + f"\r\n--{boundary}--\r\n".encode()
        req = urllib.request.Request(self.cloud_url("media"), data=body, method="POST")
        req.add_header("Authorization", "Bearer " + self.setting("whatsapp_cloud_token"))
        req.add_header("Content-Type", f"multipart/form-data; boundary={boundary}")
        with urllib.request.urlopen(req, timeout=60) as response:
            return json.loads(response.read().decode())["id"]

    def cloud_send_message(self, phone, body, media_id=None, attachment=""):
        if not phone: raise ValueError("Invalid phone number")
        payload = {"messaging_product": "whatsapp", "recipient_type": "individual", "to": phone}
        if media_id:
            mime = mimetypes.guess_type(attachment)[0] or "application/octet-stream"
            kind = ("image" if mime.startswith("image/") else
                    "video" if mime.startswith("video/") else
                    "audio" if mime.startswith("audio/") else "document")
            payload["type"] = kind
            payload[kind] = {"id": media_id}
            if kind != "audio": payload[kind]["caption"] = body
            if kind == "document": payload[kind]["filename"] = os.path.basename(attachment)
        else:
            payload.update({"type": "text", "text": {"preview_url": False, "body": body}})
        data = json.dumps(payload).encode()
        req = urllib.request.Request(self.cloud_url("messages"), data=data, method="POST")
        req.add_header("Authorization", "Bearer " + self.setting("whatsapp_cloud_token"))
        req.add_header("Content-Type", "application/json")
        with urllib.request.urlopen(req, timeout=30):
            pass

    def page_history(self):
        a = self.A
        self.header("Message History", "Every message you sent or drafted")
        bar = tk.Frame(self.content, bg=a["bg"]); bar.pack(fill="x", pady=(0, 12))
        self.hist_q = tk.StringVar()
        wrap, entry = self.search_entry(bar, self.hist_q, self.load_history, width=22)
        wrap.pack(side="left")
        self.search_entries["history"] = entry
        self.hist_channel = tk.StringVar(value="All channels")
        self.hist_status = tk.StringVar(value="All statuses")
        ttk.Combobox(bar, textvariable=self.hist_channel, state="readonly", width=18,
                     values=("All channels", "WhatsApp Desktop", "WhatsApp Cloud API")).pack(side="left", padx=8)
        ttk.Combobox(bar, textvariable=self.hist_status, state="readonly", width=16,
                     values=("All statuses", "Sent", "Draft Opened", "Failed")).pack(side="left")
        self.hist_channel.trace_add("write", lambda *_a: self.load_history())
        self.hist_status.trace_add("write", lambda *_a: self.load_history())
        right = tk.Frame(bar, bg=a["bg"]); right.pack(side="right")
        Btn(right, "⟳ Refresh", self.load_history, bg=a["panel"],
            hover=a["border"], fg=a["text"], size=10, padx=12, pady=8).pack(side="right", padx=(6, 0))
        Btn(right, "⇩ Export CSV", self.export_history_csv, bg=a["purple"],
            hover="#6d28d9", size=10, padx=12, pady=8).pack(side="right")
        box = tk.Frame(self.content, bg=a["card"], padx=10, pady=10)
        box.pack(fill="both", expand=True)
        self.history_tree = ttk.Treeview(box,
            columns=("Customer", "Channel", "Status", "Message", "Date"),
            show="headings")
        for c, w in (("Customer", 170), ("Channel", 160), ("Status", 130),
                     ("Message", 460), ("Date", 160)):
            self.history_tree.heading(c, text=c); self.history_tree.column(c, anchor="center", width=w)
        self.history_tree.column("Customer", anchor="w")
        self.history_tree.column("Message", anchor="w")
        self.history_tree.tag_configure("odd", background=a["row_alt"])
        self.history_tree.pack(fill="both", expand=True)
        self.hist_count = tk.Label(box, text="", bg=a["card"], fg=a["muted"], font=F(9))
        self.hist_count.pack(anchor="e", pady=(6, 0))
        self.load_history()

    def load_history(self):
        if not hasattr(self, "history_tree"): return
        q = self.hist_q.get().strip() if hasattr(self, "hist_q") else ""
        sql = """SELECT c.name, m.channel, m.status, m.message, m.created_at FROM messages m
                 LEFT JOIN customers c ON c.id=m.customer_id
                 WHERE (m.message LIKE ? OR c.name LIKE ?)"""
        params = [f"%{q}%", f"%{q}%"]
        ch = self.hist_channel.get() if hasattr(self, "hist_channel") else "All channels"
        st = self.hist_status.get() if hasattr(self, "hist_status") else "All statuses"
        if ch != "All channels":
            sql += " AND m.channel=?"; params.append(ch)
        if st != "All statuses":
            sql += " AND m.status=?"; params.append(st)
        sql += " ORDER BY m.id DESC LIMIT 500"
        for x in self.history_tree.get_children():
            self.history_tree.delete(x)
        with self.db() as con:
            rows = con.execute(sql, params).fetchall()
        for i, r in enumerate(rows):
            msg = r["message"] or ""
            self.history_tree.insert("", "end",
                values=(r["name"] or "Deleted customer", r["channel"], r["status"],
                        msg[:120] + ("…" if len(msg) > 120 else ""), r["created_at"]),
                tags=("odd",) if i % 2 else ())
        self.hist_count.config(text=f"{len(rows)} message(s) shown (latest 500)")

    def export_history_csv(self):
        path = filedialog.asksaveasfilename(defaultextension=".csv",
                                            filetypes=[("CSV files", "*.csv")])
        if not path: return
        try:
            with self.db() as con:
                rows = con.execute("""SELECT c.name, m.channel, m.status, m.message, m.created_at
                                      FROM messages m LEFT JOIN customers c ON c.id=m.customer_id
                                      ORDER BY m.id DESC""").fetchall()
            with open(path, "w", encoding="utf-8-sig", newline="") as f:
                writer = csv.writer(f)
                writer.writerow(["Customer", "Channel", "Status", "Message", "Date"])
                for r in rows:
                    writer.writerow([r["name"] or "Deleted customer", r["channel"],
                                     r["status"], r["message"], r["created_at"]])
            self.toast("History exported")
        except Exception as exc:
            messagebox.showerror("Export failed", str(exc))

    def _settings_card(self, parent, title):
        a = self.A
        card = tk.Frame(parent, bg=a["card"], padx=18, pady=14)
        tk.Label(card, text=title, bg=a["card"], fg=a["text"],
                 font=F(12, "bold")).pack(anchor="w", pady=(0, 10))
        return card

    def _settings_field(self, card, label, var, show=None, width=60):
        a = self.A
        tk.Label(card, text=label, bg=a["card"], fg=a["muted"],
                 font=F(10)).pack(anchor="w", pady=(6, 3))
        e = tk.Entry(card, textvariable=var, width=width, bg=a["input"], fg=a["text"],
                     insertbackground=a["text"], relief="flat", highlightthickness=1,
                     highlightbackground=a["border"], show=show or "")
        e.pack(ipady=6, anchor="w")
        return e

    def page_settings(self):
        a = self.A
        self.header("Settings", "API credentials are stored only in this app's local database")
        wrap = tk.Frame(self.content, bg=a["bg"]); wrap.pack(fill="both", expand=True)
        col1 = tk.Frame(wrap, bg=a["bg"]); col1.pack(side="left", fill="both", expand=True, padx=(0, 10))
        col2 = tk.Frame(wrap, bg=a["bg"]); col2.pack(side="left", fill="both", expand=True)

        card = self._settings_card(col1, "🚀  WhatsApp Cloud API"); card.pack(fill="x", pady=(0, 14))
        vars_ = {}
        vars_["whatsapp_cloud_token"] = tk.StringVar(value=self.setting("whatsapp_cloud_token"))
        self._settings_field(card, "Access Token", vars_["whatsapp_cloud_token"], show="•")
        vars_["whatsapp_phone_id"] = tk.StringVar(value=self.setting("whatsapp_phone_id"))
        self._settings_field(card, "Phone Number ID", vars_["whatsapp_phone_id"], width=30)
        row = tk.Frame(card, bg=a["card"]); row.pack(anchor="w", pady=(6, 0))
        vars_["whatsapp_api_version"] = tk.StringVar(value=self.setting("whatsapp_api_version", "v23.0"))
        tk.Label(row, text="API version", bg=a["card"], fg=a["muted"],
                 font=F(10)).pack(side="left")
        tk.Entry(row, textvariable=vars_["whatsapp_api_version"], width=12,
                 bg=a["input"], fg=a["text"], relief="flat",
                 highlightthickness=1, highlightbackground=a["border"]).pack(side="left", padx=8, ipady=4)
        vars_["whatsapp_country_code"] = tk.StringVar(value=self.setting("whatsapp_country_code", "880"))
        tk.Label(row, text="Country code", bg=a["card"], fg=a["muted"],
                 font=F(10)).pack(side="left", padx=(16, 0))
        tk.Entry(row, textvariable=vars_["whatsapp_country_code"], width=8,
                 bg=a["input"], fg=a["text"], relief="flat",
                 highlightthickness=1, highlightbackground=a["border"]).pack(side="left", padx=8, ipady=4)

        card2 = self._settings_card(col1, "🗃  Inventory Sync"); card2.pack(fill="x")
        vars_["inventory_db_path"] = tk.StringVar(value=self.setting("inventory_db_path", DEFAULT_INVENTORY_DB))
        tk.Label(card2, text="Inventory database path", bg=a["card"], fg=a["muted"],
                 font=F(10)).pack(anchor="w", pady=(6, 3))
        prow = tk.Frame(card2, bg=a["card"]); prow.pack(anchor="w")
        tk.Entry(prow, textvariable=vars_["inventory_db_path"], width=52,
                 bg=a["input"], fg=a["text"], relief="flat",
                 highlightthickness=1, highlightbackground=a["border"]).pack(side="left", ipady=6)
        Btn(prow, "Browse…", lambda: vars_["inventory_db_path"].set(
            filedialog.askopenfilename(title="Select DB",
                                        filetypes=[("SQLite", "*.db"), ("All", "*.*")])
            or vars_["inventory_db_path"].get()),
            bg=a["panel"], hover=a["border"], fg=a["text"], size=9,
            padx=12, pady=7).pack(side="left", padx=8)

        def save_all():
            with self.db() as con:
                for k, v in vars_.items():
                    con.execute("INSERT OR REPLACE INTO settings(key,value) VALUES(?,?)",
                                (k, v.get().strip()))
            self.toast("Settings saved")

        brow = tk.Frame(card2, bg=a["card"]); brow.pack(anchor="w", pady=12)
        Btn(brow, "💾 Save", save_all, bg=a["green"], hover=a["green_hover"],
            padx=16, pady=8).pack(side="left")
        Btn(brow, "⟳ Sync Now", self.sync_inventory, bg="#0d9488",
            hover="#0f766e", padx=14, pady=8).pack(side="left", padx=8)

        card3 = self._settings_card(col2, "🎨  Appearance"); card3.pack(fill="x", pady=(0, 14))
        theme_name = "Dark" if self.setting("theme", "dark") == "dark" else "Light"
        tk.Label(card3, text=f"Theme: {theme_name}", bg=a["card"], fg=a["muted"],
                 font=F(10)).pack(anchor="w")
        Btn(card3, "🌙 / ☀️  Toggle theme", self.toggle_theme, bg=a["panel"],
            hover=a["border"], fg=a["text"], padx=14, pady=8).pack(anchor="w", pady=(8, 0))
        Btn(card3, "🎨  Accent color", self.accent_dialog, bg=a["panel"],
            hover=a["border"], fg=a["text"], padx=14, pady=8).pack(anchor="w", pady=(6, 0))
        sound_on = self.setting("sound", "1") == "1"
        Btn(card3, f"🔔  Sound: {'ON' if sound_on else 'OFF'}",
            lambda: (self.set_setting("sound", "0" if sound_on else "1"),
                     self.toast(f"Sound {'OFF' if sound_on else 'ON'}"),
                     self.navigate("settings")),
            bg=a["panel"], hover=a["border"], fg=a["text"],
            padx=14, pady=8).pack(anchor="w", pady=(6, 0))

        card4 = self._settings_card(col2, "💾  Data Management"); card4.pack(fill="x", pady=(0, 14))
        brow2 = tk.Frame(card4, bg=a["card"]); brow2.pack(anchor="w")
        Btn(brow2, "💾 Backup", self.backup_database, bg=a["accent"],
            hover=a["accent_hover"], padx=14, pady=8).pack(side="left")
        Btn(brow2, "♻ Restore", self.restore_database, bg=a["amber"],
            hover="#b45309", fg="#1f2937", padx=14, pady=8).pack(side="left", padx=8)
        Btn(brow2, "📁 Open Folder", self.open_data_folder, bg=a["panel"],
            hover=a["border"], fg=a["text"], padx=14, pady=8).pack(side="left")
        tk.Label(card4, text=f"DB: {DB_FILE}", bg=a["card"], fg=a["muted"],
                 font=F(9), wraplength=420,
                 justify="left").pack(anchor="w", pady=(10, 0))

        card5 = self._settings_card(col2, "ℹ️  About & Shortcuts"); card5.pack(fill="x")
        info = (f"TUBROSE Messenger v{VERSION}\n\n"
                "Shortcuts:\n"
                "  Ctrl+K    → Command palette\n"
                "  Ctrl+1…6  → Switch pages\n"
                "  Ctrl+F    → Search\n"
                "  Ctrl+N    → New customer/template\n"
                "  F5        → Sync\n\n"
                "Inline edit: double-click Due cell\n"
                "Right-click: customer context menu\n"
                "Undo: click UNDO in delete toast")
        tk.Label(card5, text=info, bg=a["card"], fg=a["muted"],
                 font=F(9), justify="left").pack(anchor="w")

    def backup_database(self):
        default = "tubrose_backup_" + datetime.now().strftime("%Y%m%d_%H%M%S") + ".db"
        path = filedialog.asksaveasfilename(defaultextension=".db", initialfile=default,
                                            filetypes=[("SQLite", "*.db")])
        if not path: return
        try:
            shutil.copyfile(DB_FILE, path); self.toast("Backup saved")
        except Exception as exc:
            messagebox.showerror("Backup failed", str(exc))

    def restore_database(self):
        path = filedialog.askopenfilename(filetypes=[("SQLite", "*.db"), ("All", "*.*")])
        if not path: return
        if not messagebox.askyesno("Restore", "This REPLACES all data. Continue?"): return
        try:
            shutil.copyfile(path, DB_FILE)
            self.toast("Backup restored — restart if stale")
            self._update_status()
        except Exception as exc:
            messagebox.showerror("Restore failed", str(exc))

    def open_data_folder(self):
        try: os.startfile(APP_DIR)
        except (AttributeError, OSError):
            messagebox.showinfo("Data folder", APP_DIR)


if __name__ == "__main__":
    MessengerApp().mainloop()