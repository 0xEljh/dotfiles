{
  pkgs,
  lib,
  claudeAgentCatalog ? null,
  sourceRoot ? null,
}:
let
  python = pkgs.python3.withPackages (ps: [
    ps.pyyaml
    ps.tomli-w
  ]);
  defaultArgs = lib.optionals (sourceRoot != null) [ "--source-root" sourceRoot ]
    ++ lib.optionals (claudeAgentCatalog != null) [ "--claude-agent-catalog" claudeAgentCatalog ];
in
pkgs.writeShellApplication {
  name = "ai-agents-sync";
  runtimeInputs = [
    python
    pkgs.watchexec
  ];
  text = ''
    exec python3 ${./sync_agents.py} ${lib.escapeShellArgs defaultArgs} "$@"
  '';
}
