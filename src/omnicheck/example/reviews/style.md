# Style — A fictitious transcription factor, FCTR, regulates osmotic stress tolerance in *Chlamydomonas reinhardtii*

## Summary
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
