# Dayton Audio RS180P-8: reference data for the validation gate

Used by `backend/tests/test_rs180p8.py` (Tier C in docs/PLAN.md). Nothing here is SimCaste output.

## dayton/
The manufacturer's data package for the RS180P-8 (Parts Express part 295-365), unchanged:
https://www.parts-express.com/pedocs/tech-docs/295-365--Dayton-Audio-RS180P-8_data.zip
(also https://www.daytonaudio.com/images/resources/data-files/RS180P-8_data.zip). Revision 10/31/2014.
- `RS180P-8@0/15/30/45.frd`: SPL at 2.83 V / 1 m, OmniMic, 1/24 octave smoothing, near-field below 450 Hz. The
  baffle is not stated.
- `RS180P-8.zma`: free-air impedance, DATS, 0.28 V, after 4 h of exercise.
- `RS180P-8_readme.txt`: Dayton's description of the package.
The T/S parameters in the driver library (`dayton-rs180p-8`) are from the spec sheet:
https://www.daytonaudio.com/images/resources/295-365--dayton-audio-rs180p-8-spec-sheet.pdf

## audioxpress/
Digitised (with SimCaste's `post/digitize.py`, checked by drawing the traces over the figures) from Vance Dickason,
"Test Bench: Dayton Audio RS180P-8 7" Reference Series Midwoofer", Voice Coil / audioXpress (May 2014):
https://www.audioxpress.com/news/test-bench-dayton-audio-rs180p-8-7-reference-series-midwoofer
- `sample1_0deg.frd`, `sample2_0deg.frd`: Figure 12, the two samples on axis.
- `sample1_*deg_offaxis_set.frd`: Figure 11, 0 / 15 / 30 / 45 degrees.
Conditions (article text): 8 x 15 in baffle of an enclosure filled with foam, LinearX LMS, 100-point gated sine
sweep, 2.83 V / 1 m, 300 Hz-40 kHz; box depth, driver position and gate length not given. Two columns: Hz, dB SPL.
Table 1 (LEAP 5 LTD, free air): Fs 41.0 / 41.3 Hz, Revc 6.08 / 6.10 ohm, Qms 1.22 / 1.27, Qes 0.41 / 0.42,
Qts 0.31 / 0.32, Vas 28.3 / 27.8 L, SPL 88.5 / 88.4 dB (factory: Fs 45.5 Hz, Qts 0.34, Vas 21.9 L).
