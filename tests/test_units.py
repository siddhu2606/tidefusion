"""Tests for maritime.units.

Implements the verification mandated by CLAUDE.md [C1].

The critical tests in this file are in TestWaveDirectionConvention. Everything
else guards ordinary arithmetic; that class guards the single highest-risk
silent bug in the system, where the optimizer steers INTO storms while
reporting a saving, with no crash and no visual tell.

Expected values here are derived by hand from primary definitions (the
nautical mile is 1852 m exactly, by international agreement), not copied from
the implementation. A test that imports the constant it is checking proves
only that the module is self-consistent.
"""

import math

import pytest
from hypothesis import given
from hypothesis import strategies as st

from maritime.units import (
    KM_PER_NM,
    M_PER_NM,
    MPS_PER_KN,
    SeaSector,
    beaufort_from_wind_mps,
    km_to_nm,
    kn_to_mps,
    mps_to_kn,
    nm_to_km,
    normalize_bearing_deg,
    relative_wave_angle_deg,
    sea_sector,
    uv_to_speed_and_dir_from,
)


class TestConversions:
    """Hand-computable arithmetic. Verified by derivation, not by running."""

    def test_01_one_knot_is_1852_over_3600_mps(self):
        # 1 knot = 1 nautical mile per hour = 1852 m / 3600 s, exactly.
        assert kn_to_mps(1.0) == 1852 / 3600

    def test_02_twenty_knots_service_speed(self):
        # 20 kn * 1852 m / 3600 s = 37040/3600 = 10.2888...  m/s
        assert kn_to_mps(20.0) == pytest.approx(37040 / 3600, rel=1e-12)

    def test_03_one_nautical_mile_is_1_852_km(self):
        # 1 nm = 1852 m = 1.852 km, by definition.
        assert nm_to_km(1.0) == 1.852

    def test_04_km_to_nm_inverts_the_definition(self):
        assert km_to_nm(1.852) == pytest.approx(1.0, rel=1e-12)

    def test_05_normalize_bearing_wraps_negative_into_range(self):
        # -10 deg is 350 deg on a compass rose.
        assert normalize_bearing_deg(-10.0) == 350.0

    def test_05a_normalize_bearing_full_turn_is_zero(self):
        assert normalize_bearing_deg(360.0) == 0.0

    def test_05b_normalize_bearing_over_one_turn(self):
        assert normalize_bearing_deg(370.0) == pytest.approx(10.0, rel=1e-12)

    def test_05c_anchor_constants_match_their_definitions(self):
        # These three anchor every other conversion in the module. If one of
        # them is wrong, every distance and speed in the system is wrong by a
        # constant factor -- which is exactly the kind of error that produces
        # plausible-looking output.
        assert M_PER_NM == 1852.0
        assert KM_PER_NM == 1.852
        assert MPS_PER_KN == 1852 / 3600


