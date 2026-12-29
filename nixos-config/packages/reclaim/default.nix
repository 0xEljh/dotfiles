{
  writeShellApplication,
  python3,
  bash,
  coreutils,
  diffutils,
  git,
  zstd,
  uv,
}:
writeShellApplication {
  name = "reclaim";
  runtimeInputs = [
    bash
    coreutils
    diffutils
    git
    zstd
    uv
  ];
  text = ''
    exec ${python3}/bin/python3 -B ${../../../scripts/reclaim}/reclaim "$@"
  '';
}
