<!-- Title: a Conventional Commit, e.g. "perf(levels): read the written file back one block at a time" (see docs/ENGINEERING.md). -->

## What this changes

## Why

## Evidence
<!-- Tests added or updated. For perf: the paired benchmark run (file under bench/results/) and the gain against the noise. -->

## On disk
<!-- "Nothing" or: what is written differently, the new version tag, and which older files no longer read (docs/SPEC.md and CHANGELOG.md updated). -->

## Checklist
- [ ] `python -m pytest -q --pyargs carnet.tests` passes and new behaviour has a test
- [ ] files written by earlier versions still read (golden tests)
- [ ] `ruff check carnet tools` passes
- [ ] CHANGELOG.md has a line under Unreleased (if users would notice)
- [ ] docs/SPEC.md / docs/USAGE.md updated (if the format or the API changed)
