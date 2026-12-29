# dotfiles

This repository holds my coding-agent setup and my Nix-managed host configurations. If you are browsing for pieces to copy, start with [ai-tools/](ai-tools/) and the helper tools around it. Most of the instructions, skills, and standalone scripts work without Nix.

## One agent setup across four clients

OpenCode, Claude Code, Codex, and Antigravity all read from one shared source under [ai-tools/shared/](ai-tools/shared/). Nix activation and the sync tool generate each client's files from that directory instead of maintaining separate copies.

- Shared instructions live in [ai-tools/shared/AI.md](ai-tools/shared/AI.md). That file covers decision-making, testing discretion, subagent delegation, and verification evidence. Client files such as [ai-tools/opencode/AGENTS.md](ai-tools/opencode/AGENTS.md) add tool-specific rules. [ai-tools.nix](nixos-config/modules/shared/ai-tools.nix) joins the base file and the client file into each tool's global instructions.
- Portable subagents live in [ai-tools/shared/agents/](ai-tools/shared/agents/). Each Markdown file defines a role such as `researcher`, `researcher-heavy`, `readability`, or `shared-reviewer`, along with per-harness overrides. [ai-agent-sync](nixos-config/packages/ai-agent-sync/) renders those definitions for OpenCode, Claude Code, and Antigravity, exports TOML files for Codex, installs per-file symlinks, and checks model pins. See [shared-agents.md](docs/runbooks/shared-agents.md) for syncing and watching details.
- OpenCode specialist agents and slash commands live in [ai-tools/opencode/agents/](ai-tools/opencode/agents/) and [ai-tools/opencode/commands/](ai-tools/opencode/commands/). The agent set splits design, implementation, and acceptance review across models, including `reviewer`, `reviewer-architecture`, `reviewer-systems`, `reviewer-independent`, `reviewer-redteam`, and `reviewer-referee`. The command set adds prompts such as `deepen`, `reframe`, `high-standards`, `design`, and `pr-update`.
- Shared MCP and secret wiring connects the arXiv, Exa, and Parallel research servers through [opencode.json](nixos-config/modules/shared/config/opencode.json), [mcp.json](ai-tools/claude-code/mcp.json), and [mcp_config.json](ai-tools/antigravity/mcp_config.json). API keys stay in `~/.config/ai-tools/secrets.env`. See [secrets.env.example](ai-tools/secrets.env.example) for the expected variables. Shell wrappers in [ai-tools.nix](nixos-config/modules/shared/ai-tools.nix) load that file when you run `opencode`, `claude`, or `agy`, so credentials stay out of Git.

## Skills you can copy directly

Each folder in [ai-tools/shared/skills/](ai-tools/shared/skills/) contains a self-contained `SKILL.md` file and any supporting references. You can copy any folder straight into `~/.agents/skills`, `~/.claude/skills`, or `~/.config/opencode/skills`. The list below is partial. Browse [ai-tools/shared/skills/](ai-tools/shared/skills/) for the full directory.

- Design and modeling: `design-docs`, `design-review`, `address-feedback`, and `designing-deep-modules` structure design proposals and module boundaries. `statechart` checks a TLA+ state model and draws the resulting Mermaid statechart.
- Writing and review: `technical-writing` layers Diátaxis, Google developer style, STE, and Global English rules for docs and PRs. `writing-for-agents`, `pr`, `implementation-review`, and `cleanup-basic` cover agent docs, PR bodies, diff reviews, and cleanup passes.
- Codebase understanding and workflow: `how` and `why` separate runtime walkthroughs from decision history. `splice` and `splice-pr` split large tasks into parallel worker streams. `delicate` previews diffs before editing, `retro` reviews a finished session, and `wizard` generates an interactive bash script for steps that require a human.
- Research, QA, and GitHub: `research` gathers primary-source notes, `find-docs` queries Context7, `browser-qa` runs live browser checks, and `github-cli` and `github-attachments` wrap `gh` workflows.
- Interactive HTML visuals: `colorfigures` and `minicharts` build single-file illustrated isometric objects and charts.

## Surrounding tools and automation

Several standalone tools in [scripts/](scripts/) and [nixos-config/packages/](nixos-config/packages/) support the agent workflow and can be copied on their own.

- [reclaim](nixos-config/scripts/reclaim/) scans Linux disk usage and runs a recommended cleanup batch. Agents get JSON and `--apply`. A terminal offers the same batch with one confirmation.
- [notion_cat.py](scripts/notion_cat.py) publishes Markdown files to Notion as a standalone `uv` script. It handles local images and self-contained HTML artifacts, and supports `--dry-run` checks without credentials.
- [mermaid-check](nixos-config/packages/mermaid-check/) validates Mermaid diagrams from files, Markdown fences, or stdin. It supports full headless Chromium rendering, fast syntax checks, and Pele mode without installing npm packages in every repository.
- [opencode-claude-agent](nixos-config/packages/opencode-claude-agent/) routes OpenCode review agents through the Claude Agent SDK. In the other direction, [opencode-bridge.mjs](ai-tools/claude-code/mcp/opencode-bridge.mjs) exposes OpenCode as an MCP server so Claude Code can delegate design-doc implementation.
- [pr_maintenance](scripts/pr_maintenance/) runs a coordinator and a worker that track open pull requests and automate follow-up runs. See [pr_maintenance/README.md](scripts/pr_maintenance/README.md) and [pr-maintenance.md](docs/runbooks/pr-maintenance.md).
- [personal_telegram_bot](scripts/personal_telegram_bot/) sends scheduled host health alerts, disk checks, and daily summaries from a home server.
- [persona_broadcast](scripts/persona_broadcast/) runs a local MCP gateway that forwards avatar controls to Persona desktop apps on macOS and Windows.

## Nix hosts, editor, and terminal

The rest of the repository manages four machines from one flake and configures my editor and terminal.

- [nixos-config/](nixos-config/) builds macOS through `nix-darwin`, WSL through `NixOS-WSL`, the `sleeper-service` home server, and the `new-pc` Linux workstation using Home Manager, `sops-nix`, and `llm-agents.nix`. The flake originated in [dustinlyons/nixos-config](https://github.com/dustinlyons/nixos-config).
- [opencode-serve.nix](nixos-config/modules/shared/opencode-serve.nix) and [t3-serve.nix](nixos-config/modules/shared/t3-serve.nix) run OpenCode and T3 as user services behind Tailscale for remote agent sessions.
- [nvim/](nvim/) holds a LazyVim setup with language plugins, Jupyter support, and `fff` file search. [kitty/ssh.conf](kitty/ssh.conf) sets Kitty SSH defaults.

For host-specific setup and operations, see [nixos-config/secrets/README.md](nixos-config/secrets/README.md), [nixos-config/modules/wsl/README.md](nixos-config/modules/wsl/README.md), [nixos-config/hosts/sleeper-service/README.md](nixos-config/hosts/sleeper-service/README.md), and [docs/runbooks/](docs/runbooks/).
