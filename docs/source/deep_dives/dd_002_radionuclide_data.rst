.. _deep-dive-radionuclide-data:

Radionuclide decay data: ICRP 107, ENSDF and DDEP compared
==========================================================

*Study of November 2026, opengate 10.1.2 (development version), Geant4
11.4.3. Data downloaded on 2026-11-30.*

Goal
----

**Know how far the emission yields used by a simulation are from the
current evaluations, and choose the source of the decay data.**

A radionuclide source in opengate needs the energies and the yields of the
emitted particles: the gamma and X lines, the electrons, the beta spectra.
Three evaluated sources give them:

* **ICRP 107** (2008): one evaluation of 1252 nuclides, made for the
  dosimetry of the ICRP.
* **ENSDF**: the evaluated nuclear structure data file of the international
  network (NNDC, IAEA), revised mass chain by mass chain. Geant4 uses it for
  its radioactive decay.
* **DDEP**: the Decay Data Evaluation Project (LNHB and partners), fewer
  nuclides, evaluated for metrology.

They do not agree. For Lu177, ICRP 107 gives 5.7 % more photons at 208 keV
than the two others. This deep dive measures the differences on all the
nuclides, explains where they come from, and tells which source to use.

**What to expect.** For the gamma lines above 1 % per decay:

* DDEP and ENSDF agree within 0.7 % (median); 12 % of the lines differ by
  more than 5 %;
* ICRP 107 and ENSDF agree within 0.3 % (median), but 18 % of the lines
  differ by more than 5 %;
* for the nuclides of nuclear medicine, the gaps are below 1 % for Tc99m,
  In111, I123, I131, Zr89, Ga68 and Tl201, and reach 5 to 11 % for Lu177,
  Re188, Ra223 and Ac225.

Summary and recommendation
--------------------------

* ``get_spectrum`` and ``set_source_energy_spectrum`` have no default
  database: the choice must be written in the script. Use ENSDF, the data
  of the radioactive decay of Geant4, so that a source with a spectrum emits
  the same lines as an ion source: ``database=["ensdf", "icrp107"]`` takes
  ICRP 107 when ENSDF has no absolute intensities (about 180 nuclides). For
  the beta+ spectra, prefer ICRP 107 (see `Beta spectra`_). The tools
  (``opengate_dose_rate``, the SPECT configuration) use
  ``["ensdf", "icrp107"]`` by default and record it.
* DDEP and ENSDF agree within 0.7 % (median) on the gamma lines above 1 %
  per decay; DDEP gives the uncertainties and, for some nuclides, a more
  recent evaluation (Ra223, Re188: see `Nuclear medicine`_). Use
  ``database="ddep"`` to follow the metrology tables.
* ICRP 107 is 2.7 % (113 keV) and 5.7 % (208 keV) above ENSDF and DDEP
  for Lu177. Keep it (``database="icrp107"``) to compare with the ICRP dose
  coefficients, which are computed with it.
* With ICRP 107, the lines of a short-lived daughter isomer belong to the
  daughter: a Cs137 source has no 662 keV line, add Ba137m. ENSDF and DDEP
  give them with the parent.

How to
------

.. code:: python

   from opengate.sources.utility import get_spectrum

   # gamma lines of Lu177 from DDEP (the database is required)
   spectrum = get_spectrum("Lu177", "gamma", database="ddep")

   source = sim.add_source("GenericSource", "lu177")
   source.particle = "gamma"
   source.energy.type = "spectrum_discrete"
   source.energy.spectrum_energies = spectrum.energies
   source.energy.spectrum_weights = spectrum.weights

The databases ``icrp107``, ``ensdf`` and ``ddep`` come from the package
radionuclide-data. ``database`` can also be a list, e.g.
``["ddep", "ensdf", "icrp107"]``: the first database that has the
radionuclide and the type is used. See :ref:`source-generic-source` for the
energy spectra.

Where the differences come from
-------------------------------

**Three evaluations, made at different times.** An evaluation combines the
published measurements of the emission intensities, the level scheme and
the conversion coefficients, and gives a recommended set. The three
sources share most of the measurements, so most lines agree. They differ
where new measurements came, or where the evaluators weighted them
differently.

* ICRP 107 was built from the ENSDF evaluations available around 2006, and
  has not changed since.
* ENSDF is revised one mass chain at a time: half of its evaluations are
  older than 2014, some date from the 1990s.
* DDEP evaluates fewer nuclides, chosen for metrology and applications, and
  revises them when new measurements come (Lu177, Pb212, Cu67 in 2025).