class TestWaveDirectionConvention:
    """CLAUDE.md [C1] lines 134-141. The reason this module was built first.

    Two kinds of assertion live here, and they are NOT equally durable:

      * ANGLE assertions and sector assertions at 0 / 90 / 180 degrees are
        convention-certain. They follow from the meaning of "meteorological
        convention" alone and hold under any plausible sector partition.
        These must never change.

      * The 45-degree sector assertion depends on where the HEAD/BOW boundary
        actually sits, which is UNVERIFIED against Kwon (2008). It is marked
        @pytest.mark.boundary_sensitive so Task 4 (A3) can find and re-confirm
        it. Run `pytest -m "not boundary_sensitive"` to exercise only the
        assertions that are certain.
    """

    def test_06_MANDATED_wave_from_north_ship_heading_south_is_following(self):
        """The exact case named in CLAUDE.md line 140.

        Ship steaming south, waves arriving from the north: the waves are
        travelling the same way the ship is, so they overtake from astern.
        That is a following sea.
        """
        assert relative_wave_angle_deg(course_deg=180.0, wave_dir_from_deg=0.0) == 180.0
        assert (
            sea_sector(relative_wave_angle_deg(180.0, 0.0)) is SeaSector.FOLLOWING
        )

    def test_07_wave_from_north_ship_heading_north_is_head_sea(self):
        # Ship steams north, waves arrive from the north: straight onto the bow.
        assert relative_wave_angle_deg(course_deg=0.0, wave_dir_from_deg=0.0) == 0.0
        assert sea_sector(relative_wave_angle_deg(0.0, 0.0)) is SeaSector.HEAD

    def test_08_wave_from_east_ship_heading_north_is_beam_sea(self):
        # Waves arrive square on the starboard side.
        assert relative_wave_angle_deg(course_deg=0.0, wave_dir_from_deg=90.0) == 90.0
        assert sea_sector(relative_wave_angle_deg(0.0, 90.0)) is SeaSector.BEAM

    def test_09_wave_from_west_ship_heading_north_is_also_beam_sea(self):
        """Port/starboard symmetry.

        Waves square on the port side punish the hull the same as waves square
        on the starboard side. The relative angle folds to [0, 180]; which side
        they came from is not part of the resistance question.
        """
        assert relative_wave_angle_deg(course_deg=0.0, wave_dir_from_deg=270.0) == 90.0
        assert sea_sector(relative_wave_angle_deg(0.0, 270.0)) is SeaSector.BEAM

    def test_10_forty_five_degree_encounter_angle_arithmetic(self):
        # Convention-certain: the ANGLE is 45 regardless of sector partition.
        assert relative_wave_angle_deg(course_deg=0.0, wave_dir_from_deg=45.0) == 45.0

    @pytest.mark.boundary_sensitive
    def test_10a_forty_five_degrees_classifies_as_bow_sea(self):
        # UNVERIFIED against Kwon (2008). Re-confirm in Task 4 (A3).
        assert sea_sector(45.0) is SeaSector.BOW

    def test_11_wraparound_across_north(self):
        # Course 350, waves from 010: the shortest angle between them is 20,
        # not 340. Naive subtraction without wrapping gives -340 and would
        # classify this as a following sea -- the opposite of the truth.
        assert relative_wave_angle_deg(course_deg=350.0, wave_dir_from_deg=10.0) == 20.0

    def test_11a_wraparound_is_symmetric(self):
        assert relative_wave_angle_deg(course_deg=10.0, wave_dir_from_deg=350.0) == 20.0

    def test_12_ANTI_FLIP_GUARD_bidirectional(self):
        """The single most important test in this module. [C1] lines 136-137.

        wave_dir_from_deg is METEOROLOGICAL: the direction waves COME FROM,
        never the direction they travel toward.

        Both assertions are made together on purpose. If anyone reinterprets
        the parameter as a travel bearing, the two invert simultaneously and
        this test fails loudly. A single-direction assertion would not catch
        that -- it would just look like a different but plausible convention.

        Ship steaming south (course 180):
          waves FROM north (000) -> travelling south, with the ship  -> FOLLOWING
          waves FROM south (180) -> travelling north, into the ship  -> HEAD
        """
        assert (
            sea_sector(relative_wave_angle_deg(180.0, 0.0)) is SeaSector.FOLLOWING
        ), "waves from astern must be a following sea"
        assert (
            sea_sector(relative_wave_angle_deg(180.0, 180.0)) is SeaSector.HEAD
        ), "waves onto the bow must be a head sea"

    def test_12a_ANTI_FLIP_GUARD_off_the_cardinal_axis(self):
        """Second anchor, rotated 90 degrees off the first.

        A sign error that happens to cancel at 0/180 will not cancel here.
        Waves from 270 (west) travel eastward.
          ship on course 270 (west) steams directly into them -> HEAD
          ship on course 090 (east) runs away with them       -> FOLLOWING
        """
        assert sea_sector(relative_wave_angle_deg(270.0, 270.0)) is SeaSector.HEAD
        assert sea_sector(relative_wave_angle_deg(90.0, 270.0)) is SeaSector.FOLLOWING


