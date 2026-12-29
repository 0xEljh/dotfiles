{ pkgs, fff }:

let
  context7Cli = pkgs.callPackage ../../packages/context7-cli { };
  mermaidCheck = pkgs.callPackage ../../packages/mermaid-check { };
  fffPackages = fff.packages.${pkgs.stdenv.hostPlatform.system};
  gardenCat = pkgs.writeShellApplication {
    name = "garden-cat";
    runtimeInputs = [ pkgs.bun pkgs.openssh ];
    text = ''
      script="''${GARDEN_DIR:-$HOME/digital-garden}/scripts/garden-cat.ts"
      if [[ ! -f "$script" ]]; then
        echo "garden-cat: $script not found. Set GARDEN_DIR to your digital-garden checkout." >&2
        exit 1
      fi
      exec bun --no-install "$script" "$@"
    '';
  };
  playwrightCli = pkgs.callPackage ../../packages/playwright-cli { };
in
with pkgs; [
  kitty
  aspell
  aspellDicts.en
  bash-completion
  bat
  btop
  coreutils
  killall
  fastfetch
  openssh
  sqlite
  wget
  zip
  gh
  nix-tree

  age
  age-plugin-yubikey
  gnupg
  libfido2
  magic-wormhole

  docker
  docker-compose
  rclone

  ffmpeg
  fd
  noto-fonts
  noto-fonts-color-emoji
  meslo-lgs-nf

  nodejs_24
  bun
  llm-agents.claude-code
  llm-agents.codex
  context7Cli
  mermaidCheck
  llm-agents.agent-browser
  playwrightCli

  gcc
  tree-sitter

  lua5_1
  luarocks
  stylua

  # Required by image.nvim.
  imagemagick

  htop
  hunspell
  jq
  ripgrep
  ast-grep
  tree
  tmux
  unrar
  unzip
  eza
  ouch
  fffPackages.fff-mcp
  difftastic
  nushell
  zsh-powerlevel10k
  notion-cat
  gardenCat

  python3
  virtualenv
  uv
  ruff
  ty
  python3Packages.huggingface-hub

  sops
] ++ lib.optionals stdenv.hostPlatform.isLinux [
  (pkgs.callPackage ../../packages/reclaim { })
]
