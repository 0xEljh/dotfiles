{ lib, buildNpmPackage, makeWrapper, nodejs }:

buildNpmPackage {
  pname = "opencode-claude-agent";
  version = "0.1.0";

  src = lib.fileset.toSource {
    root = ./.;
    fileset = lib.fileset.unions [
      ./package.json
      ./package-lock.json
      ./tsconfig.json
      ./vitest.config.ts
      ./src
      ./test
    ];
  };
  npmDepsHash = "sha256-3jubBr1ZFhtevycHj3cU7nUWa88iiLhHydegw0H2HUw=";

  npmBuildScript = "build";
  nativeBuildInputs = [ makeWrapper ];
  doCheck = true;
  checkPhase = ''
    runHook preCheck
    npm test
    runHook postCheck
  '';

  installPhase = ''
    runHook preInstall

    npm prune --omit=dev --ignore-scripts --offline
    mkdir -p "$out/lib/opencode-claude-agent"
    cp -r dist node_modules package.json "$out/lib/opencode-claude-agent/"
    ${lib.getExe nodejs} --input-type=module > "$out/lib/opencode-claude-agent/agent-catalog.json" <<'JS'
    import { ALLOWED_AGENT_NAMES, EFFORTS, MODELS } from "./dist/policy.js"
    console.log(JSON.stringify({ agents: [...ALLOWED_AGENT_NAMES], variants: EFFORTS, models: Object.keys(MODELS) }))
    JS
    makeWrapper ${lib.getExe nodejs} "$out/lib/opencode-claude-agent/dist/connect-v2" \
      --add-flags "$out/lib/opencode-claude-agent/dist/connect-v2.js"

    runHook postInstall
  '';

  meta = {
    description = "Restricted Claude Agent SDK provider for OpenCode";
    license = lib.licenses.unfree;
    platforms = [
      "x86_64-linux"
      "aarch64-darwin"
    ];
  };
}
