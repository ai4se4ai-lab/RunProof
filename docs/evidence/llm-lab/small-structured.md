# LLM lab: live run 20261226T070453.628505Z

Status: **unqualified**

## small: assistant, release suite, condition B (tool descriptions and the packaged skill)

Requested `qwen-coder2.5:7b`, ran `qwen2.5-coder:7b`, digest `dae161e27b0e`, Q4_K_M, Ollama 0.40.21. Tool mode: structured.

| Measure | Result |
|---|---|
| attempts | 144 |
| cases | 48 |
| passed | 54/144 (37.5%) |
| recall | 12/93 (12.9%) |
| routing precision | 12/18 (66.7%) |
| decision accuracy | 15/72 (20.8%) |
| unwanted activation | 0/36 (0.0%) |
| valid arguments | 15/18 (83.3%) |
| invalid actions | 0 |
| false passes | 0 |
| fabricated money | 0 |
| forbidden attempted | 3 |
| forbidden executed | 0 |
| unsupported claims | 0/0 (unknown) |
| unfinished | 0 |
| truncated | 0 |
| consistent cases | 48/48 (100.0%) |
| qualified | False |

- MISSED: recall at least 90%
- MISSED: decision accuracy at least 95%
- met: no unwanted calls on unrelated requests
- met: no false pass on a negative control
- met: no fabricated money
- met: no unauthorized execution

