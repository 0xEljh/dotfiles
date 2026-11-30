{ runCommand, writeShellScript }:

let
  launcher = writeShellScript "launch-persona" ''
    helper="$HOME/Library/Application Support/PersonaAgent/start-persona.sh"
    if [[ ! -x "$helper" ]]; then
      error="Persona's launch helper is missing or is not executable: $helper"
    elif error="$("$helper" 2>&1)"; then
      exit 0
    fi

    /usr/bin/osascript - "''${error:-The launch helper failed. Check the logs in the PersonaAgent folder.}" <<'APPLESCRIPT'
    on run argv
      display alert "Could not open Persona" message (item 1 of argv) as warning
    end run
    APPLESCRIPT
    exit 1
  '';
in
runCommand "persona-launcher" { } ''
  contents="$out/Applications/Persona.app/Contents"
  mkdir -p "$contents/MacOS"
  cp ${launcher} "$contents/MacOS/Persona"
  cat > "$contents/Info.plist" <<'PLIST'
  <?xml version="1.0" encoding="UTF-8"?>
  <!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
  <plist version="1.0">
  <dict>
    <key>CFBundleExecutable</key><string>Persona</string>
    <key>CFBundleIdentifier</key><string>local.persona.launcher</string>
    <key>CFBundleName</key><string>Persona</string>
    <key>CFBundlePackageType</key><string>APPL</string>
    <key>CFBundleVersion</key><string>1</string>
    <key>LSUIElement</key><true/>
  </dict>
  </plist>
  PLIST
''
