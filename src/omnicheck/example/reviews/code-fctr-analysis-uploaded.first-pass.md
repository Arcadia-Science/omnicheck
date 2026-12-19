### Summary
The documented Linux workflow appears runnable from a fresh clone: `simulate` generates the inputs, `analyze` reads them, and all four pinned packages are available on PyPI. This was a static review, not an execution test. The repository does not fully reproduce the manuscript as written: the reported WT IC₅₀ is incompatible with its reported confidence interval, and the immunofluorescence result attributed to Fig. 4A has no corresponding input or analysis. ([pypi.org](https://pypi.org/project/numpy/2.5.3/))

### ❌ Must fix
- [ ] **Correct the WT IC₅₀ using a reference run.** Results, “FCTR is required for growth under hyperosmotic stress,” reports “208.6 mM (95% confidence interval [CI] 258.2–304.9 mM).” The code constructs the interval around the same fitted log₁₀ IC₅₀ that it uses for the point estimate, so it cannot produce a point estimate outside that interval (`fctr_analysis.py:351–358`). Use the generated `output/tables/dose_response_ic50.csv` (`fctr_analysis.py:687`) to update the estimate, interval, and any dependent ratios in the text.
- [ ] **Make the immunofluorescence result reproducible or remove it.** Results, “FCTR binds the promoters of its target genes,” attributes relocalization “within 15 min of sorbitol addition” to Fig. 4A. The input inventory includes ChIP-qPCR Ct values but no microscopy data (`fctr_analysis.py:13–20`), and the Fig. 4A code plots only ChIP-qPCR (`fctr_analysis.py:600–629`), consistent with the caption. Supply the synthetic microscopy inputs and figure-generation step if the result is intended to be part of this example; otherwise remove the claim and figure reference.

### ⚠️ Should fix
- [ ] **Distinguish simulated inputs from the fictional upstream methods.** Methods says “We aligned reads,” “We annotated transcription factor genes from PlantTFDB family assignments,” and “we extracted 1 kb of sequence upstream of the annotated TSS.” The actual workflow generates counts, TF flags, and promoter strings directly (`README.md:5–7`; `fctr_analysis.py:65–140`). State in Methods where the executable workflow starts, so readers do not look for FASTQs, annotation downloads, or genome-extraction commands.
- [ ] **Match the Fig. 1A caption to the plotting rule.** The caption says light-gray points “pass neither” threshold, but the code colors every gene that does **not pass both** thresholds light gray (`fctr_analysis.py:292–293, 455–463`). Update the caption to describe that rule.
- [ ] **Make interpreter selection explicit.** `README.md:11–17` names the tested Python version but creates the environment with bare `python`. Add a version check or use `python3.13 -m venv .venv`; the pinned environment requires Python 3.12 or newer. ([pypi.org](https://pypi.org/project/numpy/2.5.3/))
- [ ] **Add a license.** The supplied file tree and `README.md:1–33` show no license or reuse terms.

### Polish
- [ ] **Identify the exact companion manuscript version.** `README.md:1–3` gives the title but no stable citation or archive link. A versioned manuscript bundled with the release would also work for this fictitious example.

### Suggestions
Publish a reference `summary.json` from a clean run and add a smoke test that runs `all`, checks that all four figures are written, and compares key manuscript values against the reference with numeric tolerances. That would let readers verify the results, not just that the command finished.

---

**Triage notes:**

- **Recategorized (Critical → Warning):** The WT IC₅₀ mismatch prevents exact agreement with the text, but the documented run writes the fitted estimate and interval directly to a named table.
- **Recategorized (Warning → Polish/nice to have):** The Fig. 1A caption misstates the color rule, but the code applies the stated thresholds and the caption error does not block reproduction.
- **Clarified:** The immunofluorescence finding concerns a manuscript result that the repository cannot reproduce, not a failure of the workflow to generate its ChIP-qPCR panel.