class TestRejections:
    """What this module must refuse to answer.

    NaN is the important one. ERA5 leaves significant wave height undefined
    over land and ice, so NaN genuinely arrives from real data. Because every
    comparison against NaN is False, an unguarded NaN does not crash -- it
    quietly distorts the DP's cost surface and the route still looks fine.
    Rejecting at the boundary is the only place this is cheap to catch.
    """

    def test_13_relative_angle_rejects_nan_course(self):
        with pytest.raises(ValueError):
            relative_wave_angle_deg(math.nan, 0.0)

    def test_13a_relative_angle_rejects_nan_wave_direction(self):
        with pytest.raises(ValueError):
            relative_wave_angle_deg(0.0, math.nan)

    def test_14_relative_angle_rejects_infinite_input(self):
        with pytest.raises(ValueError):
            relative_wave_angle_deg(math.inf, 0.0)
        with pytest.raises(ValueError):
            relative_wave_angle_deg(0.0, -math.inf)

    def test_15_speed_conversions_reject_negative_speed(self):
        # Speed here is a magnitude. A negative value means a caller has
        # confused speed with a velocity component, which is a bug worth
        # surfacing rather than silently propagating.
        with pytest.raises(ValueError):
            kn_to_mps(-5.0)
        with pytest.raises(ValueError):
            mps_to_kn(-1.0)

    def test_15a_distance_conversions_reject_negative_distance(self):
        with pytest.raises(ValueError):
            nm_to_km(-1.0)
        with pytest.raises(ValueError):
            km_to_nm(-1.0)

    def test_15b_speed_conversions_reject_nan(self):
        with pytest.raises(ValueError):
            kn_to_mps(math.nan)

    def test_16_beaufort_rejects_negative_wind_speed(self):
        with pytest.raises(ValueError):
            beaufort_from_wind_mps(-1.0)

    def test_16a_beaufort_rejects_nan_wind_speed(self):
        # ERA5 wind can be NaN at the edges of a subset grid.
        with pytest.raises(ValueError):
            beaufort_from_wind_mps(math.nan)

    def test_17_sea_sector_rejects_angle_above_180(self):
        # sea_sector consumes the OUTPUT of relative_wave_angle_deg, which is
        # already folded to [0, 180]. A value outside that range means the
        # caller skipped the fold and is about to get a wrong sector.
        with pytest.raises(ValueError):
            sea_sector(190.0)

    def test_17a_sea_sector_rejects_negative_angle(self):
        with pytest.raises(ValueError):
            sea_sector(-1.0)

    def test_17b_sea_sector_rejects_nan(self):
        with pytest.raises(ValueError):
            sea_sector(math.nan)


