"""MODS on the mod loaders Fabric and NeoForge."""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

import httpx
import pytest
from pytest_httpx import HTTPXMock

from orchestrator.cli import load_config
from orchestrator.constants import ArtifactKind, PlatformType, PluginProviderType, PluginUpdateStrategy
from orchestrator.http import ApiTokens, create_http_client
from orchestrator.lockfile import ServerLockfile
from orchestrator.plugins import download_plugins
from orchestrator.plugins.base import PluginSpec, ResolvedPlugin
from orchestrator.plugins.curseforge import CurseForgeProvider
from orchestrator.plugins.modrinth import ModrinthProvider
from orchestrator.runner import build_java_command

MODRINTH = "https://api.modrinth.com/v2/project/lithium"
CURSEFORGE = "https://api.curseforge.com/v1"
JAR = b"mod-bytes"


def _mock_modrinth(httpx_mock: HTTPXMock, server_side: str = "required") -> None:
    httpx_mock.add_response(
        url=MODRINTH,
        json={"title": "Lithium", "loaders": ["fabric", "neoforge"], "server_side": server_side},
    )
    version = {
        "id": "abc",
        "version_number": "0.15.0",
        "version_type": "release",
        "loaders": ["fabric"],
        "game_versions": ["26.3"],
        "files": [
            {
                "url": "https://cdn.example/lithium.jar",
                "filename": "lithium.jar",
                "primary": True,
                "hashes": {"sha512": hashlib.sha512(JAR).hexdigest()},
            }
        ],
    }
    httpx_mock.add_response(url=re.compile(rf"{MODRINTH}/version\?.*"), json=[version], is_optional=True)


def _mod_spec(identifier: str = "lithium") -> PluginSpec:
    return PluginSpec(PluginProviderType.MODRINTH, identifier, "latest", force=False, kind=ArtifactKind.MOD)


def _spec(provider: PluginProviderType = PluginProviderType.MODRINTH, identifier: str = "lithium") -> PluginSpec:
    return PluginSpec(provider, identifier, "latest", force=False)


class TestConfig:
    def test_mods(self) -> None:
        config = load_config(environ={"TYPE": "FABRIC", "MODS": "modrinth:lithium\n# comment\nurl:https://x/y.jar"})

        assert [s.identifier for s in config.mod_specs] == ["lithium", "https://x/y.jar"]
        assert config.artifact_kinds == [ArtifactKind.MOD, ArtifactKind.DATAPACK]
        assert config.artifact_dir(ArtifactKind.MOD) == Path("/data/runtime/mods")

    @pytest.mark.parametrize("provider", ["hangar", "spiget", "pumpkin"])
    def test_plugin_only_providers_are_rejected(self, provider: str) -> None:
        with pytest.raises(SystemExit, match=f"Invalid MODS entry: {provider} has no mods"):
            load_config(environ={"TYPE": "NEOFORGE", "MODS": f"{provider}:something"})

    def test_plugin_platforms_keep_plugins(self) -> None:
        config = load_config(environ={"TYPE": "PAPER"})

        assert config.artifact_kinds == [ArtifactKind.PLUGIN, ArtifactKind.DATAPACK]
        assert config.artifact_dir(ArtifactKind.PLUGIN) == Path("/data/runtime/plugins")


class TestModrinth:
    async def test_server_mod(self, httpx_mock: HTTPXMock) -> None:
        _mock_modrinth(httpx_mock)

        async with httpx.AsyncClient() as client:
            resolved = await ModrinthProvider().resolve(_spec(), PlatformType.FABRIC, "26.3", client)

        assert resolved.version == "0.15.0"
        params = httpx_mock.get_requests(url=re.compile(rf"{MODRINTH}/version\?.*"))[0].url.params
        assert json.loads(params["loaders"]) == ["fabric"]

    async def test_client_only_mod_is_rejected(self, httpx_mock: HTTPXMock) -> None:
        _mock_modrinth(httpx_mock, server_side="unsupported")

        async with httpx.AsyncClient() as client:
            with pytest.raises(RuntimeError, match="only runs on the client"):
                await ModrinthProvider().resolve(_mod_spec(), PlatformType.FABRIC, "26.3", client)

    async def test_forced_client_only_mod(self, httpx_mock: HTTPXMock) -> None:
        _mock_modrinth(httpx_mock, server_side="unsupported")
        spec = PluginSpec(PluginProviderType.MODRINTH, "lithium", "latest", force=True)

        async with httpx.AsyncClient() as client:
            resolved = await ModrinthProvider().resolve(spec, PlatformType.FABRIC, "26.3", client)

        assert resolved.version == "0.15.0"