.. figure:: figures/dd_002/fig_evaluation_years.png
   :width: 100%

   Year of the evaluation of each nuclide (ENSDF: publication cut-off).
   ICRP 107 is a single 2008 evaluation (green line).

**Lu177.** The yields of the two main lines:

.. list-table::
   :header-rows: 1

   * - source
     - evaluation
     - 113 keV (%)
     - 208 keV (%)
   * - ICRP 107
     - 2008
     - 6.4
     - 11.0
   * - ENSDF
     - F.G. Kondev, 2019
     - 6.23
     - 10.41
   * - DDEP
     - LNHB, 2025
     - 6.223
     - 10.425
   * - opengate ``ddep``
     - DDEP, older version
     - 6.2
     - 10.38
   * - Geant4 11.4
     - ENSDF (PhotonEvaporation)
     - 6.226
     - 10.41

The recent evaluations agree within 0.2 %; ICRP 107 is 2.7 % and 5.7 %
above them.

**Conventions.** Some differences are not in the values but in the way they
are given:

* ICRP 107 gives the lines of a short-lived daughter isomer with the
  daughter (the 662 keV line in Ba137m, not in Cs137; same for Sn113 and
  In113m). ENSDF and DDEP give them per decay of the parent.
* ICRP 107 gives the prompt and delayed gammas of spontaneous fission
  (Cf252, Cf254, Cm248). ENSDF does not.
* ICRP 107 gives one beta spectrum per nuclide: for a nuclide with both
  beta- and beta+ (Cu64), the sum of the two.
* ICRP 107 names the isomers m, n, p (Ir192n is the second isomer, Ir192m2).

Method
------

* **Data.** The three sources were downloaded on 2026-11-30: ENSDF from the
  IAEA LiveChart API, DDEP from the LNHB Laraweb text tables, ICRP 107 from
  the files of the publication (ICRP-07.NDX, RAD, BET). Each nuclide state
  was converted to one JSON file: energies in keV, intensities per decay of
  the parent, half-lives in s, with the provenance of each value.
* **Nuclides.**

  .. list-table::
     :header-rows: 1

     * -
       - ICRP 107
       - ENSDF
       - DDEP
     * - nuclides (ground states + isomers)
       - 1252 (992 + 260)
       - 1738 (1203 + 535)
       - 231 (209 + 22)
     * - with gamma lines
       - 1174
       - 1596
       - 202
     * - with beta spectra
       - 955
       - 887
       - 0
     * - evaluation years
       - 2008
       - 1990–2026, median 2014
       - 1998–2026, median 2010
     * - emissions
       - all (photons, electrons, alphas, fission)
       - all, with uncertainties
       - photons and alphas, with uncertainties
     * - license
       - research and education, not for profit
       - public
       - public

  The 231 DDEP nuclides are all in ENSDF and ICRP 107. ENSDF has 497
  nuclides that ICRP 107 does not have, short-lived (median half-life 75 s).
* **Matching.** Two gamma lines of two sources are the same line when their
  energies differ by less than 0.3 keV + 0.2 %, the closest pairs first.
* **Metrics.** The ratio of the intensities of the matched lines, for the
  lines above 1 % per decay in at least one of the two sources; the lines
  found in one source only; for the beta spectra, the integral of the
  spectrum compared to the sum of the beta intensities, and the mean energy.

Results
-------

Gamma lines
~~~~~~~~~~~

Lines above 1 % per decay, nuclides in both sources:

.. list-table::
   :header-rows: 1

   * - sources
     - lines
     - median gap
     - > 2 %
     - > 5 %
     - > 10 %
     - in one source only
   * - DDEP / ENSDF
     - 659
     - 0.66 %
     - 179
     - 80
     - 38
     - 17
   * - ICRP 107 / ENSDF
     - 9764
     - 0.27 %
     - 2693
     - 1757
     - 1157
     - 701
   * - ICRP 107 / DDEP
     - 661
     - 0.98 %
     - 202
     - 76
     - 43
     - 23

.. figure:: figures/dd_002/fig_gamma_ratios.png
   :width: 100%

   Intensity ratio of the gamma lines above 1 % per decay. The lines beyond
   ±20 % are piled at the edges.

* ICRP 107 agrees more often with ENSDF than DDEP does: many ENSDF
  evaluations have not changed since ICRP 107 took them.
* The tails of ICRP 107 are wider: 18 % of its lines differ from today's
  ENSDF by more than 5 %, the effect of the re-evaluations since 2008.

Nuclear medicine
~~~~~~~~~~~~~~~~

.. figure:: figures/dd_002/fig_main_lines.png
   :width: 100%

   Main lines of 20 nuclides of nuclear medicine: intensity ratio to ENSDF.
   The gray band is ±2 %.

