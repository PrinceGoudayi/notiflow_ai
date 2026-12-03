import os
from pathlib import Path

from pydantic import TypeAdapter

from notiflow.domain.models import Profile


_PROFILES_ADAPTER = TypeAdapter(list[Profile])


def default_profiles_path() -> Path:
    """Retourne le chemin isolé dans AppData Local sous Windows."""
    base_dir = Path(os.getenv("LOCALAPPDATA") or Path.home())
    return base_dir / "Notiflow" / "profiles.json"


def create_default_profiles() -> list[Profile]:
    """Profils initiaux créés au tout premier lancement."""
    return [
        Profile(
            name="Travail",
            description="Priorité aux projets, collègues et blocages critiques.",
            is_active=True,
            voice_policy="urgent_only",
        ),
        Profile(
            name="Étude",
            description="Priorité aux cours, rendus et annonces académiques.",
            is_active=False,
            voice_policy="important_and_urgent",
        ),
        Profile(
            name="Repos",
            description="Silence global, uniquement les urgences personnelles.",
            is_active=False,
            voice_policy="urgent_only",
        ),
        Profile(
            name="Test (Tout recevoir)",
            description="Profil de test : accepte toutes les applications et annonce les messages importants/urgents.",
            is_active=False,
            allowed_apps=[],
            project_context="Profil de test : laisser passer et analyser toutes les notifications entrantes.",
            urgent_keywords=["test", "urgent", "alerte"],
            voice_policy="important_and_urgent",
        ),
    ]


class JsonProfileRepository:
    """Persistance locale sécurisée des profils au format JSON."""

    def __init__(self, file_path: Path | None = None) -> None:
        self._file_path = file_path or default_profiles_path()

    def list_profiles(self) -> list[Profile]:
        """Charge les profils depuis le disque ou initialise les profils par défaut."""
        if not self._file_path.exists():
            defaults = create_default_profiles()
            self.save_profiles(defaults)
            return defaults

        raw_json = self._file_path.read_text(encoding="utf-8")
        profiles = _PROFILES_ADAPTER.validate_json(raw_json)

        # Garantit qu'au plus un seul profil reste actif
        active_found = False
        for profile in profiles:
            if profile.is_active:
                if active_found:
                    profile.is_active = False
                else:
                    active_found = True

        return profiles

    def save_profiles(self, profiles: list[Profile]) -> None:
        """Sauvegarde atomique des profils sur disque."""
        self._file_path.parent.mkdir(parents=True, exist_ok=True)
        payload = _PROFILES_ADAPTER.dump_json(profiles, indent=2)
        tmp_path = self._file_path.with_suffix(".tmp")
        tmp_path.write_bytes(payload)
        os.replace(tmp_path, self._file_path)
