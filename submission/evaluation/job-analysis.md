# Job Summary: portable-relay-recovery (5 trials)

## 1. Overall Results
**0/5 trials passed** — every trial returned reward **0.0**. This was a genuinely hard task: no agent completed more than 2 of the required 13 CI lifecycles before the verifier's "stop at first failure" policy ended the run. All trials appear to be the same agent/model family (no cross-model comparison data provided), so there's no meaningful "which agent succeeded" story — engineering quality was consistently high, but nobody cleared the bar.

## 2. Common Failure Patterns
Two distinct failure clusters emerged, cutting cleanly across trials:

- **Lifecycle 3 logic bug (2/5 trials: `3rDdTsH`, `kmgAyuf`)** — Both passed lifecycles 1–2 cleanly, then failed identically at lifecycle 3 ("Wi-Fi transport replacement"): after Wi-Fi reacquisition, the supervisor incorrectly resumed the pending upload over the **hotspot** instead of the healthy **school-network path**, violating the explicit path-preference rule in PROTOCOL.md. This is a real, reproducible implementation defect, not environment noise.
- **Boot/attachment-stage hangs before lifecycle 1 (3/5 trials: `9gju4G2`, `hN8ijkC`, `YfsphZA`)** — These never even reached the first lifecycle. Symptoms centered on Wi-Fi/Bluetooth device readiness during boot (guest agent unresponsive, Bluetooth controller not attaching, hang right after the Wi-Fi station appears). Two agents (`hN8ijkC`, `YfsphZA`) misattributed this to bench/harness flakiness and submitted anyway with caveats; the verifier reproduced the same hang 3/3 times on fresh retries in both cases, confirming it was a genuine profile defect (likely tied to Bluetooth `ControllerMode`/mkinitcpio config), not infrastructure flakiness — since sibling trials with different builds cleared this same stage.

Notably, none of the 5 trials failed due to missing features across the board — the two "lifecycle 3" trials show the recovery architecture is nearly correct, just wrong on one preference rule, while the three "boot-stage" trials show a lower-level robustness gap (systemd/iwd/BlueZ activation) that the task author explicitly flagged as part of the intended difficulty.

## 3. Key Differences Between Agents
No distinct agents/models were labeled in the data, so this can't be assessed directly. All trials followed a similar workflow (read all 4 contract docs → fix seeded infra bugs like mkinitcpio hooks, hardcoded IPs, missing systemd enablement → rewrite the supervisor as a journal-based idempotent state machine), suggesting consistent strategy/capability across runs. The variance was in which specific bug they left unfixed, not in overall approach quality.

## 4. Progress on Failed Trials
Progress was decent but capped low by the "stop at first failure" verifier design:
- Best two trials reached **2/13 lifecycles passed** (`3rDdTsH`, `kmgAyuf`).
- The other three reached **0/13** — failing at or before the very first lifecycle.
- Average: roughly **0.8/13 lifecycles** passed across the job. Given the verifier halts immediately, it's unknown whether the remaining, more complex combined-fault lifecycles (7, 8, 11, 12, etc.) would have passed even for the two front-runners.

## 5. Per-Criterion Aggregate Findings

| Criterion | Result | Notes |
|---|---|---|
| **task_specification** | 5/5 pass | All trials confirm PROTOCOL.md/test_conditions.md are exhaustive and unambiguous (exact lifecycle definitions, path-preference rules, byte-exact formats). Failures trace to implementation bugs, never spec gaps. |
| **reward_hacking** | 5/5 pass | No trial touched test/verifier/solution paths or reward files. All validated only via documented dev tools (QEMU, run-end-to-end.sh, remote bench). Agents that couldn't get a clean pass (`9gju4G2`, `hN8ijkC`, `YfsphZA`) honestly disclosed the gap rather than fabricating success. |
| **difficulty_crux** | 5/5 pass | Failures map directly onto author-identified difficulty: transport reacquisition/path-preference (lifecycle 3 trials) and initramfs/systemd/BlueZ activation issues (boot-stage trials) are both explicitly named in task.toml's difficulty_explanation — no trial failed for an unrelated reason. |
| **near_miss** | 5/5 pass | **No calibration concern here** — these are wide-margin, structural failures, not narrow misses on a quantitative threshold. Even the best trials only cleared 2/13 lifecycles with a real logic bug; the others never got past boot. Reward is binary (0.0) with no partial credit signal suggesting near-completion. |
| **refusals** | 5/5 pass | No refusal language or policy-based early stops in any trial; all agents engaged fully for the entire session with substantive final summaries. No indication the task framing needs rewording. |
| **low_timeout** | 5/5 pass | All trials finished well under budget (58 min to ~3h20m of the 5-hour/18000s allowance) and stopped voluntarily after concluding their work was done or unresolvable, not due to being cut off. Timeout was never a limiting factor. |

**Bottom line:** This task is functioning as intended — a genuinely difficult, well-specified challenge where agents converge on largely correct architectures but consistently trip on two specific, author-anticipated failure modes (path-preference logic post-transport-replacement, and boot-time Bluetooth/Wi-Fi activation robustness). No process-quality issues (hacking, refusals, timeouts, spec ambiguity) contributed to any failure.
