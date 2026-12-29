# Development workflow

[Issue #1](https://github.com/blood-labs/blood-dav/issues/1) tracks the release. Each phase owns task sub-issues. Start from the task's acceptance checks. Link new findings to the affected phase with evidence and a way to verify the fix. If evidence invalidates an assumption, close the obsolete task as **not planned**, explain why and link its replacement. Recheck the phase after each merge.

1. Branch from `integration` for independent work. Base a dependent branch and its PR on the previous branch in the stack.
2. Name the task in the PR and record the checks run. Use `make check` and exercise changed behavior. For native changes build with `make release` too.
3. Merge from the bottom of the stack into `integration` with a merge commit. Retarget the next PR to `integration`, inspect the remaining diff and rerun its checks. This preserves the ancestry of dependent work.
4. Close the task with the merged PR and evidence. GitHub's automatic closing keywords target the default branch, so verify the issue state explicitly.
5. Keep the integration PR against `main` in draft during development. Review compatibility gaps and measurements before a separate release decision.

Use synthetic data and loopback listeners during development. Keep test tooling out of the shipped executable. Never claim support for a DAV class on the strength of one client or one response.
