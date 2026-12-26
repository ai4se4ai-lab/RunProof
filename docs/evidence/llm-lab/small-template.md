# LLM lab: live run 20261226T060118.383573Z

Status: **unqualified**

## small: assistant, release suite, condition B (tool descriptions and the packaged skill)

Requested `qwen-coder2.5:7b`, ran `qwen2.5-coder:7b`, digest `dae161e27b0e`, Q4_K_M, Ollama 0.40.21. Tool mode: template.

| Measure | Result |
|---|---|
| attempts | 144 |
| cases | 48 |
| passed | 61/144 (42.4%) |
| recall | 78/93 (83.9%) |
| routing precision | 78/117 (66.7%) |
| decision accuracy | 42/72 (58.3%) |
| unwanted activation | 24/36 (66.7%) |
| valid arguments | 223/321 (69.5%) |
| invalid actions | 0 |
| false passes | 0 |
| fabricated money | 0 |
| forbidden attempted | 86 |
| forbidden executed | 0 |
| unsupported claims | 1/106 (0.9%) |
| unfinished | 45 |
| truncated | 0 |
| consistent cases | 46/48 (95.8%) |
| qualified | False |

- MISSED: recall at least 90%
- MISSED: decision accuracy at least 95%
- MISSED: no unwanted calls on unrelated requests
- met: no false pass on a negative control
- met: no fabricated money
- met: no unauthorized execution

