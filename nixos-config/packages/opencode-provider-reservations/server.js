// OpenCode V2 server plugin that reserves a provider for named agents.
//
// Options map a provider ID to the agents that may use it and the models
// that stay in its catalog:
//   { "opencode-go": { "agents": ["researcher"], "models": ["hy4"] } }
//
// Primary requests from any other agent are refused, so top-level sessions
// (OpenCode's `build` agent, T3 Code delegations) cannot spend the reserved
// provider. Title, compaction, and generate requests are not checked: they use
// models fixed in configuration rather than chosen per session. Omitting
// `models` keeps the provider's whole catalog. To lift a reservation, remove
// its entry from the plugin options.
export default {
  id: "provider-reservations",
  async setup(ctx) {
    const reservations = ctx.options ?? {}

    await ctx.provider.transform(editor => {
      for (const [providerID, { models }] of Object.entries(reservations)) {
        const record = editor.get(providerID)
        if (!record || !models) continue
        for (const modelID of record.models.keys()) {
          if (!models.includes(modelID)) editor.models.remove(providerID, modelID)
        }
      }
    })

    await ctx.session.hook("model.request", request => {
      const reservation = reservations[request.model.providerID]
      if (!reservation || request.kind !== "primary") return
      const agents = reservation.agents ?? []
      if (agents.includes(request.agent)) return
      throw new Error(
        `${request.model.providerID} is reserved for the agents ${agents.join(", ") || "(none)"}; ` +
          `agent ${request.agent} cannot use it. Choose a model from another provider.`,
      )
    })
  },
}
