from __future__ import annotations

from typing import Any, TypedDict, cast

import httpx

from orchestrator.constants import (
    BUKKIT_BASED_PLATFORMS,
    CURSEFORGE_LOADER_NAMES,
    DATAPACK_PLATFORMS,
    MOD_PLATFORMS,
    ArtifactKind,
    PlatformType,
)
from orchestrator.plugins.base import AbstractPluginProvider, PluginSpec, ResolvedPlugin

API_BASE = "https://api.curseforge.com/v1"
MINECRAFT_GAME_ID = 432
# The class of the projects each list takes
CLASS_IDS: dict[ArtifactKind, int] = {
    ArtifactKind.PLUGIN: 5,  # Bukkit Plugins
    ArtifactKind.MOD: 6,  # Mods
    ArtifactKind.DATAPACK: 6945,  # Data Packs
}
RELEASE_TYPE_RELEASE = 1  # 2 = beta, 3 = alpha
HASH_ALGO_SHA1 = 1
PAGE_SIZE = 50  # maximum allowed by the API
MAX_PAGES = 20


class CurseForgeProvider(AbstractPluginProvider):
    async def _get_json(self, client: httpx.AsyncClient, path: str, **params: str | int) -> dict:
        # The client adds CURSEFORGE_API_KEY, see orchestrator.http.ApiTokenAuth
        resp = await client.get(f"{API_BASE}{path}", params=params)
        if resp.status_code in (401, 403) and "x-api-key" not in resp.request.headers:
            raise RuntimeError(
                "CurseForge API key is missing. Plugins and mods from CurseForge require a valid API key. "
                "Please set the [info]CURSEFORGE_API_KEY[/info] environment variable. "
                "You can obtain one at [url]https://console.curseforge.com/[/url]"
            )
        resp.raise_for_status()
        return resp.json()

    async def _get(self, client: httpx.AsyncClient, path: str, **params: str | int) -> object:
        return (await self._get_json(client, path, **params))["data"]

    async def _get_files(self, client: httpx.AsyncClient, mod_id: int, mc_version: str | None) -> list[CurseForgeFile]:
        """All files of a mod, optionally only those for *mc_version*."""
        params: dict[str, str | int] = {"pageSize": PAGE_SIZE}
        if mc_version:
            params["gameVersion"] = mc_version

        files: list[CurseForgeFile] = []
        for page in range(MAX_PAGES):
            body = await self._get_json(client, f"/mods/{mod_id}/files", index=page * PAGE_SIZE, **params)
            files.extend(body["data"])
            if len(files) >= body["pagination"]["totalCount"] or not body["data"]:
                break
        return files

    async def _get_mod(self, spec: PluginSpec, client: httpx.AsyncClient) -> CurseForgeMod:
        if spec.identifier.isdigit():
            return cast(CurseForgeMod, await self._get(client, f"/mods/{spec.identifier}"))

        # Slugs are only unique within a class, e.g. WorldEdit has a plugin and a mod called `worldedit`.
        # Searching all classes finds the project in the class of the list, and otherwise the one that tells
        # a mod in PLUGINS (or a plugin in MODS, ...) apart from a typo.
        results = cast(
            list[CurseForgeMod],
            await self._get(client, "/mods/search", gameId=MINECRAFT_GAME_ID, slug=spec.identifier),
        )
        if not results:
            raise RuntimeError(f"CurseForge project not found for slug: {spec.identifier}")
        return next((r for r in results if r.get("classId") == CLASS_IDS[spec.kind]), results[0])

    async def resolve(
        self,
        spec: PluginSpec,
        platform_type: PlatformType,
        mc_version: str,
        client: httpx.AsyncClient,
    ) -> ResolvedPlugin:
        is_datapack = spec.kind == ArtifactKind.DATAPACK
        supported = DATAPACK_PLATFORMS if is_datapack else BUKKIT_BASED_PLATFORMS | MOD_PLATFORMS
        if not spec.force and platform_type not in supported:
            raise self._platform_not_supported(spec, [platform_type])
        # Mods list their loaders among the game versions, files of other loaders don't run.
        # [platform=...] sets the loader, e.g. for mods on a custom JAR.
        custom_platform = spec.param("platform")
        if spec.kind == ArtifactKind.MOD and not custom_platform and platform_type not in MOD_PLATFORMS:
            raise self._mod_loader_required(spec, platform_type)
        if custom_platform:
            loader: str | None = custom_platform
        else:
            loader = None if spec.force or is_datapack else CURSEFORGE_LOADER_NAMES.get(platform_type)

        is_alias = spec.version in ("latest", "experimental")
        if not is_alias and not spec.version.isdigit():
            raise ValueError(
                f"Invalid CurseForge version '{spec.version}'. "
                "Specific versions must be numeric File IDs. "
                "Example: curseforge:chunky-pregenerator@408295"
            )

        mod = await self._get_mod(spec, client)
        actual = next((kind for kind, class_id in CLASS_IDS.items() if class_id == mod.get("classId")), None)
        if not spec.force and actual is not None and actual != spec.kind:
            raise self._wrong_kind(spec, [actual])

        check_mc_version = self._checks_mc_version(spec, mc_version)
        if is_alias:
            files = await self._get_files(client, mod["id"], mc_version if check_mc_version else None)
            candidates = [
                f
                for f in files
                if (not check_mc_version or mc_version in f["gameVersions"])
                and (loader is None or _supports_loader(f, loader))
                and (spec.version == "experimental" or f["releaseType"] == RELEASE_TYPE_RELEASE)
            ]
            # The API doesn't guarantee an order, ISO-8601 dates sort chronologically
            target_file = max(candidates, key=lambda f: f["fileDate"], default=None)
            if target_file is None:
                raise RuntimeError(
                    f"No compatible CurseForge version found for {spec.identifier} "
                    f"(version: {spec.version}, mc_version: {mc_version}" + (f", loader: {loader})" if loader else ")")
                )
        else:
            target_file = cast(CurseForgeFile, await self._get(client, f"/mods/{mod['id']}/files/{spec.version}"))
            if loader is not None and not _supports_loader(target_file, loader):
                raise self._platform_not_supported(spec, [loader])
            if check_mc_version and mc_version not in target_file["gameVersions"]:
                raise self._version_not_supported(spec, mc_version)

        if not target_file["downloadUrl"]:
            raise RuntimeError(
                f"The author of {mod['name']} has disabled third-party downloads on CurseForge. "
                "Download the file manually or use a different provider."
            )

        return ResolvedPlugin(
            display_name=mod["name"],
            version=target_file["displayName"],
            download_url=target_file["downloadUrl"],
            filename=target_file["fileName"],
            sha1=next((h["value"] for h in target_file["hashes"] if h["algo"] == HASH_ALGO_SHA1), None),
        )


