## ADDED Requirements

### Requirement: Every commit of a pull request is signed off by its author
`python3 tools/dco_check.py BASE HEAD` SHALL pass a commit in `BASE..HEAD` only when one of its `Signed-off-by` trailers carries the author's email, compared without regard to case. It SHALL skip merge commits and exempt authors whose email ends in `[bot]@users.noreply.github.com`. Exit 0 means every commit passes; 1 names each other commit and the fix; 2 is a usage error or an unknown ref. `.github/workflows/dco.yml` SHALL run the base's copy (head's if base has none) as job `dco` on each pull request.

#### Scenario: Signed, bot and merge commits
- **WHEN** the range holds two commits signed off by their author, one by `dependabot[bot]` and one unsigned merge commit
- **THEN** the script prints `2 signed off, 1 merge(s) skipped, 1 by a bot; all pass`, and the exit code is 0

#### Scenario: A commit without a sign-off
- **WHEN** one commit in the range has no `Signed-off-by` trailer, or only one with another email
- **THEN** the script prints `1 without a sign-off by the author:`, that commit's short hash, subject and author, and how to fix it with `git commit --amend -s` or `git rebase --signoff`, and the exit code is 1

#### Scenario: An unknown ref
- **WHEN** `python3 tools/dco_check.py <base> no-such-ref` runs
- **THEN** stderr shows `dco_check.py: unknown commit: no-such-ref`, and the exit code is 2

#### Scenario: A pull request in the private repo
- **WHEN** a pull request is opened while the repo is private
- **THEN** the `dco` job is skipped
