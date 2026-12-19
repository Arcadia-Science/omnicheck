# OmniReport

A fictitious transcription factor, FCTR, regulates osmotic stress tolerance in *Chlamydomonas reinhardtii*

## Inconsistencies

🚩 **Glycerol extraction temperatures differ**

- Reconcile the extraction temperature for Figure 3B: Methods, “Glycerol measurement,” says “at 70 °C for 15 min,” but protocol PRO1, step 7, says “Incubate at 60 °C for 15 min, vortexing every 5 min.”

🚩 **Glycerol baseline timing conflicts**

- Specify when the 0 h sample was collected: Methods, “Glycerol measurement,” says cells were harvested “0, 1, and 4 h after adding 200 mM sorbitol,” but Results describes the baseline as “Before stress.”

🚩 **Medium transfer versus stock addition**

- Describe the same treatment in the RNA-seq Results and Figure 1A caption as in Methods: Results says “after transfer to medium with or without 200 mM sorbitol,” but “Strains and growth conditions” says “we added sorbitol from a 2 M stock to mid-log cultures.”
- Align the Figure 3B caption with the glycerol protocol: the caption says “after transfer to 200 mM sorbitol,” but protocol PRO1, step 2, says “Add sorbitol from a 2 M stock in TAP to a final concentration of 200 mM.”

🚩 **Growth assay stress onset differs**

- Clarify which assays used mid-log addition: “Strains and growth conditions” says “we added sorbitol from a 2 M stock to mid-log cultures,” but “Growth and dose–response assays” says cultures were inoculated “in TAP with 0 or 200 mM sorbitol,” placing exposure at inoculation for the growth curves.

🚩 **Protocol cites a different title**

- Match the companion manuscript’s title in the protocol citation: PRO1 gives “A fictitious transcription factor, FctR, regulates osmotic stress tolerance,” whereas the manuscript title gives “A fictitious transcription factor, FCTR, regulates osmotic stress tolerance.”

## Summary of individual check results

**Rigor:** ❌ 2 · ⚠️ 10. ChIP supports association at three promoters, not direct activation of all 35 genes. The reported WT IC₅₀ is outside its own confidence interval, the stated estimates do not yield the claimed 55% ratio, and the dose–response analysis needs to account for shared starter cultures.

**Materials and methods:** ❌ 4 · ⚠️ 2. Key materials and laboratory procedures are underspecified, and the localization result lacks a method and replicate counts. The reference inputs and sequence-processing settings are not fully specified, and the reported wild-type IC50 conflicts with its confidence interval and the reported mutant-to-WT ratios.

**Protocol:** ❌ 6 · ⚠️ 8. The strains and assay reagent are unidentified, and the sampling instructions do not resolve the 0 h collection, replicate layout, or allowable delay before extraction. Coulter counting settings and the sorbitol dosing, calibration, and per-cell normalization calculations also need to be specified.

**Code:** ❌ 1 · ⚠️ 4. The documented Linux workflow appears runnable with Python 3.13.18 and the four pinned packages, all of which are available on PyPI.

**Style:** ❌ 3 meaning-changing · 50 edits. The WT IC₅₀ should be 280.6 mM, Fig. 4A does not show immunofluorescence, and light gray points in Fig. 1A fail at least one threshold. Most edits concern definitions, captions, and statistical notation.

---

# Rigor

The two insertion alleles and genomic rescue make a convincing case that FCTR helps *Chlamydomonas* grow and accumulate glycerol under sorbitol stress. The mechanistic evidence is narrower than the Discussion claims: ChIP shows promoter association at three loci, not direct activation of all 35 genes, and the reported IC₅₀ effect cannot be reconciled with the stated wild-type estimate.

## Scientific claims and evidence

