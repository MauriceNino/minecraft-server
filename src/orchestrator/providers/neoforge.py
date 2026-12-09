from __future__ import annotations

import asyncio
import re
import shutil
from pathlib import Path
from typing import TYPE_CHECKING, TypedDict, cast

import httpx

from orchestrator.lockfile import file_matches
from orchestrator.logging import console
from orchestrator.providers.base import AbstractPlatformProvider, ResolvedVersion

if TYPE_CHECKING:
    from orchestrator.lockfile import ServerLockfile

MAVEN_BASE = "https://maven.neoforged.net"
VERSIONS_URL = f"{MAVEN_BASE}/api/maven/versions/releases/net/neoforged/neoforge"
RELEASES_URL = f"{MAVEN_BASE}/releases/net/neoforged/neoforge"
# The installed server's libraries, relative to the runtime directory
LIBRARIES_DIR = Path("libraries/net/neoforged/neoforge")
EXTRA_KEY = "neoforge"
INSTALLER_TIMEOUT_SECONDS = 900
INSTALLER_OUTPUT_LINES = 20

# 21.1.77 is Minecraft 1.21.1, 21.0.5-beta 1.21. Since Minecraft 26.1 the Minecraft version comes first:
# 26.1.0.12 is Minecraft 26.1, 26.1.2.3-beta 26.1.2.
_VERSION_RE = re.compile(r"^(\d+)\.(\d+)\.(\d+)(?:\.(\d+))?(?:[-+].*)?$")


def minecraft_version(neoforge_version: str) -> str | None:
    """The Minecraft version a NeoForge version is for, None for versions like April Fools' snapshots."""
    match = _VERSION_RE.match(neoforge_version)
    if not match:
        return None
    first, second, third, fourth = match.groups()
    if fourth is not None:
        return f"{first}.{second}" if third == "0" else f"{first}.{second}.{third}"
    if first == "0":
        return None
    return f"1.{first}" if second == "0" else f"1.{first}.{second}"


def _is_stable(neoforge_version: str) -> bool:
    return "-" not in neoforge_version and "+" not in neoforge_version


def _sort_key(neoforge_version: str) -> tuple[tuple[int, ...], bool]:
    """Orders by the numbers, and a pre-release before the release with the same numbers."""
    numbers = re.match(r"^[\d.]*\d", neoforge_version)
    parts = tuple(int(p) for p in numbers.group(0).split(".")) if numbers else ()
    return parts, _is_stable(neoforge_version)


class NeoForgeProvider(AbstractPlatformProvider):
    """NeoForge's installer, which installs the server into the runtime directory.

    VERSION is the Minecraft version, BUILD the NeoForge version. The installer is kept and tracked as the
    server JAR, the installation in `extras`. The server starts from the argument file the installer writes.
    """

    project = "neoforge"

    async def _versions(self, client: httpx.AsyncClient) -> list[tuple[str, str]]:
        """(NeoForge version, Minecraft version) pairs, oldest first."""
        resp = await client.get(VERSIONS_URL)
        resp.raise_for_status()
        versions = cast(NeoForgeVersions, resp.json())["versions"]
        pairs = [(v, mc) for v in versions if (mc := minecraft_version(v)) is not None]
        return sorted(pairs, key=lambda p: _sort_key(p[0]))

    async def resolve_version(self, version: str, build: str, client: httpx.AsyncClient) -> ResolvedVersion:
        versions = await self._versions(client)

        if build not in ("latest", "experimental"):
            mc_version = next((mc for v, mc in versions if v == build), None)
            if mc_version is None:
                raise RuntimeError(f"NeoForge version {build} not found")
            if version not in ("latest", "experimental", mc_version):
                raise RuntimeError(f"NeoForge {build} is for Minecraft {mc_version}, not {version}")
            version = mc_version
        else:
            if version in ("latest", "experimental"):
                newest = [mc for v, mc in versions if version == "experimental" or _is_stable(v)]
                if not newest:
                    raise RuntimeError("NeoForge has no versions")
                version = newest[-1]
            candidates = [v for v, mc in versions if mc == version]
            if not candidates:
                raise RuntimeError(f"NeoForge does not support Minecraft {version}")
            stable = [v for v in candidates if _is_stable(v)]
            if build == "latest" and not stable:
                raise RuntimeError(
                    f"NeoForge has no stable version for Minecraft {version} yet, try BUILD=experimental"
                )
            build = (stable if build == "latest" else candidates)[-1]

        url = f"{RELEASES_URL}/{build}/neoforge-{build}-installer.jar"
        resp = await client.get(f"{url}.sha256")
        sha256 = resp.text.strip() if resp.is_success else None

        return ResolvedVersion(
            project=self.project,
            version=version,
            build=build,
            download_url=url,
            filename=f"neoforge-{build}-installer.jar",
            sha256=sha256 or None,
        )

    def launch_file(self, runtime_dir: Path, server_file: Path, build: str) -> Path:
        return runtime_dir / LIBRARIES_DIR / build / "unix_args.txt"

    async def install_extras(
        self, resolved: ResolvedVersion, runtime_dir: Path, client: httpx.AsyncClient, lockfile: ServerLockfile
    ) -> None:
        args_file = self.launch_file(runtime_dir, runtime_dir / resolved.filename, resolved.build)
        entry = lockfile.extras.get(EXTRA_KEY)
        if entry is not None and entry.build == resolved.build and file_matches(args_file, entry.sha256):
            console.print(f"  [cached]✓[/cached] [label]NeoForge {resolved.build}[/label]  [dim]no changes[/dim]")
            return

        console.print(f"  [info]🛈[/info] Installing [label]NeoForge {resolved.build}[/label]...")
        installer = runtime_dir / resolved.filename
        process = await asyncio.create_subprocess_exec(
            "java",
            "-jar",
            str(installer),
            "--install-server",
            str(runtime_dir),
            cwd=runtime_dir,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT,
        )
        try:
            output, _ = await asyncio.wait_for(process.communicate(), INSTALLER_TIMEOUT_SECONDS)
        except TimeoutError:
            process.kill()
            raise RuntimeError(f"The NeoForge installer took longer than {INSTALLER_TIMEOUT_SECONDS}s") from None
        finally:
            # The installer writes a log next to itself, its output is shown on errors instead
            installer.with_name(f"{installer.name}.log").unlink(missing_ok=True)

        if process.returncode != 0 or not args_file.is_file():
            tail = "\n".join(output.decode(errors="replace").splitlines()[-INSTALLER_OUTPUT_LINES:])
            raise RuntimeError(f"The NeoForge installer failed (exit code {process.returncode}):\n{tail}")

        # The libraries of the previous version are no longer used
        if entry is not None and entry.build and entry.build != resolved.build:
            shutil.rmtree(runtime_dir / LIBRARIES_DIR / entry.build, ignore_errors=True)

        lockfile.update_extra(EXTRA_KEY, runtime_dir, args_file, resolved.build)
        console.print(f"  [success]✓[/success] Installed [label]NeoForge {resolved.build}[/label]")


class NeoForgeVersions(TypedDict):
    isSnapshot: bool
    versions: list[str]
