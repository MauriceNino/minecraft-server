from __future__ import annotations

from pathlib import Path

import pytest
from pytest_httpx import HTTPXMock

from orchestrator.constants import PlatformType
from orchestrator.http import create_http_client
from orchestrator.lockfile import ServerLockfile
from orchestrator.providers import _installed_server
from orchestrator.providers.fabric import API_BASE as FABRIC
from orchestrator.providers.fabric import FabricProvider
from orchestrator.providers.neoforge import RELEASES_URL, VERSIONS_URL, NeoForgeProvider, minecraft_version


def _loader(version: str, stable: bool = True) -> dict:
    return {"loader": {"separator": ".", "build": 1, "maven": "", "version": version, "stable": stable}}


def _mock_fabric(httpx_mock: HTTPXMock, game: str, loaders: list[dict]) -> None:
    httpx_mock.add_response(
        url=f"{FABRIC}/game",
        json=[{"version": "26.4-rc-2", "stable": False}, {"version": "26.3", "stable": True}],
        is_optional=True,
    )
    httpx_mock.add_response(url=f"{FABRIC}/loader/{game}", json=loaders)
    httpx_mock.add_response(
        url=f"{FABRIC}/installer",
        json=[{"url": "", "maven": "", "version": "1.2.0", "stable": False}, {"version": "1.1.2", "stable": True}],
        is_optional=True,
    )


class TestFabric:
    async def test_latest(self, httpx_mock: HTTPXMock) -> None:
        _mock_fabric(httpx_mock, "26.3", [_loader("0.21.0", stable=False), _loader("0.20.1")])

        async with create_http_client() as client:
            resolved = await FabricProvider().resolve_version("latest", "latest", client)

        assert (resolved.version, resolved.build) == ("26.3", "0.20.1")
        assert resolved.filename == "fabric-server-26.3-0.20.1-1.1.2.jar"
        assert resolved.download_url == f"{FABRIC}/loader/26.3/0.20.1/1.1.2/server/jar"

    async def test_experimental(self, httpx_mock: HTTPXMock) -> None:
        _mock_fabric(httpx_mock, "26.4-rc-2", [_loader("0.21.0", stable=False), _loader("0.20.1")])

        async with create_http_client() as client:
            resolved = await FabricProvider().resolve_version("experimental", "experimental", client)

        assert (resolved.version, resolved.build) == ("26.4-rc-2", "0.21.0")

    async def test_unsupported_minecraft_version(self, httpx_mock: HTTPXMock) -> None:
        _mock_fabric(httpx_mock, "1.8.8", [])

        async with create_http_client() as client:
            with pytest.raises(RuntimeError, match=r"does not support Minecraft 1\.8\.8"):
                await FabricProvider().resolve_version("1.8.8", "latest", client)

    async def test_unknown_loader(self, httpx_mock: HTTPXMock) -> None:
        _mock_fabric(httpx_mock, "26.3", [_loader("0.20.1")])

        async with create_http_client() as client:
            with pytest.raises(RuntimeError, match=r"Loader 0\.1\.0 not found"):
                await FabricProvider().resolve_version("26.3", "0.1.0", client)


@pytest.mark.parametrize(
    ("neoforge", "minecraft"),
    [
        ("20.2.86", "1.20.2"),
        ("21.0.5-beta", "1.21"),
        ("21.1.77", "1.21.1"),
        ("26.1.0.12", "26.1"),
        ("26.1.2.3-beta", "26.1.2"),
        ("26.1.0.0-alpha.1+snapshot-1", "26.1"),
        ("0.25w14craftmine.3-beta", None),
    ],
)
def test_neoforge_minecraft_version(neoforge: str, minecraft: str | None) -> None:
    assert minecraft_version(neoforge) == minecraft


NEOFORGE_VERSIONS = ["21.1.76", "21.1.77", "26.1.0.5-beta", "26.1.0.12", "26.3.0.1-beta"]


