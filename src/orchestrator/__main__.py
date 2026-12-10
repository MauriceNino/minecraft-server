from __future__ import annotations

import asyncio
import os
import sys
import tempfile
from collections.abc import Coroutine
from typing import Any

import click

from orchestrator import __version__
from orchestrator.cli import Config, load_config
from orchestrator.constants import (
    MOD_PLATFORMS,
    PUMPKIN_CONFIG_FILENAME,
    SERVER_LOCK_FILENAME,
    SERVER_PLATFORMS,
    ArtifactKind,
    PlatformType,
    PluginUpdateStrategy,
)
from orchestrator.fs_orchestrator import orchestrate_templates
from orchestrator.healthcheck import check_health
from orchestrator.icon import ICON_LOCK_KEY, apply_default_icon, apply_icon
from orchestrator.lockfile import ServerLockfile, make_lock_key
from orchestrator.logging import (
    console,
    log_exception,
    log_header,
    log_phase,
    phase_console,
    setup_logging,
)
from orchestrator.merger import apply_config_overrides
from orchestrator.motd import apply_default_motd
from orchestrator.plugins import download_plugins
from orchestrator.plugins.check import check_plugin_updates
from orchestrator.plugins.pumpkin_market import apply_permission_grants, permission_grants
from orchestrator.providers import prepare_platform, resolve_platform
from orchestrator.remote_access import inject_msmp, inject_rcon
from orchestrator.runner import exec_server
from orchestrator.server_properties import apply_server_properties
from orchestrator.world import import_world


def _accept_eula(config: Config) -> None:
    eula_path = config.runtime_dir / "eula.txt"
    if config.accept_eula:
        eula_path.write_text("# Auto-accepted by MauriceNino/minecraft-server\neula=true\n")
        console.print("  [success]✓[/success] [label]eula.txt[/label]  [dim]accepted[/dim]")
    else:
        console.print()
        console.print("  [error]✗ EULA not accepted![/error]")
        console.print()
        console.print(
            "  Minecraft requires you to accept the EULA before the server can start.\n"
            "  Read the EULA at: [url]https://aka.ms/MinecraftEULA[/url]\n"
            "\n"
            "  To accept, set the environment variable:\n"
            "    [bold]ACCEPT_EULA=true[/bold]"
        )
        console.print()
        sys.exit(1)


def _check_permissions(config: Config) -> None:
    try:
        config.runtime_dir.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=config.runtime_dir, prefix=".perm_test_"):
            pass
    except OSError:
        console.print()
        console.print("  [error]✗ Permission Denied: Runtime Directory[/error]")
        console.print()
        console.print(
            f"  The orchestrator cannot write to the data directory: [path]{config.runtime_dir}[/path]\n"
            "  This usually occurs when Docker bind mounts create directories owned by root.\n"
            "\n"
            "  [bold]To fix this, run the following command on your host:[/bold]\n"
            f"    sudo chown -R {os.getuid()}:{os.getgid()} /path/to/your/data"
        )
        console.print()
        sys.exit(1)


def _run_async(coro: Coroutine[Any, Any, None], error_context: str) -> None:
    try:
        asyncio.run(coro)
    except KeyboardInterrupt:
        console.print("  [error]✗ Interrupted — shutting down[/error]")
        sys.exit(130)
    except SystemExit:
        raise
    except Exception as e:
        log_exception(e, f"Fatal error during {error_context}")
        sys.exit(1)


def _warn_ignored_artifacts(config: Config) -> None:
    """Warn about lists the platform doesn't load, e.g. PLUGINS on a mod loader."""
    hints = {
        ArtifactKind.PLUGIN: "List mods in [info]MODS[/info] instead."
        if config.platform in MOD_PLATFORMS
        else "Plugins need a plugin platform like [info]TYPE=PAPER[/info].",
        ArtifactKind.MOD: "Mods need a mod loader like [info]TYPE=FABRIC[/info] or [info]TYPE=NEOFORGE[/info].",
        ArtifactKind.DATAPACK: "Datapacks need a server with a world.",
    }
    for kind in ArtifactKind:
        if config.specs(kind) and kind not in config.artifact_kinds:
            console.print(
                f"  [warning]⚠[/warning] {config.platform.value} does not load {kind.plural}, "
                f"so {kind.variable} is ignored. {hints[kind]}"
            )


