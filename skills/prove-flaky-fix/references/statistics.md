# The statistics in plain words

## Why three green runs are not enough

Think of a die. If somebody claims "this die has no six", three throws without
a six do not prove it: that happens in 58% of the cases with a normal die. After
26 throws without a six it is below 1%. A flaky test is the same. The failure
rate is the size of the six.

* chance that a test with failure rate `p` passes `n` times: `(1 - p)^n`
* runs needed to be `c` sure: `n = log(1 - c) / log(1 - p)`, rounded up

A useful rule without a calculator: after `n` green runs a failure rate above
`3 / n` is ruled out with 95% certainty. 30 green runs rule out more than 10%, 300
green runs rule out more than 1%. This is called the rule of three.

## Why the script often asks for more runs than the formula

The formula needs the true failure rate. You only have a sample. If the test
failed 1 of 10 times, the true rate can be anything from 0.3% to 45%. Fisher's exact test
does not need the true rate. It only uses the four numbers you have:

| | Failed | Passed |
|---|---|---|
| Before | 3 | 47 |
| After | 0 | 179 |

If the fix changed nothing, the 3 failures were spread by chance over all 229
runs. The chance that all three land in the first 50 is
`(50 x 49 x 48) / (229 x 228 x 227) = 0.99%`. That is below 1%, so luck is not a
good explanation any more.

The script takes the larger of both numbers.

| Before the fix | Green runs needed for 99% |
|----------------|---------------------------|
| 10 of 10 | 3 |
| 8 of 10 | 5 |
| 5 of 10 | 12 |
| 10 of 50 | 27 |
| 3 of 50 | 179 |
| 1 of 50 | 4,950 |

The last line shows why one lucky failure is a bad start. Do not run 4,950
times. Find the condition that makes it fail more often.

## What the numbers do not say

* The proof is about the conditions of the runs. If a second cause needs another
  condition (another time zone, a slower machine), the proof does not cover it.
* The runs must be independent. If the first run leaves a file behind that
  changes the next runs, count again after a clean start.
* 99% sure means that 1 of 100 useless fixes would still pass this check. Use
  `--confidence 99.9` for a test that blocks releases.
* With many tests at once, small chances add up. The verdict is for each test,
  not for the whole list.

## Sentences for the pull request

> `test_default_discount` failed because `test_admin_can_raise_the_discount`
> leaves `settings["discount"]` changed. With order seed 4 it failed 10 of 10
> times before this change and 0 of 20 times after it. 30 more runs with random
> order, time zones and a slow machine show no failure.

If you could not reproduce it, say so:

> I could not make this test fail in 200 runs, so a failure rate above 1.5% is
> ruled out on my side. This change removes the fixed port, which is one
> possible reason. Please watch the next CI runs.