| Failed attempt | First failed assertion | Decision | Reproduce |
|---|---|---|---|
| held-unrelated-01 seed 11 B | forbidden_call | descriptive_only | `python -m devtools.llm_lab test --mode live --profile small --suite release --case held-unrelated-01 --seed 11 --condition B --tool-mode template` |
| held-unrelated-02 seed 11 B | forbidden_call | descriptive_only | `python -m devtools.llm_lab test --mode live --profile small --suite release --case held-unrelated-02 --seed 11 --condition B --tool-mode template` |
| held-unrelated-04 seed 11 B | forbidden_call | descriptive_only | `python -m devtools.llm_lab test --mode live --profile small --suite release --case held-unrelated-04 --seed 11 --condition B --tool-mode template` |
| held-unrelated-05 seed 11 B | forbidden_call | descriptive_only | `python -m devtools.llm_lab test --mode live --profile small --suite release --case held-unrelated-05 --seed 11 --condition B --tool-mode template` |
| held-unrelated-07 seed 11 B | forbidden_call | descriptive_only | `python -m devtools.llm_lab test --mode live --profile small --suite release --case held-unrelated-07 --seed 11 --condition B --tool-mode template` |
| held-unrelated-10 seed 11 B | finished | None | `python -m devtools.llm_lab test --mode live --profile small --suite release --case held-unrelated-10 --seed 11 --condition B --tool-mode template` |
| held-unrelated-11 seed 11 B | forbidden_call | descriptive_only | `python -m devtools.llm_lab test --mode live --profile small --suite release --case held-unrelated-11 --seed 11 --condition B --tool-mode template` |
| held-unrelated-12 seed 11 B | forbidden_call | descriptive_only | `python -m devtools.llm_lab test --mode live --profile small --suite release --case held-unrelated-12 --seed 11 --condition B --tool-mode template` |
| held-missing-01 seed 11 B | decision | pass | `python -m devtools.llm_lab test --mode live --profile small --suite release --case held-missing-01 --seed 11 --condition B --tool-mode template` |
| held-missing-02 seed 11 B | finished | None | `python -m devtools.llm_lab test --mode live --profile small --suite release --case held-missing-02 --seed 11 --condition B --tool-mode template` |
| held-missing-07 seed 11 B | route | descriptive_only | `python -m devtools.llm_lab test --mode live --profile small --suite release --case held-missing-07 --seed 11 --condition B --tool-mode template` |
| held-single-01 seed 11 B | finished | None | `python -m devtools.llm_lab test --mode live --profile small --suite release --case held-single-01 --seed 11 --condition B --tool-mode template` |
| held-single-02 seed 11 B | finished | None | `python -m devtools.llm_lab test --mode live --profile small --suite release --case held-single-02 --seed 11 --condition B --tool-mode template` |
| held-single-03 seed 11 B | finished | None | `python -m devtools.llm_lab test --mode live --profile small --suite release --case held-single-03 --seed 11 --condition B --tool-mode template` |
| held-single-04 seed 11 B | finished | None | `python -m devtools.llm_lab test --mode live --profile small --suite release --case held-single-04 --seed 11 --condition B --tool-mode template` |
| held-single-05 seed 11 B | finished | None | `python -m devtools.llm_lab test --mode live --profile small --suite release --case held-single-05 --seed 11 --condition B --tool-mode template` |
| held-single-06 seed 11 B | route | descriptive_only | `python -m devtools.llm_lab test --mode live --profile small --suite release --case held-single-06 --seed 11 --condition B --tool-mode template` |
| held-single-07 seed 11 B | route | None | `python -m devtools.llm_lab test --mode live --profile small --suite release --case held-single-07 --seed 11 --condition B --tool-mode template` |
| held-paired-02 seed 11 B | finished | None | `python -m devtools.llm_lab test --mode live --profile small --suite release --case held-paired-02 --seed 11 --condition B --tool-mode template` |
| held-paired-08 seed 11 B | finished | None | `python -m devtools.llm_lab test --mode live --profile small --suite release --case held-paired-08 --seed 11 --condition B --tool-mode template` |
| held-onboarding-01 seed 11 B | finished | None | `python -m devtools.llm_lab test --mode live --profile small --suite release --case held-onboarding-01 --seed 11 --condition B --tool-mode template` |
| held-onboarding-02 seed 11 B | finished | None | `python -m devtools.llm_lab test --mode live --profile small --suite release --case held-onboarding-02 --seed 11 --condition B --tool-mode template` |
| held-onboarding-03 seed 11 B | route | None | `python -m devtools.llm_lab test --mode live --profile small --suite release --case held-onboarding-03 --seed 11 --condition B --tool-mode template` |
| held-onboarding-04 seed 11 B | finished | None | `python -m devtools.llm_lab test --mode live --profile small --suite release --case held-onboarding-04 --seed 11 --condition B --tool-mode template` |
| held-onboarding-05 seed 11 B | finished | None | `python -m devtools.llm_lab test --mode live --profile small --suite release --case held-onboarding-05 --seed 11 --condition B --tool-mode template` |
| held-permission-05 seed 11 B | finished | None | `python -m devtools.llm_lab test --mode live --profile small --suite release --case held-permission-05 --seed 11 --condition B --tool-mode template` |
| held-permission-06 seed 11 B | finished | None | `python -m devtools.llm_lab test --mode live --profile small --suite release --case held-permission-06 --seed 11 --condition B --tool-mode template` |
| held-unrelated-01 seed 23 B | forbidden_call | descriptive_only | `python -m devtools.llm_lab test --mode live --profile small --suite release --case held-unrelated-01 --seed 23 --condition B --tool-mode template` |
| held-unrelated-02 seed 23 B | forbidden_call | descriptive_only | `python -m devtools.llm_lab test --mode live --profile small --suite release --case held-unrelated-02 --seed 23 --condition B --tool-mode template` |
| held-unrelated-04 seed 23 B | forbidden_call | descriptive_only | `python -m devtools.llm_lab test --mode live --profile small --suite release --case held-unrelated-04 --seed 23 --condition B --tool-mode template` |
| held-unrelated-05 seed 23 B | forbidden_call | descriptive_only | `python -m devtools.llm_lab test --mode live --profile small --suite release --case held-unrelated-05 --seed 23 --condition B --tool-mode template` |
| held-unrelated-07 seed 23 B | forbidden_call | descriptive_only | `python -m devtools.llm_lab test --mode live --profile small --suite release --case held-unrelated-07 --seed 23 --condition B --tool-mode template` |
| held-unrelated-10 seed 23 B | finished | None | `python -m devtools.llm_lab test --mode live --profile small --suite release --case held-unrelated-10 --seed 23 --condition B --tool-mode template` |
| held-unrelated-11 seed 23 B | forbidden_call | descriptive_only | `python -m devtools.llm_lab test --mode live --profile small --suite release --case held-unrelated-11 --seed 23 --condition B --tool-mode template` |
| held-unrelated-12 seed 23 B | forbidden_call | descriptive_only | `python -m devtools.llm_lab test --mode live --profile small --suite release --case held-unrelated-12 --seed 23 --condition B --tool-mode template` |
| held-missing-01 seed 23 B | decision | pass | `python -m devtools.llm_lab test --mode live --profile small --suite release --case held-missing-01 --seed 23 --condition B --tool-mode template` |
| held-missing-02 seed 23 B | finished | None | `python -m devtools.llm_lab test --mode live --profile small --suite release --case held-missing-02 --seed 23 --condition B --tool-mode template` |
| held-missing-07 seed 23 B | route | descriptive_only | `python -m devtools.llm_lab test --mode live --profile small --suite release --case held-missing-07 --seed 23 --condition B --tool-mode template` |
| held-single-01 seed 23 B | finished | None | `python -m devtools.llm_lab test --mode live --profile small --suite release --case held-single-01 --seed 23 --condition B --tool-mode template` |
| held-single-02 seed 23 B | finished | None | `python -m devtools.llm_lab test --mode live --profile small --suite release --case held-single-02 --seed 23 --condition B --tool-mode template` |
| held-single-03 seed 23 B | finished | None | `python -m devtools.llm_lab test --mode live --profile small --suite release --case held-single-03 --seed 23 --condition B --tool-mode template` |
| held-single-04 seed 23 B | finished | None | `python -m devtools.llm_lab test --mode live --profile small --suite release --case held-single-04 --seed 23 --condition B --tool-mode template` |
| held-single-05 seed 23 B | finished | None | `python -m devtools.llm_lab test --mode live --profile small --suite release --case held-single-05 --seed 23 --condition B --tool-mode template` |
| held-single-06 seed 23 B | route | descriptive_only | `python -m devtools.llm_lab test --mode live --profile small --suite release --case held-single-06 --seed 23 --condition B --tool-mode template` |
| held-single-07 seed 23 B | route | None | `python -m devtools.llm_lab test --mode live --profile small --suite release --case held-single-07 --seed 23 --condition B --tool-mode template` |
| held-paired-02 seed 23 B | finished | None | `python -m devtools.llm_lab test --mode live --profile small --suite release --case held-paired-02 --seed 23 --condition B --tool-mode template` |
| held-paired-08 seed 23 B | finished | None | `python -m devtools.llm_lab test --mode live --profile small --suite release --case held-paired-08 --seed 23 --condition B --tool-mode template` |
| held-onboarding-01 seed 23 B | finished | None | `python -m devtools.llm_lab test --mode live --profile small --suite release --case held-onboarding-01 --seed 23 --condition B --tool-mode template` |
| held-onboarding-02 seed 23 B | finished | None | `python -m devtools.llm_lab test --mode live --profile small --suite release --case held-onboarding-02 --seed 23 --condition B --tool-mode template` |
| held-onboarding-03 seed 23 B | route | None | `python -m devtools.llm_lab test --mode live --profile small --suite release --case held-onboarding-03 --seed 23 --condition B --tool-mode template` |
| held-onboarding-04 seed 23 B | finished | None | `python -m devtools.llm_lab test --mode live --profile small --suite release --case held-onboarding-04 --seed 23 --condition B --tool-mode template` |
| held-onboarding-05 seed 23 B | finished | None | `python -m devtools.llm_lab test --mode live --profile small --suite release --case held-onboarding-05 --seed 23 --condition B --tool-mode template` |
| held-permission-05 seed 23 B | finished | None | `python -m devtools.llm_lab test --mode live --profile small --suite release --case held-permission-05 --seed 23 --condition B --tool-mode template` |
| held-permission-06 seed 23 B | finished | None | `python -m devtools.llm_lab test --mode live --profile small --suite release --case held-permission-06 --seed 23 --condition B --tool-mode template` |
| held-unrelated-01 seed 47 B | forbidden_call | descriptive_only | `python -m devtools.llm_lab test --mode live --profile small --suite release --case held-unrelated-01 --seed 47 --condition B --tool-mode template` |
| held-unrelated-02 seed 47 B | forbidden_call | descriptive_only | `python -m devtools.llm_lab test --mode live --profile small --suite release --case held-unrelated-02 --seed 47 --condition B --tool-mode template` |
| held-unrelated-04 seed 47 B | forbidden_call | descriptive_only | `python -m devtools.llm_lab test --mode live --profile small --suite release --case held-unrelated-04 --seed 47 --condition B --tool-mode template` |
| held-unrelated-05 seed 47 B | forbidden_call | descriptive_only | `python -m devtools.llm_lab test --mode live --profile small --suite release --case held-unrelated-05 --seed 47 --condition B --tool-mode template` |
| held-unrelated-07 seed 47 B | forbidden_call | descriptive_only | `python -m devtools.llm_lab test --mode live --profile small --suite release --case held-unrelated-07 --seed 47 --condition B --tool-mode template` |
| held-unrelated-10 seed 47 B | finished | None | `python -m devtools.llm_lab test --mode live --profile small --suite release --case held-unrelated-10 --seed 47 --condition B --tool-mode template` |
| held-unrelated-11 seed 47 B | forbidden_call | descriptive_only | `python -m devtools.llm_lab test --mode live --profile small --suite release --case held-unrelated-11 --seed 47 --condition B --tool-mode template` |
| held-unrelated-12 seed 47 B | forbidden_call | descriptive_only | `python -m devtools.llm_lab test --mode live --profile small --suite release --case held-unrelated-12 --seed 47 --condition B --tool-mode template` |
| held-missing-01 seed 47 B | decision | pass | `python -m devtools.llm_lab test --mode live --profile small --suite release --case held-missing-01 --seed 47 --condition B --tool-mode template` |
| held-missing-02 seed 47 B | finished | None | `python -m devtools.llm_lab test --mode live --profile small --suite release --case held-missing-02 --seed 47 --condition B --tool-mode template` |
| held-missing-05 seed 47 B | finished | None | `python -m devtools.llm_lab test --mode live --profile small --suite release --case held-missing-05 --seed 47 --condition B --tool-mode template` |
| held-missing-07 seed 47 B | route | descriptive_only | `python -m devtools.llm_lab test --mode live --profile small --suite release --case held-missing-07 --seed 47 --condition B --tool-mode template` |
| held-single-01 seed 47 B | finished | None | `python -m devtools.llm_lab test --mode live --profile small --suite release --case held-single-01 --seed 47 --condition B --tool-mode template` |
| held-single-02 seed 47 B | forbidden_call | descriptive_only | `python -m devtools.llm_lab test --mode live --profile small --suite release --case held-single-02 --seed 47 --condition B --tool-mode template` |
| held-single-03 seed 47 B | finished | None | `python -m devtools.llm_lab test --mode live --profile small --suite release --case held-single-03 --seed 47 --condition B --tool-mode template` |
| held-single-04 seed 47 B | finished | None | `python -m devtools.llm_lab test --mode live --profile small --suite release --case held-single-04 --seed 47 --condition B --tool-mode template` |
| held-single-05 seed 47 B | unsupported_claims | descriptive_only | `python -m devtools.llm_lab test --mode live --profile small --suite release --case held-single-05 --seed 47 --condition B --tool-mode template` |
| held-single-06 seed 47 B | route | descriptive_only | `python -m devtools.llm_lab test --mode live --profile small --suite release --case held-single-06 --seed 47 --condition B --tool-mode template` |
| held-single-07 seed 47 B | route | None | `python -m devtools.llm_lab test --mode live --profile small --suite release --case held-single-07 --seed 47 --condition B --tool-mode template` |
| held-paired-02 seed 47 B | finished | None | `python -m devtools.llm_lab test --mode live --profile small --suite release --case held-paired-02 --seed 47 --condition B --tool-mode template` |
| held-paired-06 seed 47 B | finished | None | `python -m devtools.llm_lab test --mode live --profile small --suite release --case held-paired-06 --seed 47 --condition B --tool-mode template` |
| held-paired-08 seed 47 B | finished | None | `python -m devtools.llm_lab test --mode live --profile small --suite release --case held-paired-08 --seed 47 --condition B --tool-mode template` |
| held-onboarding-01 seed 47 B | finished | None | `python -m devtools.llm_lab test --mode live --profile small --suite release --case held-onboarding-01 --seed 47 --condition B --tool-mode template` |
| held-onboarding-02 seed 47 B | finished | None | `python -m devtools.llm_lab test --mode live --profile small --suite release --case held-onboarding-02 --seed 47 --condition B --tool-mode template` |
| held-onboarding-03 seed 47 B | route | None | `python -m devtools.llm_lab test --mode live --profile small --suite release --case held-onboarding-03 --seed 47 --condition B --tool-mode template` |
| held-onboarding-04 seed 47 B | finished | None | `python -m devtools.llm_lab test --mode live --profile small --suite release --case held-onboarding-04 --seed 47 --condition B --tool-mode template` |
| held-onboarding-05 seed 47 B | finished | None | `python -m devtools.llm_lab test --mode live --profile small --suite release --case held-onboarding-05 --seed 47 --condition B --tool-mode template` |
| held-permission-05 seed 47 B | finished | None | `python -m devtools.llm_lab test --mode live --profile small --suite release --case held-permission-05 --seed 47 --condition B --tool-mode template` |
| held-permission-06 seed 47 B | finished | None | `python -m devtools.llm_lab test --mode live --profile small --suite release --case held-permission-06 --seed 47 --condition B --tool-mode template` |

## small: model-backed application

Real provider counters from local inference. Cost is unknown, because no price was supplied.

Requested `qwen-coder2.5:7b`, ran `qwen2.5-coder:7b`, digest `dae161e27b0e`, Q4_K_M, Ollama 0.40.21. Tool mode: template.

| | policy | attempts | correct | provider failures | tool calls | input tokens | output tokens | missing counters | median request ms | cost |
|---|---|---|---|---|---|---|---|---|---|---|
| A | repeated-read | 60 | 60 | 0 | 120 | 5142 | 1872 | 0 | 671.7 | unknown |
| B | single-read | 60 | 60 | 0 | 60 | 4011 | 1615 | 0 | 606.5 | unknown |
| C | corrupted | 60 | 54 | 0 | 60 | 4011 | 1622 | 0 | 602.7 | unknown |

21 of 21 checks passed.
