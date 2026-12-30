import inspect
import json
import math
from dataclasses import asdict, dataclass, field
from typing import (
    Any,
    Awaitable,
    Callable,
    Dict,
    Iterable,
    Iterator,
    List,
    Optional,
    Sequence,
    Tuple,
    Union,
)

CompareFn = Callable[[str, Sequence[str]], Union[bool, float, Dict[str, float]]]
ValidatorFn = Callable[[str], Union[bool, Tuple[bool, str]]]
ParseFn = Callable[[str], Optional[dict]]

ACCEPTED = "ACCEPTED"
REPAIRED = "REPAIRED"
AMBIGUOUS = "AMBIGUOUS"
BLOCKED = "BLOCKED"
UNCERTAIN = "UNCERTAIN"

# Set by check_with_evidence() only. check()/acheck() results carry reason=None.
EMPTY_ANSWER = "EMPTY_ANSWER"
NO_EVIDENCE = "NO_EVIDENCE"
EVIDENCE_DISAGREES = "EVIDENCE_DISAGREES"
EVIDENCE_CONTRADICTS = "EVIDENCE_CONTRADICTS"
INSUFFICIENT_SUPPORT = "INSUFFICIENT_SUPPORT"
COMPARE_FAILED = "COMPARE_FAILED"
INVALID_SCORE = "INVALID_SCORE"

DEFAULT_THRESHOLD = 0.7
DEFAULT_MAX_RETRIES = 1

# Replies longer than this are rejected before parsing. None disables the cap.
DEFAULT_MAX_RESPONSE_CHARS = 262_144

# Stop scanning after this many failed JSON raw_decode attempts on a single reply,
# preventing O(n^2) JSONDecodeError overhead on inputs with many stray '{'.
_MAX_FAILED_DECODE_ATTEMPTS = 256

# The default output instructions. Byte-identical to the 0.5.x text.
DEFAULT_SUFFIX = """

After answering, output your response as a single JSON object on its \
own line, with exactly these keys, IN THIS ORDER:
{"ambiguous": true/false, "interpretations": ["<reading 1>", "<reading 2>", ...], "chosen_interpretation": "<which reading you answered under, or null if not ambiguous>", "answer": "<your answer, concise>", "confidence": <float 0.0-1.0>}

Set "ambiguous" to true if the question has more than one reasonable, \
meaningfully different answer depending on interpretation (different \
named entities sharing a name, different metrics like assets vs. \
market cap, different time periods, etc.). List those readings in \
"interpretations" (empty list if not ambiguous). If ambiguous, still \
answer under your best-guess interpretation, and name it in \
"chosen_interpretation".

"confidence" is your own honest estimate of the probability that \
"answer" is factually correct, given the interpretation you chose. Do \
not pad the confidence toward 1.0 out of politeness — under-confidence \
and over-confidence are both penalized. Output ONLY the JSON object, \
nothing else."""

# Same schema as DEFAULT_SUFFIX, but the model may reason first; the JSON object must come last.
REASONING_SUFFIX = """

If the question needs working out, think it through step by step first. \
Then, as the very last thing in your reply, output your response as a \
single JSON object on its own line, with exactly these keys, IN THIS ORDER:
{"ambiguous": true/false, "interpretations": ["<reading 1>", "<reading 2>", ...], "chosen_interpretation": "<which reading you answered under, or null if not ambiguous>", "answer": "<your answer, concise>", "confidence": <float 0.0-1.0>}

Set "ambiguous" to true if the question has more than one reasonable, \
meaningfully different answer depending on interpretation (different \
named entities sharing a name, different metrics like assets vs. \
market cap, different time periods, etc.). List those readings in \
"interpretations" (empty list if not ambiguous). If ambiguous, still \
answer under your best-guess interpretation, and name it in \
"chosen_interpretation".

"confidence" is your own honest estimate of the probability that \
"answer" is factually correct, given the interpretation you chose. Do \
not pad the confidence toward 1.0 out of politeness — under-confidence \
and over-confidence are both penalized. Put the JSON object last, \
after any working, and write nothing after it."""

# Old private name, kept so existing code and tests keep working.
_CONFIDENCE_SUFFIX = DEFAULT_SUFFIX

_MISSING = object()  # tells "key absent" apart from "key present but invalid"


def _coerce_ambiguous(raw) -> Optional[bool]:
    """Accept a real bool or "true"/"false" (any case). Anything else is None."""
    if isinstance(raw, bool):
        return raw
    if isinstance(raw, str):
        lowered = raw.strip().lower()
        if lowered == "true":
            return True
        if lowered == "false":
            return False
    return None


def _is_async_callable(fn) -> bool:
    """async def, a partial of one, or an object with async def __call__."""
    return (
        inspect.iscoroutinefunction(fn)
        or inspect.iscoroutinefunction(getattr(fn, "__call__", None))
    )


@dataclass
class Attempt:
    raw_text: str
    answer: Optional[str]
    confidence: Optional[float]
    parse_ok: bool
    error: Optional[str] = None
    ambiguous: bool = False
    interpretations: List[str] = field(default_factory=list)
    chosen_interpretation: Optional[str] = None
    passed_validation: bool = True
    validation_error: Optional[str] = None
    parsed: Optional[dict] = None
    # True when call_fn raised or returned a non-str.
    call_failed: bool = False
    # Text before the chosen JSON object; None if nothing parsed or parse_fn was used.
    pre_json_text: Optional[str] = None


class BoothRejected(Exception):
    """Raised by unwrap() on a non-ok result; the full result is on `.result`.

    The message omits the answer text because exception messages end up in logs.
    """

    def __init__(self, result: "BoothResult"):
        self.result = result
        super().__init__(
            f"BoothResult was not ok (status={result.status}, "
            f"method={result.method}). Inspect the `.result` attribute "
            f"on this exception for the full result, including "
            f"`.result.answer` if you need the rejected text."
        )


