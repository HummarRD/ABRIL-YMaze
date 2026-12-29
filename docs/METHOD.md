# ABRIL-YMaze 1.0.0 — method

All distances are expressed in multiples of the corridor half-width `hw`, fitted in every video, so the criteria
do not depend on resolution, zoom or camera position. Parameter names refer to the dictionary `P` in
`abril_ymaze_app/abril_ymaze.py`.

## 1. Maze geometry

A mouse-free background is built as the per-pixel 85th percentile of frames sampled across the video (per
illumination segment). A Y model (centre `c`, arm angles `θ_A, θ_B, θ_C`, half-width `hw`, arm lengths `L_k`) is
fitted to a sawdust map of that image. Arm A is the arm whose angle lies in [−90°, +30°) from "up"; B and C follow
counter-clockwise. Unit vectors along the arms are `u_k = (sin θ_k, −cos θ_k)`.

The walls of the three corridors form an equilateral triangle at the centre; its side lies at the in-radius
`m = hw / tan 60° = hw/√3 ≈ 0.577·hw` (`entry_mouth`). Each arm begins flush with that side.

If more than 3 % of mouse detections fall outside the fitted maze (`fuera_max`), the fit is corrected with the
mouse's own occupancy. Fits can be reviewed and edited by hand in *Detección y validación*.

## 2. Mouse detection

Every second frame (`step = 2`) is converted to grey, blurred (Gaussian 5 × 5) and corrected for slow exposure
changes (gain = median sawdust in the background / in the frame, applied when 0.7 < gain < 1.4). Pixels with
`background − frame > τ`, `τ = max(25, 0.30 × median sawdust grey)` (`thr_frac`), inside a Y-shaped region of
half-width `1.6·hw` (`roi_hw`) are mouse candidates. After morphological opening (elliptical element of about
`hw/3.3` px), the largest connected component with area ≥ `0.45·hw²` (`min_area_hw2`) gives the position `p_t`
(its centroid). Frames whose area exceeds 3.5 × the median are discarded (hand, shadow); gaps take the last known
position. `b = √(median area)` is the body-size scale of that mouse in that video.

## 3. Test window

The experimenter's hand is detected as a change of more than `5.6·hw²` pixels (`hand_area_hw2`). The test starts
0.5 s after the last hand detection in the first 120 s (`start_search_s`), or at the first mouse detection if no
hand is seen, and lasts `D` s (180 s by default). The test ends earlier if the hand re-enters after 30 s and the
mouse disappears.

## 4. Arm entries (default "calibrated" criterion)

For each sample, `a_k(t) = (p_t − c)·u_k`, candidate arm `k*(t) = argmax_k a_k(t)` and `a*(t) = a_{k*}(t)`.

- Entry threshold `E = 0.577·hw + 1.52·b` (`entry_mouth`, `entry_body`).
- Exit threshold `X = 0.24·b` (`exit_body`).

State `S` starts at "centre". From the centre, `a*(t) > E` records an entry into `k*` and sets `S = k*`. Inside arm
`j`, `a_j(t) < X` returns `S` to the centre; if `k*(t) ≠ j` and `a*(t) > E`, a direct entry into `k*` is recorded.
The hysteresis prevents counting peeks at the arm mouth. With `entry_body = 1.52` the whole body excluding the tail
is inside the arm when the entry is recorded (median over 180 manually scored entries from 7 videos). This is
equivalent to the four-paws rule used in manual scoring (Wall and Messier, 2002; Kraeuter et al., 2019) and to the
criterion of the hind paws completely inside the arm (Prieur and Jadavji, 2019).

An alternative criterion (`criterio_entrada = 'cuerpo'`) uses the fraction of the body silhouette, excluding the
tail, inside each arm (entry at ≥ 100 %, exit at < 10 %).

## 5. Derived measures

With the entry sequence `s_1 … s_N`: total entries `N`; an alternation is a triplet `s_i s_{i+1} s_{i+2}` with three
distinct arms, counted on overlapping triplets; % alternation = alternations / (N − 2) × 100 (Wall and Messier, 2000,
2002; Kraeuter et al., 2019; reviews of spontaneous alternation: Dember and Fowler, 1958; Lalonde, 2002; Hughes,
2004). Chance levels are our own derivation: 22.2 % (2/9, i.e. 6 of the 27 possible triplets) if each entry chose
at random among the three arms, and 50 % if the animal never re-entered the same arm.