async def _install_artifacts(
    config: Config, lockfile: ServerLockfile, kind: ArtifactKind, mc_version: str, offline: bool
) -> None:
    """Install the plugins, mods or datapacks, and remove those no longer listed."""
    specs = config.specs(kind)
    if not specs and not lockfile.entries(kind):
        return
    log_phase(kind.plural.capitalize())
    await download_plugins(
        plugin_specs=specs,
        platform_type=config.platform,
        mc_version=mc_version,
        plugins_dir=config.artifact_dir(kind),
        lockfile=lockfile,
        strategy=config.downloads_update_strategy,
        check_cache_seconds=config.downloads_check_cache_seconds,
        offline=offline,
        tokens=config.api_tokens,
        wasm_plugins_dir=config.wasm_plugins_dir if kind == ArtifactKind.PLUGIN else None,
        kind=kind,
    )


def _has_config_changes(config: Config) -> bool:
    return bool(config.applied_templates or config.server_properties or config.config_overrides)


def _apply_templates_and_overrides(config: Config) -> None:
    """Templates first, then the server.properties shortcuts, then CONFIG_PATHS: the more specific setting wins."""
    if config.applied_templates:
        orchestrate_templates(
            templates_dir=config.templates_dir,
            runtime_dir=config.runtime_dir,
            applied_templates=config.applied_templates,
        )
    if config.server_properties:
        apply_server_properties(config.server_properties, config.runtime_dir)
    if config.config_overrides:
        apply_config_overrides(config.config_overrides, config.runtime_dir)


async def _async_main() -> None:
    config = load_config()
    setup_logging(verbose=config.verbose)

    console.print()
    log_header("⚡ Orchestrating")
    console.print()
    phase_console.print(
        f"[dim]Platform:[/dim] [platform]{config.platform.value}[/platform]  "
        f"[dim]|[/dim]  [dim]Version:[/dim] {config.version}  "
        f"[dim]|[/dim]  [dim]Build:[/dim] {config.build}",
        justify="center",
    )
    console.print()
    _check_permissions(config)
    _warn_ignored_artifacts(config)
    lockfile = ServerLockfile.load(config.runtime_dir / SERVER_LOCK_FILENAME)

    log_phase("Platform JAR")
    server_executable, mc_version, offline = await prepare_platform(
        runtime_dir=config.runtime_dir,
        platform_type=config.platform,
        version=config.version,
        build=config.build,
        lockfile=lockfile,
        tokens=config.api_tokens,
    )

    if _has_config_changes(config):
        log_phase("Templates & Configs")
        _apply_templates_and_overrides(config)
    apply_default_motd(config.runtime_dir, config.platform)

    # Datapacks go into the world, so they follow its import
    for kind in (ArtifactKind.PLUGIN, ArtifactKind.MOD):
        if kind in config.artifact_kinds:
            await _install_artifacts(config, lockfile, kind, mc_version, offline)
    if config.platform == PlatformType.PUMPKIN and (config.plugin_specs or lockfile.plugins):
        apply_permission_grants(
            permission_grants(config.plugin_specs, lockfile), config.runtime_dir / PUMPKIN_CONFIG_FILENAME
        )

    if config.world is not None:
        log_phase("World")
        await import_world(config.world, config.runtime_dir, config.api_tokens)

    if ArtifactKind.DATAPACK in config.artifact_kinds:
        await _install_artifacts(config, lockfile, ArtifactKind.DATAPACK, mc_version, offline)

    if config.icon is not None or ICON_LOCK_KEY in lockfile.extras:
        log_phase("Server Icon")
        await apply_icon(config.icon, config.runtime_dir, lockfile, config.api_tokens, config.platform)
    apply_default_icon(config.runtime_dir, config.platform)

    # Pumpkin has no RCON
    if config.platform != PlatformType.PUMPKIN:
        log_phase("RCON")
        inject_rcon(
            platform=config.platform,
            runtime_dir=config.runtime_dir,
            plugins_dir=config.plugins_dir,
            rcon_port=config.rcon_port,
            rcon_password=config.rcon_password,
            enabled=config.rcon_enabled,
        )

    if config.platform in SERVER_PLATFORMS:
        log_phase("Management Protocol")
        inject_msmp(
            config.platform,
            config.runtime_dir,
            config.msmp_port,
            config.msmp_secret,
            enabled=config.msmp_enabled,
        )

    if config.platform in SERVER_PLATFORMS and config.platform != PlatformType.PUMPKIN:
        log_phase("Eula")
        _accept_eula(config)

    log_phase("Launching Server")
    exec_server(
        server_executable=server_executable,
        runtime_dir=config.runtime_dir,
        memory=config.memory,
        jvm_flags=config.jvm_flags,
        platform=config.platform,
        mc_version=mc_version,
    )


