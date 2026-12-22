# Quarantine: when a flaky test cannot be fixed today

Quarantine means that the test still runs and is still counted, but it does
not block other people. It is not the same as a skip. It needs four things:

1. **An issue** with the failure message, the failure rate and the cause so far.
2. **An owner** and **a date**. After that date the test is fixed or deleted.
3. **A job that still runs it**, so you see when it gets worse or stops failing.
4. **A limit**. If more than a few tests are in quarantine, stop adding features
   and fix them.

Do not put a test in quarantine if it guards money, data, security or a release.
In that case fix it now or block the release.

| Tool | Mark the test | Blocking job | Extra job, allowed to fail |
|------|---------------|--------------|----------------------------|
| pytest | `@pytest.mark.quarantine` (register the marker in the config) | `pytest -m "not quarantine"` | `pytest -m quarantine` |
| Jest | file name `*.quarantine.test.js` | `jest --testPathIgnorePatterns quarantine` | `jest quarantine` |
| Vitest | file name `*.quarantine.test.ts` | `vitest run --exclude '**/*.quarantine.test.ts'` | `vitest run quarantine` |
| Playwright | tag `@quarantine` in `test("...", { tag: "@quarantine" }, ...)` | `playwright test --grep-invert @quarantine` | `playwright test --grep @quarantine` |
| JUnit | `@Tag("quarantine")` | `mvn test -DexcludedGroups=quarantine` | `mvn test -Dgroups=quarantine` |
| Go | `if os.Getenv("QUARANTINE") == "" { t.Skip("issue #123") }` | `go test ./...` | `QUARANTINE=1 go test ./...` |
| Rust | `#[ignore = "flaky, issue #123"]` | `cargo test` | `cargo test -- --ignored` |

A GitHub Actions job for the second part:

```yaml
quarantine:
  runs-on: ubuntu-latest
  continue-on-error: true
  steps:
    - uses: actions/checkout@v7
    - run: pytest -m quarantine
```

## Retries

If a team decides to use retries for a while, keep them visible:

* Playwright: `retries` together with `--fail-on-flaky-tests` in a nightly job.
* Maven Surefire: `-Dsurefire.rerunFailingTestsCount=1`. The report marks them as
  `flakyFailure`.
* cargo-nextest: `--retries 1` prints `FLAKY` in the summary.
* Everywhere: list them once a week with the skill `flaky-tests-in-ci`.
