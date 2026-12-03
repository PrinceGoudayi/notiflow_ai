from pathlib import Path

from notiflow.adapters.profile_repo import JsonProfileRepository


def test_profile_repo_seeds_and_persists_atomically(tmp_path: Path) -> None:
    target = tmp_path / "Notiflow" / "profiles.json"
    repo = JsonProfileRepository(file_path=target)

    # Premier appel : initialise les 4 profils par défaut (dont Test)
    initial = repo.list_profiles()
    assert len(initial) == 4
    assert initial[0].name == "Travail"
    assert initial[0].is_active is True
    assert initial[3].name == "Test (Tout recevoir)"
    assert initial[3].allowed_apps == []
    assert target.exists()

    # Modification et sauvegarde
    initial[0].is_active = False
    initial[1].is_active = True
    initial[1].vip_senders.append("Professeur")
    repo.save_profiles(initial)

    reloaded = repo.list_profiles()
    assert reloaded[0].is_active is False
    assert reloaded[1].is_active is True
    assert "Professeur" in reloaded[1].vip_senders
