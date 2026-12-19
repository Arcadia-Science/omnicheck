# Protocol — Measuring intracellular glycerol in Chlamydomonas reinhardtii after hyperosmotic stress (fictitious)

`glycerol_assay_protocols_io.json`

## Executive summary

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
