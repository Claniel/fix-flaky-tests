# Changelog

All notable changes to this project are listed here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and versions follow
[Semantic Versioning](https://semver.org/).

## [1.0.0] - 2026-12-22

First release, with five skills.

### Added

- `find-flaky-tests`: runs any test command many times while test order, random
  seed, hash seed, time zone, date, network, CPU speed and parallel copies
  change, and prints the failure rate of every test with its 95% range.
- `flaky-test-root-cause`: pins all of these conditions, lets go of one at a
  time and names the cause, including the test that changes the state of another.
- `fix-flaky-test`: before and after code for the usual causes in pytest, Jest,
  Vitest, Playwright, JUnit, Go and Rust, and a script that flags sleeps,
  retries, skips and removed assertions in a diff.
- `prove-flaky-fix`: number of green runs needed, Fisher's exact test before and
  after, and the same failing conditions on the fixed code.
- `flaky-tests-in-ci`: tests that failed and then passed on the same commit in
  GitHub Actions, and a workflow that stresses changed tests in pull requests.
- Example projects with planted flaky tests for pytest, Jest, Vitest,
  Playwright, JUnit, Go and Rust. CI checks that the scripts find every one, name
  the right cause, leave the healthy tests alone and accept the fixed versions.
- Claude Code plugin marketplace, and install support for Codex, Cursor,
  Gemini CLI and other Agent Skills tools.

[1.0.0]: https://github.com/Claniel/fix-flaky-tests/releases/tag/v1.0.0
