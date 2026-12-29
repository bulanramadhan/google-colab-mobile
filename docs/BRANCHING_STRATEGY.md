# Repository Branching Strategy

This repository uses a lightweight integration workflow. Every independently developed feature or maintenance task has its own short-lived branch. `main` contains only release-ready, audited versions.

## Branch roles

| Branch | Purpose | Direct commits |
|---|---|---|
| `main` | Stable, release-ready application | Prohibited; update only through an approved release PR from `develop` (or an approved hotfix) |
| `develop` | Shared integration baseline for the next release | Prohibited; accept reviewed PRs only |
| `feature/<name>` | One feature or bounded capability | Allowed for that feature only |
| `fix/<name>` | One bug fix | Allowed for that fix only |
| `chore/<name>` | Repository maintenance, tooling, or non-feature housekeeping | Allowed for that task only |
| `docs/<name>` | Documentation-only work | Allowed for that task only |
| `hotfix/<name>` | Urgent production fix, branched from `main` | Allowed for that hotfix only |

Do not create permanent branches per platform or per developer. Branches represent a bounded change, not a person or environment.

## Normal feature lifecycle

1. Start from the latest `develop`: create `feature/<short-kebab-name>`.
2. Keep the branch limited to one feature and its tests/docs. Do not mix unrelated cleanup or another feature.
3. Commit in small, meaningful units. Do not rewrite or force-push shared branches.
4. Open a PR from the feature branch to `develop`. The PR must describe scope, files/components affected, tests run, known limitations, security/privacy impact, and any migration/configuration changes.
5. Update the feature branch from the latest `develop` before merging. Resolve conflicts in the feature branch, never by overwriting the integration branch.
6. Merge only after review and required checks pass. Prefer squash merge for a focused feature PR so `develop` has a readable integration history.
7. Delete the feature branch after merge when it is no longer needed. With squash merge, the changes remain in `develop` as one new integration commit; the original feature-branch commit objects are not preserved as separate commits.

A feature is not complete merely because its branch exists or its PR was merged. Its roadmap item is Done only when its Definition of Done and verification evidence are satisfied.

## Release lifecycle

1. When a release candidate is ready, open a PR from `develop` to `main`.
2. Run the full release audit, required tests, signing-identity verification, dependency/license checks, and release checklist.
3. Merge only after explicit release approval. Tag the resulting `main` commit (for example, `v1.0.0`) and publish release artifacts from that exact commit.
4. Do not merge unfinished feature branches directly into `main`.

## Hotfix lifecycle

Create `hotfix/<name>` from `main`. After review and verification, merge it into `main` and then back into `develop` so the fix is not lost from the next release.

## Isolation and conflict prevention

Separate branches isolate commit histories; they do not automatically prevent two branches from editing the same file. To reduce conflicts:

- Split work by clear component/file ownership and keep PRs small.
- Agree shared interfaces/contracts in `develop` before parallel implementation depends on them.
- Avoid simultaneous edits to global files such as `pubspec.yaml`, Gradle configuration, app routing, shared models, and central service interfaces.
- Rebase/update a feature branch from `develop` before opening or merging its PR; do not force-push `develop` or `main`.
- Merge one PR at a time when changes overlap. Run integration tests after each merge.

## GitHub repository rules to enable

The current GitHub branch listing reports the branches as unprotected. Configure these rules in **Repository → Settings → Rules → Rulesets** (or Branches → Branch protection rules if using classic protection):

### Rule for `main`
- Target branch: `main`.
- Require a pull request before merging.
- Block force pushes.
- Restrict branch deletion.
- Require conversation resolution before merging.
- Do not require GitHub Actions status checks until a non-Actions verification provider is deliberately configured. This project does not use Actions for automatic deployment.
- Keep release approval as an explicit owner decision. If the repository remains single-maintainer, do not require an approval count that would prevent the owner from merging their own release PR.

### Rule for `develop`
- Target branch: `develop`.
- Require a pull request before merging.
- Block force pushes.
- Restrict branch deletion.
- Require conversation resolution before merging.
- Add required status checks only after the project has a reliable test/check provider.

Do not add broad bypass permissions for ordinary feature contributors. The repository owner may retain an emergency recovery path for accidental lockout, but any bypass must be deliberate and recorded.

## Retiring the old branch names

The following historical development heads are already ancestors of `develop` and are no longer the active work branches:
- `feature/android-app-foundation`
- `feature/ai-self-healing-colab`
- `mcp-server-colab`

The documentation-only branches `chore/repository-governance` and `chore/branch-protection-guidance` were squash-merged into `develop`: their file changes are present, but their original branch commits are not ancestors of `develop`.

After confirming the `develop` branch contains the expected files and history, these branch references can be deleted in GitHub's Branches page. Deleting a branch reference does not remove commits reachable from `develop`. Keep `main` and `develop`.

## Current repository migration

The existing branches `feature/android-app-foundation`, `feature/ai-self-healing-colab`, and `mcp-server-colab` are historical development lines. Their combined current state is the starting point of `develop`. Do not continue new work on those old branch names. New work must use a fresh task-specific branch from `develop`.

The policy and PR template from `chore/repository-governance` have already been squash-merged into `develop`; that historical branch is not an active work branch.

## Required PR checklist

- [ ] One bounded feature/fix/chore; no unrelated changes.
- [ ] Target branch is correct (`develop`, except approved release/hotfix flow).
- [ ] Tests and static checks are listed with actual results.
- [ ] Security, privacy, permissions, credentials, and data handling are reviewed.
- [ ] README, roadmap, and progress log are synchronized where relevant.
- [ ] No secrets, generated binaries, local caches, or personal environment files are committed.
- [ ] Known limitations and follow-up work are documented.
