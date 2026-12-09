from __future__ import annotations

from typing import TypedDict, cast

import httpx

from orchestrator.providers.base import AbstractPlatformProvider, ResolvedVersion

API_BASE = "https://meta.fabricmc.net/v2/versions"


class FabricProvider(AbstractPlatformProvider):
    """Fabric's server launcher, which downloads the vanilla server and the libraries on its first start.

    VERSION is the Minecraft version, BUILD the Fabric Loader version.
    """

    project = "fabric"

    async def _get(self, client: httpx.AsyncClient, path: str) -> object:
        resp = await client.get(f"{API_BASE}{path}")
        resp.raise_for_status()
        return resp.json()

    async def resolve_version(self, version: str, build: str, client: httpx.AsyncClient) -> ResolvedVersion:
        if version in ("latest", "experimental"):
            games = cast(list[FabricGameVersion], await self._get(client, "/game"))
            game = next((g for g in games if version == "experimental" or g["stable"]), None)
            if game is None:
                raise RuntimeError("Fabric has no Minecraft versions")
            version = game["version"]

        # Also tells whether Fabric supports the Minecraft version: the list is empty if not
        loaders = [e["loader"] for e in cast(list[FabricLoaderEntry], await self._get(client, f"/loader/{version}"))]
        if not loaders:
            raise RuntimeError(f"Fabric does not support Minecraft {version}")

        if build in ("latest", "experimental"):
            loader = next((v for v in loaders if build == "experimental" or v["stable"]), None)
            if loader is None:
                raise RuntimeError(f"Fabric has no stable loader for Minecraft {version}, try BUILD=experimental")
            build = loader["version"]
        elif not any(v["version"] == build for v in loaders):
            raise RuntimeError(f"Fabric Loader {build} not found for Minecraft {version}")

        installers = cast(list[FabricInstallerVersion], await self._get(client, "/installer"))
        installer = next((i for i in installers if i["stable"]), None)
        if installer is None:
            raise RuntimeError("Fabric has no stable installer")

        return ResolvedVersion(
            project=self.project,
            version=version,
            build=build,
            download_url=f"{API_BASE}/loader/{version}/{build}/{installer['version']}/server/jar",
            # A new installer changes the name, so the launcher is downloaded again
            filename=f"fabric-server-{version}-{build}-{installer['version']}.jar",
        )


class FabricGameVersion(TypedDict):
    version: str
    stable: bool


class FabricLoaderVersion(TypedDict):
    separator: str
    build: int
    maven: str
    version: str
    stable: bool


class FabricLoaderEntry(TypedDict):
    loader: FabricLoaderVersion


class FabricInstallerVersion(TypedDict):
    url: str
    maven: str
    version: str
    stable: bool
