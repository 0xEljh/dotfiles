{
  lib,
  stdenv,
  fetchzip,
  callPackage,
  autoPatchelfHook,
  patchelf,
  makeWrapper,
  ripgrep,
  nodejs,
  sysctl,
  wayland,
  writableTmpDirAsHomeHook,
}:

let
  platform = {
    x86_64-linux = "linux-x64";
    aarch64-darwin = "darwin-arm64";
  }.${stdenv.hostPlatform.system};
  upstreamSource = fetchzip {
    url = "https://github.com/anomalyco/opencode/archive/a6b15d33daf6ab7d35569f6d711fdb630b9f04e7.tar.gz";
    hash = "sha256-7vw0TcaFsMN+XbZoU1gwHE1r8ppPPK0CTQqPbVQozT8=";
  };
  buildBun = callPackage ./bun-build.nix { };
  nodeModules = callPackage "${upstreamSource}/nix/node_modules.nix" ({
    bun = buildBun;
    rev = "a6b15d3";
  } // lib.optionalAttrs stdenv.hostPlatform.isLinux {
    # Recomputed for the pinned source and Bun 1.4.4.
    hash = "sha256-PYcpyYP/i0e6ZIt27u1tFYbjU4Cl848w77dU1NiIEls=";
  });
in
stdenv.mkDerivation (finalAttrs: {
  pname = "opencode-v2";
  version = "2.3.0";

  src = upstreamSource;

  nativeBuildInputs = [
    buildBun
    nodejs
    makeWrapper
    writableTmpDirAsHomeHook
  ] ++ lib.optionals stdenv.hostPlatform.isLinux [ autoPatchelfHook patchelf ];
  buildInputs = lib.optional stdenv.hostPlatform.isLinux stdenv.cc.cc.lib;

  # The Bun executable includes the CLI, native addons, and web assets.
  dontStrip = true;

  postPatch = ''
    cp ${./location-retention.test.ts} packages/core/test/location-retention.test.ts
  '';

  configurePhase = ''
    runHook preConfigure
    cp -R ${nodeModules}/. .
    chmod -R u+w node_modules packages/*/node_modules
    patchShebangs node_modules packages/*/node_modules
    ${lib.optionalString stdenv.hostPlatform.isLinux ''
      # This executable is embedded with a checksum, then extracted at runtime.
      # Fix its loader before embedding; install-time ELF hooks cannot reach it.
      opencodePty=$(bun --cwd packages/cli -e '
        import { resolveOpencodePty } from "./script/opencode-pty.ts"
        console.log((await resolveOpencodePty({ platform: process.platform, arch: process.arch, libc: "glibc" })).source)
      ')
      patchelf --set-interpreter ${lib.escapeShellArg stdenv.cc.bintools.dynamicLinker} \
        --set-rpath ${lib.escapeShellArg (lib.makeLibraryPath [ stdenv.cc.libc ])} "$opencodePty"
      patchelf --print-interpreter "$opencodePty"
      patchelf --print-rpath "$opencodePty"
    ''}
    runHook postConfigure
  '';

  env = {
    OPENCODE_VERSION = finalAttrs.version;
    OPENCODE_CHANNEL = "latest";
    NODE_OPTIONS = "--max-old-space-size=4096";
  } // lib.optionalAttrs stdenv.hostPlatform.isLinux {
    LD_LIBRARY_PATH = lib.makeLibraryPath [ stdenv.cc.cc.lib ];
    LD_PRELOAD = "${stdenv.cc.cc.lib}/lib/libstdc++.so.6";
  };

  buildPhase = ''
    runHook preBuild
    OPENCODE_TARGET=${platform} bun run --cwd packages/cli script/build.ts --skip-install
    runHook postBuild
  '';

  doCheck = true;
  checkPhase = ''
    runHook preCheck
    pushd packages/core
    bun test ./test/location-retention.test.ts ./test/location-activity.test.ts --timeout 30000
    popd
    runHook postCheck
  '';

  installPhase = ''
    runHook preInstall

    # Preserve the complete platform distribution and its relative layout.
    mkdir -p "$out/lib/opencode-v2" "$out/bin"
    cp -r packages/cli/dist/cli-${platform}/. "$out/lib/opencode-v2/"
    chmod +x "$out/lib/opencode-v2/bin/opencode"

    # Embedded native addons are extracted/dlopen'd at runtime, so the ELF
    # patching hook cannot give them their own Nix library search paths.
    # Preload libstdc++ for @parcel/watcher, as in the upstream Nix package.
    makeWrapper "$out/lib/opencode-v2/bin/opencode" "$out/bin/opencode" \
      --prefix PATH : ${lib.makeBinPath ([ ripgrep ] ++ lib.optional stdenv.hostPlatform.isDarwin sysctl)} \
      ${lib.optionalString stdenv.hostPlatform.isLinux ''
      --prefix LD_LIBRARY_PATH : ${lib.makeLibraryPath [ stdenv.cc.cc.lib wayland ]} \
      --prefix LD_PRELOAD : "${stdenv.cc.cc.lib}/lib/libstdc++.so.6"
      ''}

    runHook postInstall
  '';

  doInstallCheck = true;
  installCheckPhase = ''
    runHook preInstallCheck

    checkRoot=$(mktemp -d "$TMPDIR/opencode-version.XXXXXXXX")
    mkdir -p "$checkRoot"/{home,config,data,state,cache,runtime,tmp,work}
    chmod 700 "$checkRoot/runtime"
    # Clear inherited OpenCode overrides and use an empty working directory.
    # --version is the only application invocation permitted during the build.
    actualVersion=$(
      cd "$checkRoot/work"
      env -i \
        HOME="$checkRoot/home" \
        XDG_CONFIG_HOME="$checkRoot/config" \
        XDG_DATA_HOME="$checkRoot/data" \
        XDG_STATE_HOME="$checkRoot/state" \
        XDG_CACHE_HOME="$checkRoot/cache" \
        XDG_RUNTIME_DIR="$checkRoot/runtime" \
        TMPDIR="$checkRoot/tmp" \
        "$out/bin/opencode" --version
    )
    printf 'opencode --version: %s\n' "$actualVersion"
    test "$actualVersion" = "opencode v${finalAttrs.version}"
    rm -rf "$checkRoot"

    runHook postInstallCheck
  '';

  meta = {
    description = "OpenCode 2 CLI with bundled terminal interface and web assets";
    homepage = "https://opencode.ai/v2";
    license = lib.licenses.mit;
    sourceProvenance = with lib.sourceTypes; [ fromSource ];
    platforms = [ "x86_64-linux" "aarch64-darwin" ];
    mainProgram = "opencode";
  };
})
