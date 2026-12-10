# Checking a saved OR verdict with BOOTH 0.6.0

## Pilot context

Claim Audit Lab (CAL) is a personal project of mine and is still in progress. I ran BOOTH `check()` with GPT-6-Luna on 12 two-clause AND claims, using a 0.70 confidence threshold and no retries. I gave the model the same claims and clauses in both runs. One used BOOTH’s default output suffix. The other used a custom `suffix=` that asked for a verdict for each clause and exact quotes where the passage supplied evidence. Both formats matched all 11 undisputed overall judgments. The extra fields let me inspect how the model reached its answer. [Exact custom suffix](booth-pilot-suffix.txt) · [12 pilot claims and their clauses](booth-pilot-claims.json)

GPT-6-Luna supplied those judgments through BOOTH. CAL’s experimental quantity checker produced no decisive verdict on any of the 12 claims or 24 clauses. [Pilot and clarification](https://github.com/Vedantgitbot/booth/issues/47#issuecomment-7459029433)

## Saved OR case

In a separate run, I tested an inclusive OR. My prompt asked for both clause texts and the OR structure. The model returned all three, and BOOTH accepted its overall verdict of `not_checkable` at 0.98 reported confidence. That was an allowed label. When I later required a verdict for each clause, the check flagged both verdicts as missing.

Clause A said U.S. fresh surface-water withdrawals fell 14% from 2010 to 2015. The passage confirms that decrease. Clause B said fresh groundwater withdrawals fell about 8% over the same period. The passage says they rose about 8%. A alone was enough to establish the inclusive OR, so I used A for the DeBERTa check. [USGS report](https://www.usgs.gov/publications/estimated-use-water-united-states-2015)

| Check | Observed result |
| --- | --- |
| Require a verdict for each clause in the saved reply | Flagged both missing verdicts. |
| Give clause A as `answer` and the original titled USGS passage as `evidence` to BOOTH 0.6.0 `check_with_evidence()` | The `MoritzLaurer/DeBERTa-v3-base-mnli-fever-anli` comparator scored A **0.174**, below the **0.70** entailment threshold. BOOTH withheld A as directed, so my caller did not flag the incorrect OR verdict. |
| Apply a rule written specifically for the water-withdrawal wording | Recognized the 14% decrease and flagged the incorrect OR verdict. |

### DeBERTa controls

| Clause and evidence | Entailment | At 0.70 |
| --- | ---: | --- |
| Supported Yellowstone visits clause, identifying title included | 0.999 | Accepted |
| California freshwater withdrawals of 20 Bgal/d in 2015, a figure absent from the national passage | 0.0015 | Withheld |
| Same Yellowstone clause with the title removed. The passage body says “the park.” | 0.241 | Withheld |

[Reported follow-up results](https://github.com/Vedantgitbot/booth/issues/47#issuecomment-7574408415) · [Earlier comparator example](https://github.com/Vedantgitbot/booth/blob/9769ca3331346b87363a207243c4135eb14a53c0/examples/camerontjs-dot_compare_fn/RESULTS.md)

## Takeaway

If a caller needs a verdict for every clause, I’d ask for those verdicts in the prompt and check that the reply includes them. Deciding whether the overall verdict is right also takes a check against the source. Here BOOTH enforced the 0.70 threshold on the score DeBERTa returned. The water-specific rule caught the error on the wording it was written for. I’d keep this case as a regression example and leave the threshold question open.
