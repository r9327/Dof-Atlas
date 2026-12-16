from __future__ import annotations

import logging
import os
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[1]
DATA_DIR = ROOT_DIR / "data"
# launch.py sets the durable Organizer directory before importing services.
_USER_ROOT_VALUE = os.environ.get("ORGANIZER_USER_ROOT", "")
USER_DATA_ROOT = Path(_USER_ROOT_VALUE) if _USER_ROOT_VALUE else None
CONFIG_DIR = USER_DATA_ROOT / "config" if USER_DATA_ROOT else ROOT_DIR / "config"
LOCAL_DIR = USER_DATA_ROOT / "data" / "local" if USER_DATA_ROOT else DATA_DIR / "local"
LOG_DIR = USER_DATA_ROOT / "logs" if USER_DATA_ROOT else ROOT_DIR / "logs"
LOGO_PATH = DATA_DIR / "images" / "misc" / "dofus_atlas_logo.png"
ICON_PATH = DATA_DIR / "images" / "misc" / "dofus_atlas.ico"
# Canonical product artwork for the taskbar and dialogs.
APP_ICON_PATH = LOGO_PATH
ZAAP_SHORTCUTS_FILE = CONFIG_DIR / "zaap_shortcuts.json"
ZAAP_FAVORITES_KEY = "zaap_favorites"
ZAAP_CLICK_X = 540
ZAAP_CLICK_Y = 370
ZAAP_CLICK_POSITION_DEFAULT = f"{ZAAP_CLICK_X},{ZAAP_CLICK_Y}"
PROFILE_FILE = (USER_DATA_ROOT / "data" if USER_DATA_ROOT else DATA_DIR) / "client_profiles.json"
CLIENT_INDEX_JSON = (USER_DATA_ROOT / "data" if USER_DATA_ROOT else DATA_DIR) / "client_index.json"
CLIENT_INDEX_INI = (USER_DATA_ROOT / "data" if USER_DATA_ROOT else DATA_DIR) / "client_index.ini"
NETWORK_CHARACTER_BINDINGS_FILE = LOCAL_DIR / "network_character_bindings.json"
ZAAPS_FILE = LOCAL_DIR / "zaaps.json"
APP_NAME = "Organizer"

PYSIDE_LOG_FILE = LOG_DIR / "session_manager_pyside.log"
LOGGER = logging.getLogger("dofus_atlas_pyside")


def log_uncaught_exception(exc_type, exc_value, exc_tb) -> None:
    LOGGER.critical("Erreur non geree PySide.", exc_info=(exc_type, exc_value, exc_tb))


KEY_SWITCH_CHARACTER = "__switch_character_actif__"
KEY_SWITCH_CLICK = "__switch_clique_actif__"
KEY_SWITCH_DOUBLE_CLICK = "__switch_double_clique_actif__"
KEY_SWITCH_MOVEMENT = "__switch_deplacement_actif__"
KEY_CLICK_HOTKEY = "__raccourci_switch_clique__"
KEY_DOUBLE_CLICK_HOTKEY = "__raccourci_switch_double_clique__"
KEY_STOP_SCRIPT_HOTKEY = "__raccourci_stop_script__"
KEY_RADIAL_HOTKEY = "__raccourci_selection_personnage__"
KEY_RADIAL_ENABLED = "__selection_personnage_active__"
KEY_RADIAL_EXCLUDED = "__personnages_exclus_camembert__"
KEY_NEXT_CHARACTER_HOTKEY = "__raccourci_personnage_suivant__"
KEY_PREVIOUS_CHARACTER_HOTKEY = "__raccourci_personnage_precedent__"
KEY_MIRROR_TOGGLE_HOTKEY = "__raccourci_activation_miroir__"
KEY_RADIAL_PARTICIPANTS = "__personnages_selection_camembert__"
KEY_TRAVEL_TEXT = "__texte_travel__"
KEY_ZAAP_CLICK_POSITION = "__position_clic_zaap__"
KEY_ZAAP_CLICK_LOCKED = "__position_clic_zaap_verrouillee__"
KEY_PRIMARY_WINDOW = "__fenetre_principale__"
KEY_SESSION_ORDER = "__ordre_personnages__"
KEY_TOPMOST = "__fenetre_premier_plan__"
KEY_ORGANIZER_MACRO_MODE = "__organizer_macro_mode"
KEY_SCRIPT_SPEED = "__vitesse_script__"
KEY_SCRIPT_SPEED_SCHEMA = "__vitesse_script_schema__"
KEY_DEBUG_MODE = "__mode_debug_runtime__"
KEY_SELECTED_CHARACTER = "__personnage_selectionne_ui__"
