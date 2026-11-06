## Linear issue implementation workflow

For every implementation task:

1. Work against a specific Linear issue identifier.
   If none is provided, find the relevant issue. If the match is
   ambiguous, ask before changing code.

2. Before editing code, create a dedicated branch from the project's
   target branch, using an issue-based name:
   `<issue-id>-<short-description>`.
   If continuing an existing implementation, reuse its branch.

3. Move the Linear issue to In Progress, or the equivalent team state.

4. Implement the issue's requirements and acceptance criteria.
   Update README.md when setup, usage, or documented behavior changes.
   Update relevant specifications when requirements change.
   Surface requirement ambiguities rather than silently changing scope.

5. Verify the implementation with appropriate tests, linting,
   type checks, and builds. Report what passed and any checks
   that could not run.

6. Commit and push using local Git commands, never the GitHub API
   for repository content changes. Ensure the local branch and
   its remote branch point to the same commit after pushing.
   Preserve unrelated local changes.

7. Open a pull request against the appropriate target branch.
   Include the Linear issue identifier, a summary of the changes,
   and verification results. Link the PR in the Linear issue and
   move the issue to In Review, or equivalent, when appropriate.

8. Address actionable PR review feedback, verify the amendments,
   and commit and push them to the same branch.
   Explain any feedback that cannot or should not be implemented.

Do not mark the issue Done merely because a PR was opened.
If access, permissions, or tooling block a required step, report
the blocker and the remaining work explicitly.