* Tc99m, In111, I123, I131, Zr89, Ga68 and Tl201: the three sources agree
  within about 1 %.
* Lu177: ICRP 107 is +2.7 % (113 keV) and +5.7 % (208 keV).
* Sm153 and Ho166: ICRP 107 is +2 to +4 % on the main lines.
* Re188: DDEP is −2 % at 155 keV and −7 % at 633 keV.
* I124: ENSDF is 2 to 3 % above DDEP and ICRP 107 on the lines above
  1.3 MeV.
* Ra223: the three sources differ by −7 to +11 %.
* Ac225: DDEP is +8 % at 99.8 keV.
* F18, Cu64 and Y90 have no gamma line above 1 %; Tb161 is not in DDEP.

Lines in one source only
~~~~~~~~~~~~~~~~~~~~~~~~

Between ICRP 107 and ENSDF, 141 lines above 1 % are in ENSDF only (51
nuclides) and 560 in ICRP 107 only (134 nuclides). They are rarely missing
lines:

* 23 of the ENSDF-only lines (17 nuclides) are the lines of a daughter
  isomer, given with the daughter by ICRP 107 (Cs137, Sn113, ...);
* energies re-evaluated beyond the tolerance (Sn110: 280.5 keV in ENSDF,
  283.0 keV in ICRP 107);
* fission gammas, in ICRP 107 only (Cf252);
* ICRP 107 isomers that do not match the ENSDF states (Y84m is the ENSDF
  ground state);
* ENSDF evaluations without absolute normalisation: for 179 nuclides ENSDF
  gives the gamma lines without any absolute intensity (Ba129m, Tb154,
  In108, ...), and for 472 others some lines have none. For 34 nuclides,
  ICRP 107 gives gamma yields and ENSDF does not.

Beta spectra
~~~~~~~~~~~~

.. figure:: figures/dd_002/fig_beta_normalisation.png
   :width: 100%

   Integral of the beta spectrum divided by the sum of the beta intensities
   of the transitions. The spectra beyond ±20 % are piled at the edges.

* The ICRP 107 spectra integrate to the beta intensities (all within 1 %),
  and so do the ENSDF beta- spectra (97 % within 1 %).
* The ENSDF beta+ spectra do not: one third only are within 1 %, and 168
  of 444 differ by more than 5 % (Sn106: 0.19 for a beta+ intensity of
  0.995). For the PET nuclides the gap is small (F18, Ga68, Rb82, Sc44:
  below 0.1 %; Zr89 −1.2 %; I124 −2.7 %).

.. figure:: figures/dd_002/fig_lu177_beta.png
   :width: 100%

   Lu177 beta- spectrum. The two sources agree; ENSDF has a finer grid.

* The ICRP 107 spectrum is given at points, on a grid that gets coarse at
  high energy (bins up to 500 keV). The source of opengate takes a histogram
  (a density per bin) and scales its activity by its integral. Earlier
  versions of ``set_source_energy_spectrum`` gave the density at the lower
  edge of each bin: for Lu177, Y90, F18, I131 and Sm153, the mean energy was
  5 % too high (Lu177: 140.3 keV instead of 133.3 keV) and so was the number
  of betas per decay (Lu177: 1.049 instead of 1.002). It now gives the mean density
  of each bin (trapezoid rule): the mean energies are within 0.6 % of those
  of ICRP 107.

Half-lives
~~~~~~~~~~

The half-lives differ by more than 1 % for 21 of the 231 DDEP nuclides
(compared to ENSDF) and for 125 of the 1241 ICRP 107 nuclides. They are
very long-lived (Po209: DDEP −7 %, Ho166m −6 %) or very short-lived (Rn218,
At218) nuclides. For nuclear medicine the gaps are below 1 % (Ac225: 10.0 d
in ICRP 107, 9.92 d in ENSDF), except Sc44: 4.04 h in ENSDF, 3.97 h in DDEP
and ICRP 107 (−1.8 %).

Limits and discussion
---------------------

* The comparison is between evaluations, not against measurements: when
  two sources agree, they may share the same measurement.
* The uncertainties of the evaluations are not used here (ICRP 107 gives
  none). For Lu177, the DDEP uncertainty on the 208 keV line is 0.3 %: the
  ICRP 107 gap is well beyond it.
* The matching by energy can pair two different lines in dense spectra
  (heavy nuclides with hundreds of lines); the counts of the tails include
  some of these.
