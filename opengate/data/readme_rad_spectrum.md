## Data for radionuclide spectra

### Beta spectrum

The file `rad_beta_spectrum.json` is generated using data from
[doseinfo-radar](https://www.doseinfo-radar.com/RADARDecay.html)
([direct link to the excel file](https://www.doseinfo-radar.com/BetaSpec.zip)).

Column C (n (MeV)) is used as energy bin edges with a prepend 0 (which is valid
because the step is constant and equal to the first value).
Column F (#/nt) is used as weights.

### Gamma lines (DDEP)

The file `ddep_gamma_spectrum.json` gives the gamma lines (energy in MeV,
photons per decay) of Tc99m, Lu177, In111 and I131. They are DDEP values
(LNHB, [Table de Radionucléides](https://www.lnhb.fr/nuclear-data/module-lara/),
one pdf per radionuclide, e.g. `https://www.lnhb.fr/nuclides/Lu-177_tables.pdf`):

- Tc99m: evaluation of 2012 (main line only), In111: 2006, I131: 2014.
- Lu177: an older DDEP evaluation. The current one (26/11/2025) gives 6.223 %
  at 112.9 keV and 10.425 % at 208.4 keV, instead of 6.2 % and 10.38 % here.
  The Lu177 energies are the ENSDF ones.

This file was called `rad_gamma_spectrum.json`, and the database `"radar"`,
although the gamma values do not come from RADAR. `database="radar"` still
works for gammas, with a warning.
