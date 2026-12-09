from __future__ import annotations

import re
from typing import TypedDict, cast

import httpx

from orchestrator.constants import MODRINTH_PLATFORM_TAGS, ArtifactKind, PlatformType
from orchestrator.plugins.base import AbstractPluginProvider, PluginSpec, ResolvedPlugin

API_BASE = "https://api.github.com"


def raise_for_github_status(resp: httpx.Response) -> None:
    """Like `raise_for_status`, with a helpful message when the API rate limit is exhausted."""
    if resp.status_code in (403, 429) and resp.headers.get("x-ratelimit-remaining") == "0":
        hint = "" if "Authorization" in resp.request.headers else " Set GITHUB_TOKEN to raise the limit."
        raise RuntimeError(f"GitHub API rate limit exceeded.{hint}")
    resp.raise_for_status()


class GithubProvider(AbstractPluginProvider):
    @staticmethod
    def _headers() -> dict[str, str]:
        # The client adds GITHUB_TOKEN, see orchestrator.http.ApiTokenAuth
        return {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"}

    async def _get_release(self, spec: PluginSpec, client: httpx.AsyncClient) -> GitHubRelease:
        if spec.version == "experimental":
            resp = await client.get(
                f"{API_BASE}/repos/{spec.identifier}/releases", params={"per_page": 100}, headers=self._headers()
            )
            raise_for_github_status(resp)
            releases = [r for r in cast(list[GitHubRelease], resp.json()) if not r["draft"]]
            if not releases:
                raise RuntimeError(f"No releases found for {spec.identifier}")
            # Newest pre-release, or the newest release if the repo never publishes pre-releases
            return next((r for r in releases if r["prerelease"]), releases[0])

        if spec.version == "latest":
            url = f"{API_BASE}/repos/{spec.identifier}/releases/latest"
        else:
            url = f"{API_BASE}/repos/{spec.identifier}/releases/tags/{spec.version}"

        resp = await client.get(url, headers=self._headers())
        if resp.status_code == 404:
            raise self._version_could_not_be_found(spec)
        raise_for_github_status(resp)
        return cast(GitHubRelease, resp.json())

    def _select_asset(self, assets: list[GitHubAsset], spec: PluginSpec, platform_type: PlatformType) -> GitHubAsset:
        if regex := spec.param("regex"):
            pattern = re.compile(regex)
            matches = [a for a in assets if pattern.search(a["name"])]
            if len(matches) == 1:
                return matches[0]
            if not matches:
                names = ", ".join(f"'{a['name']}'" for a in assets)
                raise RuntimeError(f"No assets match regex {regex!r} for {spec.identifier}. Available: {names}")
            raise RuntimeError(
                f"Multiple assets match regex {regex!r} for {spec.identifier}: {', '.join(a['name'] for a in matches)}"
            )

        # Plugins and mods are JARs, datapacks zip files
        extension, label = (".zip", "zip") if spec.kind == ArtifactKind.DATAPACK else (".jar", "JAR")
        files = [a for a in assets if a["name"].lower().endswith(extension)]
        if not files:
            raise RuntimeError(f"No {label} assets found for {spec.identifier}")
        if len(files) == 1:
            return files[0]

        # Several files: try to pick the one named after the platform (e.g. "-paper", "-velocity")
        loaders = ["datapack"] if spec.kind == ArtifactKind.DATAPACK else MODRINTH_PLATFORM_TAGS.get(platform_type, [])
        matches = [file for file in files if any(loader in file["name"].lower() for loader in loaders)]
        if len(matches) == 1:
            return matches[0]

        file_list = "\n".join(f"- {f['name']}" for f in files)
        raise RuntimeError(
            f"Ambiguous {label} selection for {spec.identifier} (found {len(files)} {label}s). "
            f"Use \\[regex=...] to pick one. The regex needs to match exactly one of:\n{file_list}"
        )

    async def resolve(
        self, spec: PluginSpec, platform_type: PlatformType, mc_version: str, client: httpx.AsyncClient
    ) -> ResolvedPlugin:
        if spec.identifier.count("/") != 1:
            raise ValueError(f"Invalid GitHub identifier {spec.identifier!r}. Expected owner/repo")

        release = await self._get_release(spec, client)
        asset = self._select_asset(release["assets"], spec, platform_type)

        digest = asset.get("digest") or ""
        return ResolvedPlugin(
            display_name=spec.identifier,
            version=release["tag_name"],
            download_url=asset["browser_download_url"],
            filename=asset["name"],
            sha256=digest.removeprefix("sha256:") if digest.startswith("sha256:") else None,
        )


class GitHubUser(TypedDict):
    login: str
    id: int
    node_id: str
    avatar_url: str
    gravatar_id: str
    url: str
    html_url: str
    followers_url: str
    following_url: str
    gists_url: str
    starred_url: str
    subscriptions_url: str
    organizations_url: str
    repos_url: str
    events_url: str
    received_events_url: str
    type: str
    user_view_type: str
    site_admin: bool


class GitHubAsset(TypedDict):
    url: str
    id: int
    node_id: str
    name: str
    label: str | None
    uploader: GitHubUser
    content_type: str
    state: str
    size: int
    digest: str | None
    download_count: int
    created_at: str
    updated_at: str
    browser_download_url: str


class GitHubRelease(TypedDict):
    url: str
    assets_url: str
    upload_url: str
    html_url: str
    id: int
    author: GitHubUser
    node_id: str
    tag_name: str
    target_commitish: str
    name: str
    draft: bool
    immutable: bool
    prerelease: bool
    created_at: str
    updated_at: str
    published_at: str
    assets: list[GitHubAsset]
    tarball_url: str
    zipball_url: str
    body: str
