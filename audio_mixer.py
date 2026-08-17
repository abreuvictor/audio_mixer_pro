"""
AudioMixer Pro - Controle de Áudio por Categoria com Hotkeys e OSD (On-Screen Display)
=============================================================
Detecta automaticamente processos de áudio, classifica em categorias
(Jogos, Mídia, Comunicação, Navegador, Sistema) e permite controle
individual e por grupo via hotkeys globais — ideal para a Rise Mode Vision 01.

Detecção automática de jogos via Steam (libraryfolders.vdf).

v1.2: Adicionado OSD (Popup de Volume) flutuante e Topmost para sobrepor jogos.
"""

import json
import os
import re
import sys
import time
import threading
import logging
import queue
import tkinter as tk
from tkinter import ttk
from pathlib import Path
from dataclasses import dataclass, field
from enum import Enum
from typing import Optional

# --- Dependências ---
try:
    import psutil
    import keyboard
    from pycaw.pycaw import AudioUtilities
    from comtypes import CLSCTX_ALL
    from ctypes import cast, POINTER
    import pystray
    from PIL import Image, ImageDraw
    import winreg
    import ctypes
    from ctypes import wintypes
except ImportError as e:
    msg = f"[ERRO] Dependencia faltando: {e}\nInstale com: pip install pycaw psutil pystray Pillow keyboard comtypes"
    if sys.stdout is not None:
        print(msg)
    try:
        ctypes.windll.user32.MessageBoxW(0, msg, "AudioMixer Pro", 0x10)
    except Exception:
        pass
    sys.exit(1)


# =====================================================================
# SINGLE INSTANCE LOCK (Windows Mutex)
# =====================================================================

# Usa CreateMutexW para garantir que apenas uma instância rode
MUTEX_NAME = "Global\\AudioMixerPro_SingleInstance_Mutex"
ERROR_ALREADY_EXISTS = 183
_mutex_handle = None

def acquire_single_instance_lock() -> bool:
    """
    Tenta adquirir um lock global. Retorna True se for a primeira instância,
    False se já existe outra rodando.
    """
    global _mutex_handle
    kernel32 = ctypes.windll.kernel32
    kernel32.CreateMutexW.argtypes = [wintypes.LPVOID, wintypes.BOOL, wintypes.LPCWSTR]
    kernel32.CreateMutexW.restype = wintypes.HANDLE

    _mutex_handle = kernel32.CreateMutexW(None, True, MUTEX_NAME)
    last_error = kernel32.GetLastError()

    if last_error == ERROR_ALREADY_EXISTS:
        return False
    return _mutex_handle != 0

def release_single_instance_lock():
    """Libera o mutex ao sair."""
    global _mutex_handle
    if _mutex_handle:
        try:
            ctypes.windll.kernel32.ReleaseMutex(_mutex_handle)
            ctypes.windll.kernel32.CloseHandle(_mutex_handle)
        except Exception:
            pass
        _mutex_handle = None

def show_already_running_notification():
    """Mostra um aviso amigável de que o programa já está rodando."""
    msg = (
        "O AudioMixer Pro já está rodando!\n\n"
        "Verifique o ícone na bandeja do sistema (canto inferior direito, "
        "pode estar nos ícones ocultos — seta para cima).\n\n"
        "Para encerrar a instância atual, use o stop.bat ou clique em "
        "'Sair' no menu do tray."
    )
    try:
        ctypes.windll.user32.MessageBoxW(0, msg, "AudioMixer Pro", 0x40)
    except Exception:
        pass


# --- Configuração de Logging ---
LOG_DIR = Path(__file__).parent / "logs"
LOG_DIR.mkdir(exist_ok=True)

_handlers: list = [logging.FileHandler(LOG_DIR / "audio_mixer.log", encoding="utf-8")]
if sys.stdout is not None:
    try:
        _handlers.append(logging.StreamHandler())
    except Exception:
        pass

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=_handlers,
)
log = logging.getLogger("AudioMixerPro")


