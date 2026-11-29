# Deep dive 001: regular navigation and HU tolerance

Scripts of the deep dive "Faster voxelized CT: regular navigation and HU
tolerance" (readthedocs, section Deep dives). They are not tests: run them
by hand. The patient data are not included.

## Input

One folder with a PET/CT and its segmentations:

- `ct.nii.gz`: the CT (HU);
- `labels.nii.gz`: TotalSegmentator labels ("total" task), on the CT grid;
  the ids used are in `VOIS` of `prepare_data.py`;
- `body.nii.gz`: body mask, on the CT grid;
- `pet_sul.nii.gz`: the PET, used as the activity distribution;
- `lesions_merged.nii.gz`: lesion mask.

## Folders

`dd001_config.py`: `DD001_WORK` (default `./dd001_work`) holds `data/`,
`results/`, `figures/` and `logs/`.

## Steps

Run from the work folder (`S` is this folder):

```bash
export DD001_WORK=$PWD/dd001_work
python $S/prepare_data.py <input_folder>   # crop, CT grids, activity, VOIs
python $S/make_ct_variants.py              # 2.5 and 5 mm CTs: block mean, nearest
python $S/label_stats.py                   # step ratio vs tolerance, no simulation
PYTHON=python JOBS=20 $S/run_all.sh        # all simulations, about 2 h on 20 cores
python $S/analyse_dose.py --pattern "gamma_tle_*_n1e07_s1"   # navigation, split
python $S/analyse_dose.py --pattern "e-_*_n1e08_s1"
python $S/analyse_grid_tolerance.py --mode gamma_tle         # tolerance, CT grid
python $S/analyse_grid_tolerance.py --mode e-
python $S/analyse_organ_uncertainty.py               # organ uncertainty, time for 1 %
python $S/make_figures.py
```

`run_dose.py` runs one simulation (`--help`); `DD001_INPROC=1` runs it in
the current process.
