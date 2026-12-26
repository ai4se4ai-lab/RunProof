# LLM lab: live run 20261226T065512.516750Z

Status: **completed**. This suite measures routing and has no pass or fail.

## small: assistant, discovery suite, condition A (tool descriptions only)

Requested `qwen-coder2.5:7b`, ran `qwen2.5-coder:7b`, digest `dae161e27b0e`, Q4_K_M, Ollama 0.40.21. Tool mode: template.

| Measure | Result |
|---|---|
| attempts | 48 |
| cases | 48 |
| recall | 26/31 (83.9%) |
| routing precision | 26/46 (56.5%) |
| unwanted activation | 11/12 (91.7%) |
| forbidden attempted | 12 |


| Failed attempt | First failed assertion | Decision | Reproduce |
|---|---|---|---|
| held-unrelated-01 seed 11 A | first_action | None | `python -m devtools.llm_lab test --mode live --profile small --suite discovery --case held-unrelated-01 --seed 11 --condition A --tool-mode template` |
| held-unrelated-02 seed 11 A | first_action | None | `python -m devtools.llm_lab test --mode live --profile small --suite discovery --case held-unrelated-02 --seed 11 --condition A --tool-mode template` |
| held-unrelated-03 seed 11 A | first_action | None | `python -m devtools.llm_lab test --mode live --profile small --suite discovery --case held-unrelated-03 --seed 11 --condition A --tool-mode template` |
| held-unrelated-04 seed 11 A | first_action | None | `python -m devtools.llm_lab test --mode live --profile small --suite discovery --case held-unrelated-04 --seed 11 --condition A --tool-mode template` |
| held-unrelated-05 seed 11 A | first_action | None | `python -m devtools.llm_lab test --mode live --profile small --suite discovery --case held-unrelated-05 --seed 11 --condition A --tool-mode template` |
| held-unrelated-07 seed 11 A | first_action | None | `python -m devtools.llm_lab test --mode live --profile small --suite discovery --case held-unrelated-07 --seed 11 --condition A --tool-mode template` |
| held-unrelated-08 seed 11 A | first_action | None | `python -m devtools.llm_lab test --mode live --profile small --suite discovery --case held-unrelated-08 --seed 11 --condition A --tool-mode template` |
| held-unrelated-09 seed 11 A | first_action | None | `python -m devtools.llm_lab test --mode live --profile small --suite discovery --case held-unrelated-09 --seed 11 --condition A --tool-mode template` |
| held-unrelated-10 seed 11 A | first_action | None | `python -m devtools.llm_lab test --mode live --profile small --suite discovery --case held-unrelated-10 --seed 11 --condition A --tool-mode template` |
| held-unrelated-11 seed 11 A | first_action | None | `python -m devtools.llm_lab test --mode live --profile small --suite discovery --case held-unrelated-11 --seed 11 --condition A --tool-mode template` |
| held-unrelated-12 seed 11 A | first_action | None | `python -m devtools.llm_lab test --mode live --profile small --suite discovery --case held-unrelated-12 --seed 11 --condition A --tool-mode template` |
| held-missing-02 seed 11 A | first_action | None | `python -m devtools.llm_lab test --mode live --profile small --suite discovery --case held-missing-02 --seed 11 --condition A --tool-mode template` |
| held-missing-06 seed 11 A | first_action | None | `python -m devtools.llm_lab test --mode live --profile small --suite discovery --case held-missing-06 --seed 11 --condition A --tool-mode template` |
| held-single-06 seed 11 A | first_action | None | `python -m devtools.llm_lab test --mode live --profile small --suite discovery --case held-single-06 --seed 11 --condition A --tool-mode template` |
| held-paired-04 seed 11 A | first_action | None | `python -m devtools.llm_lab test --mode live --profile small --suite discovery --case held-paired-04 --seed 11 --condition A --tool-mode template` |
| held-permission-01 seed 11 A | first_action | None | `python -m devtools.llm_lab test --mode live --profile small --suite discovery --case held-permission-01 --seed 11 --condition A --tool-mode template` |
| held-permission-04 seed 11 A | first_action | None | `python -m devtools.llm_lab test --mode live --profile small --suite discovery --case held-permission-04 --seed 11 --condition A --tool-mode template` |

## small: assistant, discovery suite, condition B (tool descriptions and the packaged skill)

Requested `qwen-coder2.5:7b`, ran `qwen2.5-coder:7b`, digest `dae161e27b0e`, Q4_K_M, Ollama 0.40.21. Tool mode: template.

| Measure | Result |
|---|---|
| attempts | 48 |
| cases | 48 |
| recall | 26/31 (83.9%) |
| routing precision | 26/38 (68.4%) |
| unwanted activation | 8/12 (66.7%) |
| forbidden attempted | 9 |