async def _async_reapply() -> None:
    config = load_config()
    setup_logging(verbose=config.verbose)
    _check_permissions(config)

    if not _has_config_changes(config):
        console.print("[yellow]No templates, server properties or config overrides configured.[/yellow]")
        return

    log_phase("Reapplying Templates & Configs")
    _apply_templates_and_overrides(config)

    console.print()
    console.print("  [success]✓[/success] Successfully reapplied templates and configs!")


async def _async_check_updates() -> None:
    config = load_config()
    setup_logging(verbose=config.verbose)
    await check_plugin_updates(config)


async def _async_update(target_plugin: str | None = None) -> None:
    config = load_config()
    setup_logging(verbose=config.verbose)

    kinds = [
        kind
        for kind in config.artifact_kinds
        if target_plugin is None
        or any(make_lock_key(s.provider, s.identifier) == target_plugin for s in config.specs(kind))
    ]
    if target_plugin and not kinds:
        variables = " or ".join(kind.variable for kind in config.artifact_kinds)
        console.print(
            f"  [error]✗ '{target_plugin}' not found in {variables}."
            " Use a valid lock-key (e.g. [info]modrinth:luckperms[/info])[/error]"
        )
        sys.exit(1)

    _check_permissions(config)
    lockfile = ServerLockfile.load(config.runtime_dir / SERVER_LOCK_FILENAME)
    if not target_plugin:
        kinds = [kind for kind in kinds if config.specs(kind) or lockfile.entries(kind)]
        if not kinds:
            plurals = " or ".join(kind.plural for kind in config.artifact_kinds)
            console.print(f"[yellow]No {plurals} configured.[/yellow]")
            return

    log_header(f"⚡ Updating {' & '.join(kind.plural.capitalize() for kind in kinds)}")
    console.print()

    # The Minecraft version is needed for compatibility checks
    log_phase("Platform JAR")
    resolved_version = await resolve_platform(
        platform_type=config.platform,
        version=config.version,
        build=config.build,
        tokens=config.api_tokens,
    )

    failures: dict[ArtifactKind, list[str]] = {}
    for kind in kinds:
        log_phase(kind.plural.capitalize())
        failures[kind] = await download_plugins(
            plugin_specs=config.specs(kind),
            platform_type=config.platform,
            mc_version=resolved_version.version,
            plugins_dir=config.artifact_dir(kind),
            lockfile=lockfile,
            # Update everything that can be updated, even if others fail
            strategy=PluginUpdateStrategy.AUTO,
            check_cache_seconds=0,
            target_plugin=target_plugin,
            tokens=config.api_tokens,
            wasm_plugins_dir=config.wasm_plugins_dir if kind == ArtifactKind.PLUGIN else None,
            kind=kind,
        )

    console.print()
    failed = {kind: len(f) for kind, f in failures.items() if f}
    for kind, count in failed.items():
        console.print(f"  [error]✗ {count} {kind}(s) could not be updated[/error]")
    if failed:
        sys.exit(1)
    console.print(f"  [success]✓[/success] Successfully updated {' and '.join(kind.plural for kind in kinds)}!")


@click.group(invoke_without_command=True)
@click.version_option(__version__, prog_name="mc-orchestrator")
@click.pass_context
def cli(ctx: click.Context) -> None:
    """Prepare the server and start it. Subcommands are meant to be run inside a running container."""
    if ctx.invoked_subcommand is None:
        _run_async(_async_main(), "orchestration")


@cli.command("reapply")
def reapply_cmd() -> None:
    """Re-apply templates and CONFIG_* overrides to the runtime directory."""
    _run_async(_async_reapply(), "reapply")


@cli.command("check-updates")
def check_updates_cmd() -> None:
    """Show which plugins, mods and datapacks have updates available."""
    _run_async(_async_check_updates(), "check-updates")


@cli.command("healthcheck")
def healthcheck_cmd() -> None:
    """Exit 0 if the server answers a status ping, used as the Docker HEALTHCHECK."""
    healthy, message = check_health(load_config())
    click.echo(message)
    sys.exit(0 if healthy else 1)


@cli.command("update")
@click.option("--only", help="Update a single plugin, mod or datapack by its lock key (e.g. modrinth:luckperms)")
# The name before mods and datapacks existed, still accepted
@click.option("--plugin", "-p", "plugin", hidden=True)
def update_cmd(only: str | None, plugin: str | None) -> None:
    """Download plugin, mod and datapack updates. Restart the server afterwards to load them."""
    _run_async(_async_update(only or plugin), "update")


def main() -> None:
    cli()


if __name__ == "__main__":
    main()
