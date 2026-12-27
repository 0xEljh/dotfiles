import test from "node:test"
import assert from "node:assert/strict"
import plugin from "./server.js"
import { createAntigravity, reviewResult } from "./provider.mjs"
import { mkdirSync, mkdtempSync, rmSync, writeFileSync } from "node:fs"
import { tmpdir } from "node:os"
import { join } from "node:path"

test("review selects only an unambiguous CLI home and rejects attachments", async t => {
  const home = mkdtempSync(join(tmpdir(), "review-home-"))
  const { HOME, OPENCODE_AGY_HOME } = process.env
  t.after(() => {
    for (const [key, value] of Object.entries({ HOME, OPENCODE_AGY_HOME })) {
      if (value === undefined) delete process.env[key]
      else process.env[key] = value
    }
    rmSync(home, { recursive: true, force: true })
  })
  process.env.HOME = home
  delete process.env.OPENCODE_AGY_HOME
  const agy = join(home, "agy")
  writeFileSync(agy, `#!/bin/sh
cat >/dev/null
echo '{"event":"init","init":{"model":"gemini-4-neon-high","agent":"packet"}}'
printf '{"event":"result","result":{"status":"SUCCESS","response":"%s"}}\\n' "$HOME"
`, { mode: 0o700 })
  const model = createAntigravity({ agy }).languageModel("gemini-4-neon-high")
  const run = async (content = "proposal") =>
    (await model.doGenerate({ prompt: [{ role: "user", content }] })).content[0].text
  assert.equal(await run(), home)
  const root = join(home, ".t3/userdata/providers/antigravity")
  const first = join(root, "a/usage-home")
  mkdirSync(first, { recursive: true })
  assert.equal(await run(), first)
  mkdirSync(join(root, "b/usage-home"), { recursive: true })
  await assert.rejects(run(), /Multiple Antigravity profiles/)
  process.env.OPENCODE_AGY_HOME = home
  assert.equal(await run(), home)
  await assert.rejects(run([{ type: "file" }]), /text packet/)
})

test("review routing rejects provider overrides and unrelated callers, not title generation", async () => {
  const hooks = {}
  await plugin.setup({
    provider: { transform: fn => fn({ add() {} }) },
    session: { hook: (name, fn) => { hooks[name] = fn } },
  })
  const route = (agent, providerID, kind = "primary") =>
    hooks["model.request"]({ agent, model: { providerID, id: "gemini-4-neon-high" }, kind })
  route("reviewer", "antigravity")
  route("reviewer", "other", "title")
  route("reviewer-systems", "openai")
  assert.throws(() => route("reviewer", "google"), /antigravity/)
  assert.throws(() => route("build", "antigravity"), /reviewer/)
})

test("a partial response or unexpected route never counts as a review", () => {
  const model = "gemini-4-neon-high"
  const init = { event: "init", init: { model, agent: "packet" } }
  const result = { event: "result", result: { status: "SUCCESS", response: "finding" } }
  const parse = (...events) => reviewResult(events.map(e => JSON.stringify(e)).join("\n"), model)
  assert.equal(parse(init, result).response, "finding")
  assert.throws(() => parse(init), /incomplete/)
  assert.throws(() => parse({ ...init, init: { ...init.init, model: "other" } }, result), /route/)
  assert.throws(() => parse(init, { event: "result", result: { status: "ERROR", error: "quota" } }), /quota/)
})
