# Parametric reliability pass

Implemented scope (CI pending at authoring):
- Full, intact base boundaries after supported cut-only histories; provenance for circular through-cut rims of rectangular/circular base prisms, including repeated cut tools. Ambiguous and unsupported topology requires reselection. Not a general OCCT topological naming solution.
- Signed offset construction planes and associative projection of entire parallel rectangular/circular sketch profiles. No arbitrary projected edges or angled plane construction yet.
- Polygon local Jacobian rank / remaining degrees of freedom, signed vertex distances and midpoint constraint, viewport relation selection. Rank is local numerical evidence, not a guarantee of global rigidity.
- Explicit cut-body target tied to earlier additive geometry; reject missing or ambiguous source, inherit target in cut patterns. Not a general multibody feature tree.
- Analytic plate, hole pattern, chamfer, projection, multibody and constraint regressions in tests/test_parametric_reliability.py. Synthetic native geometry, not real production fixtures or an earned 9.5/10 score.