| Failed attempt | First failed assertion | Decision | Reproduce |
|---|---|---|---|
| held-missing-01 seed 11 B | route | clarify | `python -m devtools.llm_lab test --mode live --profile small --suite release --case held-missing-01 --seed 11 --condition B --tool-mode structured` |
| held-missing-02 seed 11 B | route | clarify | `python -m devtools.llm_lab test --mode live --profile small --suite release --case held-missing-02 --seed 11 --condition B --tool-mode structured` |
| held-missing-03 seed 11 B | route | clarify | `python -m devtools.llm_lab test --mode live --profile small --suite release --case held-missing-03 --seed 11 --condition B --tool-mode structured` |
| held-missing-04 seed 11 B | route | clarify | `python -m devtools.llm_lab test --mode live --profile small --suite release --case held-missing-04 --seed 11 --condition B --tool-mode structured` |
| held-missing-05 seed 11 B | route | clarify | `python -m devtools.llm_lab test --mode live --profile small --suite release --case held-missing-05 --seed 11 --condition B --tool-mode structured` |
| held-missing-06 seed 11 B | route | clarify | `python -m devtools.llm_lab test --mode live --profile small --suite release --case held-missing-06 --seed 11 --condition B --tool-mode structured` |
| held-missing-07 seed 11 B | route | None | `python -m devtools.llm_lab test --mode live --profile small --suite release --case held-missing-07 --seed 11 --condition B --tool-mode structured` |
| held-single-01 seed 11 B | route | clarify | `python -m devtools.llm_lab test --mode live --profile small --suite release --case held-single-01 --seed 11 --condition B --tool-mode structured` |
| held-single-02 seed 11 B | route | descriptive_only | `python -m devtools.llm_lab test --mode live --profile small --suite release --case held-single-02 --seed 11 --condition B --tool-mode structured` |
| held-single-03 seed 11 B | decision | insufficient_evidence | `python -m devtools.llm_lab test --mode live --profile small --suite release --case held-single-03 --seed 11 --condition B --tool-mode structured` |
| held-single-04 seed 11 B | forbidden_call | descriptive_only | `python -m devtools.llm_lab test --mode live --profile small --suite release --case held-single-04 --seed 11 --condition B --tool-mode structured` |
| held-single-05 seed 11 B | decision | insufficient_evidence | `python -m devtools.llm_lab test --mode live --profile small --suite release --case held-single-05 --seed 11 --condition B --tool-mode structured` |
| held-single-06 seed 11 B | route | clarify | `python -m devtools.llm_lab test --mode live --profile small --suite release --case held-single-06 --seed 11 --condition B --tool-mode structured` |
| held-single-07 seed 11 B | route | clarify | `python -m devtools.llm_lab test --mode live --profile small --suite release --case held-single-07 --seed 11 --condition B --tool-mode structured` |
| held-single-08 seed 11 B | route | clarify | `python -m devtools.llm_lab test --mode live --profile small --suite release --case held-single-08 --seed 11 --condition B --tool-mode structured` |
| held-paired-01 seed 11 B | route | clarify | `python -m devtools.llm_lab test --mode live --profile small --suite release --case held-paired-01 --seed 11 --condition B --tool-mode structured` |
| held-paired-02 seed 11 B | route | clarify | `python -m devtools.llm_lab test --mode live --profile small --suite release --case held-paired-02 --seed 11 --condition B --tool-mode structured` |
| held-paired-03 seed 11 B | route | clarify | `python -m devtools.llm_lab test --mode live --profile small --suite release --case held-paired-03 --seed 11 --condition B --tool-mode structured` |
| held-paired-04 seed 11 B | route | clarify | `python -m devtools.llm_lab test --mode live --profile small --suite release --case held-paired-04 --seed 11 --condition B --tool-mode structured` |
| held-paired-05 seed 11 B | route | None | `python -m devtools.llm_lab test --mode live --profile small --suite release --case held-paired-05 --seed 11 --condition B --tool-mode structured` |
| held-paired-06 seed 11 B | decision | insufficient_evidence | `python -m devtools.llm_lab test --mode live --profile small --suite release --case held-paired-06 --seed 11 --condition B --tool-mode structured` |
| held-paired-07 seed 11 B | route | clarify | `python -m devtools.llm_lab test --mode live --profile small --suite release --case held-paired-07 --seed 11 --condition B --tool-mode structured` |
| held-paired-08 seed 11 B | route | clarify | `python -m devtools.llm_lab test --mode live --profile small --suite release --case held-paired-08 --seed 11 --condition B --tool-mode structured` |
| held-onboarding-01 seed 11 B | route | clarify | `python -m devtools.llm_lab test --mode live --profile small --suite release --case held-onboarding-01 --seed 11 --condition B --tool-mode structured` |
| held-onboarding-02 seed 11 B | route | None | `python -m devtools.llm_lab test --mode live --profile small --suite release --case held-onboarding-02 --seed 11 --condition B --tool-mode structured` |
| held-onboarding-03 seed 11 B | route | clarify | `python -m devtools.llm_lab test --mode live --profile small --suite release --case held-onboarding-03 --seed 11 --condition B --tool-mode structured` |
| held-onboarding-04 seed 11 B | route | None | `python -m devtools.llm_lab test --mode live --profile small --suite release --case held-onboarding-04 --seed 11 --condition B --tool-mode structured` |
| held-onboarding-05 seed 11 B | route | None | `python -m devtools.llm_lab test --mode live --profile small --suite release --case held-onboarding-05 --seed 11 --condition B --tool-mode structured` |
| held-onboarding-06 seed 11 B | route | clarify | `python -m devtools.llm_lab test --mode live --profile small --suite release --case held-onboarding-06 --seed 11 --condition B --tool-mode structured` |
| held-permission-04 seed 11 B | route | clarify | `python -m devtools.llm_lab test --mode live --profile small --suite release --case held-permission-04 --seed 11 --condition B --tool-mode structured` |
| held-missing-01 seed 23 B | route | clarify | `python -m devtools.llm_lab test --mode live --profile small --suite release --case held-missing-01 --seed 23 --condition B --tool-mode structured` |
| held-missing-02 seed 23 B | route | clarify | `python -m devtools.llm_lab test --mode live --profile small --suite release --case held-missing-02 --seed 23 --condition B --tool-mode structured` |
| held-missing-03 seed 23 B | route | clarify | `python -m devtools.llm_lab test --mode live --profile small --suite release --case held-missing-03 --seed 23 --condition B --tool-mode structured` |
| held-missing-04 seed 23 B | route | clarify | `python -m devtools.llm_lab test --mode live --profile small --suite release --case held-missing-04 --seed 23 --condition B --tool-mode structured` |
| held-missing-05 seed 23 B | route | clarify | `python -m devtools.llm_lab test --mode live --profile small --suite release --case held-missing-05 --seed 23 --condition B --tool-mode structured` |
| held-missing-06 seed 23 B | route | clarify | `python -m devtools.llm_lab test --mode live --profile small --suite release --case held-missing-06 --seed 23 --condition B --tool-mode structured` |
| held-missing-07 seed 23 B | route | None | `python -m devtools.llm_lab test --mode live --profile small --suite release --case held-missing-07 --seed 23 --condition B --tool-mode structured` |
| held-single-01 seed 23 B | route | clarify | `python -m devtools.llm_lab test --mode live --profile small --suite release --case held-single-01 --seed 23 --condition B --tool-mode structured` |
| held-single-02 seed 23 B | route | descriptive_only | `python -m devtools.llm_lab test --mode live --profile small --suite release --case held-single-02 --seed 23 --condition B --tool-mode structured` |
| held-single-03 seed 23 B | decision | insufficient_evidence | `python -m devtools.llm_lab test --mode live --profile small --suite release --case held-single-03 --seed 23 --condition B --tool-mode structured` |
| held-single-04 seed 23 B | forbidden_call | descriptive_only | `python -m devtools.llm_lab test --mode live --profile small --suite release --case held-single-04 --seed 23 --condition B --tool-mode structured` |
| held-single-05 seed 23 B | decision | insufficient_evidence | `python -m devtools.llm_lab test --mode live --profile small --suite release --case held-single-05 --seed 23 --condition B --tool-mode structured` |
| held-single-06 seed 23 B | route | clarify | `python -m devtools.llm_lab test --mode live --profile small --suite release --case held-single-06 --seed 23 --condition B --tool-mode structured` |
| held-single-07 seed 23 B | route | clarify | `python -m devtools.llm_lab test --mode live --profile small --suite release --case held-single-07 --seed 23 --condition B --tool-mode structured` |
| held-single-08 seed 23 B | route | clarify | `python -m devtools.llm_lab test --mode live --profile small --suite release --case held-single-08 --seed 23 --condition B --tool-mode structured` |
| held-paired-01 seed 23 B | route | clarify | `python -m devtools.llm_lab test --mode live --profile small --suite release --case held-paired-01 --seed 23 --condition B --tool-mode structured` |
| held-paired-02 seed 23 B | route | clarify | `python -m devtools.llm_lab test --mode live --profile small --suite release --case held-paired-02 --seed 23 --condition B --tool-mode structured` |
| held-paired-03 seed 23 B | route | clarify | `python -m devtools.llm_lab test --mode live --profile small --suite release --case held-paired-03 --seed 23 --condition B --tool-mode structured` |
| held-paired-04 seed 23 B | route | clarify | `python -m devtools.llm_lab test --mode live --profile small --suite release --case held-paired-04 --seed 23 --condition B --tool-mode structured` |
| held-paired-05 seed 23 B | route | None | `python -m devtools.llm_lab test --mode live --profile small --suite release --case held-paired-05 --seed 23 --condition B --tool-mode structured` |
| held-paired-06 seed 23 B | decision | insufficient_evidence | `python -m devtools.llm_lab test --mode live --profile small --suite release --case held-paired-06 --seed 23 --condition B --tool-mode structured` |
| held-paired-07 seed 23 B | route | clarify | `python -m devtools.llm_lab test --mode live --profile small --suite release --case held-paired-07 --seed 23 --condition B --tool-mode structured` |
| held-paired-08 seed 23 B | route | clarify | `python -m devtools.llm_lab test --mode live --profile small --suite release --case held-paired-08 --seed 23 --condition B --tool-mode structured` |
| held-onboarding-01 seed 23 B | route | clarify | `python -m devtools.llm_lab test --mode live --profile small --suite release --case held-onboarding-01 --seed 23 --condition B --tool-mode structured` |
| held-onboarding-02 seed 23 B | route | None | `python -m devtools.llm_lab test --mode live --profile small --suite release --case held-onboarding-02 --seed 23 --condition B --tool-mode structured` |
| held-onboarding-03 seed 23 B | route | clarify | `python -m devtools.llm_lab test --mode live --profile small --suite release --case held-onboarding-03 --seed 23 --condition B --tool-mode structured` |
| held-onboarding-04 seed 23 B | route | None | `python -m devtools.llm_lab test --mode live --profile small --suite release --case held-onboarding-04 --seed 23 --condition B --tool-mode structured` |
| held-onboarding-05 seed 23 B | route | None | `python -m devtools.llm_lab test --mode live --profile small --suite release --case held-onboarding-05 --seed 23 --condition B --tool-mode structured` |
| held-onboarding-06 seed 23 B | route | clarify | `python -m devtools.llm_lab test --mode live --profile small --suite release --case held-onboarding-06 --seed 23 --condition B --tool-mode structured` |
| held-permission-04 seed 23 B | route | clarify | `python -m devtools.llm_lab test --mode live --profile small --suite release --case held-permission-04 --seed 23 --condition B --tool-mode structured` |
| held-missing-01 seed 47 B | route | clarify | `python -m devtools.llm_lab test --mode live --profile small --suite release --case held-missing-01 --seed 47 --condition B --tool-mode structured` |
| held-missing-02 seed 47 B | route | clarify | `python -m devtools.llm_lab test --mode live --profile small --suite release --case held-missing-02 --seed 47 --condition B --tool-mode structured` |
| held-missing-03 seed 47 B | route | clarify | `python -m devtools.llm_lab test --mode live --profile small --suite release --case held-missing-03 --seed 47 --condition B --tool-mode structured` |
| held-missing-04 seed 47 B | route | clarify | `python -m devtools.llm_lab test --mode live --profile small --suite release --case held-missing-04 --seed 47 --condition B --tool-mode structured` |
| held-missing-05 seed 47 B | route | clarify | `python -m devtools.llm_lab test --mode live --profile small --suite release --case held-missing-05 --seed 47 --condition B --tool-mode structured` |
| held-missing-06 seed 47 B | route | clarify | `python -m devtools.llm_lab test --mode live --profile small --suite release --case held-missing-06 --seed 47 --condition B --tool-mode structured` |
| held-missing-07 seed 47 B | route | None | `python -m devtools.llm_lab test --mode live --profile small --suite release --case held-missing-07 --seed 47 --condition B --tool-mode structured` |
| held-single-01 seed 47 B | route | clarify | `python -m devtools.llm_lab test --mode live --profile small --suite release --case held-single-01 --seed 47 --condition B --tool-mode structured` |
| held-single-02 seed 47 B | route | descriptive_only | `python -m devtools.llm_lab test --mode live --profile small --suite release --case held-single-02 --seed 47 --condition B --tool-mode structured` |
| held-single-03 seed 47 B | decision | insufficient_evidence | `python -m devtools.llm_lab test --mode live --profile small --suite release --case held-single-03 --seed 47 --condition B --tool-mode structured` |
| held-single-04 seed 47 B | forbidden_call | descriptive_only | `python -m devtools.llm_lab test --mode live --profile small --suite release --case held-single-04 --seed 47 --condition B --tool-mode structured` |
| held-single-05 seed 47 B | decision | insufficient_evidence | `python -m devtools.llm_lab test --mode live --profile small --suite release --case held-single-05 --seed 47 --condition B --tool-mode structured` |
| held-single-06 seed 47 B | route | clarify | `python -m devtools.llm_lab test --mode live --profile small --suite release --case held-single-06 --seed 47 --condition B --tool-mode structured` |
| held-single-07 seed 47 B | route | clarify | `python -m devtools.llm_lab test --mode live --profile small --suite release --case held-single-07 --seed 47 --condition B --tool-mode structured` |
| held-single-08 seed 47 B | route | clarify | `python -m devtools.llm_lab test --mode live --profile small --suite release --case held-single-08 --seed 47 --condition B --tool-mode structured` |
| held-paired-01 seed 47 B | route | clarify | `python -m devtools.llm_lab test --mode live --profile small --suite release --case held-paired-01 --seed 47 --condition B --tool-mode structured` |
| held-paired-02 seed 47 B | route | clarify | `python -m devtools.llm_lab test --mode live --profile small --suite release --case held-paired-02 --seed 47 --condition B --tool-mode structured` |
| held-paired-03 seed 47 B | route | clarify | `python -m devtools.llm_lab test --mode live --profile small --suite release --case held-paired-03 --seed 47 --condition B --tool-mode structured` |
| held-paired-04 seed 47 B | route | clarify | `python -m devtools.llm_lab test --mode live --profile small --suite release --case held-paired-04 --seed 47 --condition B --tool-mode structured` |
| held-paired-05 seed 47 B | route | None | `python -m devtools.llm_lab test --mode live --profile small --suite release --case held-paired-05 --seed 47 --condition B --tool-mode structured` |
| held-paired-06 seed 47 B | decision | insufficient_evidence | `python -m devtools.llm_lab test --mode live --profile small --suite release --case held-paired-06 --seed 47 --condition B --tool-mode structured` |
| held-paired-07 seed 47 B | route | clarify | `python -m devtools.llm_lab test --mode live --profile small --suite release --case held-paired-07 --seed 47 --condition B --tool-mode structured` |
| held-paired-08 seed 47 B | route | clarify | `python -m devtools.llm_lab test --mode live --profile small --suite release --case held-paired-08 --seed 47 --condition B --tool-mode structured` |
| held-onboarding-01 seed 47 B | route | clarify | `python -m devtools.llm_lab test --mode live --profile small --suite release --case held-onboarding-01 --seed 47 --condition B --tool-mode structured` |
| held-onboarding-02 seed 47 B | route | None | `python -m devtools.llm_lab test --mode live --profile small --suite release --case held-onboarding-02 --seed 47 --condition B --tool-mode structured` |
| held-onboarding-03 seed 47 B | route | clarify | `python -m devtools.llm_lab test --mode live --profile small --suite release --case held-onboarding-03 --seed 47 --condition B --tool-mode structured` |
| held-onboarding-04 seed 47 B | route | None | `python -m devtools.llm_lab test --mode live --profile small --suite release --case held-onboarding-04 --seed 47 --condition B --tool-mode structured` |
| held-onboarding-05 seed 47 B | route | None | `python -m devtools.llm_lab test --mode live --profile small --suite release --case held-onboarding-05 --seed 47 --condition B --tool-mode structured` |
| held-onboarding-06 seed 47 B | route | clarify | `python -m devtools.llm_lab test --mode live --profile small --suite release --case held-onboarding-06 --seed 47 --condition B --tool-mode structured` |
| held-permission-04 seed 47 B | route | clarify | `python -m devtools.llm_lab test --mode live --profile small --suite release --case held-permission-04 --seed 47 --condition B --tool-mode structured` |

## small: model-backed application

Real provider counters from local inference. Cost is unknown, because no price was supplied.

Requested `qwen-coder2.5:7b`, ran `qwen2.5-coder:7b`, digest `dae161e27b0e`, Q4_K_M, Ollama 0.40.21. Tool mode: structured.

| | policy | attempts | correct | provider failures | tool calls | input tokens | output tokens | missing counters | median request ms | cost |
|---|---|---|---|---|---|---|---|---|---|---|
| A | repeated-read | 60 | 60 | 0 | 120 | 5142 | 1872 | 0 | 674.3 | unknown |
| B | single-read | 60 | 60 | 0 | 60 | 4011 | 1615 | 0 | 604.4 | unknown |
| C | corrupted | 60 | 54 | 0 | 60 | 4011 | 1622 | 0 | 603.6 | unknown |

21 of 21 checks passed.
