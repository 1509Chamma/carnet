# 0011. No promise to read older files before version 1.0

**Status:** Accepted (December 2026)

## Context
Since 0.23.0 the documentation promised that every later version reads the files written by every earlier one. Such a promise is worth a lot to
users, and it costs a lot of code: each layout that was ever written needs its reader, its tests and its place in the specification for good.

There is no released version yet, and we know of no user outside the project. A new layout for price levels is about to replace today's. It is
smaller and quicker to read. Keeping the old reader beside it would mean about 600 lines that nobody needs.

## Decision
Until version 1.0 a new version may stop reading files written by older ones. The changelog says when that happens.

One promise stays: **a version never misreads a file.** Whatever changes the meaning of a file gets a new name for the layout, the block or
the kind of column, and a reader that does not know the name raises an error. A new section alone is not enough, because `carnet.read` skips
the sections that it does not know.

From 1.0 on, every version reads the files of all versions since 1.0.

## Consequences
Whoever stores data with a version before 1.0 should keep the original data, or the version that wrote the files. A file is taken along by
reading it with the old version and writing it with the new one.

The files in `carnet/tests/golden/` stay as tests of what the current version reads. When a layout goes, its files go with it.
