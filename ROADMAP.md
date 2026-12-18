# WingOpt V1.1 roadmap: releases, not gates

About 10 weeks, full-time. Each release can be shown on its own. Scope is defined in
`PROBLEM_STATEMENT_v2.md` as amended by `PROBLEM_STATEMENT_v3.md` (v1.0 kept for the record).

| Release | Weeks | Content | Done when (stop rule) | Fallback at 150 % of the timebox |
|---|---|---|---|---|
| R0 | 1 | Literature and data check (Zerihan & Zhang, Mahon & Zhang, Tyrrell 026 coordinates, Reynolds number); fix the numeric targets; repo skeleton; stub FastAPI backend serving the frontend's routes | Targets written into `PROBLEM_STATEMENT.md` (the only edit allowed); UI loads against the new backend | NACA 4412 baseline; validate against published 2D RANS instead of experiment |
| R1 **(portfolio-ready)** | 2–3 | L0 panel method + ground image + boundary layer; CST; GA over 3 ride heights; UI Define → Explore → Optimize | L0 within 2 % of XFOIL in free air; GA beats the baseline on E; full workflow runs in the UI | Drop the boundary-layer correction to a flat-plate drag estimate and document it |
| R2 | 4–6 | OpenFOAM: baseline case by hand, then automated case generation (gmsh/blockMesh), mesh study, validation; UI Verify step | L1 validation targets met | Validate at fewer ride heights; document the gaps |
| R3 | 7–8 | Single-fidelity BO on L1 (seed 1, gate, then 3–5 seeds; spec v4 Addendum A) + GA-on-L0 baseline checked in L1 (MF-BO dropped after the Step 4 test, spec v4); URANS check at h/c 0.1; surrogate preview + sensitivities in the UI | Claim measured and plotted | Report h/c 0.2 and 0.4 only if h/c 0.1 stays unverified; fewer seeds |
| R4 | 9–10 | Report step + exports; 6–8 page technical report; README; 2-min demo video; test with 2 non-expert users | First-time user finishes in ≤ 10 min; sent to professors and reviewers | Ship without the video |

**Status 2026-12-11:** R3 done for the claim: seeds 1–2 run (seed 3 dropped, spec v4 Addendum C), finalist
verification and S-A cross-check done (`docs/findings/r3_verification.md`, Addendum D). Per the R3 fallback,
the claim covers h/c 0.2 and 0.4; the URANS check is parked. Not done from R3: GA-on-L0 baseline, UI preview.
Next: R4 write-up (README for a two-minute reader, one figure), fix the failing legacy web-app tests, then freeze.

## Anti-loop rules

1. **The problem statement is frozen.** Changes go in v2; ideas go in `IDEAS.md`.
2. **Acceptance numbers are set before building.** When they're met, stop polishing.
3. **At 150 % of a release's timebox, take the fallback above.** No negotiation.
4. **Always keep an end-to-end version working.** Go wide before deep.
5. **No process overhead:** no hash-pinned protocols or qualification gates. Evidence = one notebook +
   one figure set per release.
6. **Friday self-review against this table.** If R1 slips past week 4, cut scope rather than
   extend the schedule.
7. **Honest limits live in one README section:** "What this can and can't predict".
