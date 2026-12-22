# Security policy

## Reporting a problem

If you find a security issue in a script or in advice that a skill gives,
please report it privately through
[GitHub private vulnerability reporting](https://github.com/Claniel/fix-flaky-tests/security/advisories/new).
Please do not open a public issue for it. You should get an answer within a week.

## What the scripts do

* They start the test command that you give them, many times, with changed
  environment variables. They have the same rights as that command. Do not run
  them on code that you would not run by hand.
* They write only to a temporary folder and to the file named with `--save`.
  Your tests may write more.
* `ci_flakes.py` reads runs, jobs and logs from the GitHub API. It takes the
  token from `GITHUB_TOKEN`, `GH_TOKEN` or `gh auth token`, sends it only to the API
  address, and never prints it. GitHub redirects log downloads to a storage
  host, and the token is not sent there.
* No other script opens a network connection. Nothing is sent to the author.
* The workflow files for pull requests ask for `contents: read` only and use no
  secrets, so they are safe for pull requests from forks.
