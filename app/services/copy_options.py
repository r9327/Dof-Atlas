"""The player's two choices about copying the next position of a guide. Qt-free."""
from __future__ import annotations

from app.constants import KEY_COPY_POSITION_HOTKEY, KEY_GUIDE_COPY_ON_VALIDATE
from app.core.hotkey_owners import COPY_POSITION_LABEL, hotkey_owner, hotkey_text
from app.core.profile_settings import default_profiles, profile_bool
from app.services.profile_settings_service import ProfileSettingsService


class CopyOptions:
    def __init__(self, settings: ProfileSettingsService | None = None) -> None:
        self.settings = settings or ProfileSettingsService()

    @property
    def on_validate(self) -> bool:
        """« Copier la position suivante quand je valide » : on unless the player turned it off."""
        payload = self.settings.load_fields((KEY_GUIDE_COPY_ON_VALIDATE,), default_profiles())
        return profile_bool(payload, KEY_GUIDE_COPY_ON_VALIDATE, True)

    def save_on_validate(self, wanted: bool) -> None:
        self.settings.update_values({KEY_GUIDE_COPY_ON_VALIDATE: bool(wanted)}, default=default_profiles())

    @property
    def hotkey(self) -> str:
        """No key until the player picks one: none can collide by default."""
        return hotkey_text(self.settings.load_fields((KEY_COPY_POSITION_HOTKEY,)), KEY_COPY_POSITION_HOTKEY)

    def save_hotkey(self, hotkey: str) -> str:
        """Save it, or say why not. An empty one removes the shortcut."""
        value = hotkey.strip().upper()
        if len(value) == 1:
            return "Ajoute Ctrl ou Alt, ou choisis une touche F1 à F12 : sinon tu ne pourrais plus écrire cette lettre."
        owner = hotkey_owner(self.settings.load(default_profiles()), value) if value else ""
        if owner and owner != COPY_POSITION_LABEL:
            return f"Déjà utilisé par {owner}."
        self.settings.update_values({KEY_COPY_POSITION_HOTKEY: value}, default=default_profiles())
        return ""


__all__ = ["CopyOptions"]