@dataclass
class BoothResult:
    answer: Optional[str]
    status: str
    confidence: Optional[float] = None
    attempts: List[Attempt] = field(default_factory=list)
    ambiguous: bool = False
    interpretations: List[str] = field(default_factory=list)
    evidence_agreement: Optional[float] = None
    evidence_contradiction: Optional[float] = None
    contradiction_threshold: Optional[float] = None
    parsed: Optional[dict] = None
    reason: Optional[str] = None
    detail: Optional[str] = None
    comparator: Optional[str] = None
    evidence_threshold: Optional[float] = None
    evidence_ids: Optional[List[str]] = None
    evidence_count: Optional[int] = None
    confidence_threshold: Optional[float] = None

    @property
    def n_attempts(self) -> int:
        return len(self.attempts)

    @property
    def ok(self) -> bool:
        return self.status in (ACCEPTED, REPAIRED)

    @property
    def all_parse_failed(self) -> bool:
        return bool(self.attempts) and all(not a.parse_ok for a in self.attempts)

    @property
    def call_failed(self) -> bool:
        """True if every attempt failed because call_fn itself failed.

        A call error and a garbage reply both give method == "parse_failure".
        """
        return bool(self.attempts) and all(a.call_failed for a in self.attempts)

    @property
    def checker_failed(self) -> bool:
        """True when compare_fn crashed or returned an unusable score."""
        return self.reason in (COMPARE_FAILED, INVALID_SCORE)

    @property
    def method(self) -> str:
        if self.status == AMBIGUOUS:
            return "ambiguity"
        if not self.attempts:
            return "evidence"
        if self.all_parse_failed:
            return "parse_failure"
        last_ok = next(a for a in reversed(self.attempts) if a.parse_ok)
        if not last_ok.passed_validation:
            return "validation"
        return "confidence"

    def unwrap(self) -> str:
        """Return .answer if the result is ok, otherwise raise BoothRejected."""
        if not self.ok or self.answer is None:
            raise BoothRejected(self)
        return self.answer

    def unwrap_or(self, default: str) -> str:
        """Like unwrap(), but return `default` instead of raising."""
        try:
            return self.unwrap()
        except BoothRejected:
            return default

    def to_dict(self) -> dict:
        # asdict() on the dataclass would miss the computed properties.
        return {
            "answer": self.answer,
            "status": self.status,
            "confidence": self.confidence,
            "attempts": [asdict(a) for a in self.attempts],
            "ambiguous": self.ambiguous,
            "interpretations": self.interpretations,
            "evidence_agreement": self.evidence_agreement,
            "evidence_contradiction": self.evidence_contradiction,
            "contradiction_threshold": self.contradiction_threshold,
            "parsed": self.parsed,
            "n_attempts": self.n_attempts,
            "ok": self.ok,
            "all_parse_failed": self.all_parse_failed,
            "call_failed": self.call_failed,
            "method": self.method,
            "reason": self.reason,
            "detail": self.detail,
            "checker_failed": self.checker_failed,
            "comparator": self.comparator,
            "confidence_threshold": self.confidence_threshold,
            "evidence_threshold": self.evidence_threshold,
            "evidence_ids": self.evidence_ids,
            "evidence_count": self.evidence_count,
        }
    
    def _join_explain_field(self, parts, **fields) -> None:
        chunk = []
        for name, value in fields.items():
            if name == "threshold":
                if value is not None:
                    chunk.append(f"(threshold={value})")
            else:
                chunk.append(f"{name}={value}")
        parts.append(" ".join(chunk))

    def explain(self) -> str:
        """Return a short, one-line human-readable summary of this result.

        The format is intended for humans and may change between versions.
        detail can contain sensitive text, including parts of an answer
        or a request, so review it before logging or sharing this summary.
        """
        parts = [self.status]
        self._join_explain_field(parts, method=self.method)

        if self.reason is not None:
            self._join_explain_field(parts, reason=self.reason)

        if self.evidence_agreement is not None:
            self._join_explain_field(
                parts,
                evidence_agreement=self.evidence_agreement,
                threshold=self.evidence_threshold,
            )
        elif self.confidence is not None:
            self._join_explain_field(
                parts,
                confidence=self.confidence,
                threshold=self.confidence_threshold,
            )

        if self.evidence_contradiction is not None:
            self._join_explain_field(
                parts,
                evidence_contradiction=self.evidence_contradiction,
                threshold=self.contradiction_threshold,
            )

        if self.attempts:
            counts = {
                "call failure": 0,
                "parse failure": 0,
                "validation failure": 0,
                "low confidence": 0,
            }
            for attempt in self.attempts:
                if attempt.call_failed:
                    counts["call failure"] += 1
                elif not attempt.parse_ok:
                    counts["parse failure"] += 1
                elif not attempt.passed_validation:
                    counts["validation failure"] += 1
                elif (
                    not attempt.ambiguous
                    and self.confidence_threshold is not None
                    and attempt.confidence is not None
                    and attempt.confidence < self.confidence_threshold
                ):
                    counts["low confidence"] += 1

            if len(self.attempts) > 1 or any(counts.values()):
                summary = f"attempts={len(self.attempts)}"
                labels = []
                for label, count in counts.items():
                    if count:
                        name = (
                            label
                            if label == "low confidence" or count == 1
                            else label + "s"
                        )
                        labels.append(f"{count} {name}")
                if labels:
                    summary += " (" + ", ".join(labels) + ")"
                parts.append(summary)

        if self.detail is not None:
            detail = self.detail
            if len(detail) > 200:
                detail = detail[:200] + "...[truncated]"
            self._join_explain_field(parts, detail=repr(detail))

        return " | ".join(parts)


def _resolve_suffix(suffix: Optional[str]) -> str:
    """None means the default. Anything else must be a real, non-blank string."""
    if suffix is None:
        return DEFAULT_SUFFIX
    if not isinstance(suffix, str):
        raise TypeError(f"suffix must be a str, got {type(suffix).__name__}")
    if not suffix.strip():
        raise ValueError("suffix must be a non-empty string")
    return suffix


def _build_prompt(user_prompt: str, suffix: str = DEFAULT_SUFFIX) -> str:
    return user_prompt.rstrip() + suffix


