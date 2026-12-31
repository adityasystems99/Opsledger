# Evaluation record

All runs below are on 31 December 2026 against `openai/gpt-oss-120b` on Groq, except where
noted. The three `live-run-*.md` files are the harness reports, unedited.

| Run | Cases | Result |
|---|---|---|
| Live 1 | all 15 mandatory, 5 data checks | 12 passed, 3 errored; data checks 5/5 |
| Live 2 (after the first fix attempt) | TC-3, CH-1, CH-3 | CH-3 passed; TC-3 and CH-1 errored |
| Live 3 (after the second fix) | TC-3, CH-1 | both passed |

So each of the 15 has passed live, but **not in one run of the final code**: the daily limit
of 100 requests did not allow a second full run.

## Failure 1: a plain return request was not quoted (CH-1, CH-3, TC-3)

- **Observed:** for "Please return everything on ORD-CHAOS-503" the agent asked "What
  happened with it?" instead of quoting.
- **Root cause:** the model returned `reason: null`. The extraction prompt told it to use
  null when no reason was stated. The offline interpreter reads "return" as a change of
  mind, so the deterministic evaluations could not show this.
- **First fix, which did not work:** a sentence added to the prompt. The model still returned
  null (run 2).
- **Fix:** when the model gives no reason, the same keyword rules as the offline interpreter
  fill it in. They never replace a reason already given
  (`_with_stated_reason` in `app/agent/orchestrator.py`).
- **Regression test:** `test_a_plain_return_is_quoted_when_the_model_gives_no_reason`.

## Failure 2: a changed request still quoted the dropped item (TC-3)

- **Observed:** after "Actually, keep the kettle. Return the bedsheet set instead." the quote
  covered the kettle and the bedsheet, ₹3,112.70 instead of ₹1,579.88.
- **Root cause:** the planning step received the item words of both turns with only a general
  rule that later words override earlier ones, which was not enough to drop the replaced item.
  It followed failure 1, which left the first turn unquoted. A reviewer would still have had
  to approve it, so no money moved.
- **Fix:** the extraction prompt now lists only what the customer wants refunded now, and the
  planning prompt says a later replacement supersedes earlier items
  (`app/agent/groq.py`).
- **Verification:** TC-3 in run 3. No offline test can catch this, because the fault is in
  the model's reading; only a live run can.

## An earlier failure in the deterministic evaluations (CH-2)

When the runners were first written, CH-2 failed: after a lost refund reply, the customer's
status answer neither said the refund had not failed nor cited POL-08-2.2 and POL-09-2.2.
The agent was fixed in commit `b718c0f`. That failing run's report was not kept.
