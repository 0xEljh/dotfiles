{ config, lib, pkgs, ... }:

let
  cfg = config.services.t3Serve;
  t3PackageSpec =
    if cfg.t3Package == null then "t3@${cfg.t3Version}" else cfg.t3Package;
  t3PackageArg = lib.escapeShellArg t3PackageSpec;
  t3BaseDir = "${config.home.homeDirectory}/.t3";
  t3BrowserLibraries = with pkgs; [
    glib
    nss
    nspr
    at-spi2-core
    dbus
    libX11
    libXcomposite
    libXdamage
    libXext
    libXfixes
    libXrandr
    libgbm
    expat
    libxcb
    libxkbcommon
    systemd
    alsa-lib
    glibc
    stdenv.cc.cc.lib
  ];
  t3Environment = ''
    export T3CODE_HOME=${lib.escapeShellArg t3BaseDir}
    export T3CODE_CLOUDFLARED_PATH=${lib.escapeShellArg "${pkgs.cloudflared}/bin/cloudflared"}
    export NPM_CONFIG_YES=true
    export NPM_CONFIG_LOGLEVEL=warn
    # The selected raw CLI precedes profile paths, which supply project tools.
    export PATH="$PATH:${config.home.homeDirectory}/.nix-profile/bin:/etc/profiles/per-user/${config.home.username}/bin:/run/current-system/sw/bin:/run/wrappers/bin"
    # T3 downloads Chrome for Testing, which nix-ld loads with these libraries.
    # Keep them out of LD_LIBRARY_PATH: spawned agent CLIs are Nix binaries
    # that may link a newer glibc than this one and would load it instead.
    export NIX_LD_LIBRARY_PATH="${lib.makeLibraryPath t3BrowserLibraries}''${NIX_LD_LIBRARY_PATH:+:$NIX_LD_LIBRARY_PATH}"
    unset OPENCODE_PASSWORD
  '';

  t3RuntimeInputs = [
    pkgs.nodejs_24
    pkgs.bun
    pkgs.bash
    pkgs.coreutils
    pkgs.gnutar
    pkgs.gzip
    pkgs.gnumake
    pkgs.gcc
    pkgs.python3
    config.aiTools.opencodePackage
    pkgs.llm-agents.claude-code
    pkgs.llm-agents.codex
    # T3's Antigravity driver resolves `agy` from PATH and runs `agy acp`.
    cfg.antigravityPackage
  ];

  # agy 1.5.26 began lazy-loading ACP clients' MCP servers unless the client
  # opts in to eager loading. T3 releases before 0.1.17 do not opt in, so their
  # Antigravity turns abort with HTTP 400 when calling T3's own tools.
  antigravityCliBefore1526 = pkgs.llm-agents.antigravity-cli.overrideAttrs {
    version = "1.5.25";
    src = pkgs.fetchurl {
      url = "https://storage.googleapis.com/antigravity-public/antigravity-cli/1.5.25-4542227695927296/linux-x64/cli_linux_x64.tar.gz";
      hash = "sha512-sUrra+hrpBEe0yfhjGt7YkuxfTTb+dcrnjq7d698rxEIpF/m9IB2Tx6VretoS8QRJkK8DOTVp2N6bu907fheCg==";
    };
  };

  staticArgs =
    if cfg.useTailscaleServe then [
      "serve"
      "--tailscale-serve"
      "--tailscale-serve-port"
      (toString cfg.tailscaleServePort)
    ] else [
      "serve"
      "--host"
      cfg.host
      "--port"
      (toString cfg.port)
    ];

  staticArgString = lib.concatStringsSep " " (map lib.escapeShellArg staticArgs);

  needsTailscale = cfg.useTailscaleServe || cfg.bindToTailscaleIp;

  t3Pair = pkgs.writeShellApplication {
    name = "t3-pair";
    runtimeInputs = [
      pkgs.nodejs_24
      pkgs.coreutils
      pkgs.bash
      pkgs.systemd
      pkgs.tailscale
      pkgs.python3
    ];
    text = ''
      exec python3 ${../../packages/t3-pair/t3_pair.py} \
        --package-spec ${t3PackageArg} \
        --port ${toString cfg.tailscaleServePort} \
        --home ${lib.escapeShellArg config.home.homeDirectory} "$@"
    '';
  };

  t3Operator = pkgs.writeShellApplication {
    name = "t3-operator";
    runtimeInputs = t3RuntimeInputs;
    text = t3Environment + ''
      # Operator commands must target the same environment as the service.
      unset OPENCODE_SERVER_USERNAME OPENCODE_SERVER_PASSWORD
      exec npx -y ${t3PackageArg} "$@" --base-dir ${lib.escapeShellArg t3BaseDir}
    '';
  };

  t3Wrapper = pkgs.writeShellApplication {
    name = "t3-serve-wrapper";
    # node-pty's npm postinstall needs a shell and build toolchain under systemd.
    runtimeInputs = t3RuntimeInputs ++ lib.optional needsTailscale pkgs.tailscale;
    text = t3Environment + ''
      # These credentials protect the separately managed remote OpenCode
      # service. T3 owns the credentials for its own loopback child servers.
      unset OPENCODE_SERVER_USERNAME
      unset OPENCODE_SERVER_PASSWORD
      echo ${lib.escapeShellArg "t3-serve: using ${t3PackageSpec}"}
      # Pre-warm the npx cache so the first real run doesn't hang on download.
      npx -y ${t3PackageArg} --version >/dev/null 2>&1 || true
      # T3 gives each Antigravity instance its own profile and links only
      # rules, skills and MCP settings from ~/.gemini into it. Link the custom
      # agents too; a profile created after this start gets them on restart.
      for profile_config in ${lib.escapeShellArg t3BaseDir}/userdata/providers/antigravity/*/config; do
        if [ -d "$profile_config" ] && { [ -L "$profile_config/agents" ] || [ ! -e "$profile_config/agents" ]; }; then
          ln -sfn ${lib.escapeShellArg "${config.home.homeDirectory}/.gemini/config/agents"} "$profile_config/agents"
        fi
      done
    '' + (if cfg.bindToTailscaleIp && !cfg.useTailscaleServe then ''
      # Resolve the tailnet IPv4 at start time so renaming the tailnet or
      # changing MagicDNS hostnames doesn't require a rebuild.
      TSIP=""
      for _ in $(seq 1 30); do
        TSIP="$(tailscale ip -4 2>/dev/null | head -n1 || true)"
        if [ -n "$TSIP" ]; then break; fi
        sleep 1
      done
      if [ -z "$TSIP" ]; then
        echo "t3-serve: could not resolve tailscale IPv4 within 30s" >&2
        exit 1
      fi
      exec npx -y ${t3PackageArg} serve --host "$TSIP" --port ${toString cfg.port} --base-dir ${lib.escapeShellArg t3BaseDir}
    '' else ''
      exec npx -y ${t3PackageArg} ${staticArgString} --base-dir ${lib.escapeShellArg t3BaseDir}
    '');
  };
in
{
  options.services.t3Serve = {
    enable = lib.mkEnableOption "T3 Code headless agent server (`t3 serve`)";

    useTailscaleServe = lib.mkOption {
      type = lib.types.bool;
      default = false;
      description = ''
        Bind the server via `tailscale serve`, exposing it over the tailnet
        with TLS. Requires HTTPS certs to be enabled in the tailnet admin.
        When false, bind to `host`:`port` directly (or use `bindToTailscaleIp`).
      '';
    };

    bindToTailscaleIp = lib.mkOption {
      type = lib.types.bool;
      default = false;
      description = ''
        Resolve the host's tailnet IPv4 at unit start via `tailscale ip -4`
        and bind there on `port`. Plain HTTP, tailnet-only reachable, and
        survives tailnet rename / MagicDNS changes. Ignored if
        `useTailscaleServe = true`.
      '';
    };

    tailscaleServePort = lib.mkOption {
      type = lib.types.port;
      default = 8443;
      description = "Port for `--tailscale-serve` to listen on (HTTPS).";
    };

    host = lib.mkOption {
      type = lib.types.str;
      default = "127.0.0.1";
      description = "Host to bind when `useTailscaleServe = false`.";
    };

    port = lib.mkOption {
      type = lib.types.port;
      default = 3773;
      description = "Port to bind when `useTailscaleServe = false` (T3 Code default 3773).";
    };

    t3Version = lib.mkOption {
      type = lib.types.str;
      default = "0.0.46-nightly.20261014.3093";
      description = ''
        npm tag or version of `t3` to run via `npx` when `t3Package` is unset.
        Keep this pinned to avoid alpha churn.
      '';
    };

    t3Package = lib.mkOption {
      type = lib.types.nullOr lib.types.str;
      default = null;
      example = "@your-scope/t3-open-code-fix@0.0.27-pr2673-2811";
      description = ''
        Full npm package spec to run via `npx`. When set, this overrides
        `t3Version` and allows targeted patched packages or aliases.
      '';
    };

    antigravityPackage = lib.mkOption {
      type = lib.types.package;
      default = antigravityCliBefore1526;
      defaultText = lib.literalMD "Antigravity CLI 1.5.25 (x86_64-linux)";
      description = ''
        Antigravity CLI (`agy`) placed on T3's PATH for its Antigravity
        provider. The default suits T3 releases before 0.1.17; from 0.1.17 on,
        `pkgs.llm-agents.antigravity-cli` tracks the newest release.
      '';
    };
  };

  config = lib.mkIf cfg.enable {
    home.packages = [ t3Operator pkgs.cloudflared ] ++ lib.optional cfg.useTailscaleServe t3Pair;

    systemd.user.services.t3-serve = {
      Unit = {
        Description = "T3 Code headless agent server (npx t3 serve)";
        Documentation = [ "https://github.com/pingdotgg/t3code/blob/main/docs/user/remote-access.md" ];
        Wants = [ "network-online.target" ];
        After = [ "network-online.target" ];
      };

      Service = {
        Type = "simple";
        ExecStart = "${t3Wrapper}/bin/t3-serve-wrapper";
        Restart = "on-failure";
        RestartSec = 5;
        WorkingDirectory = "%h";
        Environment = [
          "HOME=%h"
          "XDG_CONFIG_HOME=%h/.config"
          "XDG_CACHE_HOME=%h/.cache"
          "OPENCODE_ENABLE_EXA=1"
          "OPENCODE_CLAUDE_CLI=${pkgs.llm-agents.claude-code}/bin/claude"
          "CLAUDE_CODE_DISABLE_AUTO_MEMORY=1"
          "CTX7_TELEMETRY_DISABLED=1"
        ];
        # T3 launches the configured harnesses as children; they inherit this
        # optional file so the MCP clients can expand header credentials.
        EnvironmentFile = [ "-%h/.config/ai-tools/secrets.env" ];
      };

      Install.WantedBy = [ "default.target" ];
    };
  };
}