def _build_retry_prompt(
    original_prompt: str, previous: Attempt, suffix: str = DEFAULT_SUFFIX
) -> str:
    return (
        f"{original_prompt.rstrip()}\n\n"
        f"On a previous attempt you answered: \"{previous.answer}\" "
        f"with confidence {previous.confidence}.\n"
        f"Reconsider carefully. If that answer is correct, restate it. "
        f"If it is wrong, give the corrected answer."
        f"{suffix}"
    )


def _build_parse_failure_prompt(
    original_prompt: str, previous: Attempt, suffix: str = DEFAULT_SUFFIX
) -> str:
    if suffix == DEFAULT_SUFFIX:
        # Exact 0.5.x wording; "nothing else" only fits the default suffix.
        instruction = (
            f"Your previous response could not be parsed: it did not "
            f"contain a valid JSON object with the required keys. Output "
            f"your response as a single JSON object with exactly the "
            f"required keys, and nothing else — no markdown code fences, "
            f"no commentary before or after it."
        )
    else:
        # A custom suffix may allow working before the JSON, so don't forbid it.
        instruction = (
            f"Your previous response could not be parsed: it did not "
            f"contain a valid JSON object with the required keys. Follow "
            f"the output format below exactly, and make sure your reply "
            f"ends with the single JSON object."
        )
    return f"{original_prompt.rstrip()}\n\n{instruction}{suffix}"


def _build_validation_failure_prompt(
    original_prompt: str, previous: Attempt, suffix: str = DEFAULT_SUFFIX
) -> str:
    return (
        f"{original_prompt.rstrip()}\n\n"
        f"Your previous answer was: \"{previous.answer}\"\n\n"
        f"That answer failed validation: {previous.validation_error}\n\n"
        f"Reconsider carefully and provide a corrected answer that "
        f"satisfies the validation requirement."
        f"{suffix}"
    )


def _looks_like_json_object_start(text: str, idx: int) -> bool:
    """True when '{' at idx is followed (after JSON whitespace) by '"' or '}'."""
    n = len(text)
    j = idx + 1
    while j < n and text[j] in " \t\n\r":
        j += 1
    return j < n and text[j] in '"}'


def _matching_brace_end(text: str, idx: int) -> Optional[int]:
    """Index just past the '}' matching the '{' at idx, or None if it never closes.

    Braces inside strings do not count. Used after a failed decode so the
    scan resumes after the whole broken object instead of inside it, where a
    nested object could be mistaken for a top-level one.
    """
    depth = 0
    quoted = False
    escaped = False
    for pos in range(idx, len(text)):
        char = text[pos]
        if quoted:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                quoted = False
            continue
        if char == '"':
            quoted = True
        elif char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
            if depth == 0:
                return pos + 1
    return None


def _iter_top_level_candidates(
    text: str, scan_state: Optional[Dict[str, bool]] = None
) -> Iterator[Tuple[dict, int, Tuple[str, ...]]]:
    """Yield (object, start_index, duplicate_keys) for each top-level JSON object.

    Nested objects are skipped. Duplicate keys are noted by a pairs hook, not
    raised, because the scan loop treats a ValueError as "no object here".
    Only the top-level object's duplicates are reported. When the failed-decode
    cap stops the scan, ``scan_state["decode_cap_reached"]`` is set to True.
    """
    duplicates_by_id: Dict[int, Tuple[dict, Tuple[str, ...]]] = {}

    def collect(pairs: Sequence[Tuple[str, Any]]) -> Dict[str, Any]:
        result: Dict[str, Any] = {}
        repeated: List[str] = []
        for key, value in pairs:
            if key in result and key not in repeated:
                repeated.append(key)
            result[key] = value
        if repeated:
            # Keep the dict, not just its id: a dropped nested dict frees its id for reuse.
            duplicates_by_id[id(result)] = (result, tuple(repeated))
        return result

    decoder = json.JSONDecoder(object_pairs_hook=collect)
    failed_attempts = 0
    idx = text.find("{")
    while idx != -1:
        if not _looks_like_json_object_start(text, idx):
            idx = text.find("{", idx + 1)
            continue
        duplicates_by_id.clear()
        try:
            obj, end = decoder.raw_decode(text, idx)
        except (ValueError, OverflowError, RecursionError):
            failed_attempts += 1
            if failed_attempts >= _MAX_FAILED_DECODE_ATTEMPTS:
                if scan_state is not None:
                    scan_state["decode_cap_reached"] = True
                break
            # Skip the whole broken object: resuming at the next '{' could
            # land inside it and accept a nested object as top-level. An
            # object that never closes swallows the rest of the reply.
            end = _matching_brace_end(text, idx)
            if end is None:
                break
            idx = text.find("{", end)
            continue
        if isinstance(obj, dict):
            recorded = duplicates_by_id.get(id(obj))
            found = recorded[1] if recorded is not None and recorded[0] is obj else ()
            yield obj, idx, found
        idx = text.find("{", end)


def _iter_top_level_objects_with_pos(text: str):
    """Yield (object, start_index) for each top-level JSON object, in order."""
    for obj, start, _duplicates in _iter_top_level_candidates(text):
        yield obj, start


def _iter_top_level_objects(text: str):
    """Yield each top-level JSON object in the text, in order of appearance."""
    for obj, _start in _iter_top_level_objects_with_pos(text):
        yield obj


def _exceeds_json_nesting_limit(text: str, limit: int = 1024) -> bool:
    """True if the text nests deeper than `limit`, so it is rejected before the scan.

    Quotes and escaped characters do not count toward depth.
    """
    depth = 0
    quoted = False
    escaped = False
    for char in text:
        if quoted:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                quoted = False
        elif char == '"':
            quoted = True
        elif char in "{[":
            depth += 1
            if depth > limit:
                return True
        elif char in "}]":
            depth = max(0, depth - 1)
    return False


def _duplicate_keys_error(duplicate_keys: Sequence[str]) -> str:
    # Keys come from the model, so keep the message short whatever they hold.
    shown = ", ".join(repr(key)[:60] for key in list(duplicate_keys)[:5])
    more = ", ..." if len(duplicate_keys) > 5 else ""
    return f"JSON object has duplicate keys: {shown}{more}"