def _curseforge_file(name: str, date: str, loader: str) -> dict:
    return {
        "displayName": name,
        "fileName": f"{name}.jar",
        "fileDate": date,
        "releaseType": 1,
        "hashes": [],
        "downloadUrl": "https://cdn.example/x.jar",
        "gameVersions": ["26.3", loader, "Server"],
    }


class TestCurseForge:
    async def test_picks_files_for_the_loader(self, httpx_mock: HTTPXMock) -> None:
        files = [
            _curseforge_file("fabric-newer", "2026-03-01T00:00:00Z", "Fabric"),
            _curseforge_file("neoforge", "2026-02-01T00:00:00Z", "NeoForge"),
        ]
        httpx_mock.add_response(url=f"{CURSEFORGE}/mods/42", json={"data": {"id": 42, "name": "Demo"}})
        httpx_mock.add_response(
            url=f"{CURSEFORGE}/mods/42/files?pageSize=50&gameVersion=26.3&index=0",
            json={"data": files, "pagination": {"totalCount": 2}},
        )

        async with create_http_client(tokens=ApiTokens(curseforge="key")) as client:
            resolved = await CurseForgeProvider().resolve(
                _spec(PluginProviderType.CURSEFORGE, "42"), PlatformType.NEOFORGE, "26.3", client
            )

        assert resolved.version == "neoforge"

    async def test_specific_file_for_another_loader(self, httpx_mock: HTTPXMock) -> None:
        httpx_mock.add_response(url=f"{CURSEFORGE}/mods/42", json={"data": {"id": 42, "name": "Demo"}})
        httpx_mock.add_response(
            url=f"{CURSEFORGE}/mods/42/files/7",
            json={"data": _curseforge_file("fabric", "2026-03-01T00:00:00Z", "Fabric")},
        )
        spec = PluginSpec(PluginProviderType.CURSEFORGE, "42", "7", force=False)

        async with create_http_client(tokens=ApiTokens(curseforge="key")) as client:
            with pytest.raises(RuntimeError, match="does not support platform 'NeoForge'"):
                await CurseForgeProvider().resolve(spec, PlatformType.NEOFORGE, "26.3", client)


async def test_mods_are_tracked_apart_from_plugins(tmp_path: Path, httpx_mock: HTTPXMock) -> None:
    _mock_modrinth(httpx_mock)
    httpx_mock.add_response(url="https://cdn.example/lithium.jar", content=JAR)
    lockfile = ServerLockfile.load(tmp_path / "server-lock.json")
    mods_dir = tmp_path / "mods"

    failures = await download_plugins(
        plugin_specs=[_spec()],
        platform_type=PlatformType.FABRIC,
        mc_version="26.3",
        plugins_dir=mods_dir,
        lockfile=lockfile,
        strategy=PluginUpdateStrategy.AUTO,
        check_cache_seconds=300,
        kind=ArtifactKind.MOD,
    )

    assert failures == []
    assert (mods_dir / "lithium.jar").read_bytes() == JAR
    reloaded = ServerLockfile.load(tmp_path / "server-lock.json")
    assert list(reloaded.mods) == ["modrinth:lithium"]
    assert reloaded.plugins == {}
    assert reloaded.is_plugins_check_fresh(300, ArtifactKind.MOD)
    assert not reloaded.is_plugins_check_fresh(300)


