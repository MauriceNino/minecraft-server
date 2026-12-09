"""DATAPACKS, installed into the world on every server with one."""

from __future__ import annotations

import json
import re
from pathlib import Path

import httpx
import pytest
from pytest_httpx import HTTPXMock

from orchestrator.cli import load_config
from orchestrator.constants import ArtifactKind, PlatformType, PluginProviderType
from orchestrator.lockfile import ServerLockfile
from orchestrator.plugins.base import PluginSpec, ResolvedPlugin
from orchestrator.plugins.github import GithubProvider
from orchestrator.plugins.modrinth import ModrinthProvider

MODRINTH = "https://api.modrinth.com/v2/project/veinminer"


def _spec(kind: ArtifactKind = ArtifactKind.DATAPACK) -> PluginSpec:
    return PluginSpec(PluginProviderType.MODRINTH, "veinminer", "latest", False, kind=kind)


def _version(loaders: list[str], filename: str) -> dict:
    return {
        "id": filename,
        "version_number": filename,
        "version_type": "release",
        "loaders": loaders,
        "game_versions": ["26.3"],
        "files": [{"url": f"https://cdn.example/{filename}", "filename": filename, "primary": True, "hashes": {}}],
    }


class TestConfig:
    def test_datapacks(self, tmp_path: Path) -> None:
        config = load_config(environ={"TYPE": "VANILLA", "DATA_DIR": str(tmp_path), "DATAPACKS": "modrinth:veinminer"})

        assert config.datapack_specs[0].kind == ArtifactKind.DATAPACK
        assert config.artifact_kinds == [ArtifactKind.DATAPACK]
        assert config.artifact_dir(ArtifactKind.DATAPACK) == tmp_path / "runtime/world/datapacks"

    def test_datapacks_follow_the_level_name(self, tmp_path: Path) -> None:
        (tmp_path / "runtime").mkdir()
        (tmp_path / "runtime/server.properties").write_text("level-name=survival\n")
        config = load_config(environ={"DATA_DIR": str(tmp_path)})

        assert config.artifact_dir(ArtifactKind.DATAPACK) == tmp_path / "runtime/survival/datapacks"

    @pytest.mark.parametrize("platform", ["VELOCITY", "PUMPKIN"])
    def test_platforms_without_a_world(self, platform: str) -> None:
        assert ArtifactKind.DATAPACK not in load_config(environ={"TYPE": platform}).artifact_kinds

    def test_plugin_only_providers_are_rejected(self) -> None:
        with pytest.raises(SystemExit, match="Invalid DATAPACKS entry: hangar has no datapacks"):
            load_config(environ={"DATAPACKS": "hangar:something"})


class TestModrinth:
    async def test_picks_the_datapack_build_on_every_platform(self, httpx_mock: HTTPXMock) -> None:
        httpx_mock.add_response(url=MODRINTH, json={"title": "Veinminer", "loaders": ["paper", "datapack"]})
        httpx_mock.add_response(
            url=re.compile(rf"{MODRINTH}/version\?.*"), json=[_version(["datapack"], "veinminer-datapack.zip")]
        )

        async with httpx.AsyncClient() as client:
            resolved = await ModrinthProvider().resolve(_spec(), PlatformType.PAPER, "26.3", client)

        assert resolved.filename == "veinminer-datapack.zip"
        params = httpx_mock.get_requests(url=re.compile(rf"{MODRINTH}/version\?.*"))[0].url.params
        assert json.loads(params["loaders"]) == ["datapack"]

    async def test_mod_in_datapacks(self, httpx_mock: HTTPXMock) -> None:
        httpx_mock.add_response(url=MODRINTH, json={"title": "Veinminer", "loaders": ["fabric"]})

        async with httpx.AsyncClient() as client:
            with pytest.raises(RuntimeError, match=r"veinminer is a mod, not a datapack\. Mods go in"):
                await ModrinthProvider().resolve(_spec(), PlatformType.FABRIC, "26.3", client)

    async def test_datapack_in_plugins(self, httpx_mock: HTTPXMock) -> None:
        httpx_mock.add_response(url=MODRINTH, json={"title": "Veinminer", "loaders": ["datapack"]})

        async with httpx.AsyncClient() as client:
            with pytest.raises(RuntimeError, match=r"is a datapack, not a plugin. Datapacks go in \[info\]DATAPACKS"):
                await ModrinthProvider().resolve(_spec(ArtifactKind.PLUGIN), PlatformType.PAPER, "26.3", client)

    async def test_plugin_and_mod_in_datapacks(self, httpx_mock: HTTPXMock) -> None:
        httpx_mock.add_response(url=MODRINTH, json={"title": "Veinminer", "loaders": ["paper", "fabric"]})

        async with httpx.AsyncClient() as client:
            with pytest.raises(RuntimeError, match="is a plugin and a mod, not a datapack"):
                await ModrinthProvider().resolve(_spec(), PlatformType.PAPER, "26.3", client)


async def test_github_picks_the_zip(httpx_mock: HTTPXMock) -> None:
    httpx_mock.add_response(
        url="https://api.github.com/repos/owner/pack/releases/latest",
        json={
            "tag_name": "v1.0",
            "assets": [
                {"name": "pack-mod.jar", "browser_download_url": "https://cdn.example/pack-mod.jar", "digest": None},
                {"name": "pack.zip", "browser_download_url": "https://cdn.example/pack.zip", "digest": None},
            ],
        },
    )
    spec = PluginSpec(PluginProviderType.GITHUB, "owner/pack", "latest", False, kind=ArtifactKind.DATAPACK)

    async with httpx.AsyncClient() as client:
        resolved = await GithubProvider().resolve(spec, PlatformType.VANILLA, "26.3", client)

    assert resolved.filename == "pack.zip"


def test_lockfile_keeps_datapacks_apart(tmp_path: Path) -> None:
    pack = tmp_path / "pack.zip"
    pack.write_bytes(b"pack")
    lockfile = ServerLockfile.load(tmp_path / "server-lock.json")
    lockfile.update_plugin(
        "url:pack", ResolvedPlugin("pack", "1", "https://x/pack.zip", "pack.zip"), pack, "latest", ArtifactKind.DATAPACK
    )
    lockfile.record_plugins_checked(ArtifactKind.DATAPACK)
    lockfile.save()

    raw = json.loads((tmp_path / "server-lock.json").read_text())
    reloaded = ServerLockfile.load(tmp_path / "server-lock.json")

    assert list(raw["datapacks"]) == ["url:pack"]
    assert "datapacks_checked_at" in raw
    assert raw["plugins"] == {}
    assert list(reloaded.datapacks) == ["url:pack"]
    assert reloaded.is_plugins_check_fresh(300, ArtifactKind.DATAPACK)
    assert not reloaded.is_plugins_check_fresh(300, ArtifactKind.PLUGIN)
