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
