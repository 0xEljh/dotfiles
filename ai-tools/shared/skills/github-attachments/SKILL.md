---
name: github-attachments
description: Attach screenshots or demo videos to GitHub PRs and issues with gh, without committing media.
---

# Publish GitHub media attachments

Use `gh >= 2.99.0` with `--attach`. This workflow covers push-access
`github.com` repositories with user OAuth or classic PAT credentials, not App or
Actions tokens. Default to a new conversation comment.

## Prepare

Check the account and push access in the environment that will publish.
`GH_TOKEN` and `GITHUB_TOKEN` can override the stored login:

```sh
gh api --hostname github.com user --jq .login
gh api --hostname github.com repos/OWNER/REPO --jq .permissions.push
```

Transfer remote files to the publishing host and preview the selected images
there. Supported images are PNG, JPEG, GIF, WebP, and SVG, up to 10 MiB each.
GitHub accepts MP4, MOV, and WebM. Prefer H.264 MP4 for playback compatibility.
Aim below 10 MB per video; eligible uploads to paid-plan repositories can be
up to 100 MB.

## Publish

Put the caption in a body file. For images, quote the complete
`path#alt text` argument:

```sh
GH_HOST=github.com gh pr comment 123 --repo github.com/OWNER/REPO \
	--body-file '/absolute/evidence.md' \
	--attach '/absolute/screenshot.png#The corrected login error state'
```

For video, pass `--attach '/absolute/demo.mp4'` without `#alt text`. Say what
to watch for in the caption. To place the player at a specific point in the
body, put `![](/absolute/demo.mp4)` in its own paragraph.

Use `gh issue comment` for issues. Issue and PR `create` and `edit` also accept
`--attach`; line-specific review comments do not. Repeat the flag for multiple
attachments, up to 50 files. Unreferenced files are appended to the body.

Use an explicit repository. Edit an existing body or owned comment only when
that edit is requested; freshly read it and preserve unrelated content. With
`--edit-last`, confirm the latest owned comment is the intended target.

There is no upload-only or attachment dry-run mode. `--attach` conflicts with
`--web`, comment `--delete-last`, and `gh pr create --dry-run`.

## Verify and recover

Keep the command output, exit status, and post URL. Read back the published
body and check the caption and attachment references. PR conversation comments
use the REST endpoint `repos/OWNER/REPO/issues/comments/COMMENT_ID`, just like
issue comments. Retain canonical attachment URLs, not signed redirects.

Uploads and publication are not atomic: **a nonzero exit can still publish
some attachments**, and a failed publication can leave orphaned uploads. After an
error or timeout, reconcile the target before considering another write. Do
not automatically retry; report partial or unknown outcomes and get a decision
before retrying or posting missing attachments.

Deleting a comment does not guarantee attachment deletion. Public attachments
are unauthenticated; new private and internal attachments require repository
access. Do not assume expiry or revocation guarantees.

See the [GitHub CLI attachment guide](https://docs.github.com/en/github-cli/github-cli/attaching-files-with-github-cli)
for further details.
