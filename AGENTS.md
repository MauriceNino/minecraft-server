# AGENTS.md

Setup, checks and the project layout are in [CONTRIBUTING.md](CONTRIBUTING.md). Before committing, run
`uv run ruff format .`, `uv run ruff check .`, `uv run pyright` and `uv run pytest`, and for docs changes
`pnpm test` in `docs/`, and after changing links or pages `pnpm build && pnpm test:links` too.

## Commits

Follow the commit guidelines in [CONTRIBUTING.md](CONTRIBUTING.md#commit-message-guidelines). The commit messages are the
release notes, so write each subject for the users of the image, and mark breaking changes with `!` and a
`BREAKING CHANGE:` footer.

## Pumpkin

Pumpkin is very experimental, and most users don't run it. Keep everything about it on its own pages,
`docs/content/docs/platforms/pumpkin.mdx` and `docs/content/docs/providers/pumpkin.mdx`, including its edge cases and
exceptions to general behavior. Other pages only mention it where every platform, provider or environment variable is
listed (navigation, the platform overview table, `environment.mdx`).

## Docs

- Change the docs in the same commit as the code they describe, not in a separate docs commit.
- Keep doc changes focused: document a change on the page where a user would look for it, not on every page it affects.
  For example, a new parameter of a provider goes on that provider's page, not on every platform page, and a feature of
  a platform goes on that platform's page, not on the provider pages. Only repeat it elsewhere when it is critical
  enough that a user who doesn't read further would otherwise get it wrong; then keep it to a short note with a link.
- Keep the whole docs in sync with the program, not only the pages you add: when a change touches a feature, platform,
  provider or environment variable, check every page that lists or summarizes it and update it. That includes the
  introduction (`docs/content/docs/index.mdx`), the landing page (`docs/src/app/(home)/page.tsx`), the platform and
  provider overview tables, `environment.mdx` and the FAQ.
- Keep the server builder (`docs/src/components/server-builder.tsx`, `docs/src/components/server-versions.ts`) in sync
  with the program: when a change adds, renames, removes or changes the default of an environment variable, a platform
  or a backup option, update the builder in the same commit.
- Link to other pages with absolute paths like `/docs/environment#api-tokens`, never relative ones like `../environment`:
  a relative link resolves against the URL, so it breaks without the trailing slash (`/docs/plugins` vs
  `/docs/plugins/`), for example on the dev server. `pnpm test:links` (static-link-sentinel) fails on relative links and
  checks every link, asset and anchor of the built site, and CI runs it before deploying.
- American English (`color`, not `colour`).
- Hints and warnings are Fumadocs `<Callout>` components, not GitHub-style `> [!TIP]` blocks, which render as raw
  text.
- Markdown is wrapped at 120 characters by oxfmt: run `pnpm exec oxfmt` in `docs/` on the files you touched.

## Examples

Keep each example under `examples/` small and focused on one setup. Add a new example rather than growing an existing
one. Don't set `container_name` in Compose files.