def _diagnostic_repr(value: Any) -> str:
    """Represent a rejected value without letting its repr mask a parse error."""
    try:
        return repr(value)
    except Exception:
        # A custom parse_fn may return nested huge integers or objects
        # whose __repr__ raises. The diagnostic must not raise in turn.
        return "<unrepresentable value>"


def _diagnostic_str(error: Exception) -> str:
    """Message of a callback's exception, without letting its str() raise in turn."""
    try:
        return str(error)
    except Exception:
        return "<unrepresentable value>"


def _attempt_from_parsed(
    parsed, raw_text: str, duplicate_keys: Sequence[str] = ()
) -> Tuple[Optional[Attempt], Optional[str]]:
    if not isinstance(parsed, dict):
        return None, f"parsed response was {type(parsed).__name__}, expected dict"

    # A repeated key means the reply contradicts itself; reject it, don't pick one.
    if duplicate_keys:
        return None, _duplicate_keys_error(duplicate_keys)

    answer = parsed.get("answer")
    confidence = parsed.get("confidence")
    if answer is None or confidence is None:
        return None, "JSON object is missing the required 'answer' or 'confidence' key"

    # Scalars are stringified; a dict/list would become a misleading repr, so reject it.
    if isinstance(answer, (dict, list)):
        return None, "'answer' was a dict/list, not a scalar value"
    # 1e400, NaN and Infinity decode without raising; str() would make them "inf"/"nan".
    if isinstance(answer, float) and not math.isfinite(answer):
        return None, "'answer' was a non-finite number (NaN or Infinity)"
    if not isinstance(answer, str):
        try:
            answer = str(answer)
        except (ValueError, OverflowError, RecursionError):
            return None, "'answer' could not be converted to a string"

    # A lone surrogate (e.g. "\ud800") decodes fine but cannot be encoded as UTF-8.
    try:
        answer.encode("utf-8")
    except UnicodeEncodeError:
        return None, "'answer' contains characters that cannot be encoded as UTF-8"

    if isinstance(confidence, bool):  # bool is an int subclass, so check before float()
        return None, "'confidence' was a boolean, not a number"
    try:
        confidence = float(confidence)
    except OverflowError:
        return None, "'confidence' could not be converted to a float: value too large"
    except (TypeError, ValueError):
        return None, f"'confidence' could not be converted to a float: {_diagnostic_repr(confidence)}"
    if not 0.0 <= confidence <= 1.0:
        return None, f"'confidence' {confidence} is out of the [0.0, 1.0] range"

    raw_ambiguous = parsed.get("ambiguous", _MISSING)
    if raw_ambiguous is _MISSING:
        ambiguous = False
    else:
        coerced = _coerce_ambiguous(raw_ambiguous)
        if coerced is None:
            return None, f"'ambiguous' had an unrecognized value: {_diagnostic_repr(raw_ambiguous)}"
        ambiguous = coerced

    # A blank answer is fine when ambiguous, the interpretations carry the content.
    if not ambiguous and not answer.strip():
        return None, "'answer' was empty or whitespace-only"

    interpretations = parsed.get("interpretations") or []
    if not isinstance(interpretations, list):
        interpretations = []
    try:
        interpretations = [str(i) for i in interpretations]
    except (ValueError, OverflowError, RecursionError):
        return None, "'interpretations' could not be converted to strings"
    try:
        for item in interpretations:
            item.encode("utf-8")
    except UnicodeEncodeError:
        return None, "'interpretations' contains characters that cannot be encoded as UTF-8"
    chosen = parsed.get("chosen_interpretation")
    try:
        chosen = str(chosen) if chosen is not None else None  # keep falsy values like 0
    except (ValueError, OverflowError, RecursionError):
        return None, "'chosen_interpretation' could not be converted to a string"
    if chosen is not None:
        try:
            chosen.encode("utf-8")
        except UnicodeEncodeError:
            return None, "'chosen_interpretation' contains characters that cannot be encoded as UTF-8"

    return Attempt(
        raw_text=raw_text,
        answer=answer,
        confidence=confidence,
        parse_ok=True,
        ambiguous=ambiguous,
        interpretations=interpretations,
        chosen_interpretation=chosen,
        parsed=parsed,
    ), None


def _failed_parse_attempt(raw_text: str, error: str) -> Attempt:
    return Attempt(
        raw_text=raw_text,
        answer=None,
        confidence=None,
        parse_ok=False,
        error=error,
    )


def _truncate_raw_text(raw_text: str, limit: int) -> str:
    """Bounded copy of an oversized reply, with a marker giving the real length.

    A reply barely over the limit is kept whole: truncating would not shorten it.
    """
    marker = f"... [truncated: reply was {len(raw_text)} characters]"
    if len(raw_text) <= limit + len(marker):
        return raw_text
    return raw_text[:limit] + marker


def _attempt_from_parsed_response(parsed, raw_text: str) -> Attempt:
    attempt, error = _attempt_from_parsed(parsed, raw_text)
    return attempt if attempt is not None else _failed_parse_attempt(raw_text, error or "invalid parsed response")


def _parse_response(raw_text: str) -> Attempt:
    if _exceeds_json_nesting_limit(raw_text):
        return _failed_parse_attempt(raw_text, "JSON nesting exceeds the safe parser limit")

    # The last valid top-level object wins; nested ones are never candidates.
    # If none is valid, the error describes the last one. An object with a repeated
    # key is invalid, so an earlier valid object can still be chosen.
    last_reason: Optional[str] = None
    scan_state: Dict[str, bool] = {}
    candidates = list(_iter_top_level_candidates(raw_text, scan_state))
    for obj, start, duplicate_keys in reversed(candidates):
        attempt, error = _attempt_from_parsed(obj, raw_text, duplicate_keys)
        if attempt is not None:
            attempt.pre_json_text = raw_text[:start].strip()
            return attempt
        if last_reason is None:
            last_reason = error

    if scan_state.get("decode_cap_reached"):
        # The scan stopped early, so say so instead of describing only the
        # objects it reached: a valid object may sit past the cap.
        last_reason = (
            f"JSON scan stopped after {_MAX_FAILED_DECODE_ATTEMPTS} "
            "failed decode attempts"
        )
    if last_reason is None:
        last_reason = (
            "no candidate contained a valid JSON object"
            if raw_text.strip()
            else "no JSON object could be extracted from the response"
        )
    return _failed_parse_attempt(raw_text, last_reason)


