# Changelog

All notable changes to BOOTH are documented here. Versions are MAJOR.MINOR.PATCH.
While BOOTH is below 1.0, a patch release may add a feature or change a default.
Every behaviour change is listed under "Changed", and a breaking one is marked BREAKING.
Contributors are credited in the release their work shipped in.

## [Unreleased]

### Changed
- The default parser no longer accepts a nested object when the outer object fails to decode (trailing comma, Python's `False`, truncated reply): it skips to the broken object's closing brace, ignoring braces inside strings, and stops scanning if the object never closes, so an earlier complete object is still used. A stray `{"` in prose now fails the reply and triggers a retry. The 256 failed-decode cap, duplicate-key rejection and "last valid object wins" are unchanged; four decode-cap tests now use closed bad objects. TUTORIAL §3.8 and TROUBLESHOOTING entry 16. (#119)
### Added
- `BoothResult.explain()` now includes ordered attempt-failure counts and the recorded `detail`, escaped with `repr()` and truncated after 200 characters. Its docstring warns that detail may contain sensitive text, including parts of an answer or request. Decision logic and existing status/method/score fields are unchanged. (#118)

### Fixed
- A non-string `call_fn` return whose `repr()` raises (for example an object with a broken `__repr__` or an integer beyond Python's decimal display limit) crashed `check()` and `acheck()` with that exception instead of recording a failed attempt. The attempt's `raw_text` now falls back to `<unrepresentable value>` and the existing call-failure contract (`UNCERTAIN`, `call_failed=True`, `parse_failure`) applies. Regression tests cover both entry points, retry recovery, and unchanged ordinary `repr()` output. Thanks @SchlangeGoto. (#113)
- A lone surrogate in interpretations or chosen_interpretation is now a parse failure, as it already was for answer. Thanks @raghav8218. (#105, #106)
- A custom `parse_fn` could raise while formatting invalid `ambiguous` or `confidence` values in a parse error, for example an integer beyond Python's decimal display limit or a list containing one. Diagnostic formatting now falls back to a short placeholder if `repr()` raises, preserving the failed attempt and normal retry handling. Regression tests cover both `check()` and `acheck()`, with and without retries, and unchanged ordinary diagnostics. (#102)
- A custom `parse_fn` returning an excessively large integer, deeply nested value, or another unstringifiable value in `interpretations` or `chosen_interpretation` could raise out of `check()` and `acheck()`. These conversion failures now produce a failed parse attempt with an error naming the affected field and normal retry handling; values are not silently dropped. Regression tests cover both entry points, retries, and unchanged valid conversion. (#99)
- **A scalar comparator returning an integer too large for float now gives `UNCERTAIN` with `INVALID_SCORE` instead of raising `OverflowError`.** The diagnostic does not format the overflowing value, which could itself fail for very large integers. Regression tests cover positive and negative oversized integers, including integers exceeding Python's default display limit, and preserve ordinary score behavior. Thanks @gavloz-dev. (#98)
- An `answer` containing a lone surrogate (for example the JSON escape `\ud800`) was marked `ACCEPTED` although it cannot be encoded as UTF-8. It is now a parse failure for that attempt (`parse_ok=False`, error `'answer' contains characters that cannot be encoded as UTF-8`), so normal retry rules apply and a run with no good attempt is `UNCERTAIN`. A valid escaped pair such as `\ud83d\ude00` is still accepted. Covers the default parser, `parse_fn`, `check()` and `acheck()`. Thanks @abdelrahmanwesamgad. (#88, #89)
- **Coroutines returned by `call_fn` are now closed instead of leaking an unawaited-coroutine warning.** A synchronous wrapper around an async `call_fn` passed to `check()` — or an async wrapper in `acheck()` that returns an inner coroutine — is still recorded as a failed attempt (`call_failed=True`, `parse_failure`, `call_fn returned coroutine, expected str`) with the same `UNCERTAIN` result. Before, both emitted `RuntimeWarning: coroutine '...' was never awaited` when the coroutine was collected. Regression tests cover both entry points. Thanks @SchlangeGoto. (#95)
- **A coroutine returned by an `on_attempt` callback is now closed and rejected with `TypeError`.** This covers a sync wrapper around an async callback in `check()` and `acheck()`, and an async callback in `acheck()` that returns an inner coroutine. Before, the coroutine was discarded, its body never ran, and Python emitted `RuntimeWarning: coroutine '...' was never awaited`. Real `async def` callbacks passed to `acheck()` are still awaited, and sync callbacks behave as before. Regression tests cover both entry points. Thanks @SchlangeGoto. (#96, #97)
- An exception raised by `compare_fn`, `call_fn`, `validator` or `parse_fn` could escape from `check_with_evidence()`, `check()` and `acheck()` if its own `str()` raised, for example `ValueError(10**5000)`. So could a non-numeric `compare_fn` result whose `repr()` raised, such as a list holding that integer. Both now give the documented failure (`COMPARE_FAILED`, `INVALID_SCORE`, or a failed attempt with normal retry handling), with `<unrepresentable value>` in the diagnostic. New `tests/test_unrepresentable_callback_failures.py` covers every callback and unchanged ordinary diagnostics. Thanks @leofdezzz. (#115)

### Added
- `check_with_evidence()` accepts a rich comparator dictionary with `support`, `contradiction`, and optional `neutral` scores. The keyword-only `contradiction_threshold=` defaults to `0.7`; contradiction takes precedence over support, all-neutral results are `UNCERTAIN`, and `BoothResult` exposes `evidence_contradiction` and the applied `contradiction_threshold`. Existing bool/float comparator behaviour is unchanged. Thanks @faatimamir. (#61, #86)
- New evidence reasons: `EVIDENCE_CONTRADICTS` (`BLOCKED`) and `INSUFFICIENT_SUPPORT` (`UNCERTAIN`). (#61)
- Confidence Threshold field on `BoothResult`: Adds a new optional `confidence_threshold` field to record the confidence threshold used by `check()` and `acheck()`, including for `UNCERTAIN` and `AMBIGUOUS` results. This field remains `None` for results returned by `check_with_evidence()`, and for manually constructed `BoothResult` instances. It is included in `to_dict()`. Thanks @YashK2803. (#92, #94)
- `BoothResult.explain()` returns a single-line, human-readable summary of a result using its stored fields: `status`, `method`, `reason` (when set), and the applicable score(s) and threshold(s) (`confidence`, `evidence_agreement`, and `evidence_contradiction`). Numbers are printed as stored without rounding, evidence results do not duplicate their score as `confidence`, boolean comparators omit (`threshold=...`), and `answer`, `raw_text`, `detail`, and attempt counts are excluded. The method makes no model or comparator calls, changes no decisions. (#107, #111) Thanks @YashK2803.

### Tests
- Added rich comparator tests for support acceptance, contradiction precedence, separate thresholds, all-neutral evidence, invalid/missing scores, and threshold validation. (#61)
- New `tests/test_v065_call_fn_coroutine.py`: `call_fn` wrappers that return a coroutine close it and emit no unawaited-coroutine warning, while the failed-attempt contract on `check()` and `acheck()` is unchanged.
- New `tests/test_v065_on_attempt_coroutine.py`: `on_attempt` callbacks that return a coroutine close it and raise `TypeError` with no unawaited-coroutine warning, and sync/async callbacks run exactly once, on both `check()` and `acheck()`. (#97)
- New `tests/test_confidence_threshold.py`: `confidence_threshold` on every `check()` and `acheck()` status with default and custom thresholds, `None` on `check_with_evidence()` results and hand-built results, and in `to_dict()`. (#94)
- New `tests/test_lone_surrogate_answer.py`: a lone surrogate in `answer` is a parse failure on the default parser, `parse_fn`, `check()` and `acheck()`, while escaped pairs and non-English text are still accepted. (#89)
- New `tests/test_v065_regressions.py`: the rich comparator thresholds pinned at their exact boundaries, the exact `detail` text, and the dict versus scalar status difference. Closes the two boundary gaps [qikly](https://github.com/gal-a/qikly) found in #86.
- New `tests/test_boothresult_explain.py`: exact-string tests for `BoothResult.explain()` covering `ACCEPTED`, `REPAIRED`, `AMBIGUOUS`, `BLOCKED`, and `UNCERTAIN`; parse, validation, and call failures; float, boolean, and dict comparators; `NO_EVIDENCE` versus `INSUFFICIENT_SUPPORT`; checker failures (`COMPARE_FAILED` and `INVALID_SCORE`); `acheck()`; and manually constructed `BoothResult` instances with no thresholds. (#107, #111)
- CI: the advisory qikly score workflow now uses qikly 0.7.3. Thanks @gal-a. (#114)

### Docs
- Updated TUTORIAL §§7.3–7.8 with the rich comparator return format, score validation, status mapping, and result fields. (#61)
- TUTORIAL §6.1 notes that a coroutine returned by `call_fn` is closed.
- TUTORIAL §6.2 notes that a coroutine returned by `on_attempt` is closed and raises `TypeError`.
- TUTORIAL: finished documenting the rich comparator and `confidence_threshold` (reason codes, result fields, `CompareFn`, quick reference and decision flow). Thanks @Hiue259. (#110, #112)

### Examples
- `examples/YashK2803_audit_record/`: stores `check_with_evidence()` results as audit records with `comparator=` and `evidence_ids=`, using a local Qwen3-4B judge through Hugging Face Transformers, with recorded results for one accepted and one blocked answer. The same model writes and judges the answers, and the judge scored only 1.0 and 0.0, so it shows the record format, not accuracy. Thanks @YashK2803. (#87)

## [v0.6.4] — 2026-12-22 — failed-decode cap, audit metadata and UNCERTAIN detail

### Added
- **Audit metadata on `check_with_evidence()` results.** New optional keyword-only arguments `comparator=` and `evidence_ids=`, and four new `BoothResult` fields: `comparator`, `evidence_threshold`, `evidence_ids` and `evidence_count`. `comparator` defaults to `compare_fn.__name__` (a lambda records `"<lambda>"`, so pass `comparator=` for a readable name). `evidence_threshold` is the threshold applied to a numeric score, and `None` for a boolean result and on every error path. `evidence_ids` must be a sequence of strings with the same length as the evidence: a bare `str`, `bytes` or `bytearray`, or a non-string item, raises `TypeError`, and a length mismatch raises `ValueError`, both before `compare_fn` runs. Thanks @k9ddo. (#62, #69)

### Changed
- **`UNCERTAIN` results from `check()` and `acheck()` now say why in `detail`.** The final attempt's failure is copied into `BoothResult.detail`: the parse or call error, the validator's message, or `confidence X below threshold Y` when the last answer parsed and validated but scored too low. Before, `reason` and `detail` were both `None` and the failure was only visible in `result.attempts[-1].error`. `reason` stays `None` on `check()`/`acheck()` results, since the reason codes belong to `check_with_evidence()`, and accepted results keep `detail=None`. Thanks @nosmile99. (#82, #83)
- **A parse failure stopped by the failed-decode cap now says so.** When the 256-attempt cap stops the scan and no valid object was found before it, `attempt.error` reads `JSON scan stopped after 256 failed decode attempts`, instead of the generic no-candidate message or the error of the last invalid object the scan reached. A valid object found before the cap is still used, and every other parse error is unchanged. Thanks @nosmile99. (#70, #72)
- **`check_with_evidence()` now type-checks `comparator=` and checks `evidence_ids` on the empty-answer path too.** A `comparator=` that is not a `str` or `None` raises `TypeError` instead of being stored as given, and an `evidence_ids` list whose length does not match the evidence raises `ValueError` when the answer is empty, as it already did for a non-empty answer. Thanks @2389400626lh-ops. (#71, #74)
- `BoothResult.to_dict()` now includes `comparator`, `evidence_threshold`, `evidence_ids` and `evidence_count`. All four are `None` for `check()` and `acheck()` results. (#62, #69)
- **The parser skips `{` characters that cannot start a JSON object, and stops after 256 failed decode attempts per reply.** A `{` that is not followed by `"` or `}` (after JSON whitespace) is skipped without a decode attempt, and scanning stops after 256 failed `raw_decode` calls. Before, a long unterminated string containing many `{` took seconds to parse, because every `{` cost a failed decode whose price grew with its position in the text. That reply now takes one decode call. A reply with 256 or more failed decode attempts before its real JSON object is now a parse failure instead of a full scan. Thanks @Hiue259. (#65, #67)
- Known limit: the cap counts failed decodes, not the work each one does. A reply built so that every one of the 256 allowed decodes reads to the end of the text (about 255 nested openers followed by a long valid-looking tail) still took about 1.7 s at the default 262,144-character limit in one measurement, against about 10 s for the unterminated-string reply before the fix. It may be revisited in a later release.
- **Non-collection `evidence` on the empty-answer path counts as length 0.** `check_with_evidence("", 123, ..., evidence_ids=["d1"])` now raises the documented `evidence_ids` length `ValueError` instead of a raw `TypeError` from `len()`. Thanks @dantebo3010. (#76, #77)
- **Non-collection `evidence` on a non-empty answer now raises a clear `TypeError`.** `check_with_evidence("Paris", 5, ...)` raises `TypeError: evidence must be an iterable of strings, not int` before `compare_fn` runs, instead of a raw `TypeError: object of type 'int' has no len()`. `None` still returns `NO_EVIDENCE`, and the empty-answer path is unchanged. Thanks @Krshs90. (#78, #80)

### Docs
- Five behaviours found in a code review of v0.6.3 are now written down: the last valid JSON object wins, including one the model echoes from untrusted text (use `validator=` or `check_with_evidence()` when the model can repeat untrusted text); an exception in `on_attempt` aborts `check()` and `acheck()` after that attempt's model call; evidence elements are not type-checked beyond the outer type and reach `compare_fn` as given; a boolean comparator returning `True` gives `confidence == 1.0`, meaning "the comparator said yes", not a calibrated score; and more than 1,024 unclosed `{` characters fail the nesting guard. TUTORIAL §3.5, §3.8, §6.2, §7.2 and §7.4, and TROUBLESHOOTING entry 14. Thanks @sapeya-dev. (#66, #68)
- TUTORIAL §7: the audit fields and `evidence_ids`. (#69)
- TUTORIAL §3.8 (the stopped-scan error) and §7 (`comparator=` must be a `str` or `None`; the default name is `"<lambda>"` for a lambda and `None` for a `functools.partial` or callable object; `evidence_ids` is checked on the empty-answer path). (#72, #74)
- TUTORIAL: the skipped-brace rule and the current parse-time figures and probe path (§3.8, §3.10), the nesting error text and its `[` counting (§3.8), non-collection evidence (§7.2), the full `check_with_evidence()` signature, `detail` on `UNCERTAIN` results (§7.8, §18) and the v0.6.4 change table. TROUBLESHOOTING entries 1 and 12 and a new entry 15. `detail` notes in README and USECASES. (#82, #83)

### Tests
- New `tests/test_failed_decode_cap.py`: counts decode attempts instead of timing them, for the unterminated-string repro (one call), repeated malformed objects (256 calls), the 255 and 256 boundary, the whitespace and empty-object cases of the opener check, and last-valid-object-wins with stray braces. (#67)
- `tests/test_evidence.py`: two new tests, one for the audit fields (default and explicit `comparator`, threshold, ids, count, `to_dict()`) and one for `evidence_ids` validation on every result path, including generator evidence. (#69)
- `tests/test_failed_decode_cap.py`: one new test pins the stopped-scan message by decode count (at the cap, an invalid object before the cap, a valid object before the cap still accepted, and the unchanged non-cap errors). (#72)
- `tests/test_evidence.py`: one new test for the `comparator=` type check, the default names for a lambda, a `functools.partial` and a callable object, and the `evidence_ids` length check on the empty-answer path. (#74)
- `tests/test_evidence.py`: tests for non-collection evidence on the empty-answer and non-empty paths. (#76, #77, #78, #80)
- New `tests/test_uncertain_detail.py`: `detail` on `UNCERTAIN` results from `check()` and `acheck()`. (#82, #83)
- New `tests/test_v064_qikly_gaps.py`: pins the documented 256 decode cap with literal inputs, and the `ValueError` for empty evidence with non-empty `evidence_ids`, which [qikly](https://github.com/gal-a/qikly) 0.7.0 showed no test checked (thanks @gal-a). With it, qikly plants all 253 possible faults in `core.py` and the suite catches 250.
- New `tests/test_v064_regressions.py`: the `detail` text for every `UNCERTAIN` cause on both entry points, and the non-collection evidence cases, each pinned with literal expected values.

### Examples
- `examples/chavaliadi_fastapi/`: a FastAPI `POST /ask` endpoint that gates a Groq answer with `booth.acheck()`, with recorded results. Thanks @chavaliadi. (#81)
- `examples/Ronak-jain-afk_parse_size/`: the parse size probe now lives here, moved from `benchmarks/`, and its results were re-run after the decode cap. (#54)

## [v0.6.3] — 2026-12-20 — response size cap, bare-string evidence and a parse_fn fix

### Added
- **`max_response_chars=`** (keyword-only) on `check()` and `acheck()`. A reply longer than the limit is a parse failure for that attempt, not an exception: `attempt.error` names the limit and the actual length, `call_failed` stays `False`, and normal retry handling applies. The check runs before the default parser and before `parse_fn`, so neither sees an oversized reply. `attempt.raw_text` keeps a bounded copy (at most the limit plus a short truncation marker), so `to_dict()` does not retain the full reply either. The default is `DEFAULT_MAX_RESPONSE_CHARS` = 262,144 characters (about 256 KiB of ASCII; the limit counts characters, not bytes); pass `None` to disable it. (#54) Reported by Abdullah Naseer (userxnom on DEV); implemented by @Ronak-jain-afk (#58).
- The cap bounds the reply size, not the parse time. On one machine (Python 3.13, unmodified v0.6.2), a 4 MiB reply took about 108 ms for a single huge string field, 130 ms for a long reasoning trace followed by JSON, and 2.2 s for 1,000 unclosed openers near the 1024-level depth guard. At the 262,144-character default those same inputs took about 7 ms, 8 ms, and 190 ms. Another pathological 262 KiB reply, made of repeated 1,000-deep failed objects, still took about 2.4 s, because the parser tries a decode at every `{`. The cap is a ceiling on input size, not a latency guarantee. `examples/Ronak-jain-afk_parse_size/run_example.py` defines these four shapes and prints the timing table. (#54)

### Changed
- The cap is on by default, so a reply over 262,144 characters that used to be parsed is now a parse failure. Pass `max_response_chars=None` for the previous behaviour.
- `check_with_evidence()` now raises `TypeError` when `evidence` is a bare `str`, `bytes` or `bytearray`, which a comparator would otherwise see one character at a time. The message says to wrap it in a list. An empty string is rejected the same way; before, it returned `UNCERTAIN` with `NO_EVIDENCE`. An empty list or tuple behaves as before. Thanks @shivansmh. (#63, #64)

### Fixed
- If a custom `parse_fn` returns a coroutine, `check()` and `acheck()` now close it and report that the parser must be synchronous. This avoids Python's unawaited-coroutine warning while keeping the parse failure. Regression tests cover both entry points. Reported and fixed by @mindlesslyr (#59, #60).

### Tests
- New `tests/test_max_response_chars.py`: the at-limit and over-limit boundaries, the default constant and its public export, `None` disabling the cap, truncation in `Attempt.raw_text` and `to_dict()`, the slight-over-limit case where the full reply is kept, cap-before-`parse_fn`, cap-before-nesting-guard, the retry prompt, invalid argument types, keyword-only enforcement, and `check()`/`acheck()` parity including `acheck()`'s default.
- `tests/test_v058_regressions.py` now passes `max_response_chars=None` in the 50,000-level nesting test, so that test still exercises the depth guard rather than the new size cap.
- New `tests/test_v063_regressions.py`: bare `str`, `bytes`, `bytearray` and empty-string evidence raise `TypeError`, and a list of one string still works. The empty-string case was removed from a parametrized test in `tests/test_v051_regressions.py`, because it now raises instead of returning `NO_EVIDENCE`.
- New `tests/test_v063_qikly_gaps.py`: pins the truncation boundary in `_truncate_raw_text`, which [qikly](https://github.com/gal-a/qikly) 0.7.0 showed no test checked (thanks @gal-a).

### Docs
- TUTORIAL §3.10, the `check()` signature, §22 default constants, the public API exports, the entry-point validation table, and the v0.6.3 change table. TUTORIAL §3.7 (coroutine `parse_fn`) and §7.2 (bare-string evidence). TROUBLESHOOTING entries 12 and 13. USECASES §6 and the README evidence example.
- `examples/Ronak-jain-afk_parse_size/run_example.py`: the reproducible four-shape parser timing probe used for the numbers above.

### Examples
- `examples/KristofersJurevics_MCP_test/`: a plain-Python forwarding simulation that checks evidence before a message is sent on, with its own README and tests (run them directly; they are not in the default test paths). Thanks @KristofersJurevics. (#49, #55)

## [v0.6.2] — 2026-12-10 — duplicate keys, non-finite answers and async validators

- A reply whose top-level JSON object repeats a key (two `confidence` values, say) is now a parse failure with the error `JSON object has duplicate keys: 'confidence'`, instead of silently using the last value. Only the top-level object counts: a repeated key inside a nested value or a string does not trigger it, and `.parsed` is still a plain dict. Prompts are unchanged byte for byte. (#56)
- A non-finite `answer` (`1e400`, `-1e400`, `NaN`, `Infinity`) is rejected instead of being turned into the text `"inf"` or `"nan"`. The string `"inf"` is still ordinary text and still valid. A non-finite `confidence` was already rejected and now has tests.
- An `async def` validator now raises `TypeError` before any model call, in both `check()` and `acheck()`, the same way a non-callable validator does (v0.5.5). Before, it was only caught at run time. The run-time guard stays as a backstop, for example for a lambda that wraps an async function.
- Known limit: if the last object in a reply has a duplicate key, an earlier valid object can still be used (the v0.5.9 last-valid-object rule). A test pins this, and it may be revisited in a later release.
- Tests: new `tests/test_v062_regressions.py` for the three fixes, and `tests/test_v062_qikly_gaps.py`, which pins nine behaviours in the new code that [qikly](https://github.com/gal-a/qikly) 0.7.0 showed no test checked (thanks @gal-a). Three older async-validator tests were updated because that behaviour changed on purpose. 655 tests pass, and qikly 0.7.0 plants all 183 possible faults in `core.py` and the suite catches every one.
- Docs: `TUTORIAL.md` (§3.6, §3.8, §8.1 and the quick reference), `TROUBLESHOOTING.md` (entry 9 extended, new entry 11) and the version lines in `TUTORIAL.md` and `USECASES.md` now describe v0.6.2. The tutorial also says that `answer` is opaque text, so a pre-stringified JSON answer passes through unchanged and needs a validator.
- Thanks to the readers who raised these in the comments on [Why except Exception isn't enough](https://dev.to/vedant_brahmbhatt_7be1822/why-except-exception-isnt-enough-6-ways-llm-output-crashed-my-parser-18fc): Eqvero (eqvero on DEV) for duplicate keys, Ansh (fybyte on DEV) for non-finite answers, chenwinny (chenwinny on DEV) for the upfront async validator check, Raju Dandigam (raju_dandigam on DEV) for the boundary-table test, and Syed Fahad (syedfahads on DEV) for the opaque-answer note. S M Tahosin (smtahosin on DEV) helped settle reject over warn for duplicate keys.
- CI: advisory [qikly](https://github.com/gal-a/qikly) mutation check on pull requests that change Python (#51, #53). Thanks @gal-a.
- Examples: a claim-audit pilot and an OR-claim evidence check, including the case where an NLI comparator missed a supported clause (#57, @camerontjs-dot).

## [v0.6.1] — 2026-12-01 — fixes, tests and examples

- `BoothResult.method` now follows the last parsed attempt's validation result. After a validator rejection and an unparseable retry it reports `"validation"`, not `"confidence"`. (#50, @AlvaroBalbin)
- Tests for four gaps found with qikly's `--score`: case-insensitive `ambiguous` strings, the `max_retries` type check, a parsed object missing `answer` or `confidence`, and the JSON nesting depth counter. (@gal-a, qikly)
- Examples: Qwen3 8B results; `run_example.py` records interpretations, truncated replies and an optional `--think`. (#48, @Rishu026)
- Docs: benchmark figures in README and TROUBLESHOOTING updated to match the Qwen runs.


## [v0.6.0] — 2026-11-23 — control the prompt suffix

You can now replace the output instructions BOOTH appends to your prompt. The default prompt and default behaviour are unchanged, byte for byte.

### Added
- **`suffix=`** (keyword-only) on `check()` and `acheck()`. It replaces the whole default suffix and is used verbatim, so include your own leading newline. It must be a non-empty `str` (`TypeError` or `ValueError` otherwise), and it is checked before any model call. The same suffix is sent on the first call and on every retry: low confidence, parse failure, validation failure and a failed call.
- **`DEFAULT_SUFFIX`**: the current default prompt, now public. **`REASONING_SUFFIX`**: the same JSON schema, but the model may work the question out first as long as the JSON object comes last. Both are exported from `booth`. `_CONFIDENCE_SUFFIX` stays as an alias.
- **`Attempt.pre_json_text`**: the text before the JSON object the parser selected, stripped (`""` if the object starts the reply). `None` when the parse failed or a custom `parse_fn` was used. It also appears in `to_dict()`.

### Changed
- **The validator now runs on ambiguous attempts too.** Before, `passed_validation` was always `True` on an ambiguous attempt because the validator never ran. Now it is honest. The result is still `AMBIGUOUS`, `ok` is still `False`, and nothing is retried. **Code that relied on the validator being skipped for ambiguous attempts will now see it called.**
- **The parse-failure retry wording depends on the suffix.** With the default suffix it is the exact 0.5.x text. With any other suffix it no longer says "no commentary before or after it", which would contradict a suffix that asks for reasoning.

### Why
On GSM8K, Qwen 7B scored 97.5% plain but 35.0% under the JSON-only prompt, and recovered to 92.5% when given room to reason (`examples/Vedantgitbot_latency_accuracy/`). Gemma 3 12B did not show the same collapse (#38). `suffix=` makes the prompt a choice instead of a fixed cost.

### Tests
- New `tests/test_v060_suffix.py`: default prompts pinned byte for byte, `check()`/`acheck()` parity, custom suffix on every retry type, validator on ambiguous attempts, `pre_json_text`, and long-reply parsing.
- The two validator tests that pinned "never runs on an ambiguous attempt" were renamed and updated because the behaviour changed on purpose. 527 tests pass.

### Internal
- `_iter_top_level_objects_with_pos` added; `_iter_top_level_objects` kept as a wrapper. The prompt builders take an optional `suffix` argument.

### Docs
- TUTORIAL: suffix, templates and the ambiguous-attempt behaviour.

### Credits
@camerontjs-dot (Gemma 3 12B replication #38, numeric comparison #39, format limits #40), @gal-a (edge-case tests #42, #43, #45, and the [qikly](https://github.com/gal-a/qikly) mutation-testing runs that found the gaps), @rk042 (calibration example #37, scope feedback in Discussion #34).

## [v0.5.9] — 2026-11-13 — parser: last valid top-level JSON object wins

- The last valid top-level JSON object is used, not the first. Nested objects are never candidates. Parse errors describe the last object.
- Internal: `_iter_raw_decoded_objects` is now `_iter_top_level_objects`; `_JSON_RE` and `_try_json` removed.
- Docs: TUTORIAL §3.8 (parser rules), TROUBLESHOOTING entry 10, README Featured section.
- Example: `examples/Vedantgitbot_latency_accuracy/` (plain vs BOOTH, with a reasoning-room arm).
- Credits: @rk042 (parser regression tests, #35).

## [v0.5.8] — 2026-11-01 — malformed model output no longer crashes

- Malformed numbers, oversized integers and JSON nested deeper than 1024 levels now give an ordinary parse-failure attempt instead of raising. Fixes #30.
- Examples: Ollama Qwen 3B (#27) and independent sample agreement (#29).
- Credits: @Kaan081 (fix, #31), @rk042 (examples).

## [v0.5.7] — 2026-10-29 — `parse_fn`

- `parse_fn=` on `check()`/`acheck()`: a synchronous hook for provider-specific structured output. Its result goes through the normal validation, retry and `BoothResult` pipeline. Fixes #6.
- CI: mypy job against the Python 3.9 target (`typecheck` extra).
- Credits: @rk042 (#25, #26).

## [v0.5.6] — 2026-10-20 — type hint and docs

- `evidence` is now typed `Iterable[str]` (generators were already accepted). No runtime change.
- README links made absolute for PyPI; leftover dev comments removed.

## [v0.5.5] — 2026-10-20 — evidence iterators, validator check, CI

- `check_with_evidence()` converts one-shot iterators to a list once, so empty generators hit `NO_EVIDENCE` and `compare_fn` can't exhaust the input.
- A non-callable `validator` now raises `TypeError` upfront, before any model call. Before, it burned every retry and returned `UNCERTAIN`.
- CI matrix covers Python 3.9–3.15.
- Examples: `compare_fn` NLI comparison (#23), LangChain + FLAN-T5 (#22). TROUBLESHOOTING (#14).
- Credits: @camerontjs-dot (#23), @Harithalakshmikt (#22), @AkashGoswamy (TROUBLESHOOTING, #14).

## [v0.5.4] — 2026-10-08 — `call_failed`

- `Attempt.call_failed` and `BoothResult.call_failed` tell a failed `call_fn` (bad key, network, quota) apart from a model that answered badly. `status` and `method` are unchanged. Reported in #9.
- After a failed call, the retry re-sends the original prompt instead of "could not be parsed".
- `py.typed` marker (PEP 561). Credit: @AK-Lmn (#16).

## [v0.5.3] — 2026-10-05

- `on_attempt` is validated as callable upfront. SPDX license metadata; setuptools >= 77.
- Examples and docs: README overhaul (#7, @sohanpal17), Gemini (#8, @AkashGoswamy), Ollama (#10, @Maintythehuman; #13, @sohanpal17), Anthropic (#11, @opencode13241-eng).

## [v0.5.2] — 2026-09-27

- `check_with_evidence()`: whitespace-only answers give `answer=None`; a boolean `compare_fn` rejection gets an accurate `detail`.
- `check()`/`acheck()` raise a clear `TypeError` for a non-`str` prompt or non-callable `call_fn`.

## [v0.5.1] — 2026-09-25

- `BoothResult.reason`, `.detail` and `.checker_failed` on `check_with_evidence()` results, with five reason codes (`EMPTY_ANSWER`, `NO_EVIDENCE`, `COMPARE_FAILED`, `INVALID_SCORE`, `EVIDENCE_DISAGREES`).

## [v0.5.0] — 2026-09-22

- `BoothResult.unwrap()`, `unwrap_or()` and `BoothRejected`. Development Status moves to Beta.
- Added the `examples/` directory (Groq example first), plus CODE_OF_CONDUCT, CONTRIBUTING, SECURITY and issue/PR templates.

## [v0.4.9] — 2026-09-18

- Empty answers are rejected (except when ambiguous). A valid JSON object inside prose is recovered even when its answer contains braces. Numeric and boolean answers are coerced to strings.
- `check_with_evidence()` handles a non-str answer, numpy evidence and an async `compare_fn` cleanly. `evidence_threshold` is type-checked. Every parse failure records `Attempt.error`.

## [v0.4.8] — 2026-09-13 — BREAKING

- **`VERIFIED` renamed to `ACCEPTED`**, with no alias. The status string changed too.
- `check()` rejects an async `call_fn`; a non-string `call_fn` return becomes a failed attempt; non-int `max_retries` raises; a dict/list `answer` is rejected instead of stringified.

## [v0.4.7] — 2026-09-10

- Async `on_attempt` detection fixed (objects with `async def __call__`). Added `BoothResult.to_dict()`.

## [v0.4.6] — 2026-09-07

- `acheck()` accepts objects with `async def __call__`. An async `validator` no longer leaks a "never awaited" warning.

## [v0.4.5] — 2026-09-05

- `numpy.bool_` recognised in `check_with_evidence()` and across numpy 1.x/2.x. Whitespace-only answers no longer reach `compare_fn`.

## [v0.4.4] — 2026-09-01

- A boolean `confidence` is rejected (it used to become 1.0). `ambiguous: "false"` is no longer read as true. `ValidatorFn` exported. Falsy `chosen_interpretation` values kept. Validators may return `(True, None)` or a list.

## [v0.4.3] — 2026-08-29

- `Attempt.parsed` and `BoothResult.parsed`: the model's JSON exactly as parsed, before coercion.

## [v0.4.2] — 2026-08-26

- `validator=` on `check()`/`acheck()`, with its own retry prompt and `method == "validation"`. `Attempt.passed_validation` and `validation_error`. GitHub Actions CI added.

## [v0.4.1] — 2026-08-24

- `BoothResult.method` (`"ambiguity"`, `"evidence"`, `"parse_failure"`, `"confidence"`).

## [v0.4.0] — 2026-08-23

- `check_with_evidence()` and the `BLOCKED` status: checks an answer against caller-supplied evidence with a caller-supplied `compare_fn`. No LLM or network calls.

## [v0.3.1] — 2026-08-23

- Distinct retry prompt for unparseable replies; `BoothResult.all_parse_failed`.

## [v0.3.0] — 2026-08-23

- `acheck()`, the async twin of `check()`, sharing one decision step.

## [v0.2.0] — 2026-08-22

- Ambiguity detection and the `AMBIGUOUS` status (never retried). PyPI package renamed `boothpy`. Added TUTORIAL.md.

## [v0.1.0] — 2026-08-22

- Initial release: `check()` with self-reported confidence and a reconsideration retry.

[Unreleased]: https://github.com/Vedantgitbot/booth/compare/v0.6.4...HEAD
[v0.6.4]: https://github.com/Vedantgitbot/booth/releases/tag/v0.6.4
[v0.6.3]: https://github.com/Vedantgitbot/booth/releases/tag/v0.6.3
[v0.6.2]: https://github.com/Vedantgitbot/booth/releases/tag/v0.6.2
[v0.6.1]: https://github.com/Vedantgitbot/booth/releases/tag/v0.6.1
[v0.6.0]: https://github.com/Vedantgitbot/booth/releases/tag/v0.6.0
[v0.5.9]: https://github.com/Vedantgitbot/booth/releases/tag/v0.5.9
[v0.5.8]: https://github.com/Vedantgitbot/booth/releases/tag/v0.5.8
[v0.5.7]: https://github.com/Vedantgitbot/booth/releases/tag/v0.5.7
[v0.5.6]: https://github.com/Vedantgitbot/booth/releases/tag/v0.5.6
[v0.5.5]: https://github.com/Vedantgitbot/booth/releases/tag/v0.5.5
[v0.5.4]: https://github.com/Vedantgitbot/booth/releases/tag/v0.5.4
[v0.5.3]: https://github.com/Vedantgitbot/booth/releases/tag/v0.5.3
[v0.5.2]: https://github.com/Vedantgitbot/booth/releases/tag/v0.5.2
[v0.5.1]: https://github.com/Vedantgitbot/booth/releases/tag/v0.5.1
[v0.5.0]: https://github.com/Vedantgitbot/booth/releases/tag/v0.5.0
[v0.4.9]: https://github.com/Vedantgitbot/booth/releases/tag/v0.4.9
[v0.4.8]: https://github.com/Vedantgitbot/booth/releases/tag/v0.4.8
[v0.4.7]: https://github.com/Vedantgitbot/booth/releases/tag/v0.4.7
[v0.4.6]: https://github.com/Vedantgitbot/booth/releases/tag/v0.4.6
[v0.4.5]: https://github.com/Vedantgitbot/booth/releases/tag/v0.4.5
[v0.4.4]: https://github.com/Vedantgitbot/booth/releases/tag/v0.4.4
[v0.4.3]: https://github.com/Vedantgitbot/booth/releases/tag/v0.4.3
[v0.4.2]: https://github.com/Vedantgitbot/booth/releases/tag/v0.4.2
[v0.4.1]: https://github.com/Vedantgitbot/booth/releases/tag/v0.4.1
[v0.4.0]: https://github.com/Vedantgitbot/booth/releases/tag/v0.4.0
[v0.3.1]: https://github.com/Vedantgitbot/booth/releases/tag/v0.3.1
[v0.3.0]: https://github.com/Vedantgitbot/booth/releases/tag/v0.3.0
