# Materials and methods — A fictitious transcription factor, FCTR, regulates osmotic stress tolerance in *Chlamydomonas reinhardtii*

## Executive summary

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
