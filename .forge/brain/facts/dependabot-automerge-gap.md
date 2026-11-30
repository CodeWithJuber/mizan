# dependabot-automerge-gap

On mizan a Dependabot PR's CI never runs lint, provenance, browser or images (plan.py FULL_ONLY run only on push/schedule/dispatch); a merge started by auto-merge enabled with GITHUB_TOKEN probably starts no push run (GitHub docs rule; seen in forgekit). Auto-merge must be enabled only after those jobs pass on the PR.
