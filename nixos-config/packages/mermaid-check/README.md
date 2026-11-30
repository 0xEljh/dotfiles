# Verify Mermaid diagrams

```sh
mermaid-check diagram.mmd
mermaid-check proposal.md
mermaid-check --markdown < proposal.md
```

Use the default check before publishing a Mermaid diagram. It verifies that
Mermaid can draw it, not that the result looks good. Use `--mode syntax` for
faster parser feedback. Use `--mode pele` only when Pele is the intended
renderer: its grammar and layouts differ from Mermaid's.

Run `mermaid-check --help` for input rules, options, diagnostic locations, and
exit codes. Run `mermaid-check --version` for the installed engine versions.

## Run the packaged renderer

From `nixos-config`, run `nix run .#mermaid-check -- diagram.mmd` before
rebuilding. Linux includes Chromium. On macOS, install Google Chrome in
`/Applications` or set `PUPPETEER_EXECUTABLE_PATH` to a compatible browser.
There is no runtime browser download or syntax-only fallback.

Use trusted diagrams and configuration files. Rendering can fetch remote
resources and disclose their URLs. Pass Puppeteer launch and protocol timeouts
in `--puppeteer-config browser.json`. Chromium's sandbox stays enabled unless
you explicitly disable it. For a hard deadline in syntax or Pele mode, use a
process supervisor such as `timeout`.

For a large Mermaid diagram, increase `maxTextSize` in `--config mermaid.json`.
For large Pele statecharts, pass `--pele-options pele.json` with:

```json
{"limit":1000000,"outputLimit":8000000,"maxEdges":10000}
```

## Develop and measure

From this package directory:

```sh
npm ci --ignore-scripts
MERMAID_CHECK_BROWSER=/path/to/chromium npm test
MERMAID_CHECK_BROWSER=/path/to/chromium npm run benchmark
```

Without a browser environment variable, browser tests are skipped. Linux Nix
builds run them; verify macOS rendering separately.
