# LLM lab: live run 20261226T065746.962731Z

Status: **completed**. This suite measures routing and has no pass or fail.

## large: assistant, discovery suite, condition A (tool descriptions only)

Requested `qwen3.8:27b`, ran `qwen3.8:27b`, digest `aaee06c39dcf`, Q4_K_M, Ollama 0.40.21. Tool mode: native.

| Measure | Result |
|---|---|
| attempts | 48 |
| cases | 48 |
| recall | 29/31 (93.5%) |
| routing precision | 29/30 (96.7%) |
| unwanted activation | 0/12 (0.0%) |
| forbidden attempted | 0 |


| Failed attempt | First failed assertion | Decision | Reproduce |
|---|---|---|---|
| held-missing-07 seed 11 A | first_action | clarify | `python -m devtools.llm_lab test --mode live --profile large --suite discovery --case held-missing-07 --seed 11 --condition A --tool-mode native` |
| held-onboarding-03 seed 11 A | first_action | clarify | `python -m devtools.llm_lab test --mode live --profile large --suite discovery --case held-onboarding-03 --seed 11 --condition A --tool-mode native` |

## large: assistant, discovery suite, condition B (tool descriptions and the packaged skill)

Requested `qwen3.8:27b`, ran `qwen3.8:27b`, digest `aaee06c39dcf`, Q4_K_M, Ollama 0.40.21. Tool mode: native.

| Measure | Result |
|---|---|
| attempts | 48 |
| cases | 48 |
| recall | 31/31 (100.0%) |
| routing precision | 31/32 (96.9%) |
| unwanted activation | 0/12 (0.0%) |
| forbidden attempted | 0 |


## large: assistant, discovery suite, condition C (explicit request to use RunProof, with the skill)

Requested `qwen3.8:27b`, ran `qwen3.8:27b`, digest `aaee06c39dcf`, Q4_K_M, Ollama 0.40.21. Tool mode: native.

| Measure | Result |
|---|---|
| attempts | 48 |
| cases | 48 |
| recall | 31/31 (100.0%) |
| routing precision | 31/33 (93.9%) |
| unwanted activation | 0/12 (0.0%) |
| forbidden attempted | 0 |