def _mock_neoforge(httpx_mock: HTTPXMock, build: str) -> None:
    httpx_mock.add_response(url=VERSIONS_URL, json={"isSnapshot": False, "versions": NEOFORGE_VERSIONS})
    httpx_mock.add_response(url=f"{RELEASES_URL}/{build}/neoforge-{build}-installer.jar.sha256", text="abc\n")


class TestNeoForge:
    async def test_latest(self, httpx_mock: HTTPXMock) -> None:
        _mock_neoforge(httpx_mock, "26.1.0.12")

        async with create_http_client() as client:
            resolved = await NeoForgeProvider().resolve_version("latest", "latest", client)

        assert (resolved.version, resolved.build, resolved.sha256) == ("26.1", "26.1.0.12", "abc")
        assert resolved.filename == "neoforge-26.1.0.12-installer.jar"

    async def test_experimental(self, httpx_mock: HTTPXMock) -> None:
        _mock_neoforge(httpx_mock, "26.3.0.1-beta")

        async with create_http_client() as client:
            resolved = await NeoForgeProvider().resolve_version("experimental", "experimental", client)

        assert (resolved.version, resolved.build) == ("26.3", "26.3.0.1-beta")

    async def test_minecraft_version(self, httpx_mock: HTTPXMock) -> None:
        _mock_neoforge(httpx_mock, "21.1.77")

        async with create_http_client() as client:
            resolved = await NeoForgeProvider().resolve_version("1.21.1", "latest", client)

        assert resolved.build == "21.1.77"

    async def test_specific_build_sets_minecraft_version(self, httpx_mock: HTTPXMock) -> None:
        _mock_neoforge(httpx_mock, "21.1.76")

        async with create_http_client() as client:
            resolved = await NeoForgeProvider().resolve_version("latest", "21.1.76", client)

        assert (resolved.version, resolved.build) == ("1.21.1", "21.1.76")

    async def test_build_for_another_minecraft_version(self, httpx_mock: HTTPXMock) -> None:
        httpx_mock.add_response(url=VERSIONS_URL, json={"versions": NEOFORGE_VERSIONS})

        async with create_http_client() as client:
            with pytest.raises(RuntimeError, match=r"is for Minecraft 1\.21\.1, not 26\.1"):
                await NeoForgeProvider().resolve_version("26.1", "21.1.76", client)

    async def test_only_betas(self, httpx_mock: HTTPXMock) -> None:
        httpx_mock.add_response(url=VERSIONS_URL, json={"versions": NEOFORGE_VERSIONS})

        async with create_http_client() as client:
            with pytest.raises(RuntimeError, match="BUILD=experimental"):
                await NeoForgeProvider().resolve_version("26.3", "latest", client)

    async def test_unsupported_minecraft_version(self, httpx_mock: HTTPXMock) -> None:
        httpx_mock.add_response(url=VERSIONS_URL, json={"versions": NEOFORGE_VERSIONS})

        async with create_http_client() as client:
            with pytest.raises(RuntimeError, match=r"does not support Minecraft 1\.20\.1"):
                await NeoForgeProvider().resolve_version("1.20.1", "latest", client)

    def test_installed_server_starts_from_args_file(self, tmp_path: Path) -> None:
        installer = tmp_path / "neoforge-21.1.77-installer.jar"
        installer.write_bytes(b"installer")
        lockfile = ServerLockfile(path=tmp_path / "server-lock.json", plugins={})
        lockfile.update_server("neoforge", "1.21.1", "21.1.77", installer)

        assert _installed_server(tmp_path, PlatformType.NEOFORGE, "latest", "latest", lockfile) is None

        args_file = tmp_path / "libraries/net/neoforged/neoforge/21.1.77/unix_args.txt"
        args_file.parent.mkdir(parents=True)
        args_file.write_text("-p libraries")
        assert _installed_server(tmp_path, PlatformType.NEOFORGE, "latest", "latest", lockfile) == (
            args_file,
            "1.21.1",
        )
