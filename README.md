# Reviewed Matt Pocock skills

[Stable plugin](https://github.com/khoand17321/skills/tree/stable) · [Upstream mirror](https://github.com/khoand17321/skills/tree/main) · [Updates awaiting review](https://github.com/khoand17321/skills/pulls) · [Run synchronization](https://github.com/khoand17321/skills/actions/workflows/sync.yml)

Use the **stable** branch for installations. The default branch contains only the scheduler, its checks and this guide. The source is [mattpocock/skills](https://github.com/mattpocock/skills).

Every day at 23:17 UTC (06:17 in Vietnam), or on manual dispatch, the workflow checks whether the mirror can fast-forward to upstream. It stops on divergence. It reads the candidate as Git data without executing upstream scripts. It checks the promoted skill manifest, project name collisions, required skills and invocation settings. Failed candidates receive a failing `asf/skills` status. The workflow opens at most one active `main` to `stable` pull request and never merges it.

Before merging, review the latest diff and passing status for the exact SHA. Check changes to instructions, capabilities and workflows, then approve and use **Create a merge commit**. Preserve the main branch. Update local installations from stable after review. The checks cover structural compatibility. Review the behavior of changed skills separately.

If synchronization stops, inspect the Actions run. Upstream workflow changes may require a maintainer to sync main manually. Resolve divergence without force-pushing. If GitHub pauses schedules after inactivity, re-enable the workflow in Actions and run it manually.