class TestComponentToPolar:
    """uv_to_speed_and_dir_from -- the ERA5 wind ingestion boundary.

    ERA5 publishes u10/v10 components. Everything downstream wants speed and
    a from-bearing. This is where that translation happens, and where a sign
    error would inject a reversed wind convention into a system whose wave
    convention is already pinned -- producing a build where wind and waves
    disagree about which way is upwind.
    """

    def test_w1_three_four_five_triangle(self):
        # The one case checkable entirely in your head.
        speed_mps, _ = uv_to_speed_and_dir_from(u_mps=3.0, v_mps=4.0)
        assert speed_mps == pytest.approx(5.0, rel=1e-12)

    def test_w2_eastward_flow_comes_from_the_west(self):
        # u=+1 is flow toward the east, so the wind is out of the west: 270.
        _, dir_from_deg = uv_to_speed_and_dir_from(u_mps=1.0, v_mps=0.0)
        assert dir_from_deg == pytest.approx(270.0, abs=1e-9)

    def test_w3_northward_flow_comes_from_the_south(self):
        _, dir_from_deg = uv_to_speed_and_dir_from(u_mps=0.0, v_mps=1.0)
        assert dir_from_deg == pytest.approx(180.0, abs=1e-9)

    def test_w4_westward_flow_comes_from_the_east(self):
        _, dir_from_deg = uv_to_speed_and_dir_from(u_mps=-1.0, v_mps=0.0)
        assert dir_from_deg == pytest.approx(90.0, abs=1e-9)

    def test_w4a_southward_flow_comes_from_the_north(self):
        # Exercises the 360 -> 0 wrap, since 270 - (-90) = 360.
        _, dir_from_deg = uv_to_speed_and_dir_from(u_mps=0.0, v_mps=-1.0)
        assert dir_from_deg == pytest.approx(0.0, abs=1e-9)

    def test_w5_INTEGRATION_uv_output_composes_with_the_wave_convention(self):
        """Proves the two conventions agree.

        A sign error here would not be caught by the Task 1 guards, because
        those test the encounter-angle function against literal bearings, not
        against bearings this function derived. This closes that seam.

        Uses a DIAGONAL flow on purpose. A mutation check showed that the
        cardinal cases (u=1,v=0 and u=-1,v=0) are blind to a sign flip in the
        atan2 term, because atan2(0, +/-1) is 0 or 180 where 270+x and 270-x
        coincide. This test originally used u=1,v=0 and would have passed
        against a reversed wind convention.

        u=1, v=1 is flow toward the north-east, so the wind is out of the
        south-west: 225.
          ship on course 225 steams into it    -> HEAD
          ship on course 045 runs away with it -> FOLLOWING
        """
        _, dir_from_deg = uv_to_speed_and_dir_from(u_mps=1.0, v_mps=1.0)
        assert dir_from_deg == pytest.approx(225.0, abs=1e-9)
        assert (
            sea_sector(relative_wave_angle_deg(225.0, dir_from_deg))
            is SeaSector.HEAD
        )
        assert (
            sea_sector(relative_wave_angle_deg(45.0, dir_from_deg))
            is SeaSector.FOLLOWING
        )

    def test_w6_dead_calm_returns_zero_speed_and_placeholder_direction(self):
        # Direction is undefined at zero wind. 0.0 is a placeholder, not a
        # claim of a northerly. See the docstring and MOD-002.
        assert uv_to_speed_and_dir_from(0.0, 0.0) == (0.0, 0.0)

    def test_w7_components_are_signed_and_nan_is_still_rejected(self):
        # Negative components are legal; NaN is not.
        uv_to_speed_and_dir_from(-5.0, -5.0)
        with pytest.raises(ValueError):
            uv_to_speed_and_dir_from(math.nan, 0.0)
        with pytest.raises(ValueError):
            uv_to_speed_and_dir_from(0.0, math.inf)


BEARINGS = st.floats(
    min_value=-720.0, max_value=720.0, allow_nan=False, allow_infinity=False
)
COMPONENTS = st.floats(
    min_value=-200.0, max_value=200.0, allow_nan=False, allow_infinity=False
)
POSITIVE_SPEEDS = st.floats(
    min_value=0.0, max_value=1e4, allow_nan=False, allow_infinity=False
)


