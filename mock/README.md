# FCTR analysis (fictitious)

Analysis code for the fictitious manuscript "A fictitious transcription factor, FCTR, regulates osmotic stress tolerance in *Chlamydomonas reinhardtii*." The manuscript, its data, and this code were made to test automated manuscript-feedback tools. None of the data are real measurements.

## What the workflow starts from

The script doesn't start from sequencing reads or instrument files. Its `simulate` step deterministically generates every input (seed 20261208): an RNA-seq count matrix with gene annotations, promoter sequences, RT-qPCR and ChIP-qPCR Ct tables, growth and dose–response cell counts, and glycerol measurements. The `analyze` step reads only those files.

## Run it

Requires Python 3.12 or later. Tested on Linux with Python 3.13.18.

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python fctr_analysis.py all            # simulate inputs into data/, then analyze into output/
```

You can also run the steps separately:

```bash
python fctr_analysis.py simulate --data data
python fctr_analysis.py analyze --data data --out output
```

## Outputs

- `output/figures/fig1.png`–`fig4.png`: the manuscript's four figures
- `output/tables/`: per-analysis result tables (differential expression, IC₅₀ fits, Dunnett's tests, ChIP-qPCR tests, motif counts)
- `output/summary.json`: the values quoted in the manuscript, including observed 96 h culture densities and reference-gene stability

A run takes under 10 seconds on a laptop.
