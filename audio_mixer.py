"""
AudioMixer Pro - Controle de Áudio por Categoria com Hotkeys
=============================================================
Detecta automaticamente processos de áudio, classifica em categorias
(Jogos, Mídia, Comunicação, Navegador, Sistema) e permite controle
individual e por grupo via hotkeys globais — ideal para a Rise Mode Vision 01.

Detecção automática de jogos via Steam (libraryfolders.vdf).

v1.1: Single-instance lock + auto-rebind ao trocar dispositivo de áudio

Autor: Victor (gerado com assistência de Claude)
Requisitos: pip install pycaw psutil pystray Pillow keyboard comtypes
"""

import json
import os
import re
import sys
import time
import threading
import logging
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
        ctypes.windll.user32.MessageBoxW(0, msg, "AudioMixer Pro", 0x40)  # MB_ICONINFORMATION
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
    # LAUNCHERS
    "steamwebhelper.exe": Category.OTHER,
    "steam.exe": Category.OTHER,
    "epicgameslauncher.exe": Category.OTHER,
    "eadesktop.exe": Category.OTHER,
    "galaxyclient.exe": Category.OTHER,
    "battlenet.exe": Category.OTHER,
    "ubisoftconnect.exe": Category.OTHER,
    "riotclientux.exe": Category.OTHER,
    "riotclientservices.exe": Category.OTHER,
    # MÍDIA
    "spotify.exe": Category.MEDIA,
    "music.ui.exe": Category.MEDIA,
    "itunes.exe": Category.MEDIA,
    "vlc.exe": Category.MEDIA,
    "mpv.exe": Category.MEDIA,
    "mpc-hc.exe": Category.MEDIA,
    "mpc-hc64.exe": Category.MEDIA,
    "foobar2000.exe": Category.MEDIA,
    "aimp.exe": Category.MEDIA,
    "winamp.exe": Category.MEDIA,
    "audacity.exe": Category.MEDIA,
    "obs64.exe": Category.MEDIA,
    "obs32.exe": Category.MEDIA,
    "streamlabs obs.exe": Category.MEDIA,
    "video.ui.exe": Category.MEDIA,
    "wmplayer.exe": Category.MEDIA,
    "potplayer.exe": Category.MEDIA,
    "potplayer64.exe": Category.MEDIA,
    "plex.exe": Category.MEDIA,
    "plexmediaplayer.exe": Category.MEDIA,
    "kodi.exe": Category.MEDIA,
    "stremio.exe": Category.MEDIA,
    "amazonmusic.exe": Category.MEDIA,
    "tidal.exe": Category.MEDIA,
    "deezer.exe": Category.MEDIA,
    "youtube music.exe": Category.MEDIA,
    "moonlight.exe": Category.MEDIA,
    # COMUNICAÇÃO
    "discord.exe": Category.COMMUNICATION,
    "discordptb.exe": Category.COMMUNICATION,
    "discordcanary.exe": Category.COMMUNICATION,
    "telegram.exe": Category.COMMUNICATION,
    "whatsapp.exe": Category.COMMUNICATION,
    "signal.exe": Category.COMMUNICATION,
    "teams.exe": Category.COMMUNICATION,
    "ms-teams.exe": Category.COMMUNICATION,
    "slack.exe": Category.COMMUNICATION,
    "zoom.exe": Category.COMMUNICATION,
    "skype.exe": Category.COMMUNICATION,
    "ts3client_win64.exe": Category.COMMUNICATION,
    "ts3client_win32.exe": Category.COMMUNICATION,
    "mumble.exe": Category.COMMUNICATION,
    "guilded.exe": Category.COMMUNICATION,
    "viber.exe": Category.COMMUNICATION,
    "element.exe": Category.COMMUNICATION,
    # NAVEGADORES
    "chrome.exe": Category.BROWSER,
    "msedge.exe": Category.BROWSER,
    "firefox.exe": Category.BROWSER,
    "opera.exe": Category.BROWSER,
    "brave.exe": Category.BROWSER,
    "vivaldi.exe": Category.BROWSER,
    "arc.exe": Category.BROWSER,
    "thorium.exe": Category.BROWSER,
    "waterfox.exe": Category.BROWSER,
    "librewolf.exe": Category.BROWSER,
    # SISTEMA
    "svchost.exe": Category.SYSTEM,
    "systemsounds": Category.SYSTEM,
    "explorer.exe": Category.SYSTEM,
    "runtimebroker.exe": Category.SYSTEM,
    "shellexperiencehost.exe": Category.SYSTEM,
    "searchhost.exe": Category.SYSTEM,
    "widgets.exe": Category.SYSTEM,
    "windowsterminal.exe": Category.SYSTEM,
    "powershell.exe": Category.SYSTEM,
    "cmd.exe": Category.SYSTEM,
}


