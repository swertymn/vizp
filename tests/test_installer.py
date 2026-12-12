from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
INSTALLER = ROOT / "install.sh"
RELEASE = ROOT / "scripts" / "build-release.sh"


def test_installer_scripts_parse_and_show_help() -> None:
    for script in (INSTALLER, RELEASE):
        subprocess.run(["bash", "-n", str(script)], check=True)
    result = subprocess.run(
        ["bash", str(INSTALLER), "--help"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0
    assert "--install-deps" in result.stdout
    assert "--prefix" in result.stdout
    assert "--uninstall" in result.stdout


def test_portable_installer_roundtrip(tmp_path) -> None:
    prefix = tmp_path / "vizp prefix"
    install = subprocess.run(
        [
            "bash",
            str(INSTALLER),
            "--prefix",
            str(prefix),
            "--python",
            sys.executable,
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert install.returncode == 0, install.stderr

    launcher = prefix / "bin" / "vizp"
    assert launcher.is_file()
    assert (prefix / "share" / "vizp" / "lib" / "vizp" / "__main__.py").is_file()

    version = subprocess.run(
        [str(launcher), "--version"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert version.returncode == 0, version.stderr
    assert version.stdout.startswith("vizp ")

    uninstall = subprocess.run(
        ["bash", str(INSTALLER), "--prefix", str(prefix), "--uninstall"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert uninstall.returncode == 0, uninstall.stderr
    assert not launcher.exists()
    assert not (prefix / "share" / "vizp").exists()