❌ **FCTR directly activates all 35 genes** (unsupported)
- Discussion: Replace “Together with the ChIP and motif data, these results show that FCTR directly binds and activates all 35 genes of the FCTR-dependent regulon, placing it at the head of the osmotic glycerol-synthesis program.” State that FCTR-HA associates with three tested promoters and that direct regulation of the remaining genes is unresolved, as the later motif paragraph acknowledges. ChIP does not distinguish direct DNA contact from recruitment through another protein. ([pmc.ncbi.nlm.nih.gov](https://pmc.ncbi.nlm.nih.gov/articles/PMC6419906/)) (presentation gap)

❌ **Mutant IC₅₀ is 55% of WT** (unsupported)
- Results, Abstract, and Figure 2C: Verify the WT estimate against the fitted curve and use that fit to correct “their sorbitol half-maximal inhibitory concentration (IC₅₀) falls to about 55% of wild type.” The stated WT estimate of 208.6 mM lies outside its own 258.2–304.9 mM confidence interval and yields mutant ratios of 72% and 76%, not 55%. (gap type unclear)

⚠️ **Complementation fully restores WT growth** (partially supported)
- Results, Figure 2B: Replace “The complemented strain grew at 0.064 ± 0.002 h⁻¹ and reached 6.4 × 10⁶ cells mL⁻¹, fully restoring WT growth.” Describe substantial rescue, as the Abstract does: both point estimates remain below WT, and equivalence was not established. (presentation gap)

⚠️ **FCTR-dependent induction of 35 genes** (partially supported)
- Abstract and final Discussion paragraph: Replace “In *Chlamydomonas*, FCTR is required for sorbitol to induce *GPD2* and *GPD3* and for most of the glycerol that cells accumulate under sorbitol stress.” Say FCTR is required for **full** induction and use the same distinction for the 35-gene set in the Abstract; both genes retain positive induction estimates in *fctr-1*. (presentation gap)
- Results, Discussion, and Figures 3–4: Replace “Parallel regulators probably drive the FCTR-independent genes, and the other 25 differentially expressed transcription factor genes we found are candidates.” Describe the 371 genes as not meeting the dependence criteria, and use that label in the figures. One has a significant interaction, and a nonsignificant interaction does not establish independence. (presentation gap)

✅ FCTR induction is rapid and strongest (well-supported)

✅ FCTR supports intracellular glycerol accumulation (well-supported)

✅ FCTR-HA associates with three promoters (well-supported)

✅ Candidate motif enrichment (well-supported)

## Experimental design and analysis

⚠️ **Statistical models and contrasts**
- Methods, Dose–response assays: Refit the raw densities with starter culture as a block and estimate mutant-to-WT IC₅₀ ratios with intervals. The ten observations from each starter share a culture and, after normalization, a denominator; an ordinary point-level covariance estimate does not account for that dependence. ([link.springer.com](https://link.springer.com/article/10.1007/s00204-020-02913-0)) (scientific gap)
- Methods, Growth assays: Test the genotype-by-sorbitol interaction on replicate-level growth rates. Separate tests at 0 and 200 mM do not directly test whether sorbitol changes the genotype effect. (scientific gap)
- Methods, RNA-seq: Check the interaction calls with a model that accommodates the count mean–variance relationship, such as limma–voom. With three cultures per group, unweighted tests on log-transformed counts may give poorly calibrated uncertainty, particularly for low-count genes. ([genomebiology.biomedcentral.com](https://genomebiology.biomedcentral.com/counter/pdf/10.1186/gb-2014-15-2-r29.pdf#page=1)) (scientific gap)

⚠️ **Glycerol time-course control**
- Methods and Figure 3B: Include time-matched vehicle controls to distinguish sorbitol-induced glycerol accumulation from changes over four hours in otherwise untreated cultures; a shared 0 h baseline cannot make that distinction. (scientific gap)

⚠️ **Cell-count size gate**
- Methods, Growth assays: Check the particle-size distributions across strains and sorbitol doses to verify that the 4–12 µm gate does not differentially exclude cells. Sorbitol can alter cell size in *Chlamydomonas*, which could affect the measured density independently of proliferation. ([link.springer.com](https://link.springer.com/article/10.1186/s12870-022-03439-6)) (gap type unclear)

⚠️ **Precision of mechanistic effect estimates**
- Figures 3A and 4A: Report confidence intervals for the genotype-by-treatment effects at the three named targets and for the treated-versus-untreated ChIP contrasts. The reported fold changes and adjusted *p*-values do not show how precisely those effects were estimated. (presentation gap)

⚠️ **Regulon threshold robustness**
- Methods, RNA-seq, and Figures 3–4: Show how gene-set membership and motif enrichment change under reasonable alternatives to the WT induction and mutant attenuation cutoffs. This distinguishes a stable biological pattern from a result sensitive to the chosen thresholds. (scientific gap)

✅ Genetic design tests locus contribution

✅ Independent cultures replicate major phenotypes

✅ Study scope and limitations acknowledged

## Narrative and figures

⚠️ **Nuclear relocalization is not shown**
- Results and Figure 4A: Support “Immunofluorescence of the same line showed that FCTR-HA relocalizes from the cytoplasm to the nucleus within 15 min of sorbitol addition (Fig. 4A)” with images and replicate-level quantification against untreated controls, or remove the statement. Figure 4A shows promoter occupancy, not localization. (gap type unclear)

⚠️ **Links between assays**
- Figure 3A: Show normalized expression in all four genotype-by-treatment groups for *GPD2*, *GPD3*, and *FDG1*. The fold-change scatter cannot tell readers whether weaker induction reflects lower expression under stress or a higher mutant baseline. (presentation gap)
- Figure 4A–C: Show whether TCACGTGA occurs in each ChIP-tested promoter and where it lies relative to the assayed region, so readers can judge whether the occupancy and motif evidence align at the same loci. (presentation gap)
- Results and Figure 4B: State explicitly that *FCTR* is excluded from the downstream gene-set comparisons, as Figure 3A already does. That exclusion accounts for both the shift from 407 to 406 induced genes and the motif groups summing to 7,875 rather than 7,876. (presentation gap)

⚠️ **Prior work and novelty**
- Introduction: Distinguish the proposed link between FCTR and glycerol-gene induction from prior *Chlamydomonas* studies that implicated AP2 and SPL factors in osmotic acclimation and established GPD2’s bifunctional activity in glycerol synthesis under salinity stress. Neither result establishes the specific regulatory link tested here. ([pmc.ncbi.nlm.nih.gov](https://pmc.ncbi.nlm.nih.gov/articles/PMC11252407/)) (presentation gap)

# Materials and methods

The manuscript names a seeded generator for the synthetic data, but it does not say where that generator takes over from the described laboratory and sequence-processing workflows. Key materials and procedures are not specified well enough to repeat, and the 15-minute localization result has no methods or replicate counts. The reported wild-type sorbitol IC₅₀ also falls outside its own confidence interval and does not match the mutant-to-WT ratios reported in the Abstract and Figure 2C.

## Methodological transparency and completeness

❌ **Key materials identifiable**
- Give the insertion-collection identifiers and mapped insertion junctions for *fctr-1* and *fctr-2* in “Strains and growth conditions,” or explicitly label the strains as mock materials with no orderable stocks.
- Identify the vector backbone used for the untagged and HA-tagged constructs, and give a deposit or request route for the constructs and derived lines. If they exist only in the simulation, say so rather than implying they can be obtained.
- In the relevant Methods subsections, identify the anti-HA beads, RT and SYBR Green reagents, poly(A) library preparation kit, and glycerol assay kit or formulation by catalog number or equivalent identifier.

❌ **Laboratory procedures repeatable**
- Add the electroporation, recovery, and hygromycin selection settings for generating the complemented lines in “Strains and growth conditions.”
- Provide the *FCTR* and *CBLP* primer sequences and cycling conditions in “RT-qPCR.”
- Complete the “Chromatin immunoprecipitation” workflow with the chromatin and bead amounts, immunoprecipitation and wash conditions, and cross-link reversal and DNA recovery steps.
- Provide the ChIP-qPCR primer sequences and amplicon coordinates for all five loci in Figure 4A, including the two control regions.
- Add an immunofluorescence method for the 15-minute localization result, specifying sampling times, staining and imaging conditions, and how nuclear localization was scored.
- Replace the generic protocols.io mention in “Glycerol measurement” with a direct, versioned protocol link, or include the missing steps in the manuscript, particularly the extract reconstitution volume and assay dilution.

❌ **Replicate design specified**
- Report the number of independent cultures per condition and time point for the localization result, and distinguish those biological replicates from the number of cells or fields scored within each culture.
- State in “RT-qPCR” and “Glycerol measurement” whether successive time points were sampled from the same cultures or from independently grown cultures.

❌ **Analysis reproducible and values consistent**
- Reconcile the WT IC₅₀ in Results with the fitted output and update the Abstract and Figure 2C from that same output. The reported 208.6 mM falls outside its stated 258.2–304.9 mM CI and gives mutant-to-WT ratios of about 72% and 76%, not about 55%.
- Identify the exact genome FASTA and annotation used for RNA-seq, the promoter scan, and the ChIP control coordinates. “*C. reinhardtii* v6.1” alone does not distinguish the CC-4532 and CC-503 releases. ([academic.oup.com](https://academic.oup.com/plcell/article/35/2/644/6958632))
- Record the STAR and featureCounts commands for the workflow described in “RNA-seq,” if they are not already in the supplement. In particular, specify the counting strand and whether featureCounts counted individual reads or paired-end fragments. ([github.com](https://github.com/alexdobin/STAR/blob/master/extras/doc-latex/STARmanual.tex))

⚠️ **Exclusions documented**
- State explicitly in “Promoter motif analysis” which gene was omitted from the background and why. Figure 3A identifies *FCTR* as excluded from the 406-gene comparison, but the three Figure 4B groups account for 7,875 of the 7,876 expressed genes without explicitly identifying the omission.

✅ Controls described

✅ Statistical tests identified

⬜ Randomization and blinding

## Data and code availability

⚠️ **Synthetic data inputs traceable**
- Identify what `fctr_analysis.py` generates for RNA-seq and motif analysis—for example, reads versus count tables and promoter sequences versus motif calls—so readers can tell which upstream steps they can rerun.
- Point readers to the synthetic images or localization readouts behind the 15-minute result; Figure 4A contains only ChIP-qPCR. If no localization data were generated, identify that result as illustrative.

✅ Software versions given

✅ Custom code location stated

⬜ Nonregenerable intermediate outputs

# Protocol

`glycerol_assay_protocols_io.json`

This protocol is intended to measure intracellular glycerol in *Chlamydomonas reinhardtii* as fmol per cell over a 4 h sorbitol exposure. An algal physiology lab with a Coulter counter and an absorbance plate reader could run it once the strains and assay reagent are identified and the sampling, cell counting, and normalization instructions are made explicit. It is not reproducible as written.

## Clarity and structure

❌ **Sampling instructions unambiguous**
- Steps 2–3: Define exactly when to collect the 0 h sample. The current wording reads as post-addition; specify when to draw it relative to mixing, or label it as pre-addition if it is meant to be an unstressed baseline.
- Guidelines: State whether the four biological replicates are four independent cultures sampled at all three times or four separate cultures per strain at each time point.

✅ Abstract states input and output  
✅ Protocol is self-contained  
✅ Terms and abbreviations clear  
✅ Actions easy to follow  
✅ Step order and references logical  
⬜ Images and captions  

## Materials and reagents

❌ **Key materials uniquely identified**
- Materials: Identify the glycerol assay reagent by supplier and catalog number and give its working-reagent preparation, or provide the full formulation if made in-house. The generic description does not identify a reagent compatible with the specified 540 nm read. ([sigmaaldrich.com](https://www.sigmaaldrich.com/deepweb/assets/sigmaaldrich/product/documents/352/968/f6428bul.pdf#page=1))
- Materials: Give the make and model of the Coulter counter, vacuum concentrator, and absorbance plate reader used in Steps 4, 8, and 11.

❌ **Biological inputs fully specified**
- Step 1: List each strain by accession or stock ID, source, and relevant genotype so readers can obtain the inputs used.

⚠️ **Materials inventory complete**
- Materials: List the culture lighting and temperature-control setup, the centrifuges for Steps 5 and 8, and the vortex mixer.

⚠️ **Preparation recipes complete**
- Materials: Give or cite the exact TAP formulation used for both culture growth and the sorbitol stock; TAP recipes differ. ([chlamycollection.org](https://www.chlamycollection.org/methods/media-recipes/stap-robert-spreitzers-tap-recipe/))
- Materials: Give the mass, final volume, sterilization method, and storage conditions for the 2 M sorbitol stock if prepared in-house.
- Before start: Give the starting ethanol concentration and dilution volumes for preparing fresh 80% (v/v) ethanol.
- Step 9: List the intermediate glycerol standards and their dilution volumes, with enough volume for the stated number of wells.

⚠️ **Vessels and consumables specified**
- Step 1: Specify the culture vessel and working volume per replicate so readers can set up the cultures and collect all assigned 10 mL samples.
- Step 10: Specify the plate type used for the 100 µL absorbance assay.

⚠️ **Hazard precautions complete**
- Safety warnings: Specify the ventilation and ignition-source precautions for heating 80% ethanol at 60 °C; avoiding open flames alone is not a complete instruction. ([scs.illinois.edu](https://scs.illinois.edu/sites/default/files/2025-03/SCS_CHP_2025.pdf#page=3))
- Step 8: Specify the ethanol-compatible vacuum setup and vapor trapping required for drying the extracts. ([documents.thermofisher.com](https://documents.thermofisher.com/TFS-Assets/LPD/Product-Information/SpeedVac-WhiteBook-EB-SPEEDVAC-EN.pdf#page=16))

✅ Concentrations stated unambiguously  
⬜ Custom sequences and constructs  

## Step completeness and consistency

❌ **Time-critical transitions specified**
- Steps 3–6: Specify the maximum time from sampling to ethanol addition and say whether cell counting runs in parallel or after the extraction has started. As written, counting can delay pelleting by a different amount for each sample.

❌ **Calculations fully specified**
- Step 2: Give the stock-to-culture ratio explicitly: add one volume of 2 M stock to nine volumes of starting culture to reach 200 mM in the final mixture.
- Steps 9–11: Specify the calibration fit, including how to use the 0 mM reading and whether the curve returns pre-reagent concentration or glycerol amount per well.
- Step 11: Give the fmol-per-cell equation. If the curve returns pre-reagent extract concentration in mM, multiply by 100 µL, by \(10^6\) fmol per mM·µL, and by any extract dilution factor. Divide by the original culture density in cells/mL multiplied by **9.5 mL**, not 10 mL.

❌ **Instrument settings reproducible**
- Step 4: Specify the counting electrolyte, sample-to-electrolyte dilution, and whether the counter output is already corrected for that dilution. ([beckman.com](https://www.beckman.com/cell-counters-and-analyzers))
- Step 4: Give the aperture size and cell-size thresholds used to distinguish cells from debris. ([beckman.com](https://www.beckman.com/cell-counters-and-analyzers/multisizer-4e/features))

⚠️ **Times and temperatures specified**
- Step 8: Give the vacuum-drying temperature and typical time to dryness.

⚠️ **Centrifugation conditions complete**
- Step 8: State the temperature for the 16,000 × g spin.

⚠️ **Handling conditions specified**
- Step 1: State whether cultures are static or agitated, and give the agitation setting if used.
- Step 2: Specify how to mix in the sorbitol stock so each culture starts exposure uniformly.
- Steps 2–3: State whether the Step 1 temperature, light, and agitation conditions are maintained during the 4 h exposure.

⚠️ **Assay checkpoints stated**
- Step 11: Give the usable calibration range and tell readers how to handle sample readings outside it rather than leaving them to extrapolate.

✅ Transfer quantities specified  
✅ Values consistent and plausible  
✅ Described controls executable

# Code

`fctr-analysis.zip`

The documented Linux workflow appears runnable with Python 3.13.18 and the four pinned packages, all of which are available on PyPI. This was a static review, not an execution test. The workflow does not reproduce the manuscript as written: it cannot generate the reported immunofluorescence result, and its dose–response code cannot produce the reported WT IC₅₀ and confidence interval together. ([python.org](https://www.python.org/downloads/release/python-31318/))

## ❌ Must fix: 1 open, 0 fixed

- **Supply the immunofluorescence analysis or remove the claim.** The Results cite Fig. 4A for FCTR-HA relocalization within 15 minutes, but the workflow has no microscopy input (`fctr_analysis.py:13–20`), and panel 4A plots only ChIP-qPCR, as its caption describes (`fctr_analysis.py:600–629`). The relocalization result cannot be reproduced from this repository. Include the synthetic microscopy inputs and the analysis that supports the claim, or remove the claim and its figure citation.

## ⚠️ Should fix: 4 open, 0 fixed

- **Correct the WT IC₅₀ from a reference run.** The Results report 208.6 mM with a 95% CI of 258.2–304.9 mM. The code computes both from the same fitted log₁₀ IC₅₀, so the point estimate cannot fall outside its interval (`fctr_analysis.py:351–358`). Check the WT row in `output/tables/dose_response_ic50.csv`, written at `fctr_analysis.py:687`, and update the estimate, interval, and any affected ratios.
- **Distinguish the fictional upstream methods from the executable workflow.** The README explains that the workflow starts from synthetic inputs (`README.md:5–7`), but the Methods describe read alignment, PlantTFDB annotation, and promoter extraction without distinguishing those steps from the code, which directly generates counts, TF flags, and promoter sequences (`fctr_analysis.py:65–140`). State explicitly in Methods where the runnable workflow starts.
- **Select the interpreter explicitly in the setup command.** The README names Python 3.13.18 but creates the environment with bare `python` (`README.md:11–17`). That command can select an interpreter older than Python 3.12, which the NumPy and SciPy pins do not support. Use `python3.13 -m venv .venv` and show how to check the version. ([pypi.org](https://pypi.org/project/numpy/2.5.3/))
- **Add a repository license.** The supplied file tree and README contain no license or reuse terms.

## Polish: 2 open, 0 fixed

- **Correct the Fig. 1A caption.** Light-gray points fail at least one threshold; they do not necessarily fail both (`fctr_analysis.py:292–293, 455–463`). Replace “pass neither” with “do not pass both.”
- **Identify the exact companion manuscript version.** The README gives the title but no version or stable reference (`README.md:1–3`). Bundling a versioned manuscript with the release would suffice for this fictitious example.

## Suggestions

After reconciling the manuscript with a clean run, publish its `summary.json` and add a smoke test that runs `all`, checks for all four figures, and compares key reported values, including the WT IC₅₀ and its interval, against the reference within numeric tolerances.

# Style

The manuscript is clear and largely consistent. Most edits concern first-use definitions, figure captions, and statistical notation; the most consequential fixes are a transposed wild-type IC₅₀ and two figure-description errors.

## Meaning-changing errors
❌ **Meaning-changing errors**
- Results, growth under hyperosmotic stress: “The WT half-maximal inhibitory concentration (IC₅₀) was 208.6 mM” → “The WT half-maximal inhibitory concentration (IC₅₀) was 280.6 mM” (the transposed digits understate the WT estimate; the midpoint of the reported confidence interval on the log scale back-transforms to about 280.6 mM).
- Results, final sentence of the ChIP-qPCR paragraph: “within 15 min of sorbitol addition (Fig. 4A)” → “within 15 min of sorbitol addition” (Fig. 4A shows ChIP-qPCR, not the cited immunofluorescence result).
- Figure 1A caption: “light gray points pass neither” → “light gray points fail at least one threshold” (the original wording excludes points that pass exactly one threshold).

## Style and copy edits
### Minor typos and grammar issues
**Compare promoters with promoters** (1)

- Abstract: “but in only 1.4% of other expressed genes” → “but in only 1.4% of promoters of expressed genes not induced by sorbitol”.

### Clarity and readability
**Define specialized abbreviations at first use** (6)

- Abstract: “Here we identify FCTR, a basic helix-loop-helix transcription factor whose transcript rises” → “Here we identify the osmotic-fluctuation-coupled transcription regulator (FCTR), a basic helix-loop-helix transcription factor. The gene’s transcript level rises”.
- Introduction: “to identify FCTR, a basic helix-loop-helix (bHLH) transcription factor” → “to identify the osmotic-fluctuation-coupled transcription regulator (FCTR), a basic helix-loop-helix (bHLH) transcription factor”.
- Strains and growth conditions: “CC-4533 (*cw15*, mt⁻)” → “CC-4533 (*cw15*, mating type minus)”.
- RNA-seq: “with STAR (v2.7.11b)” → “with Spliced Transcripts Alignment to a Reference (STAR; v2.7.11b)”. ([github.com](https://github.com/alexdobin/star/))
- RNA-seq: “from PlantTFDB family assignments” → “from Plant Transcription Factor Database (PlantTFDB) family assignments”. ([planttfdb.gao-lab.org](https://planttfdb.gao-lab.org/))
- Chromatin immunoprecipitation: “We expressed enrichment as percent of input:” → “We expressed enrichment as a percentage of input. In the equation, IP denotes the immunoprecipitated sample:”.

**Explain figure labels and normalization in the captions** (3)

- Figure 1A caption: “A black outline marks *FCTR*.” → “A black outline marks *FCTR*, the gene encoding the osmotic-fluctuation-coupled transcription regulator.”
- Figure 1B caption: “normalized to *CBLP* and to untreated cells at 0 h” → “normalized to expression of the reference gene *CBLP* and to the baseline in untreated cells at 0 h”.
- Figure 2C caption: “curves are four-parameter logistic fits.” → “curves are four-parameter logistic fits. IC₅₀, half-maximal inhibitory concentration.”

**Name the genes as the source of the transcripts** (1)

- Introduction: “transcripts of two of them, *GPD2* and *GPD3*, rise sharply” → “transcript levels for two of the genes, *GPD2* and *GPD3*, rise sharply”.

**State key analysis details in the main text, not just in captions** (2)

- Results, FCTR-dependent regulon: “Of the 406 genes induced in WT” → “Of the 406 genes induced in WT after excluding *FCTR* from the analysis”.
- Results, promoter motif analysis: “Motifs in FCTR-dependent promoters clustered at a median of 182 bp upstream of the TSS” → “The centers of the 27 motif occurrences in FCTR-dependent promoters had a median position of 182 bp upstream of the TSS”.

### House style and consistency
**Italicize genus and species names in reference titles** (6)

- Reference 5: “of Chlamydomonas reinhardtii under sorbitol and salt stress” → “of *Chlamydomonas reinhardtii* under sorbitol and salt stress”.
- Reference 7: “isoforms in Chlamydomonas reinhardtii under abiotic stress” → “isoforms in *Chlamydomonas reinhardtii* under abiotic stress”.
- Reference 8: “osmotic tolerance in Chlamydomonas” → “osmotic tolerance in *Chlamydomonas*”.
- Reference 15: “channels in Chlamydomonas osmoregulation” → “channels in *Chlamydomonas* osmoregulation”.
- Reference 16: “hyperosmotic shock in Chlamydomonas” → “hyperosmotic shock in *Chlamydomonas*”.
- Reference 19: “in Chlamydomonas reinhardtii CC-4533” → “in *Chlamydomonas reinhardtii* CC-4533”.

**In *Chlamydomonas*, italicize nuclear gene designations when they refer to genes** (1)

- Results, identification of *FCTR*: “was Cre13.g525760, which encodes” → “was *Cre13.g525760*, which encodes”. ([chlamycollection.org](https://www.chlamycollection.org/resources/tools/gene-nomenclature/))

**State the confidence level and put interval bounds in square brackets** (4)

- Results, WT IC₅₀: “(95% confidence interval [CI] 258.2–304.9 mM)” → “(95% confidence interval [CI]: [258.2, 304.9] mM)”.
- Results, *fctr-1* IC₅₀: “(146.5–153.0 mM)” → “(95% CI [146.5, 153.0] mM)”.
- Results, *fctr-2* IC₅₀: “(148.2–167.8 mM)” → “(95% CI [148.2, 167.8] mM)”.
- Results, complemented-strain IC₅₀: “(248.6–290.6 mM)” → “(95% CI [248.6, 290.6] mM)”.

**Report the statistical test and its result with the claim** (7)

- Results, WT RNA-seq screen: “(*q* < 0.05; Fig. 1A)” → “(*t*-tests on the WT treatment contrast, *q* < 0.05, where *q* is the Benjamini–Hochberg-adjusted *p*-value; Fig. 1A)”.
- Results, *FCTR* RNA-seq induction: “(log₂ fold change 3.83, *q* < 0.001)” → “(log₂ fold change 3.83, *q* < 0.001, *t*-test on the WT treatment contrast)”.
- Results, RT-qPCR induction: “confirmed the induction and resolved its timing (Fig. 1B)” → “confirmed the induction (Welch’s *t*-tests; insert the adjusted *p*-values for the time points supporting this claim) and resolved its timing (Fig. 1B)”.
- Results, FCTR-dependent regulon: “a significant genotype × treatment interaction (*q* < 0.05)” → “a significant genotype × treatment interaction (*q* < 0.05, *t*-tests on the interaction contrast)”.
- Results, glycerol in the complemented strain: “didn't differ from WT (*p* = 0.740)” → “didn't differ from WT (*p* = 0.740, Dunnett’s test vs. WT)”.
- Results, ChIP-qPCR target promoters: “(*q* < 0.002), and 3.9–6.4-fold higher than in untreated FCTR-HA cells” → “(*q* < 0.002, Welch’s *t*-tests vs. untagged controls), and 3.9–6.4-fold higher than in untreated FCTR-HA cells (Welch’s *t*-tests; insert the adjusted *p*-values for this comparison)”.
- Results, ChIP-qPCR intergenic control: “didn't differ from background” → “didn't differ from background (Welch’s *t*-test vs. untagged cells; insert the adjusted *p*-value)”.

**Use LaTeX for model parameters and qPCR notation** (5)

- Results, growth without sorbitol: “logistic growth rate *r* = 0.085–0.087 h⁻¹” → “logistic growth rate `$r$` = 0.085–0.087 h⁻¹”.
- Growth and dose–response assays: “growth rate *r*, and carrying capacity *K*” → “growth rate `$r$`, and carrying capacity `$K$`”.
- RT-qPCR methods: “threshold cycle (Ct) values” → “threshold cycle (`$C_\mathrm{t}$`) values”.
- RT-qPCR methods: “by the ΔΔCt method” → “by the `$\Delta\Delta C_\mathrm{t}$` method”.
- Chromatin immunoprecipitation equation: “`\%\ \mathrm{input} = 100 \times 2^{\left(\mathrm{Ct}_\mathrm{input} - \log_2 100\right) - \mathrm{Ct}_\mathrm{IP}}`” → “`$$\%\,\mathrm{input} = 100 \times 2^{(C_{\mathrm{t,input}} - \log_2 100) - C_{\mathrm{t,IP}}}$$`”.

**Use LaTeX for logarithms in method notation** (4)

- RNA-seq: “log₂-transformed normalized counts” → “`$\log_2$`-transformed normalized counts”.
- Growth and dose–response assays: “to log₁₀ cell density” → “to `$\log_{10}$` cell density”.
- Growth and dose–response assays: “on the log₁₀ scale” → “on the `$\log_{10}$` scale”.
- Chromatin immunoprecipitation: “on log₁₀ percent input” → “on `$\log_{10}$` percent input”.

**Prefer words to mathematical symbols in prose** (2)

- RNA-seq: “on the four genotype × condition groups” → “across the four combinations of genotype and condition”.
- RNA-seq: “at *q* < 0.05 and |log₂ fold change| > 1” → “at *q* < 0.05 and with an absolute log₂ fold change greater than one”.

**Use generic descriptions for lab materials** (2)

- RNA-seq: “with TRIzol” → “with a phenol–guanidine isothiocyanate extraction reagent (TRIzol)”. ([documents.thermofisher.com](https://documents.thermofisher.com/TFS-Assets%2FLSG%2Fmanuals%2Ftrizol_reagent.pdf#page=1))
- RT-qPCR: “with SYBR Green chemistry” → “with a fluorescent DNA-binding dye (SYBR Green)”. ([tools.thermofisher.com](https://tools.thermofisher.com/content/sfs/manuals/cms_046739.pdf#page=29))

### Active voice
**Name who or what carried out the action** (6)

- Results, WT RNA-seq screen: “407 were induced and 223 repressed more than twofold” → “sorbitol induced 407 and repressed 223 more than twofold”.
- Discussion, limitations: “an allele-specific effect on individual targets isn't excluded” → “we can't rule out an allele-specific effect on individual targets”.
- RNA-seq: “, with the residual variance pooled across groups” → “ and pooled the residual variance across groups”.
- Growth and dose–response assays: “We fitted a four-parameter logistic model, with its lower asymptote constrained to be non-negative, to all replicate points of each strain.” → “We fitted a four-parameter logistic model to all replicate points for each strain and constrained its lower asymptote to be non-negative.”
- Figure 4A caption: “Samples are untagged cells treated with sorbitol and FCTR-HA cells treated with sorbitol or control medium for 1 h.” → “We treated untagged cells with sorbitol and FCTR-HA cells with sorbitol or control medium for 1 h.”
- Figure 4C caption: “Each distribution is scaled to sum to 1 (50 bp bins).” → “We scaled each distribution to sum to one (50 bp bins).”
