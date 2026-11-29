# The cartridges' shapes and their labels: the canonical label sizes, mm, width x height. (Were main's, src/cartridge.py:
# LABEL, CGB_LABEL, AGB_LABEL: DMG 42.5 x 37, CGB 41.5 x 37, until 2026-11-29: the user, from the precise cuts found
# (no inset; 9754 DMG, 3186 CGB, 9664 AGB label photos), medians DMG 42.03 x 36.94, CGB 41.92 x 37.07, AGB
# 42.88 x 21.93 mm: likely the intended sizes in whole mm.)
# A standard only: the crop of the restored prints, and the plausible size of a label (within 0.5 mm in width and
# height; a label fitted further off is a failed fit). A fit never forces a label to this size: the label is whatever
# size its photo shows, measured against the plastic recess, the rigid frame of reference (the user, 2026-11-29;
# label-detection.md, Approach, "Label size").
LABEL_MM = {"dmg": (42.0, 37.0), "cgb": (42.0, 37.0), "agb": (43.0, 22.0)}
