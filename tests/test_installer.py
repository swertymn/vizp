from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tarfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
INSTALLER = ROOT / "install.sh"
RELEASE = ROOT / "scripts" / "build-release.sh"


def run_installer(*args: object, env: dict[str, str] | None = None) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["bash", str(INSTALLER), *(str(arg) for arg in args)],
        capture_output=True,
        text=True,
        check=False,
        env=env,
    )


def test_installer_scripts_parse_and_show_help() -> None:
    for script in (INSTALLER, RELEASE):
        subprocess.run(["bash", "-n", str(script)], check=True)
    result = run_installer("--help")
    assert result.returncode == 0
    for option in ("--install-deps", "--prefix", "--update", "--latest", "--uninstall", "--purge"):
        assert option in result.stdout


def test_portable_installer_roundtrip(tmp_path) -> None:
    prefix = tmp_path / "vizp prefix"
    install = run_installer("--prefix", prefix, "--python", sys.executable)
    assert install.returncode == 0, install.stderr

    launcher = prefix / "bin" / "vizp"
    assert launcher.is_file()
    assert (prefix / "share" / "vizp" / "lib" / "vizp" / "__main__.py").is_file()
    assert (prefix / "share" / "doc" / "vizp" / "README.md").is_file()
    assert (prefix / "share" / "doc" / "vizp" / "README.ru.md").is_file()
    assert (prefix / "share" / "doc" / "vizp" / "LICENSE").is_file()

    version = subprocess.run(
        [str(launcher), "--version"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert version.returncode == 0, version.stderr
    assert version.stdout.startswith("vizp ")

    update = run_installer("--update", "--prefix", prefix, "--python", sys.executable)
    assert update.returncode == 0, update.stderr
    assert "обновлено" in update.stdout

    uninstall = run_installer("--prefix", prefix, "--uninstall")
    assert uninstall.returncode == 0, uninstall.stderr
    assert not launcher.exists()
    assert not (prefix / "share" / "vizp").exists()


def test_update_requires_existing_installation(tmp_path) -> None:
    result = run_installer("--update", "--prefix", tmp_path / "missing")
    assert result.returncode != 0
    assert "не установлен" in result.stderr


def test_uninstall_purge_removes_config(tmp_path) -> None:
    prefix = tmp_path / "prefix"
    config_home = tmp_path / "config"
    config_dir = config_home / "vizp"
    config_dir.mkdir(parents=True)
    (config_dir / "settings.json").write_text("{}", encoding="utf-8")
    env = os.environ.copy()
    env["XDG_CONFIG_HOME"] = str(config_home)

    install = run_installer("--prefix", prefix, "--python", sys.executable, env=env)
    assert install.returncode == 0, install.stderr

    uninstall = run_installer("--prefix", prefix, "--uninstall", "--purge", env=env)
    assert uninstall.returncode == 0, uninstall.stderr
    assert not config_dir.exists()


def test_latest_downloads_and_installs_archive(tmp_path) -> None:
    if not (shutil.which("curl") or shutil.which("wget")):
        pytest.skip("нет curl или wget")

    stage = tmp_path / "stage"
    source = stage / "vizp-0.1.0"
    shutil.copytree(ROOT / "vizp", source / "vizp")
    archive = tmp_path / "vizp-src.tar.gz"
    with tarfile.open(archive, "w:gz") as tar:
        tar.add(source, arcname="vizp-0.1.0")

    prefix = tmp_path / "prefix"
    env = os.environ.copy()
    env["VIZP_ARCHIVE_URL"] = archive.as_uri()

    install = run_installer("--latest", "--prefix", prefix, "--python", sys.executable, env=env)
    assert install.returncode == 0, install.stderr

    version = subprocess.run(
        [str(prefix / "bin" / "vizp"), "--version"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert version.returncode == 0, version.stderr
    assert version.stdout.startswith("vizp ")