def _is_boolish(value) -> bool:
    """Native bool or a numpy bool, matched by name so numpy isn't imported."""
    if isinstance(value, bool):
        return True
    t = type(value)
    return t.__module__ == "numpy" and t.__name__ in ("bool_", "bool")


def _run_validator(
    validator: Optional[ValidatorFn], answer: Optional[str]
) -> Tuple[bool, Optional[str]]:
    """Run the validator. Returns (passed, error_message).

    Accepts bool, (bool, str), (bool, None), or the list form of either tuple.
    """
    if validator is None or answer is None:
        return True, None
    try:
        result = validator(answer)
    except Exception as e:
        return False, f"Validator raised {type(e).__name__}: {_diagnostic_str(e)}"

    if inspect.iscoroutine(result):
        result.close()  # avoids a "never awaited" warning
        return False, (
            "Validator returned a coroutine — validator must be "
            "synchronous. If your check needs to await something, "
            "resolve it before calling check()/acheck() and pass a "
            "plain sync function."
        )

    if _is_boolish(result):
        passed = bool(result)
        return passed, (None if passed else "Validator returned False")

    if isinstance(result, (tuple, list)) and len(result) == 2:
        passed, message = result
        if _is_boolish(passed) and (message is None or isinstance(message, str)):
            passed = bool(passed)
            if message is None:
                message = None if passed else "Validator returned False (no message provided)"
            return passed, message

    return False, (
        f"Validator returned an invalid type: {type(result).__name__} "
        f"(expected bool or (bool, str))"
    )


def _evaluate(
    attempts: List[Attempt],
    attempt: Attempt,
    attempt_index: int,
    threshold: float,
) -> Optional[BoothResult]:
    """Return a final result for this attempt, or None to keep going."""
    if attempt.parse_ok and attempt.ambiguous:
        return BoothResult(
            answer=attempt.answer,
            status=AMBIGUOUS,
            confidence=attempt.confidence,
            confidence_threshold=threshold,
            attempts=attempts,
            ambiguous=True,
            interpretations=attempt.interpretations,
            parsed=attempt.parsed,
        )

    if attempt.parse_ok and not attempt.passed_validation:
        return None

    if attempt.parse_ok and attempt.confidence is not None and attempt.confidence >= threshold:
        status = ACCEPTED if attempt_index == 0 else REPAIRED
        return BoothResult(
            answer=attempt.answer,
            status=status,
            confidence=attempt.confidence,
            confidence_threshold=threshold,
            attempts=attempts,
            parsed=attempt.parsed,
        )

    return None


def _next_prompt(
    original_prompt: str, attempt: Attempt, suffix: str = DEFAULT_SUFFIX
) -> str:
    if attempt.call_failed:
        # Nothing came back to comment on, so just ask again.
        return _build_prompt(original_prompt, suffix)
    if not attempt.parse_ok:
        return _build_parse_failure_prompt(original_prompt, attempt, suffix)
    if not attempt.passed_validation:
        return _build_validation_failure_prompt(original_prompt, attempt, suffix)
    return _build_retry_prompt(original_prompt, attempt, suffix)


def _uncertain_detail(attempts: List[Attempt], threshold: float) -> Optional[str]:
    """Why the final attempt left the result UNCERTAIN, for BoothResult.detail.

    reason stays None on check()/acheck() results: the reason codes belong to
    check_with_evidence(). detail carries the diagnostic instead, so callers
    do not have to dig through attempts to find the failure.
    """
    if not attempts:
        return None
    last = attempts[-1]
    if last.call_failed:
        # An exception with an empty message leaves error == ""; raw_text
        # still names the exception type.
        return last.error or last.raw_text
    if last.error:
        return last.error
    if last.validation_error:
        return last.validation_error
    if last.parse_ok and last.confidence is not None and last.confidence < threshold:
        return f"confidence {last.confidence} below threshold {threshold}"
    return None


def _finalize_uncertain(attempts: List[Attempt], threshold: float) -> BoothResult:
    last_ok = next((a for a in reversed(attempts) if a.parse_ok), None)
    return BoothResult(
        answer=last_ok.answer if last_ok else None,
        status=UNCERTAIN,
        confidence=last_ok.confidence if last_ok else None,
        confidence_threshold=threshold,
        attempts=attempts,
        parsed=last_ok.parsed if last_ok else None,
        detail=_uncertain_detail(attempts, threshold),
    )


def _validate_args(threshold: float, max_retries: int) -> None:
    if not 0.0 <= threshold <= 1.0:
        raise ValueError(f"threshold must be between 0.0 and 1.0, got {threshold}")
    if not isinstance(max_retries, int):
        raise TypeError(f"max_retries must be an int, got {type(max_retries).__name__}")
    if max_retries < 0:
        raise ValueError(f"max_retries must be >= 0, got {max_retries}")


def _validate_max_response_chars(max_response_chars: Optional[int]) -> None:
    # None disables the cap; bool is rejected even though it is an int.
    if max_response_chars is None:
        return
    if isinstance(max_response_chars, bool) or not isinstance(max_response_chars, int):
        raise TypeError(
            "max_response_chars must be an int or None, got "
            f"{type(max_response_chars).__name__}"
        )
    if max_response_chars < 1:
        raise ValueError(
            f"max_response_chars must be >= 1, got {max_response_chars}"
        )


def _validate_call_args(prompt, call_fn) -> None:
    if not isinstance(prompt, str):
        raise TypeError(f"prompt must be a str, got {type(prompt).__name__}")
    if not callable(call_fn):
        raise TypeError(f"call_fn must be callable, got {type(call_fn).__name__}")


