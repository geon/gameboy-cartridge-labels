# Game identification service: notes

The service takes a user's photo and answers, for each cartridge in it, the exact print id and the homography that places that print in the photo. The UI shows the game's details from a database.

## Measured so far (2026-12-02 – 03, scratchpad prototypes)

- Whole-photo search: all of the photo's keypoints against an index of the 800 strongest keypoints of each of the 4,522 restored prints, about 0.3 s a photo. RANSAC runs on candidates in vote order until no label-sized space is left uncovered or no candidate has 8 correspondences, so lot photos give every cartridge.
- Removing keypoints common to many prints made no difference; dropped.
- Verification: straighten the photo into the claimed print by its homography and compare colour DCT pHash 16 (Oklab L, a, b; 3 × 255 bits, about 96 bytes a print). Distance between photos of one serial: median 0.09, at most 0.33; between different serials at least 0.33, except region variants of one design (about 0.1–0.18). Cutoff chosen: slightly below 0.3 (0.28).
- On 100 control photos the own print is found for 98. On the 102 poorest photos (by optimize badness) only for about 73; the misses are photos too poor to want, or tiny labels in lot photos. A user-facing service can ask for a better photo instead.
- Each place can carry a ranked list of candidate prints with inliers and pHash distance. Neither ranks prints of the same art: inliers vary more with the photo than with the print, and pHash can't see the difference.

## Idea, skipped for now: telling same-art prints apart

Prints of the same art (region variants, reprints) differ in a small area, mostly the serial and region text, about 1 % of the label. A comparison over the whole label drowns that in glare, wear and colour cast.

1. Precalculate same-art groups: restored prints whose fingerprints are within the cutoff of each other.
2. For each pair in a group, align the two prints and store a mask of the pixels where they differ.
3. At query time, when a place's candidates are in one group, compare the straightened photo with each candidate only inside their difference mask; the closest wins.

No OCR is needed, and it works for any difference (serial, rating mark, changed logo). Not built; the groups and masks haven't been counted or looked at.
