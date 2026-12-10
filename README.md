<div align="center">
  <h1>
    <img src="docs/public/banner.png" alt="MauriceNino/minecraft-server" width="100%" style="border-radius: 25px;">
  </h1>
  
  <p><b>Docker image that sets up and runs Minecraft servers and proxies from environment variables: server JAR, plugins, mods, datapacks, config templates and RCON.</b></p>

  [![License](https://img.shields.io/badge/license-GPLv3-blue.svg)](LICENSE)
  [![Python](https://img.shields.io/badge/python-3.12%2B-blue.svg)](https://www.python.org/downloads/)
  [![Discord](https://img.shields.io/badge/discord-join-5865F2.svg?logo=discord&logoColor=white)](https://discord.gg/3teHFBNQ9W)
</div>

---

## Overview

On every start, the container downloads the server JAR, installs and updates your plugins, mods and datapacks, applies your config templates and then launches the server. Everything is declared in environment variables, so the whole server lives in your `docker-compose.yml`.

📖 **[Documentation](https://mauricenino.github.io/minecraft-server/)** · 💬 **[Discord](https://discord.gg/3teHFBNQ9W)**

## Features

- **Platforms**: Paper, Purpur, Folia, Spigot, Bukkit, Vanilla, Fabric, NeoForge, Pumpkin (experimental), Velocity, Waterfall and BungeeCord, or any server JAR with `TYPE=CUSTOM`.
- **Plugins**: from Modrinth, Hangar, Spiget, CurseForge, GitHub releases or direct URLs, with compatibility checks against your server version and a lockfile to track what's installed.
- **Datapacks**: installed into the world on every server, from Modrinth, CurseForge, GitHub releases or direct URLs.
- **Mods**: for Fabric and NeoForge, from Modrinth, CurseForge, GitHub releases or direct URLs, with the same checks and lockfile, and client-only mods left out.
- **Config merging**: deep-merge `YAML`, `JSON`, `TOML`, `HOCON` and `.properties` files from templates or environment variables, controlled with `!replace:`, `!force:` and `!delete:` sigils.
- **RCON**: enabled automatically, use `docker exec -it <container> mc-rcon` to get a console.
- **Management protocol**: the Minecraft Server Management Protocol (1.21.9+) is enabled automatically too, use `docker exec -it <container> mc-msmp` to manage players, bans and settings.

## Getting Started

The quickest way to get started is using Docker Compose. Here is a minimal example:

```yaml
services:
  minecraft:
    image: ghcr.io/mauricenino/minecraft-server:latest
    environment:
      TYPE: PAPER
      VERSION: latest
      MEMORY: 2G
      ACCEPT_EULA: "true"
      PLUGINS: |
        modrinth:luckperms@latest
    volumes:
      - ./data:/data/runtime
    ports:
      - "25565:25565"
```

See the **[Documentation](https://mauricenino.github.io/minecraft-server/)** for all environment variables, templates and sigils.

---

> **AI usage:** Almost all of the code in this project is written by AI coding agents. I decide what gets built and how, the agents write the implementation. The initial draft was made with Antigravity, and later additions with Claude Code.
>
> I review every change before it goes in, and some parts I have rewritten completely myself. The code has to pass the linter, type checker and test suite, and I run the result myself. The exception are the tests: they are almost entirely AI generated and only checked very quickly, so don't treat them as carefully reviewed. The documentation is proofread by me.
