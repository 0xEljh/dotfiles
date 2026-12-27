{
  config,
  pkgs,
  lib,
  ...
}:

let
  huggingFaceCli = pkgs.python3Packages.huggingface-hub;
  opencodeClaudeAgent = pkgs.callPackage ../../packages/opencode-claude-agent { };
  agy = config.services.t3Serve.antigravityPackage or pkgs.llm-agents.antigravity-cli;
  playwrightCli = pkgs.callPackage ../../packages/playwright-cli { };
  agentSync = pkgs.callPackage ../../packages/ai-agent-sync { };
  opencodePackage = config.aiTools.opencodePackage;
  opencodeConfig = pkgs.writeText "opencode.json" (
    builtins.toJSON (
      builtins.fromJSON (builtins.readFile ./config/opencode.json)
      // {
        plugins = [
          "-opencode.provider.claude-agent"
          "file://${opencodeClaudeAgent}/lib/opencode-claude-agent/dist/v2"
          {
            package = "file://${../../packages/opencode-antigravity}";
            options.agy = "${agy}/bin/agy";
          }
          {
            # The OpenCode Go subscription serves only these subagents, and
            # its catalog shows only their models. Top-level sessions,
            # including T3 Code delegations, are refused.
            package = "file://${../../packages/opencode-provider-reservations}";
            options."opencode-go" = {
              agents = [
                "implementation-reviewer"
                "implementation-reviewer-heavy"
                "researcher"
              ];
              models = [
                "deepseek-v4.1-flash"
                "hy4"
                "kimi-k3.1-pro"
              ];
            };
          }
        ];
      }
    )
  );