# =====================================================================
# DETECÇÃO AUTOMÁTICA DE PASTAS DE JOGOS (STEAM + CUSTOM)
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
                    log.info("Steam encontrada em: %s", val)
                    return val
        except (FileNotFoundError, OSError):
            continue

    common = [
        Path(r"C:\Program Files (x86)\Steam"),
        Path(r"C:\Program Files\Steam"),
        Path(r"D:\Steam"),
        Path(r"D:\SteamLibrary"),
    ]
    for p in common:
        if p.exists():
            log.info("Steam encontrada (fallback) em: %s", p)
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
    except Exception as e:
        log.warning("Erro ao parsear %s: %s", vdf_path, e)
    return paths


def discover_steam_game_dirs() -> list[Path]:
    game_dirs: list[Path] = []
    steam_path = _find_steam_install_path()
    if not steam_path:
        log.warning("Steam nao encontrada no sistema.")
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
            log.info("Pasta de jogos Steam detectada: %s", common_dir)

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
            log.info("Pasta de jogos manual: %s", p)
    _game_directories = dirs
    _game_dir_strings = [str(d).lower() for d in dirs]
    log.info("Total de pastas de jogos monitoradas: %d", len(dirs))


def _is_exe_in_game_dirs(exe_path: str) -> bool:
    if not exe_path:
        return False
    path_lower = exe_path.lower()
    return any(path_lower.startswith(gd) for gd in _game_dir_strings)


_NON_GAME_EXE_PATTERNS = {
    "steamwebhelper", "crashhandler", "crashreport",
    "unitycrashhandler", "updater", "launcher", "setup",
    "installer", "unins", "redist", "dxsetup", "vcredist",
    "dotnet", "ue4prereqsetup", "cefprocess",
    "overlay", "bootstrap", "webhelper",
}


def _is_likely_game(proc_name: str, exe_path: Optional[str] = None) -> bool:
    name = proc_name.lower().replace(".exe", "")
    if any(kw in name for kw in _NON_GAME_EXE_PATTERNS):
        return False
    if exe_path and _is_exe_in_game_dirs(exe_path):
        return True
    if exe_path:
        path_lower = exe_path.lower()
        generic_dirs = ["epic games", "riot games", "ubisoft", "ea games",
                        "gog galaxy", "program files\\games"]
        if any(d in path_lower for d in generic_dirs):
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
                    log.info("Auto-detectado como JOGO: %s (%s)", proc_name, exe_path)
                    return Category.GAME
                break
    except (psutil.Error, Exception):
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
        "game_vol_up": "ctrl+shift+alt+1",
        "game_vol_down": "ctrl+shift+alt+2",
        "game_mute": "ctrl+shift+alt+3",
        "media_vol_up": "ctrl+shift+alt+4",
        "media_vol_down": "ctrl+shift+alt+5",
        "media_mute": "ctrl+shift+alt+6",
        "comm_vol_up": "ctrl+shift+alt+7",
        "comm_vol_down": "ctrl+shift+alt+8",
        "comm_mute": "ctrl+shift+alt+9",
        "browser_vol_up": "ctrl+shift+alt+0",
        "browser_vol_down": "ctrl+shift+alt+-",
        "browser_mute": "ctrl+shift+alt+=",
        "master_vol_up": "ctrl+shift+alt+page up",
        "master_vol_down": "ctrl+shift+alt+page down",
        "master_mute": "ctrl+shift+alt+end",
    },
    "custom_processes": {},
    "extra_game_dirs": [],
    "default_volumes": {
        "game": 80,
        "media": 50,
        "communication": 70,
        "browser": 60,
        "system": 40,
        "other": 50,
    },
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
            log.info("Configuracao carregada de %s", CONFIG_PATH)
        except Exception as e:
            log.warning("Erro ao ler config, usando padrao: %s", e)
            cfg = DEFAULT_CONFIG.copy()
    else:
        cfg = DEFAULT_CONFIG.copy()
        save_config(cfg)
        log.info("Config padrao criada em %s", CONFIG_PATH)

    _user_processes.clear()
    custom = cfg.get("custom_processes", {})
    for proc_name, cat_str in custom.items():
        try:
            _user_processes[proc_name.lower()] = Category(cat_str)
        except ValueError:
            log.warning("Categoria invalida '%s' para processo '%s'", cat_str, proc_name)

    _classification_cache.clear()
    init_game_directories(cfg)
    return cfg