Every overlapping triplet is classified as SAP (three different arms, e.g. A-B-C), AAR (alternate arm return, the
third entry repeats the first arm, e.g. A-B-A) or SAR (same arm return, two consecutive entries into the same arm,
e.g. A-A-B). The terms come from Wall and Messier (2002); there AAR and SAR are expressed relative to total entries,
whereas ABRIL-YMaze expresses the three classes as % of triplets (SAP + AAR + SAR = 100 %), so AAR and SAR values are
not directly comparable with that work (SAP is identical to % alternation).

Each transition is coded as a turn by
`d = (q − p) mod 3` with A = 0, B = 1, C = 2: `d = 1` R, `d = 2` L, `d = 0` re-entry. With turn frequencies
`pR, pL, pS`, the alternation expected from turn bias alone is `100 × (pR² + pL²)` and the turn-corrected
alternation index is `IACG = (SAP_obs − SAP_exp) / (100 − SAP_exp)` (computed with ≥ 10 triplets). The IACG is an
index of ABRIL-YMaze with a kappa-type normalisation (Cohen, 1960); it is motivated by the finding that turn
preference raises % alternation (Bak et al., 2017), who propose a different correction (entropy of spontaneous
alternation). A permutation
test (5 000 shuffles of the animal's own turns) gives a one-tailed p value `(count + 1)/(5 001)`.

Group summaries use one value per animal (the mean of its tests in each cell of the pivot table), so that n is the
number of animals (Lazic, 2010).

## References

- Bak J, Pyeon HI, Seok JI, Choi YS (2017). Effect of rotation preference on spontaneous alternation behavior on Y maze
  and introduction of a new analytical method, entropy of spontaneous alternation. *Behavioural Brain Research*
  320:219–224. https://doi.org/10.1016/j.bbr.2016.12.011
- Cohen J (1960). A coefficient of agreement for nominal scales. *Educational and Psychological Measurement*
  20(1):37–46. https://doi.org/10.1177/001316446002000104
- Dember WN, Fowler H (1958). Spontaneous alternation behavior. *Psychological Bulletin* 55(6):412–428.
  https://doi.org/10.1037/h0045446
- Hughes RN (2004). The value of spontaneous alternation behavior (SAB) as a test of retention in pharmacological
  investigations of memory. *Neuroscience & Biobehavioral Reviews* 28(5):497–505.
  https://doi.org/10.1016/j.neubiorev.2004.06.006
- Kraeuter AK, Guest PC, Sarnyai Z (2019). The Y-maze for assessment of spatial working and reference memory in mice.
  *Methods in Molecular Biology* 1916:105–111. https://doi.org/10.1007/978-1-4939-8994-2_10
- Lalonde R (2002). The neurobiological basis of spontaneous alternation. *Neuroscience & Biobehavioral Reviews*
  26(1):91–104. https://doi.org/10.1016/S0149-7634%2801%2900041-0
- Lazic SE (2010). The problem of pseudoreplication in neuroscientific studies: is it affecting your analysis?
  *BMC Neuroscience* 11:5. https://doi.org/10.1186/1471-2202-11-5
- Prieur EAK, Jadavji NM (2019). Assessing spatial working memory using the spontaneous alternation Y-maze test in aged
  male mice. *Bio-protocol* 9(3):e3162. https://doi.org/10.21769/BioProtoc.3162
- Wall PM, Messier C (2000). Concurrent modulation of anxiety and memory. *Behavioural Brain Research* 109(2):229–241.
  https://doi.org/10.1016/S0166-4328%2899%2900177-1
- Wall PM, Messier C (2002). Infralimbic kappa opioid and muscarinic M1 receptor interactions in the concurrent
  modulation of anxiety and memory. *Psychopharmacology* 160(3):233–244. https://doi.org/10.1007/s00213-001-0979-9