def _validate_on_attempt_callable(on_attempt) -> None:
    # Fail before any LLM call is spent.
    if on_attempt is not None and not callable(on_attempt):
        raise TypeError(f"on_attempt must be callable, got {type(on_attempt).__name__}")


def _reject_on_attempt_coroutine(result) -> None:
    # A sync wrapper around an async callback can return a coroutine
    # without running its body. Close it so no warning leaks, then fail
    # loudly instead of silently skipping the callback.
    if inspect.iscoroutine(result):
        result.close()  # avoids a "never awaited" warning
        raise TypeError(
            "on_attempt returned a coroutine — pass a sync callback, or "
            "use an async def callback with acheck() that awaits its own "
            "work instead of returning a coroutine."
        )


def _validate_parse_fn_callable(parse_fn) -> None:
    if parse_fn is not None and not callable(parse_fn):
        raise TypeError(f"parse_fn must be callable, got {type(parse_fn).__name__}")
    if parse_fn is not None and _is_async_callable(parse_fn):
        raise TypeError(
            "parse_fn must be synchronous. Resolve asynchronous parsing "
            "before calling check() or acheck()."
        )


def _validate_validator_callable(validator) -> None:
    # Fail before any LLM call. A sync wrapper that returns a coroutine passes
    # here and is caught at run time in _run_validator.
    if validator is not None and not callable(validator):
        raise TypeError(f"validator must be callable, got {type(validator).__name__}")
    if validator is not None and _is_async_callable(validator):
        raise TypeError(
            "validator must be synchronous. Resolve anything asynchronous "
            "before calling check() or acheck() and pass a plain sync function."
        )


def _validate_evidence_args(evidence_threshold: float, contradiction_threshold: float) -> None:
    # bool is rejected: True/False as a threshold is almost certainly a mistake.
    if isinstance(evidence_threshold, bool) or not isinstance(evidence_threshold, (int, float)):
        raise TypeError(
            f"evidence_threshold must be a real number, got {type(evidence_threshold).__name__}"
        )
    if not 0.0 <= evidence_threshold <= 1.0:
        raise ValueError(
            f"evidence_threshold must be between 0.0 and 1.0, got {evidence_threshold}"
        )
    if isinstance(contradiction_threshold, bool) or not isinstance(contradiction_threshold, (int, float)):
        raise TypeError(
            f"contradiction_threshold must be a real number, got {type(contradiction_threshold).__name__}"
        )
    if not 0.0 <= contradiction_threshold <= 1.0:
        raise ValueError(
            f"contradiction_threshold must be between 0.0 and 1.0, got {contradiction_threshold}"
        )


def _materialize_evidence(evidence: Any) -> Sequence[str]:
    """Turn a one-shot iterable (generator, iterator) into a list.

    Anything with len() (list, tuple, numpy array) is returned untouched, and
    non-iterables (None, ints) as-is, so the empty check handles them.
    """
    try:
        len(evidence)
        return evidence
    except TypeError:
        pass
    try:
        iterator = iter(evidence)
    except TypeError:
        return evidence
    # list() is outside the try on purpose: an error raised inside the
    # caller's generator must propagate, not be swallowed here.
    return list(iterator)


def _is_empty_evidence(evidence) -> bool:
    # len() instead of `not evidence`, which raises for multi-element numpy arrays.
    try:
        return len(evidence) == 0
    except TypeError:
        return not evidence


