# Deep dive 003: dose rate, the VRT modes against the analog decay

Scripts of the deep dive "Dose rate: the VRT modes against the analog decay"
(readthedocs, section Deep dives). They are not tests: run them by hand. The
patient images of the study (CT, activity with the lesions, VOIs) are in
the data of the advanced test: https://www.creatis.insa-lyon.fr/~dsarrut/opengate_dose_rate_data/data_dose_rate_p009.zip. The advanced test `test158`
(`opengate/tests/src/advanced_tests/dose_rate`) runs the same comparison
from a stored reference.

## Input

The input folder and the data folder of deep dive 001 (see
`../deep_dive_001/readme.md`): the PET/CT, its segmentations, and the
cropped native CT (`ct_native.mhd`, `data_info.json`).

## Folders

`dd003_config.py`: `DD003_WORK` (default `./dd003_work`) holds `data/`,
`results/` and `figures/`.

## Steps

Run from the work folder (`S` is this folder):

```bash
export DD003_WORK=$PWD/dd003_work
# activity (2 and 4 mm) with the artificial lesions, VOIs, CT copied
python $S/prepare_data.py <dd001 input folder> <dd001 data folder>
```

Campaigns: one job per seed, one thread each; the jobs are the batches
(the uncertainty is the standard error over the jobs). Sizes used (2 mm):

| campaign | jobs x decays | per radionuclide |
|---|---|---|
| `<rad>_analog_2mm_cut0.1` (`--mode analog --cut 0.1`) | 100 x 3e6 (I131, In111: 2e6) | Lu177, Y90, Tc99m, I131, In111, Xe131m |
| `<rad>_e-_2mm` (`--mode e-`) | 20 x 1.5e7 | Lu177, Y90, Tc99m, I131, In111 |
| `<rad>_gamma_tle_2mm` (`--mode gamma_tle`) | 20 x 1.5e7 (I131: 1e7, In111: 4e6) | Lu177, Tc99m, I131, In111 |
| `<rad>_analog_nophot_2mm_cut0.1` (`--kill-decay-photons`) | 20 x 5e6 | Lu177, Tc99m, I131, In111, Xe131m |

The 4 mm campaigns (Table 6) are the same, with `4mm` in place of `2mm`
(`--grid 4mm`), without the nophot ones.

Each job, e.g. a slurm array task `$i`:

```bash
python $S/run_dose.py --rad Lu177 --mode analog --cut 0.1 --n 3e6 --light \
  --seed $((1000 + i)) --tag _j$i --out $DD003_WORK/results/Lu177_analog_2mm_cut0.1/jobs
```

Then:

```bash
python $S/merge_jobs.py results/Lu177_analog_2mm_cut0.1      # merged.json, dose.mhd
# I131: subtract Xe131m (1.077 % of the decays in Geant4), for the total and the electron part
python $S/subtract_daughter.py results/I131_analog_2mm_cut0.1 results/Xe131m_analog_2mm_cut0.1 0.010768 results/I131_analog_2mm_cut0.1_parent
python $S/subtract_daughter.py results/I131_analog_nophot_2mm_cut0.1 results/Xe131m_analog_nophot_2mm_cut0.1 0.010768 results/I131_analog_nophot_2mm_cut0.1_parent
# emissions per decay (Geant4 vs decay data), results/emission.json
python <opengate>/opengate/tests/src/advanced_tests/dose_rate/test158a_dose_rate_emission.py -n 1e6
cp <opengate>/opengate/tests/output/test158_dose_rate/emission.json results/
# figures and tables (figures/tables.rst)
python $S/make_figures.py
# bowel: gas and tissue voxels, mass-weighted
python $S/voi_split.py data bowel results/Tc99m_analog_2mm_cut0.1 results/Tc99m_e-_2mm
```

The analog campaigns take 60 to 100 CPU hours per radionuclide (2 mm), the
VRT ones a few CPU hours. The study ran on the CC-IN2P3 cluster.

The analog dose depends on the Geant4 version (11.4.2 to 11.4.3: the beta
spectra changed by about 1 %): the emissions and the analog campaigns must
come from the same build.
