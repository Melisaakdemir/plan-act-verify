# Labeling rule

Each bug report in `labels.csv` is matched by hand to one injected bug id or `FP`.

A report matches bug X when it points at X's feature and describes the misbehaviour
that X injects (for example a wrong checked-items count for N3), even if the
report's own guess about the expected value is off. Otherwise it is `FP`.
Reports on clean builds are always `FP`. Duplicate reports of the same bug in one
run each count as a true report (report-level precision); recall counts each bug
once per run.

Cases worth a second look (labeled FP):
- row 36 (notes, buggy, C4 r2): a checklist emptied after a check and a tap; the
  trace does not show which control was tapped, so the cause is unclear.
- rows 104-105 (orgzly, buggy, C3/C4 r2): the tap hit a saved-search entry in the
  still-open drawer, not the notebook card; the same report would arise on the
  clean build.
- row 39 (notes, buggy, C5 r0): a checklist reported as emptied; the goal's own trace
  has no deletion, so the cause is unclear (possibly an earlier goal).
- row 42 (notes, buggy, C5 r0): a note opens as an empty checklist. This is a downstream
  effect of N5 (the note was created through the new-note dialog), but the report
  blames opening the note from search results, not note creation.
- row 134 (orgzly, buggy, C5 r2): same situation as rows 104-105.

Row 43 (C5 r1) is labeled N2: after "Delete checked items" the checked item is still
present; on the clean build it is removed.