async def test_removed_mods_are_deleted(tmp_path: Path) -> None:
    lockfile = ServerLockfile.load(tmp_path / "server-lock.json")
    mods_dir = tmp_path / "mods"
    mods_dir.mkdir()
    jar = mods_dir / "lithium.jar"
    jar.write_bytes(JAR)
    resolved = ResolvedPlugin("Lithium", "0.15.0", "https://cdn.example/lithium.jar", "lithium.jar")
    lockfile.update_plugin("modrinth:lithium", resolved, jar, "latest", ArtifactKind.MOD)

    await download_plugins(
        plugin_specs=[],
        platform_type=PlatformType.FABRIC,
        mc_version="26.3",
        plugins_dir=mods_dir,
        lockfile=lockfile,
        strategy=PluginUpdateStrategy.AUTO,
        check_cache_seconds=300,
        kind=ArtifactKind.MOD,
    )

    assert not jar.exists()
    assert lockfile.mods == {}


def test_neoforge_starts_from_its_args_file() -> None:
    args = build_java_command(Path("/data/runtime/unix_args.txt"), "2G", [], PlatformType.NEOFORGE)

    assert args[-2:] == ["@/data/runtime/unix_args.txt", "--nogui"]
    assert "-jar" not in args


class TestWrongList:
    """A mod in PLUGINS or a plugin in MODS gets an error that says so."""

    def test_specs_know_their_list(self) -> None:
        config = load_config(environ={"TYPE": "FABRIC", "PLUGINS": "modrinth:luckperms", "MODS": "modrinth:lithium"})

        assert config.plugin_specs[0].kind == ArtifactKind.PLUGIN
        assert config.mod_specs[0].kind == ArtifactKind.MOD

    async def test_mod_in_plugins(self, httpx_mock: HTTPXMock) -> None:
        httpx_mock.add_response(url=MODRINTH, json={"title": "Lithium", "loaders": ["fabric", "neoforge"]})

        async with httpx.AsyncClient() as client:
            with pytest.raises(RuntimeError, match="lithium is a mod, not a plugin"):
                await ModrinthProvider().resolve(_spec(), PlatformType.PAPER, "26.3", client)

    async def test_plugin_in_mods(self, httpx_mock: HTTPXMock) -> None:
        httpx_mock.add_response(url=MODRINTH, json={"title": "LuckPerms", "loaders": ["paper", "velocity"]})
        spec = PluginSpec(PluginProviderType.MODRINTH, "lithium", "latest", False, kind=ArtifactKind.MOD)

        async with httpx.AsyncClient() as client:
            with pytest.raises(RuntimeError, match="lithium is a plugin, not a mod"):
                await ModrinthProvider().resolve(spec, PlatformType.FABRIC, "26.3", client)

    async def test_mod_for_another_loader(self, httpx_mock: HTTPXMock) -> None:
        httpx_mock.add_response(url=MODRINTH, json={"title": "Lithium", "loaders": ["fabric"]})
        spec = PluginSpec(PluginProviderType.MODRINTH, "lithium", "latest", False, kind=ArtifactKind.MOD)

        async with httpx.AsyncClient() as client:
            with pytest.raises(RuntimeError, match="Mod lithium does not support platform 'neoforge'"):
                await ModrinthProvider().resolve(spec, PlatformType.NEOFORGE, "26.3", client)

    async def test_curseforge_picks_the_class_of_the_list(self, httpx_mock: HTTPXMock) -> None:
        httpx_mock.add_response(
            url=f"{CURSEFORGE}/mods/search?gameId=432&slug=worldedit",
            json={
                "data": [
                    {"id": 41, "name": "WorldEdit", "classId": 5},
                    {"id": 42, "name": "WorldEdit", "classId": 6},
                ]
            },
        )
        httpx_mock.add_response(
            url=f"{CURSEFORGE}/mods/42/files?pageSize=50&gameVersion=26.3&index=0",
            json={"data": [_curseforge_file("we", "2026-03-01T00:00:00Z", "Fabric")], "pagination": {"totalCount": 1}},
        )
        spec = PluginSpec(PluginProviderType.CURSEFORGE, "worldedit", "latest", False, kind=ArtifactKind.MOD)

        async with create_http_client(tokens=ApiTokens(curseforge="key")) as client:
            resolved = await CurseForgeProvider().resolve(spec, PlatformType.FABRIC, "26.3", client)

        assert resolved.version == "we"

    async def test_curseforge_mod_in_plugins(self, httpx_mock: HTTPXMock) -> None:
        httpx_mock.add_response(
            url=f"{CURSEFORGE}/mods/search?gameId=432&slug=jei",
            json={"data": [{"id": 42, "name": "JEI", "classId": 6}]},
        )

        async with create_http_client(tokens=ApiTokens(curseforge="key")) as client:
            with pytest.raises(RuntimeError, match="jei is a mod, not a plugin"):
                await CurseForgeProvider().resolve(
                    _spec(PluginProviderType.CURSEFORGE, "jei"), PlatformType.PAPER, "26.3", client
                )