in
{
  imports = [ ./ai-agent-sync.nix ];

  options.aiTools = {
    opencodePackage = lib.mkOption {
      type = lib.types.package;
      readOnly = true;
      default = pkgs.callPackage ../../packages/opencode-v2 { };
      description = "Raw OpenCode package shared by the CLI and agent services.";
    };
  };

  config = {
    home = {
      # Use a Nix-packaged browser on Linux; project configs can override it.
      file.".playwright/cli.config.json" = lib.mkIf pkgs.stdenv.hostPlatform.isLinux {
        text = builtins.toJSON {
          browser = {
            browserName = "chromium";
            launchOptions.executablePath = "${pkgs.chromium}/bin/chromium";
          };
        };
      };

      packages = [
        (pkgs.callPackage ../../packages/opencode-buffered { opencode = opencodePackage; })
      ];

      sessionVariables = {
        # Do not set EXA_API_KEY: OpenCode sends that credential in the URL.
        OPENCODE_ENABLE_EXA = "1";
        OPENCODE_CLAUDE_CLI = "${pkgs.llm-agents.claude-code}/bin/claude";
        CTX7_TELEMETRY_DISABLED = "1";
      };

      # Install generated provider settings before restarting their consumers.
      activation.setupAITools = lib.hm.dag.entryBetween [ "reloadSystemd" ] [ "writeBoundary" ] ''
        DOTFILES_DIR="$HOME/dotfiles"
        AI_TOOLS="$DOTFILES_DIR/ai-tools"
        HF_CLI=${huggingFaceCli}/bin/hf
        PLAYWRIGHT_CLI=${playwrightCli}/bin/playwright-cli
        PLAYWRIGHT_SKILL=${playwrightCli}/share/playwright-cli/skills/playwright-cli

        link_config() {
          local src="$1" dest="$2"
          if [ -e "$src" ]; then
            if [ -e "$dest" ] || [ -L "$dest" ]; then
              rm -rf "$dest"
            fi
            mkdir -p "$(dirname "$dest")"
            ln -sf "$src" "$dest"
            echo "Linked: $src -> $dest"
          else
            echo "Warning: Source not found: $src"
          fi
        }

        concat_with_separator() {
          local base="$1" ext="$2" out="$3"
          if [ -f "$base" ]; then
            mkdir -p "$(dirname "$out")"
            cat "$base" > "$out"
            [ -s "$ext" ] && printf '\n\n---\n\n' >> "$out" && cat "$ext" >> "$out"
            echo "Generated: $out"
          fi
        }

        link_skills() {
          local src="$1" dest="$2" skill name target
          if [ ! -d "$src" ]; then
            echo "Warning: Source not found: $src"
            return
          fi

          if [ -L "$dest" ] || { [ -e "$dest" ] && [ ! -d "$dest" ]; }; then
            rm -f "$dest"
          fi
          mkdir -p "$dest"
          for skill in "$src"/* "$src"/.[!.]*; do
            [ -e "$skill" ] || continue
            name="$(basename "$skill")"
            [ "$name" = "playwright-cli" ] && continue
            target="$dest/$name"
            if [ -e "$target" ] || [ -L "$target" ]; then
              rm -rf "$target"
            fi
            ln -s "$skill" "$target"
          done
          target="$dest/playwright-cli"
          if [ -e "$target" ] || [ -L "$target" ]; then
            rm -rf "$target"
          fi
          ln -s "$PLAYWRIGHT_SKILL" "$target"
          echo "Linked shared and Playwright CLI skills: $dest"
        }

        reconcile_claude_mcp() {
          local src="$1" dest="$HOME/.claude.json" tmp
          if [ -f "$src" ]; then
            mkdir -p "$(dirname "$dest")"
            [ -f "$dest" ] || printf '{}' > "$dest"
            tmp="$(mktemp "$dest.tmp.XXXXXX")"
            if ${pkgs.jq}/bin/jq -e '.mcpServers | type == "object"' "$src" >/dev/null \
              && ${pkgs.jq}/bin/jq -s '.[1].mcpServers as $managed | .[0] | .mcpServers = ($managed // {})' "$dest" "$src" > "$tmp"; then
              mv "$tmp" "$dest"
              echo "Reconciled Claude MCP: $src -> $dest"
            else
              rm -f "$tmp"
              echo "Warning: Failed to reconcile Claude MCP config: $src"
            fi
          else
            echo "Warning: Source not found: $src"
          fi
        }

        # Antigravity sends ''${VAR} in mcp_config.json literally, so fill
        # placeholders from secrets.env here and keep the result private.
        render_antigravity_mcp() {
          local src="$1" dest="$2" tmp
          if [ ! -f "$src" ]; then
            echo "Warning: Source not found: $src"
            return
          fi
          mkdir -p "$(dirname "$dest")"
          tmp="$(mktemp "$dest.tmp.XXXXXX")"
          if (
            if [ -r "$HOME/.config/ai-tools/secrets.env" ]; then
              set -a
              . "$HOME/.config/ai-tools/secrets.env"
              set +a
            fi
            ${pkgs.jq}/bin/jq 'walk(if type == "string" then gsub("\\$\\{(?<v>[A-Za-z_][A-Za-z0-9_]*)\\}"; env[.v] // "") else . end)' "$src"
          ) > "$tmp"; then
            chmod 600 "$tmp"
            mv "$tmp" "$dest"
            echo "Rendered Antigravity MCP: $src -> $dest"
          else
            rm -f "$tmp"
            echo "Warning: Failed to render Antigravity MCP config: $src"
          fi
        }

        mkdir -p "$HOME/.config/ai-tools"
        if [ -f "$HOME/.config/ai-tools/secrets.env" ]; then
          chmod 600 "$HOME/.config/ai-tools/secrets.env"
        fi

        ARXIV_STORAGE="$HOME/.local/share/arxiv-mcp/papers"
        if [ -d "$ARXIV_STORAGE" ]; then
          ARXIV_KIB="$(${pkgs.coreutils}/bin/du -sk "$ARXIV_STORAGE" | ${pkgs.coreutils}/bin/cut -f1)"
          if [ "$ARXIV_KIB" -gt 2097152 ]; then
            echo "Warning: Local arXiv MCP storage exceeds its 2 GiB budget: $ARXIV_STORAGE"
          fi
        fi

        ${lib.optionalString (!pkgs.stdenv.hostPlatform.isLinux) ''
          if ! "$PLAYWRIGHT_CLI" install-browser chromium; then
            echo "Warning: Failed to install the browser revision pinned by Playwright CLI"
          fi
        ''}

        link_config ${lib.escapeShellArg (toString opencodeConfig)} "$HOME/.config/opencode/opencode.json"
        # The CLI writes its own preferences; only seed new installations.
        if [ ! -e "$HOME/.config/opencode/cli.json" ]; then
          link_config "$AI_TOOLS/opencode/cli.json" "$HOME/.config/opencode/cli.json"
        fi
        link_skills "$AI_TOOLS/shared/skills"          "$HOME/.config/opencode/skills"
        link_config "$AI_TOOLS/opencode/commands"      "$HOME/.config/opencode/commands"
        concat_with_separator "$AI_TOOLS/shared/AI.md" "$AI_TOOLS/opencode/AGENTS.md" "$HOME/.config/opencode/AGENTS.md"

        link_config "$AI_TOOLS/claude-code/settings.json" "$HOME/.claude/settings.json"
        link_skills "$AI_TOOLS/shared/skills"             "$HOME/.claude/skills"
        reconcile_claude_mcp "$AI_TOOLS/claude-code/mcp.json"
        concat_with_separator "$AI_TOOLS/shared/AI.md" "$AI_TOOLS/claude-code/CLAUDE.md" "$HOME/.claude/CLAUDE.md"

        ${lib.optionalString (!config.aiTools.sharedAgents.enable) ''
          ${agentSync}/bin/ai-agents-sync --seed-native --source-root "$AI_TOOLS" --home "$HOME"
        ''}

        # Codex CLI: portable instructions and skills only, with no global MCPs.
        link_skills "$AI_TOOLS/shared/skills" "$HOME/.agents/skills"
        concat_with_separator "$AI_TOOLS/shared/AI.md" "$AI_TOOLS/codex/AGENTS.md" "$HOME/.codex/AGENTS.md"

        # Antigravity: use the ~/.gemini paths that T3 also links into its
        # Antigravity profiles. The agy CLI reads ~/.agents/skills itself; T3
        # sessions read only ~/.gemini/config/skills, so point that at the same
        # set. Subagents get MCP servers only from the global config, so the
        # research servers live there; this replaces servers added by `agy mcp`.
        concat_with_separator "$AI_TOOLS/shared/AI.md" "$AI_TOOLS/antigravity/AGENTS.md" "$HOME/.gemini/AGENTS.md"
        link_config "$HOME/.agents/skills" "$HOME/.gemini/config/skills"
        render_antigravity_mcp "$AI_TOOLS/antigravity/mcp_config.json" "$HOME/.gemini/config/mcp_config.json"

        # --claude installs the pinned CLI's skill under ~/.agents for every
        # client and links Claude's legacy location.
        if ! "$HF_CLI" skills add --claude --global --force; then
          echo "Warning: Failed to install the Hugging Face CLI skill"
        fi

      '';
    };

    programs.zsh.initContent = lib.mkAfter ''
      opencode() (
        if [[ -r "$HOME/.config/ai-tools/secrets.env" ]]; then
          set -a
          source "$HOME/.config/ai-tools/secrets.env" || return
          set +a
        fi
        command opencode "$@"
      )

      claude() (
        if [[ -r "$HOME/.config/ai-tools/secrets.env" ]]; then
          set -a
          source "$HOME/.config/ai-tools/secrets.env" || return
          set +a
        fi
        command claude "$@"
      )

      agy() (
        if [[ -r "$HOME/.config/ai-tools/secrets.env" ]]; then
          set -a
          source "$HOME/.config/ai-tools/secrets.env" || return
          set +a
        fi
        command agy "$@"
      )
    '';
  };
}
