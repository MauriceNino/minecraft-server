"""Brand the MOTD of a new server. Only written when the config file doesn't exist yet, never changed afterwards."""

from __future__ import annotations

from pathlib import Path

from orchestrator.constants import PUMPKIN_CONFIG_FILENAME, PlatformType
from orchestrator.logging import log_change
from orchestrator.merger import merge_file_content
from orchestrator.server_properties import (
    SERVER_PROPERTIES_FILENAME,
    apply_server_properties,
    supports_server_properties,
)

BRAND = "MauriceNino/minecraft-server"
DEFAULT_MOTD = f"§7powered by §f{BRAND}"
# Pumpkin sends the text as is, the client renders the § codes
PUMPKIN_MOTD = DEFAULT_MOTD


def apply_default_motd(runtime_dir: Path, platform: PlatformType) -> None:
    """Set the branded MOTD on the first start of a server. An existing config file is never touched.

    The server adds its other settings around it. Proxies create their config on the first start in a format
    that can't be pre-filled, so they keep their own MOTD.
    """
    if supports_server_properties(platform):
        if not (runtime_dir / SERVER_PROPERTIES_FILENAME).exists():
            apply_server_properties({"motd": DEFAULT_MOTD}, runtime_dir)
    elif platform == PlatformType.PUMPKIN:
        path = runtime_dir / PUMPKIN_CONFIG_FILENAME
        if not path.exists():
            overlay = "".join(f'[networking.{edition}]\nmotd = "{PUMPKIN_MOTD}"\n' for edition in ("java", "bedrock"))
            merge_file_content(path, overlay)
            log_change("merged", path.name, reason="default motd")
