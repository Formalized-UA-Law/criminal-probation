import CriminalProbation.Basic
import CriminalProbation.Generated

open CriminalProbation.Generated

/-
`lake build` elaborates every theorem.
These commands record the axioms of one theorem of each kind.
`tools/verify.py` prints the axioms of every theorem.
-/

#print axioms bounds_ok
#print axioms caps_ok
#print axioms range_count
#print axioms cap_count
#print axioms copied_cap_count
#print axioms general_bands_are_stored
#print axioms CriminalProbation.Year.le_refl
#print axioms CriminalProbation.one_probation_year_is_not_twelve