def _supports_loader(file: CurseForgeFile, loader: str) -> bool:
    return any(v.lower() == loader.lower() for v in file["gameVersions"])


class CurseForgeLinks(TypedDict):
    websiteUrl: str
    wikiUrl: str
    issuesUrl: str
    sourceUrl: str


class CurseForgeCategory(TypedDict):
    id: int
    gameId: int
    name: str
    slug: str
    url: str
    iconUrl: str
    dateModified: str
    isClass: bool
    classId: int
    parentCategoryId: int


class CurseForgeAuthor(TypedDict):
    id: int
    name: str
    url: str
    avatarUrl: str


class CurseForgeLogo(TypedDict):
    id: int
    modId: int
    title: str
    description: str
    thumbnailUrl: str
    url: str


class CurseForgeFileHash(TypedDict):
    value: str
    algo: int


class CurseForgeSortableGameVersion(TypedDict):
    gameVersionName: str
    gameVersionPadded: str
    gameVersion: str
    gameVersionReleaseDate: str
    gameVersionTypeId: int


class CurseForgeFileModule(TypedDict):
    name: str
    fingerprint: int


class CurseForgeFile(TypedDict):
    id: int
    gameId: int
    modId: int
    isAvailable: bool
    displayName: str
    fileName: str
    releaseType: int
    fileStatus: int
    hashes: list[CurseForgeFileHash]
    fileDate: str
    fileLength: int
    downloadCount: int
    fileSizeOnDisk: int
    downloadUrl: str | None
    gameVersions: list[str]
    sortableGameVersions: list[CurseForgeSortableGameVersion]
    dependencies: list[Any]
    alternateFileId: int
    isServerPack: bool
    fileFingerprint: int
    modules: list[CurseForgeFileModule]


class CurseForgeFileIndex(TypedDict):
    gameVersion: str
    fileId: int
    filename: str
    releaseType: int
    gameVersionTypeId: int


class CurseForgeMod(TypedDict):
    id: int
    gameId: int
    name: str
    slug: str
    links: CurseForgeLinks
    summary: str
    status: int
    downloadCount: int
    isFeatured: bool
    primaryCategoryId: int
    categories: list[CurseForgeCategory]
    classId: int
