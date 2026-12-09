"""Eigener Schlüssel pro Konto, Umstellung alter Passwörter und getrennter Hauptschlüssel."""
import os

from app import tenants
from app.db import Store


def _fresh(monkeypatch, tmp_path, keydir=None):
    tenants._master.clear()
    tenants._fernet.clear()
    tenants._sub.clear()
    if keydir:
        monkeypatch.setenv("VAULT_KEY_DIR", str(keydir))
    else:
        monkeypatch.delenv("VAULT_KEY_DIR", raising=False)
    d = tmp_path / "data"
    d.mkdir(exist_ok=True)
    return str(d)


def test_per_account_keys_are_separate(monkeypatch, tmp_path):
    root = _fresh(monkeypatch, tmp_path)
    a = tenants.seal(root, "geheim-a", "konto_a")
    assert a.startswith("v2:") and "geheim-a" not in a
    assert tenants.unseal(root, a, "konto_a") == "geheim-a"
    assert tenants.unseal(root, a, "konto_b") == ""          # anderes Konto kann es nicht lesen
    assert tenants.unseal(root, a) == ""                     # der Besitzer-Schlüssel auch nicht
    assert tenants.unseal(root, tenants.seal(root, "x")) == "x"


def test_old_passwords_are_migrated(monkeypatch, tmp_path):
    root = _fresh(monkeypatch, tmp_path)
    legacy = tenants._cipher(root).encrypt(b"app-pw").decode()   # so wurde bisher gespeichert
    assert tenants.unseal(root, legacy, "konto_a") == "app-pw"   # bleibt lesbar
    store = Store(os.path.join(root, "t.sqlite3"))
    store.set("features", {"email": {"user": "a@example.org", "password": legacy}, "wetter": {"city": "Köln"}})
    assert tenants.migrate_features(root, store, "konto_a") == 1
    pw = store.get("features")["email"]["password"]
    assert pw.startswith("v2:") and tenants.unseal(root, pw, "konto_a") == "app-pw"
    assert tenants.migrate_features(root, store, "konto_a") == 0      # nur einmal


def test_master_key_moves_out_of_data_folder(monkeypatch, tmp_path):
    root = _fresh(monkeypatch, tmp_path)
    sealed = tenants.seal(root, "bleibt-lesbar", "konto_a")
    assert os.path.exists(os.path.join(root, "vault.key"))
    keys = tmp_path / "keys"
    _fresh(monkeypatch, tmp_path, keys)                              # Neustart mit eigenem Schlüssel-Ordner
    assert tenants.unseal(root, sealed, "konto_a") == "bleibt-lesbar"
    assert (keys / "vault.key").exists() and not os.path.exists(os.path.join(root, "vault.key"))
    assert oct(os.stat(keys / "vault.key").st_mode & 0o777) == "0o600"
