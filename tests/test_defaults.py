from __future__ import annotations

import tomllib
from pathlib import Path

from orchestrator.constants import PlatformType
from orchestrator.icon import DEFAULT_ICON_PATH, ICON_FILENAME, apply_default_icon
from orchestrator.motd import DEFAULT_MOTD, PUMPKIN_MOTD, apply_default_motd


def test_default_icon_is_written(tmp_path: Path) -> None:
    apply_default_icon(tmp_path, PlatformType.PAPER)
    assert (tmp_path / ICON_FILENAME).read_bytes() == DEFAULT_ICON_PATH.read_bytes()


def test_existing_icon_is_kept(tmp_path: Path) -> None:
    (tmp_path / ICON_FILENAME).write_bytes(b"mine")
    apply_default_icon(tmp_path, PlatformType.PAPER)
    assert (tmp_path / ICON_FILENAME).read_bytes() == b"mine"


def test_pumpkin_is_pointed_at_the_default_icon(tmp_path: Path) -> None:
    apply_default_icon(tmp_path, PlatformType.PUMPKIN)
    config = tomllib.loads((tmp_path / "pumpkin.toml").read_text())
    assert config["use_favicon"] is True
    assert config["favicon_path"] == ICON_FILENAME


def test_default_motd_is_set(tmp_path: Path) -> None:
    apply_default_motd(tmp_path, PlatformType.PAPER)
    assert "motd=" in (tmp_path / "server.properties").read_text()
    assert DEFAULT_MOTD.startswith("§")


def test_existing_motd_is_kept(tmp_path: Path) -> None:
    (tmp_path / "server.properties").write_text("motd=Hello\n")
    apply_default_motd(tmp_path, PlatformType.PAPER)
    assert (tmp_path / "server.properties").read_text() == "motd=Hello\n"


def test_pumpkin_motd(tmp_path: Path) -> None:
    apply_default_motd(tmp_path, PlatformType.PUMPKIN)
    data = tomllib.loads((tmp_path / "pumpkin.toml").read_text())
    assert data["networking"]["java"]["motd"] == PUMPKIN_MOTD

    (tmp_path / "pumpkin.toml").write_text('[networking.java]\nmotd = "Mine"\n')
    apply_default_motd(tmp_path, PlatformType.PUMPKIN)
    assert tomllib.loads((tmp_path / "pumpkin.toml").read_text())["networking"]["java"]["motd"] == "Mine"


def test_proxies_get_the_default_icon(tmp_path: Path) -> None:
    apply_default_icon(tmp_path, PlatformType.VELOCITY)
    assert (tmp_path / ICON_FILENAME).read_bytes() == DEFAULT_ICON_PATH.read_bytes()


def test_existing_config_is_never_branded(tmp_path: Path) -> None:
    (tmp_path / "server.properties").write_text("motd=A Minecraft Server\n")
    apply_default_motd(tmp_path, PlatformType.VANILLA)
    assert (tmp_path / "server.properties").read_text() == "motd=A Minecraft Server\n"


def test_proxies_keep_their_motd(tmp_path: Path) -> None:
    for platform in (PlatformType.VELOCITY, PlatformType.WATERFALL, PlatformType.BUNGEECORD):
        apply_default_motd(tmp_path, platform)
    assert list(tmp_path.iterdir()) == []
