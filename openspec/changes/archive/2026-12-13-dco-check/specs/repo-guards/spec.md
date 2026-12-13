## ADDED Requirements

### Requirement: Every commit of a pull request is signed off by its author
`python3 tools/dco_check.py BASE HEAD` SHALL pass a commit in `BASE..HEAD` only when a `Signed-off-by` trailer carries the author's email, case ignored. It SHALL skip merges and exempt author emails ending in `[bot]@users.noreply.github.com`. It SHALL exit 0 if all pass, 1 naming each other commit and the fix, and 2 on a usage error, unknown ref or unreadable git output. `.github/workflows/dco.yml` SHALL run the base's copy (head's if none) as job `dco` on each pull request.

#### Scenario: Signed, bot and merge commits
- **WHEN** the range holds two commits signed off by their author, one by `dependabot[bot]` and one unsigned merge commit
- **THEN** the script prints `2 signed off, 1 merge(s) skipped, 1 by a bot; all pass`, and the exit code is 0

#### Scenario: A commit without a sign-off
- **WHEN** one commit in the range has no `Signed-off-by` trailer, or only one with another email
- **THEN** the script prints `1 without a sign-off by the author:`, that commit's short hash, subject and author, and how to fix it with `git commit --amend -s` or `git rebase --signoff`, and the exit code is 1

#### Scenario: A subject that imitates another commit
- **WHEN** the only commit in the range has no sign-off and a subject that holds the control characters `\x1f` and `\x1e` followed by fields of a bot commit
- **THEN** the script counts `1 commit(s)` and `0 by a bot`, names that commit with the escapes printed as text, and the exit code is 1

#### Scenario: An unknown ref
- **WHEN** `python3 tools/dco_check.py <base> no-such-ref` runs
- **THEN** stderr shows `dco_check.py: unknown commit: no-such-ref`, and the exit code is 2

#### Scenario: A pull request in the private repo
- **WHEN** a pull request is opened while the repo is private
- **THEN** the `dco` job is skipped
