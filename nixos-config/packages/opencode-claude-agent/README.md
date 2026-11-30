# Claude Agent reviewer provider

Use the normal OpenCode `subagent` tool to call a reviewer with your existing Claude login.

Reviewers receive OpenCode system messages as task context, not SDK system instructions. Conflicting requests or long histories can weaken instruction following.

On follow-up, the reviewer may need to reread files because earlier SDK tool results can be missing from history.

Reviewers can read workspace files and search the web. They cannot edit files or run commands. A search query or review response can disclose file contents.

Each request has a 16-turn limit, a ten-minute timeout, and a $5 budget at SDK list prices. The estimated cost is not an account charge. A failed request does not retry on another model.

Run `npm ci --ignore-scripts`, `npm test`, `npm run typecheck`, and `npm run build` to verify the package. Tests mock the SDK boundary and make no model requests.
