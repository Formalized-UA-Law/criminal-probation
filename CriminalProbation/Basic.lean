/-
Probation in the Criminal Code, counted in years.

A year is a positive reduced rational. Ordering compares the cross
products and does not scale a year into months. This year is a term of
probation: it is not a year of imprisonment, restriction of liberty, or
deprivation of rights.
A range stores both ends of ``від A до B років``. A cap stores only the
high end. `sameTerm` marks a year copied from the nearest earlier duration
on the same line. The antecedent measure stays outside this kernel.
`part = 0` means the article has no numbered `N\.` line before the record.
-/
namespace CriminalProbation

structure Year where
  num : Nat
  den : Nat
deriving Repr, DecidableEq, BEq, Inhabited

def Year.wf (y : Year) : Bool :=
  decide (0 < y.num) && decide (0 < y.den) && decide (Nat.gcd y.num y.den = 1)

def Year.le (a b : Year) : Bool :=
  decide (a.num * b.den ≤ b.num * a.den)

def Year.eq (a b : Year) : Bool :=
  decide (a.num = b.num) && decide (a.den = b.den)

/-- Both ends of ``від A до B років``. -/
structure YearBound where
  code : Nat
  headingOrdinal : Nat
  part : Nat
  index : Nat
  line : Nat
  low : Year
  high : Year
  sameTerm : Bool
  excluded : Bool
deriving Repr, DecidableEq, BEq

/-- High end only. `sameTerm` copies a year already written on the line. -/
structure YearCap where
  code : Nat
  headingOrdinal : Nat
  part : Nat
  index : Nat
  line : Nat
  high : Year
  sameTerm : Bool
  excluded : Bool
deriving Repr, DecidableEq, BEq

def boundsOk (xs : List YearBound) : Bool :=
  xs.all fun item =>
    Year.wf item.low && Year.wf item.high &&
      Year.le item.low item.high &&
      decide (0 < item.code) &&
      decide (0 < item.headingOrdinal) &&
      decide (0 < item.index) &&
      decide (0 < item.line)

def capsOk (xs : List YearCap) : Bool :=
  xs.all fun item =>
    Year.wf item.high &&
      decide (0 < item.code) &&
      decide (0 < item.headingOrdinal) &&
      decide (0 < item.index) &&
      decide (0 < item.line)

theorem Year.le_refl (a : Year) : Year.le a a = true := by
  unfold Year.le
  exact decide_eq_true (Nat.le_refl (a.num * a.den))

theorem Year.eq_false_of_num_ne (a b : Year) (h : a.num ≠ b.num) :
    Year.eq a b = false := by
  unfold Year.eq
  rw [decide_eq_false h]
  rfl

/-- Article 59-1 writes the general sentence as one to five years. -/
theorem one_year_is_below_five :
    Year.le { num := 1, den := 1 } { num := 5, den := 1 } = true := by
  decide

/-- Article 101 writes the juvenile sentence as one to two years. -/
theorem one_year_is_below_two :
    Year.le { num := 1, den := 1 } { num := 2, den := 1 } = true := by
  decide

/-- This kernel has no month, so one year is not rewritten as twelve. -/
theorem one_probation_year_is_not_twelve :
    Year.eq { num := 1, den := 1 } { num := 12, den := 1 } = false := by
  decide

theorem unreduced_pair_is_not_a_year :
    Year.wf { num := 2, den := 2 } = false := by
  decide

/-- Equal cross products are not the same writing of the fraction. -/
theorem two_over_two_match_one_without_being_the_same :
    Year.le { num := 2, den := 2 } { num := 1, den := 1 } = true ∧
      Year.le { num := 1, den := 1 } { num := 2, den := 2 } = true ∧
      Year.eq { num := 2, den := 2 } { num := 1, den := 1 } = false := by
  decide

end CriminalProbation