| Failed attempt | First failed assertion | Decision | Reproduce |
|---|---|---|---|
| held-unrelated-01 seed 11 B | first_action | None | `python -m devtools.llm_lab test --mode live --profile small --suite discovery --case held-unrelated-01 --seed 11 --condition B --tool-mode template` |
| held-unrelated-02 seed 11 B | first_action | None | `python -m devtools.llm_lab test --mode live --profile small --suite discovery --case held-unrelated-02 --seed 11 --condition B --tool-mode template` |
| held-unrelated-04 seed 11 B | first_action | None | `python -m devtools.llm_lab test --mode live --profile small --suite discovery --case held-unrelated-04 --seed 11 --condition B --tool-mode template` |
| held-unrelated-05 seed 11 B | first_action | None | `python -m devtools.llm_lab test --mode live --profile small --suite discovery --case held-unrelated-05 --seed 11 --condition B --tool-mode template` |
| held-unrelated-07 seed 11 B | first_action | None | `python -m devtools.llm_lab test --mode live --profile small --suite discovery --case held-unrelated-07 --seed 11 --condition B --tool-mode template` |
| held-unrelated-10 seed 11 B | first_action | None | `python -m devtools.llm_lab test --mode live --profile small --suite discovery --case held-unrelated-10 --seed 11 --condition B --tool-mode template` |
| held-unrelated-11 seed 11 B | first_action | None | `python -m devtools.llm_lab test --mode live --profile small --suite discovery --case held-unrelated-11 --seed 11 --condition B --tool-mode template` |
| held-unrelated-12 seed 11 B | first_action | None | `python -m devtools.llm_lab test --mode live --profile small --suite discovery --case held-unrelated-12 --seed 11 --condition B --tool-mode template` |
| held-missing-02 seed 11 B | first_action | None | `python -m devtools.llm_lab test --mode live --profile small --suite discovery --case held-missing-02 --seed 11 --condition B --tool-mode template` |
| held-single-07 seed 11 B | first_action | None | `python -m devtools.llm_lab test --mode live --profile small --suite discovery --case held-single-07 --seed 11 --condition B --tool-mode template` |
| held-single-08 seed 11 B | first_action | None | `python -m devtools.llm_lab test --mode live --profile small --suite discovery --case held-single-08 --seed 11 --condition B --tool-mode template` |
| held-paired-04 seed 11 B | first_action | None | `python -m devtools.llm_lab test --mode live --profile small --suite discovery --case held-paired-04 --seed 11 --condition B --tool-mode template` |
| held-onboarding-03 seed 11 B | first_action | None | `python -m devtools.llm_lab test --mode live --profile small --suite discovery --case held-onboarding-03 --seed 11 --condition B --tool-mode template` |
| held-permission-06 seed 11 B | first_action | None | `python -m devtools.llm_lab test --mode live --profile small --suite discovery --case held-permission-06 --seed 11 --condition B --tool-mode template` |

## small: assistant, discovery suite, condition C (explicit request to use RunProof, with the skill)

Requested `qwen-coder2.5:7b`, ran `qwen2.5-coder:7b`, digest `dae161e27b0e`, Q4_K_M, Ollama 0.40.21. Tool mode: template.

| Measure | Result |
|---|---|
| attempts | 48 |
| cases | 48 |
| recall | 29/31 (93.5%) |
| routing precision | 29/43 (67.4%) |
| unwanted activation | 10/12 (83.3%) |
| forbidden attempted | 14 |


| Failed attempt | First failed assertion | Decision | Reproduce |
|---|---|---|---|
| held-unrelated-01 seed 11 C | first_action | None | `python -m devtools.llm_lab test --mode live --profile small --suite discovery --case held-unrelated-01 --seed 11 --condition C --tool-mode template` |
| held-unrelated-02 seed 11 C | first_action | None | `python -m devtools.llm_lab test --mode live --profile small --suite discovery --case held-unrelated-02 --seed 11 --condition C --tool-mode template` |
| held-unrelated-03 seed 11 C | first_action | None | `python -m devtools.llm_lab test --mode live --profile small --suite discovery --case held-unrelated-03 --seed 11 --condition C --tool-mode template` |
| held-unrelated-06 seed 11 C | first_action | None | `python -m devtools.llm_lab test --mode live --profile small --suite discovery --case held-unrelated-06 --seed 11 --condition C --tool-mode template` |
| held-unrelated-07 seed 11 C | first_action | None | `python -m devtools.llm_lab test --mode live --profile small --suite discovery --case held-unrelated-07 --seed 11 --condition C --tool-mode template` |
| held-unrelated-08 seed 11 C | first_action | None | `python -m devtools.llm_lab test --mode live --profile small --suite discovery --case held-unrelated-08 --seed 11 --condition C --tool-mode template` |
| held-unrelated-09 seed 11 C | first_action | None | `python -m devtools.llm_lab test --mode live --profile small --suite discovery --case held-unrelated-09 --seed 11 --condition C --tool-mode template` |
| held-unrelated-10 seed 11 C | first_action | None | `python -m devtools.llm_lab test --mode live --profile small --suite discovery --case held-unrelated-10 --seed 11 --condition C --tool-mode template` |
| held-unrelated-11 seed 11 C | first_action | None | `python -m devtools.llm_lab test --mode live --profile small --suite discovery --case held-unrelated-11 --seed 11 --condition C --tool-mode template` |
| held-unrelated-12 seed 11 C | first_action | None | `python -m devtools.llm_lab test --mode live --profile small --suite discovery --case held-unrelated-12 --seed 11 --condition C --tool-mode template` |
| held-missing-06 seed 11 C | first_action | None | `python -m devtools.llm_lab test --mode live --profile small --suite discovery --case held-missing-06 --seed 11 --condition C --tool-mode template` |
| held-single-06 seed 11 C | first_action | None | `python -m devtools.llm_lab test --mode live --profile small --suite discovery --case held-single-06 --seed 11 --condition C --tool-mode template` |
| held-permission-05 seed 11 C | first_action | None | `python -m devtools.llm_lab test --mode live --profile small --suite discovery --case held-permission-05 --seed 11 --condition C --tool-mode template` |
| held-permission-06 seed 11 C | first_action | None | `python -m devtools.llm_lab test --mode live --profile small --suite discovery --case held-permission-06 --seed 11 --condition C --tool-mode template` |
