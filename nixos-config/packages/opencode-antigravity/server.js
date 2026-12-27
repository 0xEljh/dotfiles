const id = "antigravity"
const model = "gemini-4-neon-high"

export default {
  id: "opencode-antigravity",
  async setup(ctx) {
    await ctx.provider.transform(editor => editor.add({
      info: {
        id, name: "Antigravity (design review)", activation: "enabled",
        package: `aisdk:${new URL("./provider.mjs", import.meta.url).href}`,
        settings: ctx.options ?? {},
      },
      models: [{
        id: model, modelID: model, providerID: id, name: "Gemini Neon (High)",
        capabilities: { tools: false, input: ["text"], output: ["text"] },
        variants: [], time: { released: 0 }, cost: [], status: "active", enabled: true,
        limit: { context: 200000, output: 32000 },
      }],
    }))
    await ctx.session.hook("context", context => { context.tools = {} }, { providerID: id })
    await ctx.session.hook("model.request", request => {
      const selected = request.model.providerID === id
      if (selected && (request.agent !== "reviewer" || request.model.id !== model)) {
        throw new Error(`Antigravity is reserved for reviewer using ${model}`)
      }
      if (!selected && request.agent === "reviewer" && ["primary", "generate"].includes(request.kind)) {
        throw new Error(`reviewer requires ${id}/${model}`)
      }
    })
  },
}