# =====================================================================
# INTERFACE OSD (POPUP FLUTUANTE TOPMOST)
# =====================================================================

class OSDManager:
    """Gerencia uma janela de notificação (OSD) sobreposta aos jogos."""
    def __init__(self):
        self.q = queue.Queue()
        self.root = None
        self.timer = None
        # Roda o Tkinter em uma thread separada para não bloquear o áudio
        threading.Thread(target=self._run_tk, daemon=True).start()

    def _run_tk(self):
        self.root = tk.Tk()
        self.root.overrideredirect(True) # Remove bordas
        self.root.attributes('-topmost', True) # Mantém acima de TUDO
        self.root.attributes('-alpha', 0.9) # Leve transparência
        self.root.config(bg='#1a1a2e')

        # Centralizado na parte inferior da tela
        sw = self.root.winfo_screenwidth()
        sh = self.root.winfo_screenheight()
        w, h = 320, 60
        x = (sw - w) // 2
        y = sh - h - 150 
        self.root.geometry(f"{w}x{h}+{x}+{y}")

        self.label = tk.Label(self.root, text="", fg="white", bg="#1a1a2e", font=("Segoe UI", 12, "bold"))
        self.label.pack(pady=(8, 2))

        style = ttk.Style(self.root)
        style.theme_use('clam')
        style.configure("TProgressbar", foreground='#e94560', background='#e94560', troughcolor='#0f0f1a')

        self.progress = ttk.Progressbar(self.root, orient="horizontal", length=290, mode="determinate", style="TProgressbar")
        self.progress.pack(pady=2)

        self.root.withdraw() # Inicia invisível
        self._check_queue()
        self.root.mainloop()

    def _check_queue(self):
        try:
            while True:
                text, value = self.q.get_nowait()
                self._update_ui(text, value)
        except queue.Empty:
            pass
        # Checa novas requisições a cada 50ms (Thread-safe)
        self.root.after(50, self._check_queue)

    def _update_ui(self, text, value):
        self.label.config(text=text)
        self.progress['value'] = value
        
        self.root.deiconify() # Mostra a janela
        self.root.lift() # Garante que venha pra frente
        self.root.attributes('-topmost', True) # Reforça o estado de topmost
        
        if self.timer:
            self.root.after_cancel(self.timer)
        # Oculta automaticamente após 2 segundos
        self.timer = self.root.after(2000, self.root.withdraw)

    def show(self, text: str, value: int):
        """Envia os dados para a fila da interface gráfica."""
        self.q.put((text, value))


# =====================================================================
# CATEGORIAS E BANCO DE DADOS DE PROCESSOS
# =====================================================================

class Category(str, Enum):
    GAME = "game"
    MEDIA = "media"
    COMMUNICATION = "communication"
    BROWSER = "browser"
    SYSTEM = "system"
    OTHER = "other"


KNOWN_PROCESSES: dict[str, Category] = {
    "steamwebhelper.exe": Category.OTHER, "steam.exe": Category.OTHER,
    "epicgameslauncher.exe": Category.OTHER, "eadesktop.exe": Category.OTHER,
    "spotify.exe": Category.MEDIA, "vlc.exe": Category.MEDIA,
    "discord.exe": Category.COMMUNICATION, "teams.exe": Category.COMMUNICATION,
    "chrome.exe": Category.BROWSER, "msedge.exe": Category.BROWSER,
    "firefox.exe": Category.BROWSER, "opera.exe": Category.BROWSER,
    "svchost.exe": Category.SYSTEM, "systemsounds": Category.SYSTEM,
}

# =====================================================================
# DETECÇÃO AUTOMÁTICA DE PASTAS DE JOGOS
# =====================================================================

