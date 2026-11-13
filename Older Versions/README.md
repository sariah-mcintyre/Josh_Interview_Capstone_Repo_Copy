# Older Versions

This folder keeps a copy of each version of the MicroPDV Auto Alignment program, listed in order from oldest to newest. Use it to look back at (or run) the program as it was at an earlier point.

The current work lives in the `MicroPDV Auto Alignment` folder, not here. Treat these copies as read-only snapshots and don't edit them.

## Versions

| Version | Obsoletion | What's in it |
|---------|------|--------------|
| R1.0 | 10/22/2026 | First working version, made soon after the initial Claude prompt. |
| R1.1 | 11/13/2026 | New features and bug fixes from Luke and Josh through 11/13/2026. |

Each version is in a folder named after its version number (`R1.0`, `R1.1`, ...) and is also tagged in git with the same name. A tag is a permanent bookmark on one commit, so `git checkout R1.0` brings back that exact code.

## Adding a new version

1. On your branch, run `git merge origin/main` so it is up to date.
2. Copy the program into a new folder here (example for `R1.2`). Use this command instead of copying by hand, so local files like logs and personal settings don't come along:
   `git read-tree --prefix="Older Versions/R1.2/" -u "HEAD:MicroPDV Auto Alignment"`
3. Add a row to the table above with the version, date, and a short summary, then commit.
4. Merge your branch into `main` with a pull request ("Create a merge commit", not squash).
5. Tag the result: run `git fetch`, then `git tag -a R1.2 origin/main -m "R1.2"`, then `git push origin R1.2`.
