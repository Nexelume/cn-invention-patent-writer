# Candidate invention dashboard

Generate a standalone HTML page when the user requests a dashboard or invention exploration files. The page embeds the candidate material locally. A browser is sufficient to read it.

## Input and export

Use the existing [opportunity record](opportunity-record.md). Reuse its original route IDs internally. Show the current candidate routes together, including provisional or deferred routes, with their recorded judgment and evidence gaps. A request to simplify the controls changes presentation only. Do not hide routes or reclassify them as baselines during export. Keep genuine comparison-only baselines, rejected routes, prior grades and earlier decisions in the linked record. Do not use IDs as visible titles. If no current candidate has emerged, say so.

A visible invention candidate needs a specific proposed technical relationship and a stated difference. An existing measurement method without such a difference belongs in the comparison evidence. Preserve its rejection or evidence gap in the record.

Write a descriptive Chinese title. Each card gives the background, closest public solution, concrete technical deficiency, problem to solve, proposed mechanism, expected benefit and difference from existing patents. Expand the technical evidence to show source locators, validation steps and any available review findings. Keep expected effects separate from any recorded results. If the closest publication or distinction is unresolved, say what remains to be checked.

Before assessment, the optional route `candidate_summary` gives `background`, `closest_existing_solution`, `technical_shortcoming`, `technical_problem`, `expected_benefit` and `patent_difference`. Populate them from material actually available. Use `purpose: "BASELINE"` only where the route's documented role is comparison-only. Preserve the user's requested candidate breadth. No field is needed for an ordinary or deferred candidate. Optional `supporting_sources` lists `title`, `url` and `locator` for checked source links. Previous records without these fields still work. In an assessed card, use the current assessment for the closest publication and the distinguishing mechanism.

Run from the skill directory, replacing the file paths as needed.

```text
python -B -X utf8 scripts/build_candidate_dashboard.py 工作流记录.json --output 候选发明点看板.html
```

The script validates the opportunity record before export. Use `--replace` to refresh an existing dashboard at the requested path. Preserve the dashboard and record's relative locations if moving the files together.

## Review the result

Verify that the visible titles describe actual candidate inventions, reference baselines are kept in the record, required technical sections are readable and at least one real source locator can be found. Do not regrade, invent evidence or draft patent text during export.
