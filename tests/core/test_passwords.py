"""How strong a vault's new password looks, and one that can't be used."""

from gfgmd.core import passwords


def test_length_and_variety_make_a_password_stronger() -> None:
    names = [passwords.STRENGTH_NAMES[passwords.strength(p)] for p in
             ("", "short", "password2026", "aaaaaaaaaaaa", "tennisball", "Tennis-ball-9", "Seven-quiet-rivers-9")]
    assert names == ["", "Very weak", "Weak", "Weak", "Weak", "Strong", "Strong"]


def test_only_text_that_can_be_written_down_is_usable() -> None:
    assert passwords.unusable("\ud800") and not passwords.unusable("p\u00e4ssword")