def save_config(cfg: dict):
    with open(CONFIG_PATH, "w", encoding="utf-8") as f:
        json.dump(cfg, f, indent=2, ensure_ascii=False)


# =====================================================================
# AUDIO DEVICE CHANGE NOTIFIER (usando pycaw.callbacks.MMNotificationClient)
# =====================================================================

try:
    from pycaw.callbacks import MMNotificationClient
    _MM_NOTIFICATION_AVAILABLE = True
except ImportError:
    _MM_NOTIFICATION_AVAILABLE = False
    log.warning("pycaw.callbacks.MMNotificationClient nao disponivel - atualize o pycaw")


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
                # flow_id: 0=eRender (output), 1=eCapture (input), 2=eAll
                # role_id: 0=eConsole, 1=eMultimedia, 2=eCommunications
                # Reagimos só para output e roles Multimedia/Console (evita duplicar com Communications)
                try:
                    new_id = str(default_device_id) if default_device_id else ""
                    if flow_id == 0 and role_id in (0, 1):
                        if new_id != self._last_id:
                            self._last_id = new_id
                            log.info("Dispositivo de audio padrao mudou (flow=%s, role=%s)",
                                     flow, role)
                            if self._cb:
                                # Callback em thread separada (nao bloquear COM)
                                threading.Thread(target=self._cb, daemon=True).start()
                except Exception as e:
                    log.error("Erro em on_default_device_changed: %s", e)

        enumerator = AudioUtilities.GetDeviceEnumerator()
        notifier = _Notifier(callback)
        enumerator.RegisterEndpointNotificationCallback(notifier)
        log.info("Listener de dispositivos de audio registrado com sucesso.")
        return (enumerator, notifier)
    except Exception as e:
        log.warning("Nao foi possivel registrar listener de dispositivos: %s", e)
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
    def __init__(self, config: dict):
        self.config = config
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
                # Força o pycaw a re-enumerar tudo do zero
                log.info("Reescaneamento completo solicitado (rebind ao novo dispositivo)")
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
                            pid=session.Process.pid,
                            name=proc_name,
                            category=category,
                            volume=vol,
                            muted=muted,
                            session=session,
                        )
                        new_apps.append(app)

            if full_rescan:
                log.info("Rescan completo: %d sessoes encontradas", len(new_apps))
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
            log.warning("Nenhum app na categoria %s para alterar volume", category.value)
            return
        for app in apps:
            try:
                ctrl = app.session.SimpleAudioVolume
                current = ctrl.GetMasterVolume()
                new_vol = max(0.0, min(1.0, current + delta_pct / 100.0))
                ctrl.SetMasterVolume(new_vol, None)
                app.volume = new_vol
                log.info("Volume %s: %d%% [%s]", app.name, int(new_vol * 100), category.value)
            except Exception as e:
                log.error("Erro ao alterar volume de %s: %s - tentando rescan", app.name, e)
                # Sessão pode estar morta - força rescan
                threading.Thread(target=lambda: self.refresh(full_rescan=True), daemon=True).start()
                return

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
                state = "MUTE" if any_unmuted else "UNMUTE"
                log.info("%s %s [%s]", state, app.name, category.value)
            except Exception as e:
                log.error("Erro ao mutar %s: %s - tentando rescan", app.name, e)
                threading.Thread(target=lambda: self.refresh(full_rescan=True), daemon=True).start()
                return

    def change_master_volume(self, delta_pct: int):
        try:
            from pycaw.pycaw import IAudioEndpointVolume
            devices = AudioUtilities.GetSpeakers()
            interface = devices.Activate(IAudioEndpointVolume._iid_, CLSCTX_ALL, None)
            master = cast(interface, POINTER(IAudioEndpointVolume))
            current = master.GetMasterVolumeLevelScalar()
            new_vol = max(0.0, min(1.0, current + delta_pct / 100.0))
            master.SetMasterVolumeLevelScalar(new_vol, None)
            log.info("Master volume: %d%%", int(new_vol * 100))
        except Exception as e:
            log.error("Erro ao alterar master volume: %s", e)

    def toggle_master_mute(self):
        try:
            from pycaw.pycaw import IAudioEndpointVolume
            devices = AudioUtilities.GetSpeakers()
            interface = devices.Activate(IAudioEndpointVolume._iid_, CLSCTX_ALL, None)
            master = cast(interface, POINTER(IAudioEndpointVolume))
            current_mute = master.GetMute()
            master.SetMute(not current_mute, None)
            log.info("Master %s", "MUTE" if not current_mute else "UNMUTE")
        except Exception as e:
            log.error("Erro ao mutar master: %s", e)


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
                    log.info("Hotkey registrada: %s -> %s", combo, action_name)
                except Exception as e:
                    log.error("Erro ao registrar hotkey %s: %s", combo, e)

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
    bar_colors = ["#e74c3c", "#3498db", "#2ecc71", "#f39c12"]
    bar_heights = [28, 36, 22, 32]
    bar_width = 8
    gap = 4
    total_w = len(bar_colors) * bar_width + (len(bar_colors) - 1) * gap
    start_x = (size - total_w) // 2
    base_y = size - 14
    for i, (color, h) in enumerate(zip(bar_colors, bar_heights)):
        x = start_x + i * (bar_width + gap)
        draw.rounded_rectangle([x, base_y - h, x + bar_width, base_y], radius=2, fill=color)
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

        # Pastas de jogos detectadas
        n_dirs = len(_game_directories)
        items.append(pystray.MenuItem(
            f"🎮 {n_dirs} pasta(s) de jogos detectada(s)",
            pystray.Menu(*[
                pystray.MenuItem(str(d), None, enabled=False)
                for d in _game_directories
            ]) if _game_directories else None,
            enabled=bool(_game_directories),
        ))

        items.append(pystray.Menu.SEPARATOR)

        # *** NOVO: Reescaneamento completo (resolve troca de output do Windows) ***
        items.append(pystray.MenuItem(
            "🔁 Reescanear (rebind ao audio atual)",
            self._full_rescan,
        ))
        items.append(pystray.MenuItem(
            "🔄 Atualizar sessoes (rapido)",
            lambda icon, item: self.audio.refresh(),
        ))
        items.append(pystray.MenuItem(
            "📂 Abrir config.json",
            lambda icon, item: os.startfile(str(CONFIG_PATH)),
        ))
        items.append(pystray.MenuItem(
            "📂 Abrir pasta de logs",
            lambda icon, item: os.startfile(str(LOG_DIR)),
        ))
        items.append(pystray.MenuItem("🔄 Recarregar config", self._reload_config))
        items.append(pystray.Menu.SEPARATOR)
        items.append(pystray.MenuItem("❌ Sair", self._quit))
        return pystray.Menu(*items)

    def _full_rescan(self, icon=None, item=None):
        """Força rescan completo (limpa caches, re-enumera tudo)."""
        log.info("Reescaneamento manual solicitado pelo usuario.")
        self.audio.refresh(full_rescan=True)
        if self.icon:
            self.icon.menu = self._build_menu()
            self.icon.notify("Reescaneamento concluido", "AudioMixer Pro")

    def _on_device_changed(self):
        """Callback automático quando o dispositivo de áudio padrão muda."""
        log.info("Auto-rescan: dispositivo de audio mudou")
        # Pequeno delay para o Windows finalizar a transição
        time.sleep(0.5)
        self.audio.refresh(full_rescan=True)
        if self.icon:
            self.icon.menu = self._build_menu()
            try:
                self.icon.notify(
                    "Dispositivo de audio mudou - rebind automatico feito",
                    "AudioMixer Pro"
                )
            except Exception:
                pass

    def _reload_config(self, icon, item):
        self.config = load_config()
        self.hotkeys.config = self.config
        self.hotkeys.register_all()
        self.audio.config = self.config
        log.info("Configuracao recarregada.")

    def _quit(self, icon, item):
        self._running = False
        self.hotkeys.unregister_all()
        if self.icon:
            self.icon.stop()
        log.info("AudioMixer Pro encerrado.")

    def _update_loop(self):
        interval = self.config.get("poll_interval_seconds", 3)
        while self._running:
            self.audio.refresh()
            if self.icon:
                self.icon.menu = self._build_menu()
            time.sleep(interval)

    def run(self):
        log.info("=" * 50)
        log.info("AudioMixer Pro v1.1 iniciando...")
        log.info("=" * 50)
        self.audio.refresh()
        self.hotkeys.register_all()

        # Registra listener nativo para mudanças de dispositivo de áudio
        if self.config.get("auto_rescan_on_device_change", True):
            self._device_listener = register_audio_device_listener(self._on_device_changed)

        log.info("--- Hotkeys configuradas ---")
        for action, combo in self.config.get("hotkeys", {}).items():
            log.info("  %s: %s", action, combo)
        log.info("----------------------------")

        update_thread = threading.Thread(target=self._update_loop, daemon=True)
        update_thread.start()

        self.icon = pystray.Icon(
            name="AudioMixerPro",
            icon=create_tray_icon(),
            title="AudioMixer Pro",
            menu=self._build_menu(),
        )
        log.info("AudioMixer Pro rodando na bandeja do sistema.")
        self.icon.run()