class TestCustomJar:
    """MODS on TYPE=CUSTOM, where [platform=...] says which mod loader the JAR runs."""

    def test_custom_takes_plugins_and_mods(self) -> None:
        config = load_config(environ={"TYPE": "CUSTOM", "CUSTOM_JAR": "https://x/server.jar"})

        assert config.artifact_kinds == [ArtifactKind.PLUGIN, ArtifactKind.MOD, ArtifactKind.DATAPACK]

    async def test_modrinth_needs_the_loader(self) -> None:
        async with httpx.AsyncClient() as client:
            with pytest.raises(RuntimeError, match=r"doesn't say which mod loader.*\[platform=fabric\]"):
                await ModrinthProvider().resolve(_mod_spec(), PlatformType.CUSTOM, "26.3", client)

    async def test_modrinth_with_the_loader(self, httpx_mock: HTTPXMock) -> None:
        _mock_modrinth(httpx_mock)
        spec = PluginSpec(
            PluginProviderType.MODRINTH, "lithium", "latest", False, {"platform": "fabric"}, ArtifactKind.MOD
        )

        async with httpx.AsyncClient() as client:
            resolved = await ModrinthProvider().resolve(spec, PlatformType.CUSTOM, "26.3", client)

        assert resolved.version == "0.15.0"
        params = httpx_mock.get_requests(url=re.compile(rf"{MODRINTH}/version\?.*"))[0].url.params
        assert json.loads(params["loaders"]) == ["fabric"]

    async def test_curseforge_needs_the_loader(self) -> None:
        spec = PluginSpec(PluginProviderType.CURSEFORGE, "42", "latest", False, kind=ArtifactKind.MOD)

        async with create_http_client(tokens=ApiTokens(curseforge="key")) as client:
            with pytest.raises(RuntimeError, match="doesn't say which mod loader"):
                await CurseForgeProvider().resolve(spec, PlatformType.CUSTOM, "26.3", client)

    async def test_curseforge_filters_by_the_loader(self, httpx_mock: HTTPXMock) -> None:
        files = [
            _curseforge_file("neoforge-newer", "2026-03-01T00:00:00Z", "NeoForge"),
            _curseforge_file("fabric", "2026-02-01T00:00:00Z", "Fabric"),
        ]
        httpx_mock.add_response(url=f"{CURSEFORGE}/mods/42", json={"data": {"id": 42, "name": "Demo", "classId": 6}})
        httpx_mock.add_response(
            url=f"{CURSEFORGE}/mods/42/files?pageSize=50&gameVersion=26.3&index=0",
            json={"data": files, "pagination": {"totalCount": 2}},
        )
        spec = PluginSpec(
            PluginProviderType.CURSEFORGE, "42", "latest", False, {"platform": "fabric"}, ArtifactKind.MOD
        )

        async with create_http_client(tokens=ApiTokens(curseforge="key")) as client:
            resolved = await CurseForgeProvider().resolve(spec, PlatformType.CUSTOM, "26.3", client)

        assert resolved.version == "fabric"
