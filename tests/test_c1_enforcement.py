"""Automated enforcement of CLAUDE.md [C1] lines 129-132.

Closes MOD-001 open items OI-4 and OI-5.

[C1] states two codebase-wide invariants that no unit test of any individual
module can verify, because they are about what does NOT exist elsewhere:

    L129-130  every physical-quantity name carries its unit as a suffix
    L131-132  all unit conversions live in ONE module; no ad-hoc conversion
              arithmetic inline anywhere else

Until now both were review-enforced only. This file makes them mechanical, and
does so before Task 2 introduces the first modules that could violate them.

WHY A TEST RATHER THAN A PRE-COMMIT HOOK
    A hook needs installing, and an uninstalled hook enforces nothing. This
    runs in the same pytest invocation as everything else, so it is already
    part of the CI job planned in T12 with no extra wiring.

WHY AST RATHER THAN GREP
    grep cannot tell a conversion factor in code from the same number in a
    comment or a docstring. Walking the parsed tree looks at real numeric
    literals only, so the check has no false positives from prose -- and a
    check that cries wolf is a check somebody disables.

SCOPE
    Only `maritime/` is scanned. `tests/` legitimately contains these
    constants: test_units.py asserts M_PER_NM == 1852.0 on purpose.
"""

from __future__ import annotations

import ast
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
PACKAGE_ROOT = REPO_ROOT / "maritime"
UNITS_MODULE = PACKAGE_ROOT / "units.py"


# Conversion factors that must appear only inside units.py. Seeing any of
# these anywhere else means someone has re-derived a conversion by hand, which
# is how the two halves of a codebase start disagreeing about how long a mile
# is.
FORBIDDEN_CONVERSION_LITERALS: dict[float, str] = {
    1852.0: "metres per nautical mile",
    1.852: "kilometres per nautical mile",
    0.5144: "m/s per knot (truncated)",
    0.51444: "m/s per knot (truncated)",
    0.514444: "m/s per knot (truncated)",
    1.94384: "knots per m/s",
    0.539957: "nautical miles per kilometre",
    0.836: "Beaufort scale coefficient",
}

# Deliberately NOT included: 3600. It is a genuine conversion factor, but it
# also appears legitimately as a timeout or a bucket size, and a rule with
# false positives gets switched off. If a later module needs seconds-per-hour,
# add a named constant to units.py and the intent stays visible without this
# check having to guess.

# Bare parameter names that name a physical quantity without saying which
# unit. `speed` is a bug waiting to happen; `speed_kn` is not.
AMBIGUOUS_PARAMETER_NAMES = frozenset(
    {
        "angle",
        "bearing",
        "beam",
        "breadth",
        "consumption",
        "depth",
        "direction",
        "displacement",
        "dist",
        "distance",
        "draft",
        "duration",
        "fuel",
        "heading",
        "height",
        "length",
        "mass",
        "power",
        "pressure",
        "resistance",
        "speed",
        "temperature",
        "velocity",
        "wave_height",
        "weight",
        "width",
        "wind",
    }
)


# --------------------------------------------------------------------------
# Checkers, written against source text so they can be tested directly.
# --------------------------------------------------------------------------


def find_conversion_literals(source: str, filename: str) -> list[str]:
    """Report real numeric literals that are known conversion factors."""
    violations: list[str] = []
    tree = ast.parse(source, filename=filename)
    for node in ast.walk(tree):
        if not isinstance(node, ast.Constant):
            continue
        value = node.value
        # bool is a subclass of int; True is not a conversion factor.
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            continue
        meaning = FORBIDDEN_CONVERSION_LITERALS.get(float(value))
        if meaning is not None:
            violations.append(
                f"{filename}:{node.lineno} literal {value!r} ({meaning})"
            )
    return violations