# =====================================================================
# GERADOR DE INSTRUCOES PARA RISE VISION 01
# =====================================================================

def generate_rise_shortcuts():
    cfg = load_config()
    hotkeys = cfg.get("hotkeys", {})

    output = []
    output.append("=" * 60)
    output.append("  CONFIGURACAO DA RISE MODE VISION 01")
    output.append("  AudioMixer Pro - Mapeamento de Teclas")
    output.append("=" * 60)
    output.append("")
    output.append("No software da Rise Mode (Vision01 Software 8.0),")
    output.append("configure cada tecla LCD como 'Hotkey' e atribua")
    output.append("as combinacoes abaixo:")
    output.append("")
    output.append("-" * 60)

    layout = {
        "JOGOS": [
            ("Vol +", "game_vol_up"),
            ("Vol -", "game_vol_down"),
            ("Mute", "game_mute"),
        ],
        "MIDIA": [
            ("Vol +", "media_vol_up"),
            ("Vol -", "media_vol_down"),
            ("Mute", "media_mute"),
        ],
        "COMUNICACAO": [
            ("Vol +", "comm_vol_up"),
            ("Vol -", "comm_vol_down"),
            ("Mute", "comm_mute"),
        ],
        "NAVEGADOR": [
            ("Vol +", "browser_vol_up"),
            ("Vol -", "browser_vol_down"),
            ("Mute", "browser_mute"),
        ],
        "MASTER": [
            ("Vol +", "master_vol_up"),
            ("Vol -", "master_vol_down"),
            ("Mute", "master_mute"),
        ],
    }

    tecla_num = 1
    for group_name, actions in layout.items():
        output.append(f"\n  {group_name}")
        output.append(f"  {'-' * 40}")
        for label, action_key in actions:
            combo = hotkeys.get(action_key, "NAO CONFIGURADO")
            output.append(f"    Tecla {tecla_num:2d} | {label:6s} | {combo}")
            tecla_num += 1
        output.append("")

    output.append("-" * 60)
    output.append("")
    output.append("DICAS:")
    output.append("- Voce pode alterar as hotkeys editando o config.json")
    output.append("- Apos editar, clique em 'Recarregar config' no menu do tray")
    output.append("- O passo de volume padrao e 10% (ajustavel em config.json)")
    output.append("- Processos novos sao detectados automaticamente a cada 3s")
    output.append("- Se trocar o dispositivo de audio, o rebind e automatico")
    output.append("- Forcar rescan manual: tray -> 'Reescanear'")
    output.append("")

    txt_path = Path(__file__).parent / "rise_vision_setup.txt"
    with open(txt_path, "w", encoding="utf-8") as f:
        f.write("\n".join(output))
    log.info("Instrucoes de setup salvas em %s", txt_path)
    return txt_path


# =====================================================================
# ENTRY POINT
# =====================================================================

def main():
    if sys.platform != "win32":
        log.error("AudioMixer Pro funciona apenas no Windows.")
        sys.exit(1)

    # *** SINGLE INSTANCE CHECK ***
    if not acquire_single_instance_lock():
        log.warning("Outra instancia ja esta rodando. Encerrando esta.")
        show_already_running_notification()
        sys.exit(0)

    if not ctypes.windll.shell32.IsUserAnAdmin():
        log.warning(
            "Rodando sem privilegios de administrador. "
            "Algumas hotkeys podem nao funcionar em apps elevados."
        )

    try:
        config = load_config()
        generate_rise_shortcuts()

        audio = AudioManager(config)
        hotkeys = HotkeyManager(audio, config)
        tray = TrayApp(audio, hotkeys, config)

        try:
            tray.run()
        except KeyboardInterrupt:
            log.info("Encerrado por Ctrl+C.")
            hotkeys.unregister_all()
    finally:
        release_single_instance_lock()


if __name__ == "__main__":
    main()
