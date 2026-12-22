// Vitest reporter used by the fix-flaky-tests scripts. The built in JSON report
// lists tests as they are written in the file. This one records the order in
// which they really ran, which is needed to find order dependent tests.
import fs from "node:fs";

export default class FlakyProbeReporter {
  rows = [];

  onTestCaseResult(test) {
    const info = test.diagnostic();
    if (info) this.rows.push({ file: test.module.moduleId, name: test.fullName, start: info.startTime });
  }

  onTestRunEnd() {
    if (process.env.FLAKY_PROBE_OUT) fs.writeFileSync(process.env.FLAKY_PROBE_OUT, JSON.stringify(this.rows));
  }
}
