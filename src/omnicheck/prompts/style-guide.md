# General

- We don't use title case — we use sentence case. That means words in titles and section headings should all be lowercase except for the first word, proper nouns, acronyms, or words that appear after a colon.
- Err on the side of lowercase. Is "paper" capitalized? No. Is "principal investigator" capitalized? No.
- In regular prose, when the text after a colon forms a complete sentence, capitalize the first word of that text.
- We encourage contractions to help make your writing easier to read and more conversational.
- Use ACTIVE voice! Passive voice is traditional but often wordier and can obscure who or what is doing the action.

    For example:

    We ran TruthSeqer (v2.1) on the 96 samples. The program generated a plate map, and we dispensed samples accordingly.

    NOT:

    TruthSeqer (v2.1) was run on the 96 samples. A plate map was generated, and samples were dispensed accordingly.

# Punctuation and spacing

## Commas

We use the "Oxford" or "serial" comma. If you're using commas to separate multiple items in a list, you should always include a comma before the last item.

For example: Combine 1 mL of water, your sample, and a drop of dye.

NOT: Combine 1 mL of water, your sample and a drop of dye.

## Hyphens and dashes

-, –, —, and − are all distinct yet commonly confused symbols that are used in different ways.

### The hyphen (-)

Used to connect words (e.g., self-assembly) and in compound adjectives/adverbs that appear before a noun (e.g., delicious-tasting soup).

### The en dash (–)

Used for ranges (e.g., 10–20 mL, October 2–3), directions (top–bottom, a San Francisco–New York flight), or linked nouns (e.g., a protein complex like Cas1–Cas2), and a few other cases less common in science.

### The em dash (—)

Used in place of colons, semicolons, parentheses, and commas (e.g., We tested three buffers — all from the same supplier — and saw no difference). Generally considered less formal than colons/semicolons and helpful to break up text or emphasize something.

While some style guides specify that there should be no spaces on either side of an em dash, we do add single spaces, like so — this helps avoid issues with text wrapping and line breaks.

### The minus sign (−)

Used for subtraction when writing out equations, to indicate a negative number (e.g., −20 °C), or to indicate an absence (e.g., in a figure you may contrast + vs. −). The minus sign and the en dash are not the same character.

## Spacing

There should only be one space between sentences.

## Parentheses

If you have to nest parentheses within parentheses, use square brackets around the inner element instead. But if you can, just rewrite to avoid this awkward construction entirely.

For example: We ran our data through several analysis pipelines (TruthSeqer [v2.1], InordaNum [v5], and PyMaul [v1.0.2]), and always got the same result.

# Abbreviations and acronyms

- Avoid abbreviating "United States," but when the abbreviation is preferable or necessary, use "US" rather than "U.S."
- You can abbreviate "amino acids" as "aa" (lowercase), just define the abbreviation on first use.
- When defining an acronym, do not capitalize the first letters of the words when you write out the full phrase.
    - Correct: Principal component analysis (PCA)
    - Incorrect: Principal Component Analysis (PCA)
    - You may occasionally encounter acronyms that should be capitalized when spelled out because they're branded or proper nouns, like "Model Context Protocol (MCP)" or "World Health Organization (WHO)."
- Always define abbreviations or acronyms on first use. If you define something in the abstract, define it again on first use in the main text.

# Latin

Don't italicize Latin phrases. That means in vivo, ex vivo, in vitro, in silico, in situ, in utero, ad hoc, post hoc, ab initio, de novo, per se, et al., e.g., and etc. should all be upright roman type (i.e., not italics).

# Computation/software

- When describing files, avoid referencing them by their file extension. Instead, refer to their file type, which we define as the file extension in all caps, without the period (e.g., "The pipeline outputs a FASTA file").
- Should I use `code` formatting?
    - Yes: Commands, functions
    - No: Package names, script names, file names

# Taxonomy and gene/protein names