def _find_steam_install_path() -> Optional[str]:
    """Encontra o diretório de instalação da Steam via registro do Windows."""
    registry_paths = [
        (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Valve\Steam"),
        (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Valve\Steam"),
        (winreg.HKEY_CURRENT_USER, r"SOFTWARE\Valve\Steam"),
    ]
    for hive, subkey in registry_paths:
        try:
            with winreg.OpenKey(hive, subkey) as key:
                val, _ = winreg.QueryValueEx(key, "InstallPath")
                if val and Path(val).exists():
                    return val
        except (FileNotFoundError, OSError):
            continue

    common = [Path(r"C:\Program Files (x86)\Steam"), Path(r"D:\Steam")]
    for p in common:
        if p.exists():
            return str(p)
    return None

def _parse_vdf_library_paths(vdf_path: Path) -> list[str]:
    paths = []
    if not vdf_path.exists():
        return paths
    try:
        text = vdf_path.read_text(encoding="utf-8", errors="ignore")
        for match in re.finditer(r'"path"\s+"([^"]+)"', text):
            raw = match.group(1).replace("\\\\", "\\")
            if Path(raw).exists():
                paths.append(raw)
        if not paths:
            for match in re.finditer(r'"\d+"\s+"([A-Za-z]:\\[^"]+)"', text):
                raw = match.group(1).replace("\\\\", "\\")
                if Path(raw).exists():
                    paths.append(raw)
    except Exception:
        pass
    return paths

def discover_steam_game_dirs() -> list[Path]:
    game_dirs: list[Path] = []
    steam_path = _find_steam_install_path()
    if not steam_path:
        return game_dirs

    steam_root = Path(steam_path)
    vdf_locations = [
        steam_root / "config" / "libraryfolders.vdf",
        steam_root / "steamapps" / "libraryfolders.vdf",
    ]

    all_lib_paths: set[str] = set()
    if (steam_root / "steamapps").exists():
        all_lib_paths.add(str(steam_root))

    for vdf in vdf_locations:
        for p in _parse_vdf_library_paths(vdf):
            all_lib_paths.add(p)

    for lib_path in all_lib_paths:
        common_dir = Path(lib_path) / "steamapps" / "common"
        if common_dir.exists():
            game_dirs.append(common_dir)

    return game_dirs

_game_directories: list[Path] = []
_game_dir_strings: list[str] = []
_user_processes: dict[str, Category] = {}
_classification_cache: dict[str, Category] = {}

def init_game_directories(config: dict):
    global _game_directories, _game_dir_strings
    dirs: list[Path] = []
    dirs.extend(discover_steam_game_dirs())
    for manual in config.get("extra_game_dirs", []):
        p = Path(manual)
        if p.exists():
            dirs.append(p)
    _game_directories = dirs
    _game_dir_strings = [str(d).lower() for d in dirs]

def _is_exe_in_game_dirs(exe_path: str) -> bool:
    if not exe_path:
        return False
    path_lower = exe_path.lower()
    return any(path_lower.startswith(gd) for gd in _game_dir_strings)

_NON_GAME_EXE_PATTERNS = {
    "steamwebhelper", "crashhandler", "launcher", "setup",
    "installer", "unins", "redist", "overlay", "webhelper",
}

def _is_likely_game(proc_name: str, exe_path: Optional[str] = None) -> bool:
    name = proc_name.lower().replace(".exe", "")
    if any(kw in name for kw in _NON_GAME_EXE_PATTERNS):
        return False
    if exe_path and _is_exe_in_game_dirs(exe_path):
        return True
    try:
        for p in psutil.process_iter(["name", "memory_info"]):
            if p.info["name"] and p.info["name"].lower() == proc_name.lower():
                mem = p.info["memory_info"]
                if mem and mem.rss > 500 * 1024 * 1024:
                    return True
                break
    except (psutil.Error, Exception):
        pass
    return False

def classify_process(proc_name: str) -> Category:
    if not proc_name:
        return Category.SYSTEM
    name_lower = proc_name.lower()
    if name_lower in _classification_cache:
        return _classification_cache[name_lower]
    if name_lower in KNOWN_PROCESSES:
        cat = KNOWN_PROCESSES[name_lower]
        _classification_cache[name_lower] = cat
        return cat
    if name_lower in _user_processes:
        cat = _user_processes[name_lower]
        _classification_cache[name_lower] = cat
        return cat
    try:
        for p in psutil.process_iter(["name", "exe"]):
            if p.info["name"] and p.info["name"].lower() == name_lower:
                exe_path = p.info.get("exe", "")
                if exe_path and _is_likely_game(name_lower, exe_path):
                    _classification_cache[name_lower] = Category.GAME
                    return Category.GAME
                break
    except Exception:
        pass
    _classification_cache[name_lower] = Category.OTHER
    return Category.OTHER

# =====================================================================
# CONFIGURAÇÃO
# =====================================================================

CONFIG_PATH = Path(__file__).parent / "config.json"
DEFAULT_CONFIG = {
    "volume_step": 10,
    "poll_interval_seconds": 3,
    "auto_rescan_on_device_change": True,
    "categories": {
        "game": {"icon": "🎮", "color": "#e74c3c"},
        "media": {"icon": "🎵", "color": "#3498db"},
        "communication": {"icon": "🎙️", "color": "#2ecc71"},
        "browser": {"icon": "🌐", "color": "#f39c12"},
        "system": {"icon": "⚙️", "color": "#95a5a6"},
        "other": {"icon": "📦", "color": "#9b59b6"},
    },
    "hotkeys": {
        "game_vol_up": "ctrl+shift+alt+1", "game_vol_down": "ctrl+shift+alt+2", "game_mute": "ctrl+shift+alt+3",
        "media_vol_up": "ctrl+shift+alt+4", "media_vol_down": "ctrl+shift+alt+5", "media_mute": "ctrl+shift+alt+6",
        "comm_vol_up": "ctrl+shift+alt+7", "comm_vol_down": "ctrl+shift+alt+8", "comm_mute": "ctrl+shift+alt+9",
        "browser_vol_up": "ctrl+shift+alt+0", "browser_vol_down": "ctrl+shift+alt+-", "browser_mute": "ctrl+shift+alt+=",
        "master_vol_up": "ctrl+shift+alt+page up", "master_vol_down": "ctrl+shift+alt+page down", "master_mute": "ctrl+shift+alt+end",
    },
    "custom_processes": {},
    "extra_game_dirs": [],
}

def load_config() -> dict:
    global _user_processes
    if CONFIG_PATH.exists():
        try:
            with open(CONFIG_PATH, "r", encoding="utf-8") as f:
                cfg = json.load(f)
            for key, val in DEFAULT_CONFIG.items():
                if key not in cfg:
                    cfg[key] = val
        except Exception:
            cfg = DEFAULT_CONFIG.copy()
    else:
        cfg = DEFAULT_CONFIG.copy()
        save_config(cfg)

    _user_processes.clear()
    for proc_name, cat_str in cfg.get("custom_processes", {}).items():
        try:
            _user_processes[proc_name.lower()] = Category(cat_str)
        except ValueError:
            pass

    _classification_cache.clear()
    init_game_directories(cfg)
    return cfg

def save_config(cfg: dict):
    with open(CONFIG_PATH, "w", encoding="utf-8") as f:
        json.dump(cfg, f, indent=2, ensure_ascii=False)

# =====================================================================
# AUDIO DEVICE CHANGE NOTIFIER
# =====================================================================

try:
    from pycaw.callbacks import MMNotificationClient
    _MM_NOTIFICATION_AVAILABLE = True
except ImportError:
    _MM_NOTIFICATION_AVAILABLE = False

def register_audio_device_listener(callback) -> Optional[tuple]:
    """
    Registra um listener nativo do Windows para mudanças de dispositivo de áudio.
    Quando o dispositivo padrão muda, o callback é chamado em uma thread separada
    (para evitar bloqueio - regra do IMMNotificationClient).

    Retorna (enumerator, notifier_instance) para evitar garbage collection, ou None.
    """
    if not _MM_NOTIFICATION_AVAILABLE:
        return None
    try:
        class _Notifier(MMNotificationClient):
            def __init__(self, cb):
                super().__init__()
                self._cb = cb
                self._last_id = None
            def on_default_device_changed(self, flow, flow_id, role, role_id, default_device_id):
                try:
                    new_id = str(default_device_id) if default_device_id else ""
                    if flow_id == 0 and role_id in (0, 1):
                        if new_id != self._last_id:
                            self._last_id = new_id
                            if self._cb:
                                threading.Thread(target=self._cb, daemon=True).start()
                except Exception:
                    pass

        enumerator = AudioUtilities.GetDeviceEnumerator()
        notifier = _Notifier(callback)
        enumerator.RegisterEndpointNotificationCallback(notifier)
        return (enumerator, notifier)
    except Exception:
        return None

# =====================================================================
# AUDIO MANAGER
# =====================================================================

@dataclass
class AudioApp:
    pid: int
    name: str
    category: Category
    volume: float
    muted: bool
    session: object = field(repr=False)

class AudioManager:
    def __init__(self, config: dict, osd: OSDManager = None):
        self.config = config
        self.osd = osd
        self.apps: list[AudioApp] = []
        self._lock = threading.Lock()

    def refresh(self, full_rescan: bool = False):
        """
        Atualiza a lista de sessões de áudio.
        Se full_rescan=True, força nova enumeração completa do dispositivo padrão.
        """
        new_apps = []
        try:
            if full_rescan:
                _classification_cache.clear()

            sessions = AudioUtilities.GetAllSessions()
            for session in sessions:
                if session.Process:
                    proc_name = session.Process.name()
                    volume_ctrl = session.SimpleAudioVolume
                    if volume_ctrl:
                        try:
                            vol = volume_ctrl.GetMasterVolume()
                            muted = bool(volume_ctrl.GetMute())
                        except Exception:
                            vol = 1.0
                            muted = False
                        category = classify_process(proc_name)
                        app = AudioApp(
                            pid=session.Process.pid, name=proc_name, category=category,
                            volume=vol, muted=muted, session=session,
                        )
                        new_apps.append(app)
        except Exception as e:
            log.error("Erro ao atualizar sessoes: %s", e)
        with self._lock:
            self.apps = new_apps

    def get_by_category(self, category: Category) -> list[AudioApp]:
        with self._lock:
            return [a for a in self.apps if a.category == category]

    def change_category_volume(self, category: Category, delta_pct: int):
        apps = self.get_by_category(category)
        if not apps:
            return
        
        new_vol_to_display = 0
        for app in apps:
            try:
                ctrl = app.session.SimpleAudioVolume
                current = ctrl.GetMasterVolume()
                new_vol = max(0.0, min(1.0, current + delta_pct / 100.0))
                ctrl.SetMasterVolume(new_vol, None)
                app.volume = new_vol
                new_vol_to_display = int(new_vol * 100)
            except Exception:
                threading.Thread(target=lambda: self.refresh(full_rescan=True), daemon=True).start()
                return

        if self.osd:
            self.osd.show(f"{category.name} VOL: {new_vol_to_display}%", new_vol_to_display)

    def toggle_category_mute(self, category: Category):
        apps = self.get_by_category(category)
        if not apps:
            return
        
        any_unmuted = any(not a.muted for a in apps)
        for app in apps:
            try:
                ctrl = app.session.SimpleAudioVolume
                ctrl.SetMute(any_unmuted, None)
                app.muted = any_unmuted
            except Exception:
                threading.Thread(target=lambda: self.refresh(full_rescan=True), daemon=True).start()
                return

        if self.osd:
            state = "MUTADO" if any_unmuted else "DESMUTADO"
            vol_val = 0 if any_unmuted else int(apps[0].volume * 100)
            self.osd.show(f"{category.name}: {state}", vol_val)

    def change_master_volume(self, delta_pct: int):
        try:
            from pycaw.pycaw import IAudioEndpointVolume
            devices = AudioUtilities.GetSpeakers()
            interface = devices.Activate(IAudioEndpointVolume._iid_, CLSCTX_ALL, None)
            master = cast(interface, POINTER(IAudioEndpointVolume))
            current = master.GetMasterVolumeLevelScalar()
            new_vol = max(0.0, min(1.0, current + delta_pct / 100.0))
            master.SetMasterVolumeLevelScalar(new_vol, None)
            
            if self.osd:
                self.osd.show(f"MASTER VOL: {int(new_vol * 100)}%", int(new_vol * 100))
        except Exception:
            pass

    def toggle_master_mute(self):
        try:
            from pycaw.pycaw import IAudioEndpointVolume
            devices = AudioUtilities.GetSpeakers()
            interface = devices.Activate(IAudioEndpointVolume._iid_, CLSCTX_ALL, None)
            master = cast(interface, POINTER(IAudioEndpointVolume))
            current_mute = master.GetMute()
            master.SetMute(not current_mute, None)
            
            if self.osd:
                state = "MUTADO" if not current_mute else "DESMUTADO"
                vol_val = 0 if not current_mute else int(master.GetMasterVolumeLevelScalar() * 100)
                self.osd.show(f"MASTER: {state}", vol_val)
        except Exception:
            pass

# =====================================================================
# HOTKEY MANAGER
# =====================================================================

class HotkeyManager:
    def __init__(self, audio: AudioManager, config: dict):
        self.audio = audio
        self.config = config
        self._registered = []

    def register_all(self):
        self.unregister_all()
        hotkeys = self.config.get("hotkeys", {})
        step = self.config.get("volume_step", 10)

        actions = {
            "game_vol_up": lambda: self.audio.change_category_volume(Category.GAME, step),
            "game_vol_down": lambda: self.audio.change_category_volume(Category.GAME, -step),
            "game_mute": lambda: self.audio.toggle_category_mute(Category.GAME),
            "media_vol_up": lambda: self.audio.change_category_volume(Category.MEDIA, step),
            "media_vol_down": lambda: self.audio.change_category_volume(Category.MEDIA, -step),
            "media_mute": lambda: self.audio.toggle_category_mute(Category.MEDIA),
            "comm_vol_up": lambda: self.audio.change_category_volume(Category.COMMUNICATION, step),
            "comm_vol_down": lambda: self.audio.change_category_volume(Category.COMMUNICATION, -step),
            "comm_mute": lambda: self.audio.toggle_category_mute(Category.COMMUNICATION),
            "browser_vol_up": lambda: self.audio.change_category_volume(Category.BROWSER, step),
            "browser_vol_down": lambda: self.audio.change_category_volume(Category.BROWSER, -step),
            "browser_mute": lambda: self.audio.toggle_category_mute(Category.BROWSER),
            "master_vol_up": lambda: self.audio.change_master_volume(step),
            "master_vol_down": lambda: self.audio.change_master_volume(-step),
            "master_mute": lambda: self.audio.toggle_master_mute(),
        }

        for action_name, combo in hotkeys.items():
            if action_name in actions:
                try:
                    keyboard.add_hotkey(combo, actions[action_name], suppress=True)
                    self._registered.append(combo)
                except Exception:
                    pass

    def unregister_all(self):
        for combo in self._registered:
            try:
                keyboard.remove_hotkey(combo)
            except Exception:
                pass
        self._registered.clear()

# =====================================================================
# SYSTEM TRAY
# =====================================================================

def create_tray_icon() -> Image.Image:
    size = 64
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    draw.ellipse([2, 2, size - 2, size - 2], fill="#1a1a2e", outline="#e94560", width=2)
    return img

class TrayApp:
    def __init__(self, audio: AudioManager, hotkeys: HotkeyManager, config: dict):
        self.audio = audio
        self.hotkeys = hotkeys
        self.config = config
        self.icon: Optional[pystray.Icon] = None
        self._running = True
        self._device_listener = None

    def _build_menu(self):
        items = []
        cat_info = self.config.get("categories", {})
        for cat in [Category.GAME, Category.MEDIA, Category.COMMUNICATION, Category.BROWSER]:
            apps = self.audio.get_by_category(cat)
            icon_str = cat_info.get(cat.value, {}).get("icon", "•")
            if apps:
                names = ", ".join(a.name.replace(".exe", "") for a in apps[:3])
                avg_vol = int(sum(a.volume for a in apps) / len(apps) * 100)
                muted_all = all(a.muted for a in apps)
                status = "MUTE" if muted_all else f"{avg_vol}%"
                label = f"{icon_str} {cat.value.upper()}: {status} - {names}"
            else:
                label = f"{icon_str} {cat.value.upper()}: (nenhum)"
            items.append(pystray.MenuItem(label, None, enabled=False))

        items.append(pystray.Menu.SEPARATOR)
        items.append(pystray.MenuItem("🔁 Reescanear (rebind ao audio atual)", self._full_rescan))
        items.append(pystray.MenuItem("📂 Abrir config.json", lambda icon, item: os.startfile(str(CONFIG_PATH))))
        items.append(pystray.MenuItem("🔄 Recarregar config", self._reload_config))
        items.append(pystray.Menu.SEPARATOR)
        items.append(pystray.MenuItem("❌ Sair", self._quit))
        return pystray.Menu(*items)

    def _full_rescan(self, icon=None, item=None):
        self.audio.refresh(full_rescan=True)
        if self.icon:
            self.icon.menu = self._build_menu()

    def _on_device_changed(self):
        time.sleep(0.5)
        self.audio.refresh(full_rescan=True)
        if self.icon:
            self.icon.menu = self._build_menu()

    def _reload_config(self, icon, item):
        self.config = load_config()
        self.hotkeys.config = self.config
        self.hotkeys.register_all()
        self.audio.config = self.config

    def _quit(self, icon, item):
        self._running = False
        self.hotkeys.unregister_all()
        if self.icon:
            self.icon.stop()

    def _update_loop(self):
        interval = self.config.get("poll_interval_seconds", 3)
        while self._running:
            self.audio.refresh()
            if self.icon:
                self.icon.menu = self._build_menu()
            time.sleep(interval)

    def run(self):
        self.audio.refresh()
        self.hotkeys.register_all()

        if self.config.get("auto_rescan_on_device_change", True):
            self._device_listener = register_audio_device_listener(self._on_device_changed)

        threading.Thread(target=self._update_loop, daemon=True).start()

        self.icon = pystray.Icon(
            name="AudioMixerPro", icon=create_tray_icon(), title="AudioMixer Pro", menu=self._build_menu(),
        )
        self.icon.run()

# =====================================================================
# ENTRY POINT
# =====================================================================

def main():
    if sys.platform != "win32":
        sys.exit(1)

    if not acquire_single_instance_lock():
        show_already_running_notification()
        sys.exit(0)

    try:
        config = load_config()
        osd = OSDManager() # Inicia a interface gráfica OSD
        audio = AudioManager(config, osd=osd) # Passa o OSD pro Audio Manager
        hotkeys = HotkeyManager(audio, config)
        tray = TrayApp(audio, hotkeys, config)
        
        try:
            tray.run()
        except KeyboardInterrupt:
            hotkeys.unregister_all()
    finally:
        release_single_instance_lock()


if __name__ == "__main__":
    main()