class TestProperties:
    """Invariants that must hold for every input, not just the tabled ones.

    The tabled cases above check the convention at points a human chose. These
    check it everywhere, which is where sign and wraparound errors actually
    hide -- such an error can cancel exactly at 0 and 180 and still be wrong
    at 037 degrees.
    """

    @given(course=BEARINGS, wave_from=BEARINGS)
    def test_18_relative_angle_is_always_in_zero_to_180(self, course, wave_from):
        rel = relative_wave_angle_deg(course, wave_from)
        assert 0.0 <= rel <= 180.0

    @given(course=BEARINGS, wave_from=BEARINGS)
    def test_18a_relative_angle_is_symmetric_in_its_arguments(
        self, course, wave_from
    ):
        # |wrap(w - c)| == |wrap(c - w)|. Folding to [0,180] discards which
        # side the sea is on, so swapping the arguments cannot change it.
        assert relative_wave_angle_deg(course, wave_from) == pytest.approx(
            relative_wave_angle_deg(wave_from, course), abs=1e-9
        )

    @given(course=BEARINGS, wave_from=BEARINGS, rotation=BEARINGS)
    def test_18b_relative_angle_is_rotation_invariant(
        self, course, wave_from, rotation
    ):
        """Rotating the whole picture must not change the encounter angle.

        This is the property that catches wraparound bugs. A sign or modulo
        error often behaves correctly near due north and misbehaves only at
        some other heading; rotating by an arbitrary amount walks the bug
        into view.
        """
        assert relative_wave_angle_deg(course, wave_from) == pytest.approx(
            relative_wave_angle_deg(course + rotation, wave_from + rotation),
            abs=1e-6,
        )

    @given(rel=st.floats(min_value=0.0, max_value=180.0, allow_nan=False))
    def test_19_sea_sector_is_total_over_its_domain(self, rel):
        # Every angle in [0,180] maps to exactly one sector. A gap here is a
        # crash in production on an ordinary input; an overlap is ambiguity
        # the fuel model would resolve arbitrarily.
        assert isinstance(sea_sector(rel), SeaSector)

    @given(speed_kn=POSITIVE_SPEEDS)
    def test_20_speed_conversion_roundtrips(self, speed_kn):
        assert mps_to_kn(kn_to_mps(speed_kn)) == pytest.approx(speed_kn, rel=1e-12)

    @given(deg=BEARINGS)
    def test_20a_normalize_bearing_output_is_in_range(self, deg):
        assert 0.0 <= normalize_bearing_deg(deg) < 360.0

    @given(deg=BEARINGS)
    def test_scalar_and_array_normalisation_agree(self, deg):
        """Pins the vectorised twin to the scalar original.

        Two implementations of the same fold is a drift hazard, and the
        360-rounding guard is subtle enough that a divergence would be easy to
        introduce and hard to spot. This makes divergence a test failure.
        """
        import numpy as np

        from maritime.units import normalize_bearing_deg_array

        scalar_result = normalize_bearing_deg(deg)
        array_result = float(normalize_bearing_deg_array(np.array([deg]))[0])
        assert scalar_result == pytest.approx(array_result, abs=1e-12)

    def test_array_normalisation_passes_nan_through_but_scalar_rejects_it(self):
        """The one deliberate difference between the twins.

        Gridded fields carry NaN legitimately (ERA5 over land). Scalars feed
        the physics, where NaN must never arrive. Asserting both halves here
        stops someone 'fixing' the asymmetry later.
        """
        import numpy as np

        from maritime.units import normalize_bearing_deg_array

        result = normalize_bearing_deg_array(np.array([math.nan, 10.0]))
        assert np.isnan(result[0])
        assert result[1] == pytest.approx(10.0)

        with pytest.raises(ValueError):
            normalize_bearing_deg(math.nan)

    def test_BEARING_INTERPOLATION_HANDLES_THE_WRAP_POINT(self):
        """Why bearings must be interpolated as vectors, not as numbers.

        Halfway between 359 and 001 is 000. Arithmetic says 180 -- the exact
        opposite. The error is silent, worst precisely at the wrap point, and
        yields a direction field that looks fine everywhere else.

        The 0.5-degree wave grid is interpolated onto the 0.25-degree wind
        grid on every ingest, so this path runs against every cell of every
        real file.
        """
        import numpy as np

        from maritime.units import (
            bearing_to_unit_vector_array,
            unit_vector_to_bearing_array,
        )

        # The wrong answer, stated explicitly so the contrast is on the page.
        assert (359.0 + 1.0) / 2.0 == 180.0

        x, y = bearing_to_unit_vector_array(np.array([359.0, 1.0]))
        midpoint_deg = float(
            unit_vector_to_bearing_array(np.array(x.mean()), np.array(y.mean()))
        )
        assert midpoint_deg == pytest.approx(0.0, abs=1e-6)

    @given(bearing=st.floats(min_value=0.0, max_value=359.999, allow_nan=False))
    def test_bearing_vector_roundtrip_is_lossless(self, bearing):
        import numpy as np

        from maritime.units import (
            bearing_to_unit_vector_array,
            unit_vector_to_bearing_array,
        )

        x, y = bearing_to_unit_vector_array(np.array([bearing]))
        recovered = float(unit_vector_to_bearing_array(x, y)[0])
        # Compare as a circular difference so 359.9999 vs 0.0 is not a failure.
        separation = abs((recovered - bearing + 180.0) % 360.0 - 180.0)
        assert separation == pytest.approx(0.0, abs=1e-9)

    @given(u_mps=COMPONENTS, v_mps=COMPONENTS)
    def test_scalar_and_array_uv_conversion_agree(self, u_mps, v_mps):
        """Pins uv_to_speed_and_dir_from_array to its scalar original."""
        import numpy as np

        from maritime.units import uv_to_speed_and_dir_from_array

        scalar_speed, scalar_dir = uv_to_speed_and_dir_from(u_mps, v_mps)
        array_speed, array_dir = uv_to_speed_and_dir_from_array(
            np.array([u_mps]), np.array([v_mps])
        )
        assert float(array_speed[0]) == pytest.approx(scalar_speed, abs=1e-12)
        assert float(array_dir[0]) == pytest.approx(scalar_dir, abs=1e-9)

    @given(course=BEARINGS, wave_from=BEARINGS)
    def test_scalar_and_array_relative_angle_agree(self, course, wave_from):
        """Pins relative_wave_angle_deg_array to its scalar original."""
        import numpy as np

        from maritime.units import relative_wave_angle_deg_array

        scalar_result = relative_wave_angle_deg(course, wave_from)
        array_result = float(
            relative_wave_angle_deg_array(
                np.array([course]), np.array([wave_from])
            )[0]
        )
        assert array_result == pytest.approx(scalar_result, abs=1e-12)

    @given(u_mps=COMPONENTS, v_mps=COMPONENTS)
    def test_20c_uv_speed_is_non_negative_and_direction_is_on_the_rose(
        self, u_mps, v_mps
    ):
        speed_mps, dir_from_deg = uv_to_speed_and_dir_from(u_mps, v_mps)
        assert speed_mps >= 0.0
        assert 0.0 <= dir_from_deg < 360.0

    @given(
        u_mps=COMPONENTS,
        v_mps=COMPONENTS,
        rotation_deg=st.floats(
            min_value=-360.0, max_value=360.0, allow_nan=False, allow_infinity=False
        ),
    )
    def test_20d_uv_speed_is_rotation_invariant(self, u_mps, v_mps, rotation_deg):
        """Rotating the wind vector changes its bearing but never its speed.

        A sign or axis-swap error in the atan2 term would leave speed intact,
        so this does not catch that on its own -- test_w2 through test_w5 do.
        What it catches is any accidental coupling between the magnitude and
        the angle, which is easy to introduce and invisible at the cardinals.
        """
        theta = math.radians(rotation_deg)
        rotated_u = u_mps * math.cos(theta) - v_mps * math.sin(theta)
        rotated_v = u_mps * math.sin(theta) + v_mps * math.cos(theta)

        original_speed, _ = uv_to_speed_and_dir_from(u_mps, v_mps)
        rotated_speed, _ = uv_to_speed_and_dir_from(rotated_u, rotated_v)
        assert rotated_speed == pytest.approx(original_speed, abs=1e-9)

    @given(wind_mps=POSITIVE_SPEEDS)
    def test_20b_beaufort_is_non_decreasing_in_wind_speed(self, wind_mps):
        # Stronger wind can never mean a lower Beaufort number.
        assert beaufort_from_wind_mps(wind_mps + 1.0) >= beaufort_from_wind_mps(
            wind_mps
        )


@pytest.mark.skip(
    reason="CARRY-FORWARD TO TASK 4 (A3). CLAUDE.md [C1] line 140-141 requires the "
    "direction convention be checked against Kwon's actual resistance output, not "
    "only the sector arithmetic. Kwon's method does not exist until Task 4. Unskip "
    "and implement there -- do not delete."
)
def test_TASK4_kwon_resistance_ordering_confirms_the_convention():
    """Mandated by [C1], dischargeable only once Kwon exists (Task 4 / A3).

    At a fixed Beaufort number and fixed vessel, added resistance must be
    strictly ordered:

        HEAD > BOW > BEAM > FOLLOWING

    Using the same fixtures as test_06 through test_12a. This is what turns
    the sector classification from an arithmetic claim into a physical one:
    it proves the sector labels actually track the resistance penalty, rather
    than merely being consistently named.

    If this ordering ever comes out reversed, the convention is flipped and
    the optimizer is steering into weather.
    """
    raise NotImplementedError("Implement in Task 4 alongside vessel/resistance.py")
