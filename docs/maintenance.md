# Maintenance and releases

For the maintainer: how the pinned versions are kept current, and how a
release is made. [Building a release](building.md#building-a-release) is for
whoever builds one. [Testing](testing.md) says which build "the current
build" is.

## Keeping it current

The pins move only when the maintainer moves them. Each of these ends with
an entry under `## [Unreleased]` of `CHANGELOG.md`, `make check`, a commit,
and a release when users should build again.

- Known vulnerabilities: `make audit`, before each release and at any other
  time; it needs PyPI (see [Make targets](building.md#make-targets)). It
  does not see the collections, CPython and the libraries that fsbpyr embeds
  (the `runtime` lines of `fsbpyr-ansible-version`), or code that a
  distribution carries inside it, unless an advisory names the distribution:
  the cryptography wheel carries an OpenSSL of its own, which reported 4.1.1
  in the current build, beside the 3.5.10 of the runtime. For a vulnerability
  that no version fixes yet, `--ignore-vuln ID` of pip-audit, on the line of
  the Makefile with a comment that says why, lets `make audit` pass, and the
  entry goes under `### Security`.
- ansible-core: its `==` pin in `dependencies` of `app/pyproject.toml`, then
  `UV_PYTHON_DOWNLOADS=never uv lock --project app`, then the versions that
  `README.md`, the documents of `docs/` and `CHANGELOG.md` state, of which
  `tests/test_docs.py` names each stale one, and `make containers`.
- The other Python libraries:
  `UV_PYTHON_DOWNLOADS=never uv lock --project app --upgrade --dry-run`
  shows what would move, and changes nothing; on 2026-12-21 it printed
  `No lockfile changes detected`. `--upgrade-package NAME` in place of
  `--dry-run` moves one, `--upgrade` alone all, and `git diff app/uv.lock`
  shows what moved.
- Collections: `make collection-update NAME=...`, one collection at a time,
  which also writes `collections.sha256`; see
  [Adding, updating and removing a
  collection](collections.md#adding-updating-and-removing-a-collection).
- The tools of the Makefile: its lines `*_VERSION`, then `make lint`,
  `make pytest` and `make audit`.
- fsbpyr, and with it CPython and the libraries it embeds: a newer fsbpyr,
  then `make check containers`, and the `runtime` lines of
  `dist/fsbpyr-ansible-version` against those of the build before, to which
  the version of CPython that `docs/building.md` and `docs/contents.md` state
  is corrected. The minimum of [Requirements](building.md#requirements) rises
  only when the project needs a newer fsbpyr. Another minor version of
  CPython is `app/.python-version` and `requires-python` of
  `app/pyproject.toml`, then `uv lock`.

## Releasing

A release is a commit of `main` with an annotated tag `vX.Y.Z`, both pushed
to the two remotes of the maintainer's clone, `origin`, the repository on
GitLab, and `hub`, devitops-com/fsbpyr-ansible on GitHub, and a release on
GitHub at that tag. Its notes are a fixed paragraph, which says that no
executable is published and how to build one, and the section of
`CHANGELOG.md`. Its one attached file, `fsbpyr-ansible-X.Y.Z-pins.txt`, is
what `fsbpyr-ansible-version` printed for the build that passed the gates at
the tag. No executable is attached, uploaded or published. The tags are
annotated and not signed.

The version, `version` in `app/pyproject.toml`, is this project's own, not
that of ansible-core, and changes only in the commit of a release. It stays
at 0.y.z until the maintainer declares 1.0.0. z rises for fixes and for pins
moved within upstream's own patch level: a patch release of the pinned minor
of ansible-core, a patch release of a Python library, and a patch release of
a collection. y rises for a new minor of ansible-core; a Python library moved
to a new minor or major release; a collection added, removed or moved to a new
minor or major release; a new minor of CPython; a higher minimum of fsbpyr;
and new behaviour of the executable.

Once, before the first release:

- In the settings of devitops-com/fsbpyr-ansible on GitHub, switch on the
  private vulnerability reporting that `SECURITY.md` names, before a push
  puts `SECURITY.md` on GitHub.
- `make images`, for the gates.
- `gh auth status` shows the account that gh uses, which must be allowed to
  create releases in devitops-com/fsbpyr-ansible.
- The directories of personal tools go into `.git/info/exclude`, not into
  `.gitignore`. `.gitignore` names only what the build, the tests and the
  linters write, so any other file that git does not know shows in
  `git status`: the build then records `modified yes`, and `make release`
  refuses the tree.

Each release, from a clone whose remotes are `origin` and `hub`:

1. On `main`, with everything committed, `git fetch --multiple origin hub`.
   `main` must contain both: `git merge-base --is-ancestor origin/main main`
   and the same for `hub/main` exit with status 0.
2. `make audit`. A finding is fixed first (see
   [Keeping it current](#keeping-it-current)), or named in an entry under
   `### Security`.
3. `UV_PYTHON_DOWNLOADS=never uv version --project app --no-sync X.Y.Z`,
   which changes the version in `app/pyproject.toml` and `app/uv.lock`, one
   line in each. Not at the first release, whose version 0.1.0 is there.
4. In `CHANGELOG.md`, below `## [Unreleased]`, a blank line and
   `## [X.Y.Z] - YYYY-MM-DD`, dated with the day of the tag in the time zone
   of the tagger. At the first release only, the sentence "No release has
   been made yet." leaves the opening of `README.md`.
5. `make check`, as before each commit, then
   `git commit -am "chore: release X.Y.Z"` and
   `git tag -a vX.Y.Z -m "fsbpyr-ansible X.Y.Z"`.
6. `make release`. After a refusal or a failed gate: fix it, commit,
   `git tag -d vX.Y.Z`, which was not pushed, tag again, and run it again.
7. Read `build/release/notes.md` and
   `build/release/fsbpyr-ansible-X.Y.Z-pins.txt`, then run the three commands
   that `make release` printed, in their order:

   ```sh
   git push --atomic origin main vX.Y.Z
   git push --atomic hub main vX.Y.Z
   gh release create vX.Y.Z --repo devitops-com/fsbpyr-ansible --verify-tag --title "fsbpyr-ansible X.Y.Z" --notes-file build/release/notes.md build/release/fsbpyr-ansible-X.Y.Z-pins.txt
   ```

8. `gh release view vX.Y.Z --repo devitops-com/fsbpyr-ansible` shows the
   notes and one attached file. At the first release only: the source
   archives of the tag from GitHub and from GitLab must hold the commit and
   `vX.Y.Z` in `archived-commit.txt`, and the paragraph on them in
   [Building a release](building.md#building-a-release) is corrected, in a
   commit after the release, to what they held.

`make release` runs `release.py` on the Python of `build/galaxy/venv`,
which it makes when it is missing. Before anything else runs, it refuses,
with a message `release.py: ...` (the lines of `git status` follow it for a
tree that is not clean) and status 1, after which make exits with status 2,
and leaves `build/release` as it was:

- a directory that is not the root of a git work tree, and a work tree for
  which `git status --porcelain --untracked-files=normal` prints anything,
  untracked files included, also where `status.showUntrackedFiles` would
  hide them. A file that `.git/info/exclude` or the user's global excludes
  file of git hides is not refused, and the build packs it where it is below
  `app/fsbpyr_ansible`: keep in those files only what a personal tool writes
  outside `app/`;
- a branch other than `main`, and a detached HEAD;
- a version in `app/pyproject.toml` that is not of the form X.Y.Z;
- a HEAD without the annotated tag `vX.Y.Z` of that version: no tag, a
  lightweight tag, the tag of another commit, or only a tag below its name,
  such as `vX.Y.Z/x`;
- a `CHANGELOG.md` without exactly one `## [Unreleased]`, with entries under
  it, without `## [X.Y.Z] - YYYY-MM-DD` and a valid date as the next
  section, with no entry in that section, or with another date than that of
  the tag.

Then it removes `build/release` and the fetched collections, so that the
gates test what Ansible Galaxy serves that day, checked against
`collections.sha256`, and runs `make check containers`. A failed gate ends
it with `release.py: make check containers failed with exit status N` and
status 1. It starts `dist/fsbpyr-ansible-version` without the caller's
`FSBPYR_*` variables and with a cache in `build/release/cache`, which it
removes again, and refuses a build whose first four lines are not
`fsbpyr-ansible X.Y.Z`, `source vX.Y.Z`, `commit COMMIT` and
`modified no`. Only then does it write the two files into `build/release`
and print the commands. It changes no tracked file, makes no commit and no
tag, and pushes and publishes nothing. On SIGINT, as from Ctrl-C,
`release.py` exits with status 130. Like the record of a build, its git
commands, and the gates, run without the variables that git names local to
a repository, such as the `GIT_DIR` of a hook.

fsbpyr's own label names the commit also for a modified tree, and gives the
label of a release to a modified tree at a tag (see
[What an executable says about
itself](contents.md#what-an-executable-says-about-itself)).
The record of the build is this project's answer: `make release` refuses a
tree that is not clean and a build that does not report the tag, the commit
and `modified no`, and it fetches the collections anew, which `git status`
does not see.

A tag that was pushed is not moved or deleted: a mistake in a release is
corrected by the next patch release. With `--atomic`, a push that a remote
rejects puts neither the branch nor the tag there; then `git tag -d`, merge
the remote's `main`, and go on from step 5 with the merge as its commit.
When `origin` took the push and `hub` rejects it, the tag is published on
GitLab and stays; that case was not tried.

In a scratch clone, with local bare repositories as `origin` and `hub`, the
steps 4 to 7 of the first release passed, without gh. `make release` took
9 min 45 s, of which `make containers` took 7 min 8 s, and wrote the notes
and a list of 46 lines. Both remotes were unchanged after it, and the two
printed pushes then put `main` and the tag on each. Against a repository
whose `main` was ahead, `git push --atomic` exited with status 1, with
`! [rejected] main -> main (non-fast-forward)` and
`! [rejected] v0.1.0 -> v0.1.0 (atomic push failed)`, and put neither there.
An untracked file and a commit after the tag were each refused in about
0.03 s. In another scratch clone, `git fetch --multiple origin hub` and the
test of step 1 passed, the test exited with status 1 for a `hub` whose `main`
had a commit more, and step 3 with 0.2.0 changed one line in each file. At
the release of 0.1.0, GitLab and GitHub both took the push with `--atomic`,
and `main` and the tag were then on each; `gh release create` exited with
status 0, and the release had the notes and the one attached file. A shallow
clone of the tag from GitHub, built on the same machine with the same fsbpyr
and uv, gave no difference to that file. Not seen: a push that GitLab or
GitHub rejects.
