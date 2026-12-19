> **Repository:** `fctr-analysis`
> **Branch:** `uploaded`
> **Reviewed:** 2026-12-11 00:20 UTC
>
> ⚠️ Reading the selected files directly, including matching untracked files. Remove private files before starting.

### Summary
The documented Linux workflow appears runnable with Python 3.13.18 and the four pinned packages, all of which are available on PyPI. This was a static review, not an execution test. The workflow does not reproduce the manuscript as written: it cannot generate the reported immunofluorescence result, and its dose–response code cannot produce the reported WT IC₅₀ and confidence interval together. ([python.org](https://www.python.org/downloads/release/python-31318/))

### ❌ Must fix
- [ ] **Supply the immunofluorescence analysis or remove the claim.** The Results cite Fig. 4A for FCTR-HA relocalization within 15 minutes, but the workflow has no microscopy input (`fctr_analysis.py:13–20`), and panel 4A plots only ChIP-qPCR, as its caption describes (`fctr_analysis.py:600–629`). The relocalization result cannot be reproduced from this repository. Include the synthetic microscopy inputs and the analysis that supports the claim, or remove the claim and its figure citation.

### ⚠️ Should fix
- [ ] **Correct the WT IC₅₀ from a reference run.** The Results report 208.6 mM with a 95% CI of 258.2–304.9 mM. The code computes both from the same fitted log₁₀ IC₅₀, so the point estimate cannot fall outside its interval (`fctr_analysis.py:351–358`). Check the WT row in `output/tables/dose_response_ic50.csv`, written at `fctr_analysis.py:687`, and update the estimate, interval, and any affected ratios.
- [ ] **Distinguish the fictional upstream methods from the executable workflow.** The README explains that the workflow starts from synthetic inputs (`README.md:5–7`), but the Methods describe read alignment, PlantTFDB annotation, and promoter extraction without distinguishing those steps from the code, which directly generates counts, TF flags, and promoter sequences (`fctr_analysis.py:65–140`). State explicitly in Methods where the runnable workflow starts.
- [ ] **Select the interpreter explicitly in the setup command.** The README names Python 3.13.18 but creates the environment with bare `python` (`README.md:11–17`). That command can select an interpreter older than Python 3.12, which the NumPy and SciPy pins do not support. Use `python3.13 -m venv .venv` and show how to check the version. ([pypi.org](https://pypi.org/project/numpy/2.5.3/))
- [ ] **Add a repository license.** The supplied file tree and README contain no license or reuse terms.

### Polish
- [ ] **Correct the Fig. 1A caption.** Light-gray points fail at least one threshold; they do not necessarily fail both (`fctr_analysis.py:292–293, 455–463`). Replace “pass neither” with “do not pass both.”
- [ ] **Identify the exact companion manuscript version.** The README gives the title but no version or stable reference (`README.md:1–3`). Bundling a versioned manuscript with the release would suffice for this fictitious example.

### Suggestions
After reconciling the manuscript with a clean run, publish its `summary.json` and add a smoke test that runs `all`, checks for all four figures, and compares key reported values, including the WT IC₅₀ and its interval, against the reference within numeric tolerances.

---
*Automated reproducibility review • model: `gpt-6.2-sol` • tokens: 93,508 in / 4,592 out • cache: 44,937 written, 8,870 read*
