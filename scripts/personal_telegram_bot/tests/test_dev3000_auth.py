from pathlib import Path
from subprocess import CompletedProcess

import pytest

from personal_telegram_bot.dev3000_auth import read_credentials, rotate_credentials


def _seed_auth_dir(auth_dir: Path) -> None:
    generation = auth_dir / "generations" / "baseline"
    generation.mkdir(parents=True)
    (generation / "password").write_text("old-password\n", encoding="utf-8")
    (generation / "htpasswd").write_text("dev:old-hash\n", encoding="utf-8")
    (auth_dir / "current").symlink_to("generations/baseline")
    (auth_dir / "lock").touch()


def test_read_credentials_follows_current_generation(tmp_path):
    _seed_auth_dir(tmp_path)

    credentials = read_credentials(tmp_path, "dev")

    assert credentials.username == "dev"
    assert credentials.password == "old-password"


def test_rotate_atomically_publishes_matching_credentials(tmp_path, monkeypatch):
    _seed_auth_dir(tmp_path)
    observed = {}

    def fake_run(command, **kwargs):
        observed["command"] = command
        observed["input"] = kwargs["input"]
        return CompletedProcess(command, 0, stdout="dev:new-hash\n", stderr="")

    monkeypatch.setattr("personal_telegram_bot.dev3000_auth.subprocess.run", fake_run)
    monkeypatch.setattr(
        "personal_telegram_bot.dev3000_auth.secrets.token_urlsafe",
        lambda _size: "new-password",
    )

    credentials = rotate_credentials(tmp_path, "dev", "/bin/htpasswd")

    assert credentials.password == "new-password"
    assert "new-password" not in observed["command"]
    assert observed["input"] == "new-password\n"
    current = (tmp_path / "current").resolve()
    assert (current / "password").read_text(encoding="utf-8") == "new-password\n"
    assert (current / "htpasswd").read_text(encoding="utf-8") == "dev:new-hash\n"
    # nginx reads the hash through the group; the password stays private to the bot.
    assert (current / "htpasswd").stat().st_mode & 0o777 == 0o640
    assert (current / "password").stat().st_mode & 0o777 == 0o600


def test_failed_hash_write_preserves_current_credentials(tmp_path, monkeypatch):
    _seed_auth_dir(tmp_path)
    monkeypatch.setattr(
        "personal_telegram_bot.dev3000_auth.subprocess.run",
        lambda argv, **_: CompletedProcess(argv, 0, stdout="dev:new-hash\n"),
    )
    write_text = Path.write_text

    def fail_hash_write(path, data, **kwargs):
        if path.name == "htpasswd":
            raise OSError("cannot write hash")
        return write_text(path, data, **kwargs)

    monkeypatch.setattr(Path, "write_text", fail_hash_write)

    with pytest.raises(OSError, match="cannot write hash"):
        rotate_credentials(tmp_path, "dev", "/bin/htpasswd")

    assert read_credentials(tmp_path, "dev").password == "old-password"
    assert (tmp_path / "current" / "htpasswd").read_text(encoding="utf-8") == "dev:old-hash\n"