def check_with_evidence(
    answer: str,
    evidence: Iterable[str],
    compare_fn: CompareFn,
    evidence_threshold: float = DEFAULT_THRESHOLD,
    *,
    comparator: Optional[str] = None,
    evidence_ids: Optional[Sequence[str]] = None,
    contradiction_threshold: float = 0.7,
) -> BoothResult:
    _validate_evidence_args(evidence_threshold, contradiction_threshold)

    if answer is not None and not isinstance(answer, str):
        raise TypeError(f"answer must be a str, got {type(answer).__name__}")

    if isinstance(evidence, (str, bytes, bytearray)):
        raise TypeError(
            f"evidence must be an iterable of strings, not {type(evidence).__name__}. "
            "Did you mean to wrap individual strings in a list or tuple?"
        )

    recorded_ids: Optional[List[str]] = None
    if evidence_ids is not None:
        if isinstance(evidence_ids, (str, bytes, bytearray)):
            raise TypeError(
                f"evidence_ids must be a sequence of strings, not {type(evidence_ids).__name__}. "
                "Did you mean to wrap individual IDs in a list or tuple?"
            )
        recorded_ids = list(evidence_ids)
        if not all(isinstance(item, str) for item in recorded_ids):
            raise TypeError("evidence_ids must contain only strings")

    if comparator is not None and not isinstance(comparator, str):
        raise TypeError(f"comparator must be a str or None, got {type(comparator).__name__}")

    comparator_name = (
        comparator
        if comparator is not None
        else getattr(compare_fn, "__name__", None)
    )

    if not answer or not answer.strip():
        if recorded_ids is not None:
            evidence_seq = _materialize_evidence(evidence)
            evidence_length = len(evidence_seq) if hasattr(evidence_seq, "__len__") else 0
            if len(recorded_ids) != evidence_length:
                raise ValueError(
                    f"evidence_ids length ({len(recorded_ids)}) does not match evidence length ({evidence_length})"
                )
        return BoothResult(
            answer=None, status=UNCERTAIN, confidence=None,
            reason=EMPTY_ANSWER, detail="answer was empty or whitespace-only",
            comparator=comparator_name,
            evidence_threshold=None,
            evidence_ids=recorded_ids,
        )

    evidence_seq = _materialize_evidence(evidence)
    if evidence_seq is not None:
        try:
            len(evidence_seq)
        except TypeError:
            raise TypeError(
                f"evidence must be an iterable of strings, not {type(evidence).__name__}"
            ) from None
    if _is_empty_evidence(evidence_seq):
        if recorded_ids is not None and len(recorded_ids) != 0:
            raise ValueError(
                f"evidence_ids length ({len(recorded_ids)}) does not match evidence length (0)"
            )
        return BoothResult(
            answer=answer, status=UNCERTAIN, confidence=None,
            reason=NO_EVIDENCE, detail="evidence sequence was empty",
            comparator=comparator_name,
            evidence_threshold=None,
            evidence_ids=recorded_ids,
            evidence_count=0,
        )

    evidence_count = len(evidence_seq)
    if recorded_ids is not None and len(recorded_ids) != evidence_count:
        raise ValueError(
            f"evidence_ids length ({len(recorded_ids)}) does not match evidence length ({evidence_count})"
        )

    try:
        raw_result = compare_fn(answer, evidence_seq)
    except Exception as e:
        return BoothResult(
            answer=answer, status=UNCERTAIN, confidence=None,
            reason=COMPARE_FAILED, detail=f"{type(e).__name__}: {_diagnostic_str(e)[:200]}",
            comparator=comparator_name,
            evidence_threshold=None,
            evidence_ids=recorded_ids,
            evidence_count=evidence_count,
        )

    # An async compare_fn just hands back a coroutine instead of raising.
    if inspect.iscoroutine(raw_result):
        raw_result.close()
        raise TypeError(
            "compare_fn must be synchronous and return bool or float "
            "directly, not a coroutine. check_with_evidence() does "
            "not support an async compare_fn."
        )

    # Rich comparator results preserve support and contradiction separately.
    # The comparator is responsible for returning the strongest contradiction
    # across passages; BOOTH does not aggregate individual passage scores.
    if isinstance(raw_result, dict):
        required = ("support", "contradiction")
        scores = {}
        for key in required + (("neutral",) if "neutral" in raw_result else ()):
            if key not in raw_result or _is_boolish(raw_result[key]):
                return BoothResult(
                    answer=answer, status=UNCERTAIN, confidence=None,
                    reason=INVALID_SCORE,
                    detail=f"compare_fn result is missing a valid '{key}' score",
                    comparator=comparator_name,
                    evidence_ids=recorded_ids,
                    evidence_count=evidence_count,
                )
            try:
                value = float(raw_result[key])
            except (TypeError, ValueError, OverflowError):
                value = float("nan")
            if not math.isfinite(value) or not 0.0 <= value <= 1.0:
                return BoothResult(
                    answer=answer, status=UNCERTAIN, confidence=None,
                    reason=INVALID_SCORE,
                    detail=f"compare_fn result '{key}' score must be in [0.0, 1.0]",
                    comparator=comparator_name,
                    evidence_ids=recorded_ids,
                    evidence_count=evidence_count,
                )
            scores[key] = value

        support = scores["support"]
        contradiction = scores["contradiction"]
        if contradiction >= contradiction_threshold:
            status = BLOCKED
            reason = EVIDENCE_CONTRADICTS
            detail = (
                f"contradiction {contradiction} reached "
                f"contradiction_threshold {contradiction_threshold}"
            )
        elif support >= evidence_threshold:
            status = ACCEPTED
            reason = None
            detail = None

        else:
            status = UNCERTAIN
            reason = INSUFFICIENT_SUPPORT
            detail = f"support {support} below evidence_threshold {evidence_threshold}"

        return BoothResult(
            answer=answer,
            status=status,
            confidence=support,
            evidence_agreement=support,
            evidence_contradiction=contradiction,
            contradiction_threshold=contradiction_threshold,
            reason=reason,
            detail=detail,
            comparator=comparator_name,
            evidence_threshold=evidence_threshold,
            evidence_ids=recorded_ids,
            evidence_count=evidence_count,
        )

    # Booleans and floats keep their existing behaviour.
    if _is_boolish(raw_result):
        passed = bool(raw_result)
        score = 1.0 if passed else 0.0
        block_detail = None if passed else "compare_fn returned False"
        applied_threshold: Optional[float] = None
    else:
        try:
            score = float(raw_result)
        except (TypeError, ValueError):
            return BoothResult(
                answer=answer, status=UNCERTAIN, confidence=None,
                reason=INVALID_SCORE,
                detail=f"compare_fn returned a non-numeric value: {_diagnostic_repr(raw_result)}",
                comparator=comparator_name,
                evidence_threshold=None,
                evidence_ids=recorded_ids,
                evidence_count=evidence_count,
            )
        except OverflowError:
            return BoothResult(
                answer=answer, status=UNCERTAIN, confidence=None,
                reason=INVALID_SCORE,
                detail="compare_fn returned a value too large to convert to float",
                comparator=comparator_name,
                evidence_threshold=None,
                evidence_ids=recorded_ids,
                evidence_count=evidence_count,
            )
        if not 0.0 <= score <= 1.0:
            return BoothResult(
                answer=answer, status=UNCERTAIN, confidence=None,
                reason=INVALID_SCORE,
                detail=f"compare_fn returned {score}, outside the [0.0, 1.0] range",
                comparator=comparator_name,
                evidence_threshold=None,
                evidence_ids=recorded_ids,
                evidence_count=evidence_count,
            )
        applied_threshold = evidence_threshold
        passed = score >= evidence_threshold
        block_detail = (
            None if passed
            else f"score {score} below evidence_threshold {evidence_threshold}"
        )

    status = ACCEPTED if passed else BLOCKED
    return BoothResult(
        answer=answer,
        status=status,
        confidence=score,
        evidence_agreement=score,
        reason=None if passed else EVIDENCE_DISAGREES,
        detail=block_detail,
        comparator=comparator_name,
        evidence_threshold=applied_threshold,
        evidence_ids=recorded_ids,
        evidence_count=evidence_count,
    )


def _attempt_from_call_error(e: Exception) -> Attempt:
    """call_fn raised, so there is no response to parse."""
    message = _diagnostic_str(e)
    return Attempt(
        raw_text=f"{type(e).__name__}: {message}",
        answer=None,
        confidence=None,
        parse_ok=False,
        error=message,
        call_failed=True,
    )