def find_ambiguous_parameters(source: str, filename: str) -> list[str]:
    """Report function parameters named for a quantity but not for a unit."""
    violations: list[str] = []
    tree = ast.parse(source, filename=filename)
    for node in ast.walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        spec = node.args
        parameters = [*spec.posonlyargs, *spec.args, *spec.kwonlyargs]
        if spec.vararg is not None:
            parameters.append(spec.vararg)
        if spec.kwarg is not None:
            parameters.append(spec.kwarg)
        for parameter in parameters:
            if parameter.arg in AMBIGUOUS_PARAMETER_NAMES:
                violations.append(
                    f"{filename}:{parameter.lineno} "
                    f"{node.name}({parameter.arg}) has no unit suffix"
                )
    return violations


def _package_files() -> list[Path]:
    return sorted(PACKAGE_ROOT.rglob("*.py"))


# --------------------------------------------------------------------------
# The checkers, applied to this repository
# --------------------------------------------------------------------------


class TestRepositoryCompliance:
    def test_OI4_no_conversion_literals_outside_units_module(self):
        """[C1] L131-132: all conversions live in units.py."""
        violations: list[str] = []
        for path in _package_files():
            if path == UNITS_MODULE:
                continue
            violations += find_conversion_literals(
                path.read_text(encoding="utf-8"),
                str(path.relative_to(REPO_ROOT)),
            )
        assert not violations, (
            "Unit conversion arithmetic found outside maritime/units.py.\n"
            "[C1] requires every conversion to live in that one module.\n\n"
            + "\n".join(violations)
        )

    def test_OI5_no_ambiguous_physical_parameter_names(self):
        """[C1] L129-130: physical quantities carry their unit in the name."""
        violations: list[str] = []
        for path in _package_files():
            violations += find_ambiguous_parameters(
                path.read_text(encoding="utf-8"),
                str(path.relative_to(REPO_ROOT)),
            )
        assert not violations, (
            "Parameters named for a physical quantity without a unit suffix.\n"
            "Rename e.g. `speed` -> `speed_kn`, `dist` -> `dist_nm`.\n\n"
            + "\n".join(violations)
        )


# --------------------------------------------------------------------------
# Do the checkers actually work?
#
# maritime/ currently holds only __init__.py and units.py, so the two tests
# above would pass on an empty scan. A vacuous pass is worse than no test: it
# reports safety that was never checked. These tests plant real violations and
# confirm the checkers catch them, and plant near-misses to confirm they do
# not cry wolf.
# --------------------------------------------------------------------------


class TestCheckersHaveTeeth:
    def test_detects_a_planted_conversion_literal(self):
        source = "def convert(x_kn):\n    return x_kn * 0.5144\n"
        assert find_conversion_literals(source, "planted.py")

    def test_ignores_the_same_number_in_a_docstring(self):
        source = '"""One nautical mile is 1852 metres."""\n\n\ndef f(x_nm):\n    return x_nm\n'
        assert not find_conversion_literals(source, "planted.py")

    def test_ignores_the_same_number_in_a_comment(self):
        source = "def f(x_nm):\n    # 1852 metres per nautical mile\n    return x_nm\n"
        assert not find_conversion_literals(source, "planted.py")

    def test_ignores_an_unrelated_number(self):
        source = "def f(count):\n    return count * 42\n"
        assert not find_conversion_literals(source, "planted.py")

    def test_detects_a_planted_ambiguous_parameter(self):
        source = "def burn(speed):\n    return speed\n"
        assert find_ambiguous_parameters(source, "planted.py")

    def test_detects_ambiguous_keyword_only_parameter(self):
        source = "def burn(*, distance):\n    return distance\n"
        assert find_ambiguous_parameters(source, "planted.py")

    def test_accepts_a_unit_suffixed_parameter(self):
        source = "def burn(speed_kn, dist_nm):\n    return speed_kn * dist_nm\n"
        assert not find_ambiguous_parameters(source, "planted.py")

    def test_accepts_non_physical_parameter_names(self):
        source = "def f(self, name, count, path):\n    return name\n"
        assert not find_ambiguous_parameters(source, "planted.py")
