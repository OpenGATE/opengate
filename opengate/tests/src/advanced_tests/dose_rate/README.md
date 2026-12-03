# Dose rate validation (test158)

Advanced tests of `opengate_dose_rate`: the VRT modes (`e-` and `gamma_tle`, the
tool as used) against the analog ion source (Geant4 radioactive decay), in a
patient. Lu177, Y90, Tc99m, I131, In111. They are long and not run by the CI.
Method and results: deep dive dd_003.

## Data

The patient data (anonymised CT, activity, VOI) and the analog references
are not public (patient data): ask the maintainers for a login, then

    wget --user <login> --ask-password https://www.creatis.insa-lyon.fr/~dsarrut/opengate_dose_rate_data/data_dose_rate_p009.zip
    unzip data_dose_rate_p009.zip

The folder `data_dose_rate_p009/` goes next to the tests, or set
`OPENGATE_DOSE_RATE_DATA` to its path. It holds (about 210 MB):

- `ct_native.mhd`: the CT (HU);
- `activity_2mm.mhd`, `activity_4mm.mhd`: the activity (SPECT), with
  artificial spherical lesions of 10, 20 and 40 mm in the liver, lungs and
  spine, 10 times the local activity;
- `voi_2mm.mhd`, `voi_4mm.mhd`: the VOI labels (organs, lesions);
  `data_info.json`: the labels and the lesions;
- `reference_<rad>_<grid>.json`: the analog references (test158c), with the
  Geant4 version and what Geant4 emitted per decay in the same build.

## Tests

| test | what | data | time |
|---|---|---|---|
| `test158a_dose_rate_emission.py` | what the Geant4 ion source emits per decay, against the decay data of the VRT modes (photons 1 %, electrons 3 %, above 1 keV) | none | about 2 min per radionuclide, 1 thread |
| `test158b_dose_rate_vrt_vs_analog.py` | VRT against the analog reference, dose per decay in each VOI | yes | 10 to 30 CPU min per radionuclide (2 mm) |
| `test158c_dose_rate_analog_reference.py` | computes an analog reference | yes | cluster: 60 to 100 CPU h per radionuclide (2 mm) |

All take the radionuclides as arguments (default: all five), and `-t` for
the threads. Outputs go to `opengate/tests/output/test158_dose_rate/`.

    python test158a_dose_rate_emission.py -t 4
    python test158b_dose_rate_vrt_vs_analog.py Lu177 In111 -t 8

**test158b criterion.** The VRT modes read the ENSDF tables (lines above
1 keV); the Geant4 decay starts from ENSDF too, but computes the beta
spectrum shape and the atomic relaxation (Auger electrons, X-rays) itself.
They do not emit the same electron energy (Lu177 -1.1 %, Y90 -1.0 %, Tc99m
-3.5 %, I131 +0.7 %, In111 -5.6 %, Geant4 11.4.3).
The test divides the VRT electron and photon parts by these ratios (from
the emission stored in the reference), then compares with the analog dose:
in each VOI, |VRT corrected / analog - 1| below 1.5 % + k sigma (k: Student t
at 99.9 %, 4.8 with 10 batches). The bowel is left out (gas voxels of very
low mass). The uncorrected difference is printed too.

**test158c, on a cluster.** One job per call, then the merge (which also
runs the emission check, a few minutes):

    # slurm array 0-99, each task:
    python test158c_dose_rate_analog_reference.py Lu177 --job $SLURM_ARRAY_TASK_ID --n 3e6 --output <shared folder>
    # when all are done:
    python test158c_dose_rate_analog_reference.py Lu177 --merge --output <shared folder>

The merge writes `reference_<rad>_<grid>.json` in the data folder. I131: the
reference of Xe131m (its daughter, 1.077 % of the decays) must be computed
first; it is subtracted. Sizes used for the current references (2 mm, Geant4
11.4.3, 100 jobs): 3e6 decays per job (Lu177, Y90, Tc99m, Xe131m), 2e6
(I131, In111). 1 thread, 0.5 to 1 h per job.

The references depend on Geant4 (11.4.2 to 11.4.3: beta spectra changed by
about 1 %): recompute them when Geant4 changes, then run test158a and
test158b.
