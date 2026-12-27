---
name: ssh
description: Use when running commands over SSH, including remote checks and deployments.
---

# SSH

Batch short checks on the same host into one SSH call to save round trips.
Use `&&` when the first failure should stop the batch:

```sh
ssh host 'cd ~/app && git status --short && git log -1 --oneline'
```

Split calls when the output determines what to run next, each command needs
its own exit status, or the commands need different SSH options or stdin.

Single-quote the command so the remote shell expands variables and paths.
For multiline scripts, use `ssh host 'sh -s'` with a quoted heredoc (`<<'EOF'`).