* Defects found in the sources:

  * the DDEP text tables truncate the alpha branching ("1" for 100 %, "3"
    for 35.93 %); the converted files use 1 minus the other modes;
  * DDEP has no Tb161, Tb149, Tb152, Tb155, Th227 nor In113m, and no
    electrons nor beta spectra in its text tables;
  * the IAEA API has no Ag109m;
  * in ICRP 107, the branchings of a few nuclides sum to less than 1
    (At219: 0.97, U228: 0.975).

* The year is 365.2422 days in ENSDF; Geant4 uses 365 days (0.07 % on the
  long half-lives).

How to reproduce
----------------

The data, the conversion and comparison scripts and the figures are in the
`radionuclide-data <https://github.com/OpenGATE/radionuclide-data>`_
repository:

.. code:: bash

   python scripts/ensdf_download.py      # IAEA API
   python scripts/ddep_download.py
   python scripts/icrp107_download.py --source <ICRP 107 zip>
   python scripts/ensdf_to_json.py && python scripts/ddep_to_json.py \
       && python scripts/icrp107_to_json.py
   python scripts/compare.py --out tables
   python scripts/deep_dive_002_figures.py --out figures/dd_002

The raw downloads used here are in the repository; the comparison and the
figures take about 20 s.

Open questions
--------------

These points came up during the comparison and are not solved yet.

* **ENSDF beta+ spectra.** The binned beta+ spectra given by the IAEA API
  often do not integrate to the sum of the beta+ intensities of the same
  dataset: one third only are within 1 %, and 168 of 444 differ by more
  than 5 %. The extreme case is Sn106 (integral 0.19 for a beta+ intensity
  of 0.995). The beta- spectra do not have the problem (97 % within 1 %),
  and the PET nuclides are close (F18, Ga68, Rb82, Sc44 below 0.1 %; Zr89
  -1.2 %; I124 -2.7 %). The cause is not known: it may come from the way
  the spectra are computed for the electron capture / beta+ branches, or
  from the branches that are included. Until it is understood, prefer
  ICRP 107 for the beta+ spectra, or scale the ENSDF spectrum to the beta+
  intensity. To check with the IAEA.
* **DDEP alpha branchings in the text tables.** The Laraweb text export
  truncates some alpha branchings and Q values: "1" for 100 %, "3" for
  35.93 %. 38 files are affected. The converted files use 1 minus the other
  decay modes, which is right when the other modes are complete. To report
  to the LNHB.
* **DDEP decay modes of Tc99m.** DDEP gives an isomeric transition of 1.0
  and a beta- branch of 4e-5: the sum is above 1. The isomeric transition
  is probably rounded (0.99996). The lines are not affected (they are
  given per decay), but a code that uses the branchings would be. To check
  in the DDEP evaluation.
* **Geant4 and ENSDF for In111.** The gamma yields of Geant4 11.4
  (PhotonEvaporation 6.1.2), computed from its data files, match ENSDF for
  Lu177 (6.226 vs 6.23 % at 113 keV) but are 0.35 % below ENSDF for In111
  at 171 keV (90.33 vs 90.65 %; 245 keV: 94.00 vs 94.09 %). It may be a
  different ENSDF version, or the way Geant4 builds the yields from the
  level cascade (relative intensities and conversion coefficients). A
  simulation of an In111 ion source (Geant4 11.4.3, 10\ :sup:`6` decays)
  confirms it: 90.39 % at 171 keV (-0.29 ± 0.10 %) and 93.97 % at 245 keV
  (-0.13 ± 0.10 %). See :ref:`deep-dive-dose-rate-validation` for the
  emissions per decay of five radionuclides, Geant4 against ENSDF.
* **Auger electrons and X-rays.** ENSDF gives mostly the K-shell Auger
  electrons and X-rays; ICRP 107 also gives the L and M shells. For Lu177:
  0.09 Auger electrons and 0.09 X-rays per decay in ENSDF, 1.1 and 1.37 in
  ICRP 107. The energy per decay is close (Auger 0.81 vs 1.13 keV, X-rays
  3.4 vs 3.5 keV), so the dose changes little, but the counts differ by a
  factor of 10. Most of the ICRP 107 count is outer shell lines below
  1 keV: for Lu177, 1.28 X-rays per decay at 19 eV and 0.82 Auger
  electrons, 0.14 keV per decay in all. ``opengate_dose_rate`` skips the
  lines below 1 keV: each one would cost a Geant4 event for almost no
  energy. For low-energy emissions (Auger therapy, low-energy X-ray
  imaging), ICRP 107 is more complete.
* **Redistribution of the DDEP tables.** radionuclide-data keeps the DDEP
  text tables (raw files) and their conversion. ENSDF is public, and the
  ICRP 107 license allows a non-profit redistribution with its license
  file. The terms of the LNHB for the DDEP tables are to be confirmed.
