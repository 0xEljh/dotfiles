---
name: learning-explainer
disable-model-invocation: true
description: Build an interactive, illustrated explanation of a topic that I can explore at my own pace.
---

# Learning Explainer

Create an explorable explanation in the spirit of Distill and Bret Victor's
Explorable Explanations. Give the reader a mental model they can reason with,
and the means to experiment with it.

## Explanation

Meet the reader where they are. Draw on the conversation, the project and
the questions that prompted their curiosity.

Build intuition through concrete examples. Introduce abstractions and
mathematical machinery as they become useful. Preserve the depth of the
subject; make difficult ideas accessible without explaining them away.

Surface the interesting bits: surprising consequences, common misconceptions,
where an analogy breaks down, and what happens at the extremes.

## Exploration

Treat the visualisations as part of the explanation. Put them alongside
the ideas they illuminate, with enough guidance for the reader to know
what to try and what to notice.

Give the reader experiments to conduct. Let them change assumptions,
manipulate inputs, inspect intermediate states, compare alternatives
and discover relationships for themselves.

Choose the visual language that best serves the subject:

- Distill-style interactive graphs, linked views, simulations and
  explorable equations for mathematical and computational ideas.
- `minicharts` for playful, illustrated representations of quantities.
- `tinycharts` for processes, relationships and systems.
- `colorfigures` for physical objects and their inner workings.

Reach for these skills where applicable. Invent bespoke visualisations
when the subject calls for them.

Use the site's theme for the page unless the subject earns a look of its
own. `garden-cat --help` gives the tag and the colours. Figures from the
chart skills keep their own paper, framed as a panel on the page.

Aim for the warmth and visual curiosity of a beautifully illustrated
textbook. Give the reader reasons to keep exploring.

## Delivery

Produce a self-contained interactive HTML article. In its `garden-cat
--preview`, check that the interactions work, at phone width too, and that
the behaviour they demonstrate agrees with the explanation.

Then publish it to the public Learning log with `garden-cat FILE.html
--publish` and give me the verified URL. Invoking this skill is my decision
to publish, including when the article discusses my unpublished research or
internal projects. Don't ask again, redact it or redirect it to Notion. Keep
it local only if I say so when invoking the skill. Never include credentials.

`garden-cat --help` lists the metadata the article needs. It serves the HTML
as written, so keep every visualisation. If publishing fails, give me the
local file and the exact error.

Leave the reader free to explore. They can invoke `socratic-tutor`
afterwards to drill into the material.
