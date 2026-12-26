# Pilot with five developers

This is a plan. No pilot has been run, and there is no evidence of demand yet.

## Who

Five Python developers outside the project who maintain an agent or another model-backed application. Participation is voluntary. Notes are taken by hand. The SDK contains no tracking. Ask before you record anything, and never collect their traces.

## Session, 45 minutes

Give only the README. Do not help until ten minutes have passed without progress, and note when you do.

| Step | Record |
|---|---|
| 1. Install from scratch and run the demo | Minutes to the first report, help needed |
| 2. "What did the demo show?" | Their own words |
| 3. Instrument one function of their application | Number of edits, minutes |
| 4. Find something in the report | Was it real? Could they act on it? Any false finding? |
| 5. Try one change and compare | Decision, change in task quality |
| 6. Optional: ask their coding assistant the same question | Host, was RunProof used, was the answer right? |
| 7. "Would you keep this check in CI? What would you remove?" | Answer |

Ask again after seven days whether they used it.

## Decision rule

Continue if at least **four of five** get a report without help within ten minutes, and at least **three** can explain an actionable finding in their own application. Otherwise, list the obstacles and fix them before adding features.

Report the number of participants and each miss. A demo that worked is not the same as a finding in someone's own project.