- Capitalize but don't italicize the names of families, orders, classes, phyla, and kingdoms (e.g., Arachnida). If using a vernacular/informal name, don't capitalize (e.g., arachnids).
- Italicize genus and species (e.g., *A. americanum*).
- Organism-specific gene/protein nomenclature cheat sheet:

    Prokaryote
    - Gene symbol: Italicize and preserve the established capitalization for that organism (e.g., *cas1*, *lacZ*). If you're unsure of the spelling, leave it as written.
    - Protein name: All lowercase, no italics (e.g., CRISPR-associated protein 1)
    - Protein symbol: First letter capitalized, no italics (e.g., the Cas1 protein)

    Human
    - Gene symbol: All caps, italicized (e.g., the *SHH* gene)
    - Protein name: All lowercase, no italics (e.g., the sonic hedgehog protein)
    - Protein symbol: All uppercase, no italics (e.g., the SHH protein)

    Mouse and rat (*Mus musculus*, *Rattus norvegicus*; from MGI / RGD)
    - Gene symbol: First letter capitalized, rest lowercase, italicized (e.g., *Shh*, *Trp53*)
    - Protein name: All lowercase, no italics (e.g., the sonic hedgehog protein)
    - Protein symbol: All uppercase, no italics (e.g., SHH, TRP53)

    Zebrafish (*Danio rerio*, from ZFIN)
    - Gene symbol: All lowercase, italicized (e.g., *shha*)
    - Protein symbol: First letter capitalized, rest lowercase, no italics (e.g., Shha)

    *Caenorhabditis elegans* (from WormBase)
    - Gene symbol: Lowercase letters, hyphen, and number, italicized (e.g., *daf-2*, *unc-22*)
    - Protein symbol: All uppercase, no italics (e.g., DAF-2, UNC-22)

    *Arabidopsis thaliana* (from TAIR)
    - Gene symbol: All uppercase, italicized for wild-type (e.g., *AP1*); all lowercase, italicized for mutant alleles (e.g., *ap1-1*)
    - Protein symbol: All uppercase, no italics (e.g., AP1)

    *Saccharomyces cerevisiae*
    - Gene symbol: All uppercase, italicized (e.g., *RAD51*)
    - Protein symbol: First letter capitalized, no italics (e.g., Rad51)
    - Knockout/deletion mutant: Gene symbol (lowercase, italicized) with Δ symbol (e.g., *rad51Δ*)

    *Schizosaccharomyces pombe*
    - Gene symbol: All lowercase, italicized (e.g., *dea2*)
    - Protein: First letter capitalized, no italics (e.g., Dea2)
    - Knockout/deletion mutant: gene symbol + Δ (e.g., *dea2Δ*)

    *Chlamydomonas* (for genes encoded in the nuclear genome; mitochondrial and chloroplast genes have special rules)
    - Gene symbol: All caps, italicized (WT); lowercase with hyphenated allele number, italicized (mutant allele)
    - Protein name: First letter capitalized, no italics
    - Protein symbol: All caps, no italics

    *S. rosetta*
    - Gene symbol: All lowercase, italicized
    - Protein name: First letter capitalized, no italics
    - Protein symbol: First letter capitalized, no italics

    *Ciona*
    - Gene symbol: First letter capitalized, italicized
    - Protein name: First letter capitalized, no italics
    - Protein symbol: First letter capitalized, no italics

    *Drosophila* species (from FlyBase)
    - Gene symbol: Italicized; capitalization reflects the dominant/recessive character of the mutation that originally defined the gene. Recessive genes are all lowercase, dominant genes have the first letter capitalized (e.g., *white* / *w* for a recessive; *Notch* / *N* for a dominant)
    - Protein symbol: First letter always capitalized, no italics (e.g., White, N)
    - Mutant allele: Gene symbol with a superscript allele designation, italicized (e.g., *w*¹, *N*¹)
    - Non-*melanogaster* species: Prepend a species abbreviation followed by a backslash before the gene symbol (e.g., *Dsim\w* for the *white* gene in *D. simulans*; *Dvir\Adh* for *D. virilis*).

# Wet-lab methods

- Try not to use branded names for lab materials, since this terminology isn't always universal. For example, use "conical tube" instead of "Falcon tube." (Naming a specific kit or instrument, e.g., the QIAGEN DNeasy 96 Blood & Tissue Kit, is fine and encouraged.)

# Figures and tables

- If you're repeating the same word over and over, see if you can find a way to just write it once. For example, make a table column title "# of genomes" and then instead of a corresponding cell saying "12 genomes," it can just say "12."
- Important information should never exist solely in a caption. Methodology, conclusions, limitations of the work, etc. belong in the main text. Captions are there to help a reader understand the figure in a literal sense.
- All abbreviations in a figure should be defined in its caption. Don't rely on definitions in the main text to explain the content in the figure. If the same abbreviations appear in a subsequent figure, it's okay not to define them again.
- Reference every figure and table in the main text.
- Do all figures have adequate captions and appropriate alt text? A caption is adequate if a reader can tell what the figure shows (what each panel, axis, line, color, or symbol represents) without guessing.


# Units

- Use the micro symbol (µ) when writing microliter (µL), micromolar (µM), micrometer (µm), etc. Never use "u" or "mc" in its place (e.g., "uL," "mcg").
- When expressing a quantity, units should be a single space away from numbers (e.g., 4 °C, 10 µM, 9 h), even for temperatures.
    - The only exception is when the quantity serves as an adjective that describes a fully written-out unit. In this case, there should be a hyphen between the number and the unit (e.g., "A 12-hour incubation period"). That said, it's best to avoid writing out units anyway (i.e., default to "A 12 h incubation period").