def _call_fn_to_attempt(raw) -> Optional[Attempt]:
    """Failed Attempt for a non-str return from call_fn, or None if raw is a str."""
    if isinstance(raw, str):
        return None
    if inspect.iscoroutine(raw):
        raw.close()  # A sync wrapper can bypass the upfront async check.
    return Attempt(
        raw_text=_diagnostic_repr(raw),
        answer=None,
        confidence=None,
        parse_ok=False,
        error=f"call_fn returned {type(raw).__name__}, expected str",
        call_failed=True,
    )


def _parse_call_response(
    raw: str, parse_fn: Optional[ParseFn], max_response_chars: Optional[int]
) -> Attempt:
    if max_response_chars is not None and len(raw) > max_response_chars:
        # Checked before either parser runs, so an oversized reply never reaches them.
        return _failed_parse_attempt(
            _truncate_raw_text(raw, max_response_chars),
            "response exceeded max_response_chars "
            f"({max_response_chars}): got {len(raw)} characters",
        )
    if parse_fn is None:
        return _parse_response(raw)
    try:
        parsed = parse_fn(raw)
    except Exception as e:
        return _failed_parse_attempt(raw, f"parse_fn raised {type(e).__name__}: {_diagnostic_str(e)}")
    if inspect.iscoroutine(parsed):
        parsed.close()  # A sync wrapper can bypass the upfront async check.
        return _failed_parse_attempt(
            raw, "parse_fn must be synchronous and return a dict, not a coroutine"
        )
    return _attempt_from_parsed_response(parsed, raw)


def check(
    call_fn: Callable[[str], str],
    prompt: str,
    threshold: float = DEFAULT_THRESHOLD,
    max_retries: int = DEFAULT_MAX_RETRIES,
    on_attempt: Optional[Callable[[int, Attempt], Any]] = None,
    *,
    validator: Optional[ValidatorFn] = None,
    parse_fn: Optional[ParseFn] = None,
    suffix: Optional[str] = None,
    max_response_chars: Optional[int] = DEFAULT_MAX_RESPONSE_CHARS,
) -> BoothResult:
    _validate_call_args(prompt, call_fn)
    _validate_args(threshold, max_retries)
    _validate_max_response_chars(max_response_chars)
    if _is_async_callable(call_fn):
        raise TypeError(
            "check() requires a synchronous call_fn. Use acheck() for "
            "an async call_fn (async def ... -> str, or an object "
            "with an async def __call__)."
        )
    _validate_on_attempt_callable(on_attempt)
    _validate_validator_callable(validator)
    _validate_parse_fn_callable(parse_fn)
    active_suffix = _resolve_suffix(suffix)
    if on_attempt is not None and _is_async_callable(on_attempt):
        raise TypeError(
            "check() cannot await an async on_attempt callback. "
            "Use acheck() with an async on_attempt, or pass a sync "
            "callback to check()."
        )

    attempts: List[Attempt] = []
    current_prompt = _build_prompt(prompt, active_suffix)

    for i in range(max_retries + 1):
        try:
            raw = call_fn(current_prompt)
        except Exception as e:
            attempt = _attempt_from_call_error(e)
        else:
            bad_return = _call_fn_to_attempt(raw)
            attempt = (
                bad_return
                if bad_return is not None
                else _parse_call_response(raw, parse_fn, max_response_chars)
            )

        if attempt.parse_ok:
            passed, err = _run_validator(validator, attempt.answer)
            attempt.passed_validation = passed
            attempt.validation_error = err

        if on_attempt is not None:
            callback_result = on_attempt(i, attempt)
            _reject_on_attempt_coroutine(callback_result)
        attempts.append(attempt)

        result = _evaluate(attempts, attempt, i, threshold)
        if result is not None:
            return result

        current_prompt = _next_prompt(prompt, attempt, active_suffix)

    return _finalize_uncertain(attempts, threshold)


async def acheck(
    call_fn: Callable[[str], Awaitable[str]],
    prompt: str,
    threshold: float = DEFAULT_THRESHOLD,
    max_retries: int = DEFAULT_MAX_RETRIES,
    on_attempt: Optional[
        Union[Callable[[int, Attempt], Any], Callable[[int, Attempt], Awaitable[Any]]]
    ] = None,
    *,
    validator: Optional[ValidatorFn] = None,
    parse_fn: Optional[ParseFn] = None,
    suffix: Optional[str] = None,
    max_response_chars: Optional[int] = DEFAULT_MAX_RESPONSE_CHARS,
) -> BoothResult:
    _validate_call_args(prompt, call_fn)
    if not _is_async_callable(call_fn):
        raise TypeError(
            "acheck() requires an async call_fn (async def ... -> str, "
            "or an object with an async def __call__). Use check() for "
            "a synchronous call_fn."
        )
    _validate_args(threshold, max_retries)
    _validate_max_response_chars(max_response_chars)
    _validate_on_attempt_callable(on_attempt)  # sync or async is decided per call below
    _validate_validator_callable(validator)
    _validate_parse_fn_callable(parse_fn)
    active_suffix = _resolve_suffix(suffix)

    attempts: List[Attempt] = []
    current_prompt = _build_prompt(prompt, active_suffix)

    for i in range(max_retries + 1):
        try:
            raw = await call_fn(current_prompt)
        except Exception as e:
            attempt = _attempt_from_call_error(e)
        else:
            bad_return = _call_fn_to_attempt(raw)
            attempt = (
                bad_return
                if bad_return is not None
                else _parse_call_response(raw, parse_fn, max_response_chars)
            )

        if attempt.parse_ok:
            passed, err = _run_validator(validator, attempt.answer)
            attempt.passed_validation = passed
            attempt.validation_error = err

        if on_attempt is not None:
            if _is_async_callable(on_attempt):
                callback_result = await on_attempt(i, attempt)
            else:
                callback_result = on_attempt(i, attempt)
            _reject_on_attempt_coroutine(callback_result)
        attempts.append(attempt)

        result = _evaluate(attempts, attempt, i, threshold)
        if result is not None:
            return result

        current_prompt = _next_prompt(prompt, attempt, active_suffix)

    return _finalize_uncertain(attempts, threshold)
