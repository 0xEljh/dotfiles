---
name: ssh
description: Use before running remote commands over SSH, transferring files with scp, sftp or rsync over SSH, or troubleshooting an SSH connection. Applies even when SSH is an implementation detail of a deployment or remote check.
---

# SSH

## Establish the destination

Use the configured host alias so the user's port, identity and jump host apply.
If the target is ambiguous, inspect the effective settings with `ssh -G host`
before connecting. Confirm the remote host, account and working directory
before a change that depends on them.

For unattended commands, use `-o BatchMode=yes` to fail instead of waiting for
input. Use `-n` only when the remote command needs no stdin. Request a terminal
only for interactive work. If host verification fails, verify the fingerprint
through a trusted channel before changing known hosts.

## Choose the command boundary

Batch short read-only checks with the same destination and options when one
shell and a single fail-fast result are enough. This saves repeated handshakes:

```sh
ssh -n -o BatchMode=yes host 'uname -s && uname -m'
```

Here the second check runs only if the first succeeds. Use separate calls
when each result matters even after failure, a check needs its own login,
shell or input, or the next action depends on what you learn.

Single-quote remote shell code so variables such as `$HOME` expand on the
host. For a multiline POSIX script, use `ssh host 'sh -s'` with a quoted
here-document delimiter. The script consumes stdin; send file data separately.

## Verify the outcome

After a transfer, check the intended path and contents on the receiving side.
After a remote change, read back the resulting state, such as the running
service version. A dropped connection can leave the outcome unknown: reconnect
and check what took effect before retrying a write. If you cannot verify it,
report the last confirmed state and what remains uncertain.
