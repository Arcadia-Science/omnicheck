# Rigor — A fictitious transcription factor, FCTR, regulates osmotic stress tolerance in *Chlamydomonas reinhardtii*

## Summary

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
