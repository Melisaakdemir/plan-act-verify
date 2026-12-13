# Injected bugs (ground truth)

`injected.csv` lists every bug injected into the two apps under test. It was committed
before any experiment run and is not changed afterwards; the git history shows this.

- 10 non-crash functional bugs (N1-N5, O1-O5) for RQ2/RQ3, one per feature so that
  bugs do not mask each other. Types follow Xiong et al. (ISSTA 2023): data loss,
  wrong display, wrong logic, wrong navigation.
- 2 crash bugs (NC, OC) for RQ1, replacing the Themis subset (see the paper's
  deviations section). A crash counts as triggering a bug when a stack frame contains
  the bug's `crash_frame`.
- `patches/notes.patch` and `patches/orgzly.patch` are the exact source changes, each a
  minimal edit, applied on top of the commits listed in `apps/README.md`.

`reproduce.py` drives each bug with the agent's own tool layer. Every bug was checked
on the emulator before the experiments: the scripted observation shows the fault on
the buggy build and the expected behaviour on the clean build.

Clean builds (no injected bugs) are also tested, to count false reports.