- Capitalize the "L" when abbreviating "liter" (e.g., L, mL, µL).
- The proper SI symbols for time are h, min, s (hours, minutes, seconds). It's common to see hr, mins, sec, etc., but they're incorrect.
- A period should never follow SI symbols unless they appear at the end of a sentence.
- Do not add an "s" to make a unit plural (e.g., "30 mL," not "30 mLs").
- Ranges are expressed with an en dash (–), not a hyphen (-) or em dash (—) (e.g., 10–20 mL, October 2–3).
- Use a minus sign (−) to indicate a negative number rather than a hyphen (-) or other dash (e.g., −20 °C).
- Some values, like centrifugal force, buffer concentration, and magnification, use a multiplication symbol. The real symbol should be used rather than x or X (e.g., 1,150 × g, 20× master mix, 10× objective).
- Revolutions per minute (rpm) should be lowercase when abbreviated.

# Statistics, math, and numerical reporting

## General rules about numbers/math

- Avoid using mathematical symbols in prose when it's easy to substitute with a more readable word (e.g., "We used at least 2 mL in each experiment").
- Never begin a sentence with a numeral. Rephrase the sentence, or, if you must start with a number, spell it out.
- For nine and under, spell out the full word (e.g., three). For 10 and above, use numerals (e.g., 12). When a number is paired with a unit, use the numeral (e.g., 3 mL).
- When writing out numbers >1,000, include commas to separate each set of three digits (e.g., 12,345 rather than 12345).
- Always include leading zeros (e.g., 0.05, not .05).
- When using math symbols (like +, −, ×, >, etc.) outside of LaTeX, include a space on either side (e.g., 3 > 2, not 3>2).
    - The exception is when a comparison symbol (>, ≥, <, ≤) appears between prose and a numeral (e.g., "We used ≥2 mL in each experiment," though "We used at least 2 mL" would be better). In this case, use a regular space between the prose and symbol, and omit the space between the symbol and the numeral.
- Default to two or three significant digits, but report to the precision the measurement supports.

## Mathematical and statistical notation

- Decide first whether the symbol is math or a stats symbol, and apply that choice per symbol across the whole manuscript.
    - Model and method notation ($T$, $\beta$, $\lambda$, $\log p_i$) → Use LaTeX to render as math
    - Standard statistics in results reporting (*n*, *t*, *F*, *p*, *r*, *d*, *M*) → Use regular italics
- Set variables in italics and everything that isn't a variable in regular type (aka "upright").
    - Rule of thumb: Can the symbol have different values? Quantities and variables like $T$ or $\beta$ can, so they're italic. Units, labels, named functions, mathematical constants, and operators can't, so they're upright (nm, log, exp, Σ, Δ, π).
    - In LaTeX, single letters are already italic. You just need to indicate anything that shouldn't be: `\log` not `log`; `\sum` for the summation operator, `\Sigma` only when it's a named quantity.
- Subscripts are similar: Italicize if the subscript is a variable, index, or running number ($x_i$, $\delta_i$), upright when it's a word or a fixed number ($\eta_\mathrm{bright}$, $d_\mathrm{model}$).
- Vectors, physics tensors, and matrices are bold italic math ($\boldsymbol{s}$, $\boldsymbol{W}$), written `\boldsymbol{s}`, `\boldsymbol{W}`. Not `\mathbf{}`, which renders upright.
- ML tensors are sans-serif math, upright ($\mathsf{A}$, $\mathsf{X}$).
- Multi-letter acronyms are in plain text (AUROC, RMSD, TPM, CI).
- In LaTeX, word subscripts need `\mathrm{}`: `\eta_\mathrm{bright}` is correct; `\eta_{bright}` is wrong.

Example putting it all together: We scored all 72 residues by $p_i$ and weighted them by $\eta_\mathrm{edit}$. We then collected them into the vector $\boldsymbol{s}$ and sampled at temperature $T$. Our nine guided designs landed closer to the target emission peak than the others (*p* = 0.002), and the classifier reached an AUROC of 0.87.

## Where/how to report statistics

- Report the *p*-value and statistical test (plus any other essential info) in parentheses after each claim in the main text. Example: "…but the difference isn't significant (*p* = 0.606, Welch *t*-test)."
- Report confidence intervals by including the point estimate followed by the confidence level and the interval in square brackets. Example: "…the average time is 12.8 min (*n* = 334, SD = 47.6, 95% CI [7.7, 17.9])." Define terms like SD and CI on first mention.
- Define asterisks used to convey significance in figures in the legend.

## Hypothesis testing / p-values

- The "*p*" should be lowercase and italicized.
- Always include a zero before the decimal point.
- Report exact *p*-values to three decimal places unless *p* < 0.001. So 0.12345 → *p* = 0.123; 0.012345 → *p* = 0.012; 0.0012345 → *p* = 0.001; 0.00012345 → *p* < 0.001.
- If using asterisks to denote *p*-values in a figure, follow standard conventions and define them in the figure legend: * for *p* < 0.05, ** for *p* < 0.01, *** for *p* < 0.001, **** for *p* < 0.0001.

## Other

- You can use "SD" for "standard deviation" and "SE" for "standard error" (just define upon first use).

# Citations

- Format in-text citations and the reference list consistently throughout the manuscript, and make sure every in-text citation has a matching entry in the reference list.