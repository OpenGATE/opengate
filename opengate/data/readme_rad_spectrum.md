## Data for radionuclide spectra

The lines and the beta spectra of `get_spectrum` and
`set_source_energy_spectrum` (databases `"ensdf"`, `"icrp107"` and `"ddep"`)
come from the package
[radionuclide-data](https://github.com/OpenGATE/radionuclide-data).

The beta+ spectra of `source.energy.type = "F18"` (and Ga68, Zr89, Na22, C11,
N13, O15, Rb82) are in `opengate/sources/beta_plus_spectra`: BetaShape 2.2
spectra (X. Mougeot, LNHB, 2021), from the LNHB
([module-lara](http://www.lnhb.fr/nuclear-data/module-lara/)).

The former database `"radar"` was removed: its beta- spectra (RADAR, 20 bins
per radionuclide) are replaced by ENSDF or ICRP 107, and its gamma lines were
DDEP values (`"ddep"`).
