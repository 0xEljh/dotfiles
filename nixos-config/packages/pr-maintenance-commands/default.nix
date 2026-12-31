{
  lib,
  writeShellScriptBin,
  symlinkJoin,
  releaseDirectory,
}:

assert lib.assertMsg (lib.hasPrefix "/" releaseDirectory) "releaseDirectory must be absolute";
symlinkJoin {
  name = "pr-maintenance-commands";
  paths = [
    (writeShellScriptBin "pr-maintenance" ''
      exec ${lib.escapeShellArg "${releaseDirectory}/package/bin/pr-maintenance"} "$@"
    '')
    (writeShellScriptBin "pr-worker" ''
      exec ${lib.escapeShellArg "${releaseDirectory}/worker/bin/pr-worker"} "$@"
    '')
  ];
}
