# Changelog

All notable changes to BOOTH are documented here. Versions are MAJOR.MINOR.PATCH.
While BOOTH is below 1.0, a patch release may add a feature or change a default.
A breaking change is marked BREAKING.
Contributors are credited in the release their work shipped in.

## [Unreleased]

- Rich comparator results: `support`, `contradiction` and optional `neutral` scores, with `contradiction_threshold=` (default `0.7`), checked first. Adds `evidence_contradiction`, `EVIDENCE_CONTRADICTS` and `INSUFFICIENT_SUPPORT`. Thanks @faatimamir. (#61, #86)
- `BoothResult.confidence_threshold`. Thanks @YashK2803. (#92, #94)
- `BoothResult.explain()`, a one-line summary for humans. Thanks @YashK2803. (#107, #111)
- `explain()` shows attempt counts and `detail`, which may contain sensitive text. Thanks @faatimamir. (#118, #120)
- A lone surrogate in `answer`, `interpretations` or `chosen_interpretation` is a parse failure. Thanks @abdelrahmanwesamgad and @raghav8218. (#88, #89, #105, #106)
- A NumPy boolean in `parse_fn`'s `confidence` field now fails parsing like a Python boolean. Previously `float()` could turn `numpy.bool_(True)` into an accepted score of 1.0.
- `threshold=` rejects booleans and non-numeric values with `TypeError` before any model call. Previously `threshold=True` silently used `1` and `threshold=False` used `0`.
- A coroutine returned by `on_attempt` raises `TypeError`. Thanks @SchlangeGoto. (#96, #97)
- Coroutines returned by `call_fn` are closed. Thanks @SchlangeGoto. (#95)
- An oversized comparator score gives `INVALID_SCORE` instead of raising. Thanks @gavloz-dev. (#98, #101)
- Unstringifiable or unprintable `parse_fn` values no longer crash a check. Thanks @StillnWater and @atharvb7. (#99, #100, #102, #104)
- A `call_fn` return whose `repr()` raises is recorded as a failed call. Thanks @SchlangeGoto. (#113)
- Unprintable exceptions and comparator results no longer crash a check. Thanks @leofdezzz. (#115)
- Known limit: a nested object inside a broken outer object can be returned as `ACCEPTED`. Use `parse_fn=json.loads` for strict parsing. (#119)
- New COOKBOOK.md. Thanks @shihabulminhaz. (#108)
- TUTORIAL covers the rich comparator. Thanks @Hiue259. (#110, #112)
- Shorter README. Thanks @Hiue259. (#117, #122)
- Audit record example. Thanks @YashK2803. (#87)
- qikly 0.7.3 in CI. Thanks @gal-a. (#114)

## [v0.6.4] — 2026-12-22 — failed-decode cap, audit metadata and UNCERTAIN detail

- `comparator=` and `evidence_ids=` on `check_with_evidence()`, with four audit fields on `BoothResult`. Thanks @k9ddo. (#62, #69)
- `UNCERTAIN` results from `check()` and `acheck()` explain why in `detail`. Thanks @nosmile99. (#82, #83)
- The parser skips braces that cannot start an object and stops after 256 failed decodes. Thanks @Hiue259. (#65, #67)
- A scan stopped by that cap says so. Thanks @nosmile99. (#70, #72)
- `comparator=` is type-checked, and `evidence_ids` is checked for empty answers. Thanks @2389400626lh-ops. (#71, #74)
- Non-collection `evidence` raises a clear error. Thanks @dantebo3010 and @Krshs90. (#76, #77, #78, #80)
- Five behaviours documented after a code review. Thanks @sapeya-dev. (#66, #68)
- FastAPI example. Thanks @chavaliadi. (#81)
- Parse-size probe moved to `examples/`. (#54)
- Tests for gaps found by qikly. Thanks @gal-a.

## [v0.6.3] — 2026-12-20 — response size cap, bare-string evidence and a parse_fn fix

- `max_response_chars=` on `check()` and `acheck()`. Reported by userxnom on DEV; implemented by @Ronak-jain-afk. (#54, #58)
- Replies over 262,144 characters are parse failures by default. Pass `None` to disable.
- A bare `str`, `bytes` or `bytearray` as evidence raises `TypeError`. Thanks @shivansmh. (#63, #64)
- A coroutine returned by `parse_fn` is closed. Thanks @mindlesslyr. (#59, #60)
- Evidence checkpoint between agents. Thanks @KristofersJurevics. (#49, #55)
- Tests for gaps found by qikly. Thanks @gal-a.

## [v0.6.2] — 2026-12-10 — duplicate keys, non-finite answers and async validators

- Duplicate top-level keys are a parse failure. (#56)
- A non-finite `answer` is rejected.
- An `async def` validator raises `TypeError` before any model call.
- Claim-audit examples. Thanks @camerontjs-dot. (#57)
- qikly mutation check on pull requests. Thanks @gal-a. (#51, #53)
- From DEV, thanks to eqvero, fybyte, chenwinny, raju_dandigam, syedfahads and smtahosin.

## [v0.6.1] — 2026-12-01 — fixes, tests and examples

- `method` follows the last parsed attempt's validation result. Thanks @AlvaroBalbin. (#50)
- Tests for four gaps found with qikly. Thanks @gal-a.
- Qwen3 8B results. Thanks @Rishu026. (#48)

## [v0.6.0] — 2026-11-23 — control the prompt suffix

- `suffix=`, `DEFAULT_SUFFIX`, `REASONING_SUFFIX` and `Attempt.pre_json_text`.
- The validator also runs on ambiguous attempts.
- The parse-failure retry wording depends on the suffix.
- Thanks @camerontjs-dot (#38, #39, #40), @gal-a (#42, #43, #45) and @rk042 (#37, discussion #34).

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
