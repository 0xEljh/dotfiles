{ pkgs, fff }:

let
  context7Cli = pkgs.callPackage ../../packages/context7-cli { };
  mermaidCheck = pkgs.callPackage ../../packages/mermaid-check { };
  fffPackages = fff.packages.${pkgs.stdenv.hostPlatform.system};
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

  python3
  virtualenv
  uv
  ruff
  ty
  python3Packages.huggingface-hub

  sops
]
