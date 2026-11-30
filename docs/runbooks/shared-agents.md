# Install and update shared agents

1. Before enabling installation on a new host, verify that OpenCode V2 and Claude Code discover personal agents through per-file symlinks. Both passed native delegation checks on Linux; macOS still needs qualification.
2. Set `aiTools.sharedAgents.enable = true;` in Home Manager and activate. To sync on edits, also set `aiTools.sharedAgents.watch.enable = true;`.
3. Start fresh native runtimes and delegate to `shared-reviewer`. Check that it receives the prompt and selects the expected model. Use `opencode --standalone` to test without restarting a shared service, which can retain its catalog across sessions.

Codex is export-only on the tested release: it discovers regular agent TOML but ignores per-file symlinks. Inspect its output in `~/.local/share/ai-tools/agents/codex/`. If installing an export manually, set permissions, providers, and MCP servers on the parent session.

## Edit and check a definition

Start from an [existing shared definition](../../ai-tools/shared/agents/). Edit the source rather than a generated export. Run `ai-agents-sync` to install changes manually. Without Home Manager, run the packaged command from the repo root:

```sh
"$(nix build --no-link --print-out-paths path:./nixos-config#ai-agent-sync)/bin/ai-agents-sync"
```

Run `ai-agents-sync --check` to check model pins. For a standalone install, supply the deployed SDK package's `agent-catalog.json` with `--claude-agent-catalog`. A passing result does not verify login or the catalog of a running T3 workspace. Check the selected model and variant there before retrying a failed reviewer.

## Recover from a failed sync

- Inspect `journalctl --user -u ai-agent-sync` on Linux or `~/.local/state/ai-tools/agent-sync.log` on macOS. For Telegram alert delivery on `contents-may-differ`, inspect `journalctl -u ai-agent-sync-alert.service`.
- For a collision, compare the definitions before renaming one. Inspect unrelated files or unknown links under `~/.config/opencode/agents/` and `~/.claude/agents/` before moving them aside.
- For validation errors, fix the source and sync again. For an I/O error, restore directory access and rerun sync. An interrupted write can leave harnesses at different revisions.
- If the watcher is unhealthy, disable it and use manual sync. Disabling installation does not uninstall existing agents. Inspect and remove unwanted owned links individually; preserve host-local files.
