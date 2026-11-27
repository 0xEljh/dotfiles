---
name: browser-qa
description: Browser QA for live web acceptance, exploratory UI bug hunts, and repeatable browser regression tests.
---

# Browser QA

**Regression:** For a check that must rerun in CI, use the project's existing
test runner (prefer Playwright Test for a new web end-to-end suite). Start with
controlled data and assert the user-visible outcome. For a bug fix, confirm the
test fails for that bug before confirming the fix. Load `playwright-cli` if you
need help translating browser actions into Playwright locators.

**Acceptance and exploration:** Use local `agent-browser`. If it cannot drive
the target browser, use `playwright-cli` with the same evidence requirements.

1. **Set the target.** Identify the app URL/build and use a fresh named local
   session with disposable test data. Pass the same session name on each
   command. Load `agent-browser skills get core` for version-matched commands,
   or load `playwright-cli` if using the fallback. Keep
   `AGENT_BROWSER_NO_WEBMCP=1` set on every `agent-browser` command in the
   session so the journey exercises visible controls. Use only the supplied
   test accounts, in a separate profile from the user's browser.
2. **Drive the real UI.** For acceptance, derive the expected outcomes from the
   requirements before acting, then cover each criterion. For exploration,
   vary ordinary inputs, sequence, or navigation around the changed behavior.
   Check the result, not just the action: if a change should persist, reload
   or revisit the page and check it again.
3. **Leave evidence.** Record the target, shortest exact steps, expected and
   observed outcomes, and a relevant snapshot or screenshot. For acceptance,
   mark each criterion **PASS**, **FAIL**, or **BLOCKED**. For exploration,
   report confirmed findings and what you covered; no findings is not a pass
   for the whole app. Preserve evidence and close only the session you started.
