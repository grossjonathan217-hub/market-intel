import os
import shutil
import subprocess

from app import updates
from tests.test_tenants import _guest, _owner

SCRIPT = os.path.join(os.path.dirname(__file__), "..", "deploy", "auto_update.sh")


def test_update_state_and_admin_controls(svc, settings):
    d = settings.data_dir
    owner, _ = _owner(svc, settings)
    g = _guest(owner.app, owner.post("/app/api/invite").json()["code"], "u@example.org", "Uli")
    r = g.get("/app/api/me")
    assert r.headers["X-YPA-Update"] == "0" and r.headers["X-YPA-Version"].startswith("ypa-v")
    assert g.get("/app/api/admin/update").status_code == 403            # nur der Admin
    v = owner.get("/app/api/admin/update").json()
    assert v["timer_ok"] is False and v["available"] == []
    assert owner.post("/app/api/admin/update", json={"action": "install"}).status_code == 409  # Zeitplan fehlt
    # Skript auf dem Server hat nachgesehen und eine neue Version gefunden
    open(os.path.join(d, "last_update_check.txt"), "w").close()
    with open(os.path.join(d, "update_available.txt"), "w") as f:
        f.write("Neues Logo\nSchnellere App\n")
    v = owner.get("/app/api/admin/update").json()
    assert v["timer_ok"] and v["available"] == ["Neues Logo", "Schnellere App"]
    assert owner.post("/app/api/admin/update", json={"auto": True}).json()["auto"] is True
    owner.post("/app/api/admin/update", json={"action": "install"})
    assert os.path.exists(os.path.join(d, "update_request"))
    updates._cache.clear()
    assert g.get("/app/api/me").headers["X-YPA-Update"] == "1"           # alle Konten sehen: Update läuft
    os.remove(os.path.join(d, "update_request"))
    with open(os.path.join(d, "update_state.txt"), "w") as f:
        f.write("done 2026-12-09T22:00")
    updates._cache.clear()
    assert g.get("/app/api/me").headers["X-YPA-Update"] == "0"
    v = owner.get("/app/api/admin/update").json()
    assert v["done"] and not v["updating"]                               # grünes Häkchen in der App
    owner.post("/app/api/admin/update", json={"action": "install"})       # nochmal: läuft wieder, kein Häkchen
    v = owner.get("/app/api/admin/update").json()
    assert v["updating"] and not v["done"]


def _git(cwd, *a):
    subprocess.run(["git", *a], cwd=cwd, check=True, capture_output=True,
                   env={**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t",
                        "GIT_COMMITTER_EMAIL": "t@t"})


def test_server_script_installs_on_request(tmp_path):
    """Das Skript mit einem Probe-Repository: sudo/docker sind nur Attrappen, die mitschreiben."""
    up, work, bin_ = tmp_path / "up.git", tmp_path / "work", tmp_path / "bin"
    _git(tmp_path, "init", "--bare", "-b", "main", str(up))
    _git(tmp_path, "clone", str(up), str(work))
    os.makedirs(work / "deploy")
    shutil.copy(SCRIPT, work / "deploy" / "auto_update.sh")
    (work / "a.txt").write_text("1")
    _git(work, "add", "-A")
    _git(work, "commit", "-m", "Start")
    _git(work, "push", "-u", "origin", "main")
    other = tmp_path / "other"                       # jemand lädt eine neue Version hoch
    _git(tmp_path, "clone", str(up), str(other))
    (other / "a.txt").write_text("2")
    _git(other, "commit", "-am", "Neues Logo")
    _git(other, "push")
    os.makedirs(bin_)
    (bin_ / "sudo").write_text('#!/bin/sh\nexec "$@"\n')
    (bin_ / "docker").write_text(f'#!/bin/sh\necho "$@" >> {tmp_path}/docker.log\n')
    for f in ("sudo", "docker"):
        os.chmod(bin_ / f, 0o755)
    env = {**os.environ, "PATH": f"{bin_}:{os.environ['PATH']}"}
    run = lambda: subprocess.run(["bash", "deploy/auto_update.sh"], cwd=work, env=env, capture_output=True, text=True)  # noqa: E731

    r = run()                                        # 1. nachsehen: Update gefunden, aber nicht automatisch
    assert r.returncode == 0, r.stderr
    assert (work / "data" / "update_available.txt").read_text().strip() == "Neues Logo"
    assert not (tmp_path / "docker.log").exists() and (work / "a.txt").read_text() == "1"
    (work / "data" / "update_request").write_text("x")   # 2. Admin tippt „Jetzt installieren“
    r = run()
    assert r.returncode == 0, r.stderr
    assert (work / "a.txt").read_text() == "2" and not (work / "data" / "update_request").exists()
    assert (work / "data" / "update_state.txt").read_text().startswith("done")
    assert "Neues Logo" in (work / "data" / "update_note.txt").read_text()
    assert "compose up -d" in (tmp_path / "docker.log").read_text()
    assert not (work / "data" / "update_available.txt").exists()
