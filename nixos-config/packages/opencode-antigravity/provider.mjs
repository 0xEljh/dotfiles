import { execFile } from "node:child_process"
import { existsSync, readdirSync } from "node:fs"
import { homedir } from "node:os"
import { join } from "node:path"
import { fileURLToPath } from "node:url"

// T3 already prepares a CLI home for its usage queries, separate from ACP
// workspaces. Select it only when unambiguous. agy handles login itself.
function cliHome() {
  if (process.env.OPENCODE_AGY_HOME) return process.env.OPENCODE_AGY_HOME
  const root = join(homedir(), ".t3/userdata/providers/antigravity")
  if (!existsSync(root)) return homedir()
  const homes = readdirSync(root).map(name => join(root, name, "usage-home")).filter(existsSync)
  if (homes.length > 1) throw new Error("Multiple Antigravity profiles: set OPENCODE_AGY_HOME")
  return homes[0] ?? homedir()
}

export function reviewResult(stdout, model) {
  const events = stdout.trim().split("\n").filter(Boolean).map(line => JSON.parse(line))
  const init = events.find(e => e.event === "init")?.init
  const result = events.find(e => e.event === "result")?.result
  if (result?.error) throw new Error(`Antigravity: ${result.error}`)
  if (init?.model !== model || init.agent !== "packet") throw new Error("Unexpected Antigravity route")
  if (result?.status !== "SUCCESS" || !result.response?.trim()) throw new Error("Antigravity review incomplete")
  return result
}

function review(agy, model, { prompt, abortSignal }) {
  const transcript = prompt.map(({ role, content }) => {
    const text = typeof content === "string" ? content : content.map(part => {
      if (part.type !== "text") throw new Error("Antigravity review requires a text packet")
      return part.text
    }).join("\n")
    return `${role}:\n${text}`
  }).join("\n\n")
  const args = ["--agent", "packet", "--model", model, "--disable-slash-commands",
    "--input-format", "stream-json", "--output-format", "stream-json", "--print", ""]
  return new Promise((resolve, reject) => {
    const child = execFile(agy, args, {
      cwd: fileURLToPath(new URL("./packet/", import.meta.url)),
      env: { HOME: cliHome(), PATH: process.env.PATH, LANG: process.env.LANG,
        SSL_CERT_FILE: process.env.SSL_CERT_FILE },
      signal: abortSignal, timeout: 600000, maxBuffer: 16 * 1024 * 1024,
    }, (error, stdout) => {
      if (error) return reject(error)
      try { resolve(reviewResult(stdout, model)) } catch (cause) { reject(cause) }
    })
    child.stdin.on("error", reject)
    child.stdin.end(JSON.stringify({ event: "user", message: { content: transcript } }) + "\n")
  })
}

// OpenCode's AI SDK bridge loads the named create* export. Only publish the
// terminal answer: step deltas may precede a failure or contain reasoning.
export function createAntigravity({ agy = "agy" } = {}) {
  return {
    languageModel(modelId) {
      async function generate(options) {
        const { response, usage } = await review(agy, modelId, options)
        return {
          content: [{ type: "text", text: response }], warnings: [],
          finishReason: { unified: "stop", raw: "SUCCESS" },
          usage: {
            inputTokens: {
              total: usage?.input_tokens,
              noCache: usage && usage.input_tokens - usage.cache_read_tokens,
              cacheRead: usage?.cache_read_tokens,
            },
            outputTokens: { total: usage?.output_tokens, reasoning: usage?.thinking_tokens },
          },
        }
      }
      return {
        specificationVersion: "v3", provider: "antigravity", modelId, supportedUrls: {},
        doGenerate: generate,
        async doStream(options) {
          const result = await generate(options)
          return { stream: new ReadableStream({
            start(controller) {
              controller.enqueue({ type: "stream-start", warnings: [] })
              controller.enqueue({ type: "text-start", id: "review" })
              controller.enqueue({ type: "text-delta", id: "review", delta: result.content[0].text })
              controller.enqueue({ type: "text-end", id: "review" })
              controller.enqueue({ type: "finish", finishReason: result.finishReason, usage: result.usage })
              controller.close()
            },
          }) }
        },
      }
    },
  }
}
