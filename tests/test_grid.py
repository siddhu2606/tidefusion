"""Tests for maritime.grid. Implements [A2], [S2], [P1] verification.

Two risks dominate this module and both are named in [A2]:

  PENTAGONS -- 12 cells have five neighbours, not six, and Uber placed them
  over water. At resolution 4 one sits in the Arabian Sea, on the flagship
  route. Code assuming six neighbours fails there and nowhere else.

  DISTANCE -- cell size varies across the grid, so a fixed cell width is
  wrong by roughly ten percent per edge and compounds over a long voyage.

Neither failure raises. Both produce a plausible-looking route.
"""

from __future__ import annotations

import math

import h3
import pytest

from maritime.units import km_to_nm

# One res-4 pentagon sits in the Arabian Sea, directly on the Singapore to
# Rotterdam route. Verified by probe 2026-08-03.
ARABIAN_SEA_PENTAGON = "8462001ffffffff"
CORRIDOR_BBOX = (-10.0, 60.0, -10.0, 110.0)  # lat_min, lat_max, lon_min, lon_max
RESOLUTION = 4


class TestPentagons:
    """[A2] mandatory. Twelve cells break the six-neighbour assumption."""

    def test_06_exactly_twelve_pentagons_exist_at_res_4(self):
        assert len(h3.get_pentagons(RESOLUTION)) == 12

    def test_a_pentagon_sits_inside_the_corridor_bbox(self):
        """Not hypothetical -- this is why [A2] makes pentagon handling
        mandatory rather than defensive."""
        lat_min, lat_max, lon_min, lon_max = CORRIDOR_BBOX
        inside = [
            cell
            for cell in h3.get_pentagons(RESOLUTION)
            if lat_min <= h3.cell_to_latlng(cell)[0] <= lat_max
            and lon_min <= h3.cell_to_latlng(cell)[1] <= lon_max
        ]
        assert inside, "expected at least one pentagon in the corridor bbox"
        assert ARABIAN_SEA_PENTAGON in inside

    def test_07_pentagon_has_five_neighbours_not_six(self):
        assert h3.is_pentagon(ARABIAN_SEA_PENTAGON)
        assert len(h3.grid_ring(ARABIAN_SEA_PENTAGON, 1)) == 5

    def test_ordinary_hexagon_has_six(self):
        hexagon = h3.latlng_to_cell(0.0, -160.0, RESOLUTION)
        assert not h3.is_pentagon(hexagon)
        assert len(h3.grid_ring(hexagon, 1)) == 6


class TestDistance:
    """[A2]: real great-circle distance between centroids, never a fixed width."""

    def test_01_one_degree_of_latitude_is_sixty_nautical_miles(self):
        """Hand-computable: a nautical mile is one minute of arc, so one
        degree of latitude is 60 nm by definition."""
        north = h3.latlng_to_cell(1.0, 0.0, RESOLUTION)
        south = h3.latlng_to_cell(0.0, 0.0, RESOLUTION)
        centroid_separation_km = h3.great_circle_distance(
            h3.cell_to_latlng(north), h3.cell_to_latlng(south), unit="km"
        )
        # Centroids are not exactly on the requested points, so allow a cell's
        # worth of slack. The point is the ORDER of magnitude and the unit.
        assert km_to_nm(centroid_separation_km) == pytest.approx(60.0, abs=15.0)

    def test_02_distance_conversion_goes_through_units_module(self):
        """[C1]: h3 reports km, routing works in nm, and exactly one module
        may convert between them."""
        assert km_to_nm(111.32) == pytest.approx(60.108, abs=0.01)

    def test_09_NEIGHBOUR_DISTANCE_IS_NOT_CONSTANT(self):
        """The measurement that makes a fixed cell width indefensible.

        Measured at res 4: neighbour separation ranges 38.6-47.4 km across the
        grid, and varies by up to 4.4 km between neighbours of a SINGLE cell.
        """
        spreads = []
        for latitude in (0.0, 30.0, 52.0):
            cell = h3.latlng_to_cell(latitude, 4.0, RESOLUTION)
            centroid = h3.cell_to_latlng(cell)
            distances = [
                h3.great_circle_distance(centroid, h3.cell_to_latlng(n), unit="km")
                for n in h3.grid_ring(cell, 1)
            ]
            spreads.append(max(distances) - min(distances))
        assert max(spreads) > 1.0, (
            "neighbour distances appear uniform; a fixed cell width would be "
            "defensible and [A2]'s requirement would be pointless. Check the "
            "distance calculation."
        )

    def test_03_res_4_cell_area_is_in_the_expected_range(self):
        """Pins the D1 resolution decision to a measured value."""
        equator_area_km2 = h3.cell_area(
            h3.latlng_to_cell(0.0, 0.0, RESOLUTION), unit="km^2"
        )
        assert 1200.0 < equator_area_km2 < 1600.0

    def test_res_4_is_matched_to_the_wave_grid(self):
        """D1: res 4 is chosen because its area is nearest one wave cell.

        A 0.5 degree wave cell is ~3,091 km2 at the equator. res 3 spans
        several wave cells and discards data; res 5 packs ~14 cells into one
        wave value. res 4 sits closest to parity.
        """
        earth_radius_km = 6371.0
        half_degree_rad = math.radians(0.5)
        wave_cell_km2 = (earth_radius_km * half_degree_rad) ** 2

        ratios = {
            res: h3.cell_area(h3.latlng_to_cell(0.0, 0.0, res), unit="km^2")
            / wave_cell_km2
            for res in (3, 4, 5)
        }
        best = min(ratios, key=lambda r: abs(math.log(ratios[r])))
        assert best == RESOLUTION, f"res {best} is closer to parity: {ratios}"


class TestLandMask:
    """Ocean/land classification against known points."""

    @pytest.fixture(scope="class")
    def land(self):
        from maritime.grid.landmask import load_land_polygons

        try:
            return load_land_polygons()
        except Exception as exc:  # pragma: no cover - environment dependent
            pytest.skip(f"coastline cache unavailable: {exc}")

    @pytest.mark.parametrize(
        "name,lat,lon,expected_land",
        [
            ("mid-Pacific", 0.0, -160.0, False),
            ("Sahara", 25.0, 10.0, True),
            ("Malacca mid-strait", 2.5, 100.5, False),
            ("Arabian Sea", 15.0, 65.0, False),
            ("Gibraltar Strait", 35.95, -5.6, False),
            ("Suez isthmus", 30.5, 32.35, True),
            # The [C2] port-cell problem, confirmed here at source: Rotterdam
            # is genuinely inland on the Nieuwe Waterweg. Task 7 must snap it
            # to a sea approach; this test pins the fact that it needs to.
            ("Rotterdam city", 51.95, 4.14, True),
        ],
    )
    def test_04_05_known_points_classify_correctly(
        self, land, name, lat, lon, expected_land
    ):
        from shapely.geometry import Point

        assert land.contains(Point(lon, lat)) is expected_land, name


class TestTopology:
    """maritime.grid.topology -- the pentagon-safe adjacency layer."""

    def test_07b_neighbours_returns_five_for_a_pentagon(self):
        from maritime.grid.topology import neighbours

        assert len(neighbours(ARABIAN_SEA_PENTAGON)) == 5

    def test_neighbours_returns_six_for_a_hexagon(self):
        from maritime.grid.topology import neighbours

        assert len(neighbours(h3.latlng_to_cell(0.0, -160.0, RESOLUTION))) == 6

    def test_neighbours_never_includes_the_cell_itself(self):
        from maritime.grid.topology import neighbours

        for cell in (ARABIAN_SEA_PENTAGON, h3.latlng_to_cell(15.0, 65.0, RESOLUTION)):
            assert cell not in neighbours(cell)

    def test_17_neighbour_relation_is_symmetric(self):
        """If b is adjacent to a, a must be adjacent to b.

        Checked ON A PENTAGON as well as a hexagon: asymmetry around the
        twelve special cells would let the solver enter a cell it can never
        leave, which looks like a routing failure rather than a grid bug.
        """
        from maritime.grid.topology import neighbours

        for cell in (
            ARABIAN_SEA_PENTAGON,
            h3.latlng_to_cell(15.0, 65.0, RESOLUTION),
            h3.latlng_to_cell(52.0, 4.0, RESOLUTION),
        ):
            for neighbour in neighbours(cell):
                assert cell in neighbours(neighbour), f"{cell} -> {neighbour} asymmetric"

    def test_18_distance_is_symmetric_and_positive(self):
        from maritime.grid.topology import cell_distance_nm

        a = h3.latlng_to_cell(15.0, 65.0, RESOLUTION)
        b = h3.latlng_to_cell(16.0, 66.0, RESOLUTION)
        assert cell_distance_nm(a, b) == pytest.approx(cell_distance_nm(b, a))
        assert cell_distance_nm(a, b) > 0.0
        assert cell_distance_nm(a, a) == pytest.approx(0.0, abs=1e-9)

    def test_distance_to_neighbours_is_a_plausible_cell_width(self):
        """Res 4 neighbours sit roughly 21-26 nm apart (38-47 km)."""
        from maritime.grid.topology import cell_distance_nm, neighbours

        cell = h3.latlng_to_cell(15.0, 65.0, RESOLUTION)
        for neighbour in neighbours(cell):
            assert 18.0 < cell_distance_nm(cell, neighbour) < 30.0

    def test_10_antimeridian_neighbours_give_sane_distance(self):
        """Shanghai to Los Angeles crosses 180 degrees.

        A naive longitude subtraction would report roughly half the globe
        between two adjacent cells, which the solver would read as an
        impossibly expensive edge and route around -- silently.
        """
        from maritime.grid.topology import cell_distance_nm, neighbours

        cell = h3.latlng_to_cell(20.0, 179.9, RESOLUTION)
        for neighbour in neighbours(cell):
            assert cell_distance_nm(cell, neighbour) < 40.0

    def test_pentagon_neighbour_distances_are_also_sane(self):
        """Pentagons distort the grid locally; distances must stay finite
        and plausible rather than degenerate."""
        from maritime.grid.topology import cell_distance_nm, neighbours

        for neighbour in neighbours(ARABIAN_SEA_PENTAGON):
            distance_nm = cell_distance_nm(ARABIAN_SEA_PENTAGON, neighbour)
            assert 0.0 < distance_nm < 50.0

    def test_pentagons_at_returns_twelve(self):
        from maritime.grid.topology import pentagons_at

        assert len(pentagons_at(RESOLUTION)) == 12


# ---------------------------------------------------------------------------
# Real-grid tests. These build from the cached Natural Earth coastlines and
# are the only tests that can prove the corridor actually exists.
# ---------------------------------------------------------------------------


@pytest.fixture(scope="module")
def real_grid():
    from maritime.grid.build import build_ocean_grid

    try:
        return build_ocean_grid()
    except Exception as exc:  # pragma: no cover - environment dependent
        pytest.skip(f"coastline cache unavailable: {exc}")


@pytest.fixture(scope="module")
def navigation(real_grid):
    """Ocean set plus passage adjacency -- what the solver will traverse."""
    from maritime.grid.passages import apply_passages, passage_links

    return (
        real_grid.ocean_cells,
        apply_passages(real_grid.ocean_cells),
        passage_links(),
    )


def _flood(start, ocean, extra):
    from collections import deque

    from maritime.grid.topology import navigable_neighbours

    seen = {start}
    queue = deque([start])
    while queue:
        cell = queue.popleft()
        for neighbour in navigable_neighbours(cell, ocean, extra):
            if neighbour not in seen:
                seen.add(neighbour)
                queue.append(neighbour)
    return seen


def _shortest_path(start, goal, ocean, extra):
    from collections import deque

    from maritime.grid.topology import navigable_neighbours

    previous = {start: None}
    queue = deque([start])
    while queue:
        cell = queue.popleft()
        if cell == goal:
            break
        for neighbour in navigable_neighbours(cell, ocean, extra):
            if neighbour not in previous:
                previous[neighbour] = cell
                queue.append(neighbour)
    if goal not in previous:
        return []
    path = []
    cell = goal
    while cell is not None:
        path.append(cell)
        cell = previous[cell]
    path.reverse()
    return path


class TestRealGrid:
    def test_ocean_fraction_is_plausible(self, real_grid):
        # The corridor bbox spans Eurasia and Africa, so most of it is land.
        # A number near 0 or 1 would mean the classification inverted.
        assert 0.25 < real_grid.ocean_fraction < 0.6

    def test_08_PENTAGONS_SURVIVE_MASKING(self, real_grid):
        """[A2] requires this explicitly: confirm the mask does not silently
        drop pentagon cells."""
        assert ARABIAN_SEA_PENTAGON in real_grid.pentagons(), (
            "the Arabian Sea pentagon was dropped from the ocean set; it sits "
            "directly on the Singapore-Rotterdam route"
        )

    def test_pentagon_is_reachable_not_merely_present(self, real_grid, navigation):
        """Presence is not enough. A pentagon in the ocean set but isolated
        from it still breaks routing, and looks like a solver bug."""
        from maritime.grid.topology import navigable_neighbours

        ocean, extra, _ = navigation
        assert navigable_neighbours(ARABIAN_SEA_PENTAGON, ocean, extra)


class TestPassages:
    """Named links where the grid cannot represent a real passage.

    BOTH endpoints of BOTH passages were initially wrong in the same way: a
    plausible-looking coastal point that was not attached to the main ocean
    component. Suez pointed at an isolated pocket in the Gulf of Suez;
    Gibraltar had both ends on the Mediterranean side. Each linked two cells
    to each other and left the corridor severed.

    These tests exist so that mistake cannot recur silently.
    """

    def test_every_passage_endpoint_is_navigable(self, real_grid):
        from maritime.grid.passages import PASSAGES

        for passage in PASSAGES:
            for label, lat, lon in (
                ("A", passage.lat_a, passage.lon_a),
                ("B", passage.lat_b, passage.lon_b),
            ):
                cell = h3.latlng_to_cell(lat, lon, RESOLUTION)
                assert cell in real_grid.ocean_cells, (
                    f"{passage.name} endpoint {label} is not an ocean cell"
                )

    def test_PASSAGE_ENDPOINTS_OPEN_ONTO_SUBSTANTIAL_SEA(self, real_grid, navigation):
        """The exact failure that cost two debugging rounds.

        An endpoint can be genuine ocean and still be useless. The first Suez
        attempt pointed at a cell in the northern Gulf of Suez whose only
        navigable neighbour was the passage link itself -- linking to it
        joined two cells and left the corridor severed.

        NEIGHBOUR COUNT IS THE WRONG TEST, and an earlier version of this test
        used it and failed on correct data. The real Suez endpoint has exactly
        ONE ordinary neighbour, because the Gulf of Suez is narrower than a
        cell and appears as a single-file chain. That is a legitimate strait,
        not a pocket.

        What actually matters is whether the endpoint reaches a substantial
        body of water, so that is what this measures: flood-fill from the
        endpoint with passages DISABLED, and require a large component.
        """
        from maritime.grid.passages import PASSAGES

        ocean, _, _ = navigation
        for passage in PASSAGES:
            for label, lat, lon in (
                ("A", passage.lat_a, passage.lon_a),
                ("B", passage.lat_b, passage.lon_b),
            ):
                cell = h3.latlng_to_cell(lat, lon, RESOLUTION)
                # No passage adjacency: this must be real sea on its own.
                reachable = _flood(cell, ocean, {})
                assert len(reachable) > 500, (
                    f"{passage.name} endpoint {label} reaches only "
                    f"{len(reachable)} cells without passages -- it is an "
                    "isolated pocket, so linking to it connects nothing"
                )

    def test_passage_links_are_symmetric(self):
        from maritime.grid.passages import passage_links

        links = passage_links()
        for cell_a, cell_b in list(links):
            assert (cell_b, cell_a) in links, "a canal is navigable both ways"

    def test_transit_distance_is_used_not_centroid_distance(self):
        """A passage spans terrain the grid calls impassable, so its cost must
        be the stated transit distance, not the straight line between ends."""
        from maritime.grid.passages import passage_links
        from maritime.grid.topology import cell_distance_nm, edge_distance_nm

        links = passage_links()
        cell_a, cell_b = next(iter(links))
        assert edge_distance_nm(cell_a, cell_b, links) == links[(cell_a, cell_b)][0]
        assert edge_distance_nm(cell_a, cell_b, links) != pytest.approx(
            cell_distance_nm(cell_a, cell_b)
        )

    def test_navigable_neighbours_has_no_duplicates(self, navigation):
        """A passage endpoint can also be an ordinary grid neighbour."""
        from maritime.grid.passages import PASSAGES
        from maritime.grid.topology import navigable_neighbours

        ocean, extra, _ = navigation
        for passage in PASSAGES:
            cell = h3.latlng_to_cell(passage.lat_a, passage.lon_a, RESOLUTION)
            reachable = navigable_neighbours(cell, ocean, extra)
            assert len(reachable) == len(set(reachable))


class TestCorridorConnectivity:
    """THE LOAD-BEARING TEST FOR TASK 3.

    If Singapore and Rotterdam are not connected, the flagship demo returns
    "no route" and the cause sits three tasks upstream of where anyone would
    look for it.
    """

    def test_SINGAPORE_TO_ROTTERDAM_IS_CONNECTED(self, navigation):
        ocean, extra, _ = navigation
        singapore = h3.latlng_to_cell(1.2, 104.3, RESOLUTION)
        north_sea = h3.latlng_to_cell(52.5, 3.5, RESOLUTION)

        assert singapore in ocean, "Singapore approach cell is not navigable"
        assert north_sea in ocean, "North Sea approach cell is not navigable"
        assert north_sea in _flood(singapore, ocean, extra), (
            "no ocean path from Singapore to Rotterdam. At resolution 4 the "
            "corridor is severed at Suez and Gibraltar without named passages."
        )

    def test_distance_is_within_reason_of_the_customary_distance(self, navigation):
        """~8,300 nm is the customary Singapore-Rotterdam distance via Suez.

        A hex grid cannot run perfectly straight, so a fewest-hop path should
        run ~10% long. A ratio near 1.0 would suggest straight-line distance
        is being measured rather than path length; 2.0+ would mean the path
        wanders and the grid is wrong.
        """
        from maritime.grid.topology import edge_distance_nm

        ocean, extra, links = navigation
        path = _shortest_path(
            h3.latlng_to_cell(1.2, 104.3, RESOLUTION),
            h3.latlng_to_cell(52.5, 3.5, RESOLUTION),
            ocean,
            extra,
        )
        assert path, "no path found"
        distance_nm = sum(
            edge_distance_nm(path[i], path[i + 1], links)
            for i in range(len(path) - 1)
        )
        assert 1.0 < distance_nm / 8300.0 < 1.5, f"{distance_nm:,.0f} nm"

    def test_the_route_uses_both_passages(self, navigation):
        """Reaching Rotterdam without Suez would mean sailing around Africa --
        valid, but not this corridor, and a sign the Suez link is dead."""
        ocean, extra, links = navigation
        path = _shortest_path(
            h3.latlng_to_cell(1.2, 104.3, RESOLUTION),
            h3.latlng_to_cell(52.5, 3.5, RESOLUTION),
            ocean,
            extra,
        )
        used = {
            links[(path[i], path[i + 1])][1]
            for i in range(len(path) - 1)
            if (path[i], path[i + 1]) in links
        }
        assert used == {"Suez Canal", "Strait of Gibraltar"}


@pytest.fixture(scope="module")
def sampled(real_grid):
    """Weather sampled onto the real grid, with the G4 fill policy applied."""
    from maritime.grid.sampling import sample_weather_onto_cells
    from maritime.weather.loader import load_era5

    try:
        dataset = load_era5("data/corridor_seasonal.nc")
    except Exception as exc:  # pragma: no cover - environment dependent
        pytest.skip(f"corridor weather snapshot unavailable: {exc}")
    return sample_weather_onto_cells(dataset, real_grid.ocean_cells)


class TestWeatherSampling:
    """D5/D6/G4: weather onto cells, and the two-land-mask disagreement."""

    def test_21_SAMPLING_IS_NEAREST_NEIGHBOUR_NOT_INTERPOLATION(self, sampled):
        """Every sampled wave direction must exist in the source field.

        This is the test that proves no bearing was interpolated. A value
        sitting between two source values would mean something averaged them,
        and averaging 359 and 1 degrees gives 180 -- the exact opposite of the
        truth. Filled cells are excluded because they copy a neighbour's
        value, which is still a real source value but not one at that point.
        """
        import numpy as np

        from maritime.weather.loader import load_era5

        source = load_era5("data/corridor_seasonal.nc")["mwd"].values
        source_values = set(np.round(source[~np.isnan(source)].ravel(), 6).tolist())

        unfilled = sampled.fill_distance_km == 0.0
        sampled_values = np.round(sampled.wave_dir_from_deg[unfilled], 6)
        assert set(sampled_values.ravel().tolist()) <= source_values

    def test_22_NO_NAN_REACHES_THE_PHYSICS(self, sampled):
        """The whole point of the fill policy.

        A NaN wave height in the cost function does not raise -- every
        comparison against it is False, so the DP silently mis-ranks the cell.
        """
        import numpy as np

        assert not np.isnan(sampled.wave_height_m).any()
        assert not np.isnan(sampled.wave_dir_from_deg).any()
        assert not np.isnan(sampled.wind_speed_mps).any()

    def test_every_cell_and_time_builds_a_valid_WeatherState(self, sampled):
        """Stronger than an absence-of-NaN check: WeatherState also rejects
        negative magnitudes and bearings off the compass rose."""
        from maritime.weather import WeatherState

        for cell_index in range(0, sampled.n_cells, 97):  # stride for speed
            for time_index in range(sampled.n_times):
                WeatherState(
                    wind_speed_mps=float(sampled.wind_speed_mps[cell_index, time_index]),
                    wind_dir_from_deg=float(
                        sampled.wind_dir_from_deg[cell_index, time_index]
                    ),
                    wave_height_m=float(sampled.wave_height_m[cell_index, time_index]),
                    wave_dir_from_deg=float(
                        sampled.wave_dir_from_deg[cell_index, time_index]
                    ),
                )

    def test_24_table_shape_matches_cells_times(self, sampled):
        for array in (
            sampled.wind_speed_mps,
            sampled.wind_dir_from_deg,
            sampled.wave_height_m,
            sampled.wave_dir_from_deg,
        ):
            assert array.shape == (sampled.n_cells, sampled.n_times)

    def test_25_sampling_is_deterministic(self, real_grid):
        import numpy as np

        from maritime.grid.sampling import sample_weather_onto_cells
        from maritime.weather.loader import load_era5

        dataset = load_era5("data/corridor_seasonal.nc")
        first = sample_weather_onto_cells(dataset, real_grid.ocean_cells)
        second = sample_weather_onto_cells(dataset, real_grid.ocean_cells)
        np.testing.assert_array_equal(first.wave_height_m, second.wave_height_m)
        np.testing.assert_array_equal(first.fill_distance_km, second.fill_distance_km)

    def test_23_D6_fill_stays_within_the_source_resolution(self, sampled):
        """G4's justification, pinned.

        Filling is defensible because the median borrow distance (46 km) is
        SHORTER than the wave model's own resolution (55 km) -- the source
        cannot distinguish the two locations, so the nearest real value is the
        best available answer rather than an invented one. If this ever
        regresses, the justification no longer holds.
        """
        import numpy as np

        filled = sampled.fill_distance_km[sampled.fill_distance_km > 0.0]
        assert filled.size, "expected some cells to need filling"
        assert float(np.median(filled)) < 55.0, "median fill exceeds wave resolution"
        assert float((filled < 110.0).mean()) > 0.90, "too many long-range fills"

    def test_fill_provenance_is_recorded_per_cell(self, sampled):
        """A 46 km borrow and a 280 km borrow must be distinguishable."""
        assert sampled.fill_distance_km is not None
        assert sampled.n_filled > 0
        assert (sampled.fill_distance_km >= 0.0).all()

    def test_SEA_ICE_CELLS_ARE_RECORDED_NOT_JUST_FILLED(self, sampled):
        """ERA5 reports no waves under ice, so 39 Baltic and Caspian cells are
        undefined at the January timesteps only.

        Their waves are filled so nothing NaN reaches the physics, but they
        are listed separately: ice-covered water is arguably not navigable at
        all, and that is a routing decision for Task 5 rather than something
        to silently paper over here.
        """
        assert sampled.ice_affected_cells, "expected sea-ice cells in a winter month"


class TestConnectivityAfterWeather:
    """STEP 11 GATE. The corridor must survive weather masking.

    Measured: excluding the 1,233 cells ERA5 leaves undefined collapsed the
    Singapore component from 15,261 cells to 619 and removed both Suez
    endpoints. The fill policy (G4) exists because of that measurement.
    """

    def test_SINGAPORE_TO_ROTTERDAM_SURVIVES_WEATHER_MASKING(self, sampled):
        from maritime.grid.passages import apply_passages

        ocean = frozenset(sampled.cells)
        extra = apply_passages(ocean)
        singapore = h3.latlng_to_cell(1.2, 104.3, RESOLUTION)
        north_sea = h3.latlng_to_cell(52.5, 3.5, RESOLUTION)

        assert singapore in ocean and north_sea in ocean
        assert north_sea in _flood(singapore, ocean, extra), (
            "corridor severed after weather masking. Excluding cells without "
            "ERA5 weather is measured to break Suez and Malacca -- check the "
            "G4 fill policy in maritime.grid.sampling."
        )

    def test_passage_endpoints_survive_weather_masking(self, sampled):
        from maritime.grid.passages import PASSAGES

        ocean = frozenset(sampled.cells)
        for passage in PASSAGES:
            for label, lat, lon in (
                ("A", passage.lat_a, passage.lon_a),
                ("B", passage.lat_b, passage.lon_b),
            ):
                cell = h3.latlng_to_cell(lat, lon, RESOLUTION)
                assert cell in ocean, (
                    f"{passage.name} endpoint {label} lost to the weather mask"
                )


class TestPersistence:
    """[S2]: Parquet plus a pickled cell set. No PostGIS."""

    def test_20_grid_roundtrips_exactly(self, real_grid, tmp_path):
        from maritime.grid.store import load_grid, save_grid

        save_grid(real_grid, tmp_path)
        restored = load_grid(tmp_path)

        assert restored.ocean_cells == real_grid.ocean_cells
        assert restored.land_cells == real_grid.land_cells
        assert restored.resolution == real_grid.resolution
        assert restored.bbox_deg == real_grid.bbox_deg

    def test_15_RESOLUTION_MISMATCH_IS_REJECTED(self, real_grid, tmp_path):
        """Cell ids from different resolutions are all valid integers, so
        mixing them raises nothing on its own -- the grid just quietly
        acquires holes and neighbours that are not neighbours."""
        from maritime.grid.errors import ResolutionMismatchError
        from maritime.grid.store import load_grid, save_grid

        save_grid(real_grid, tmp_path)
        with pytest.raises(ResolutionMismatchError):
            load_grid(tmp_path, expected_resolution=5)

    def test_load_grid_accepts_the_matching_resolution(self, real_grid, tmp_path):
        from maritime.grid.store import load_grid, save_grid

        save_grid(real_grid, tmp_path)
        assert load_grid(tmp_path, expected_resolution=RESOLUTION) is not None

    def test_14_missing_artefact_raises_clearly(self, tmp_path):
        from maritime.grid.store import load_grid, load_weather_table

        with pytest.raises(FileNotFoundError):
            load_grid(tmp_path / "absent")
        with pytest.raises(FileNotFoundError):
            load_weather_table(tmp_path / "absent")

    def test_weather_table_roundtrips_with_provenance(self, sampled, tmp_path):
        from maritime.grid.store import load_weather_table, save_weather_table

        save_weather_table(sampled, tmp_path)
        table = load_weather_table(tmp_path, expected_resolution=RESOLUTION)

        assert table.num_rows == sampled.n_cells * sampled.n_times
        assert "fill_distance_km" in table.column_names, (
            "fill provenance must travel with the data, not live in a doc"
        )
        metadata = table.schema.metadata
        assert int(metadata[b"n_filled"]) == sampled.n_filled

    def test_weather_table_resolution_mismatch_is_rejected(self, sampled, tmp_path):
        from maritime.grid.errors import ResolutionMismatchError
        from maritime.grid.store import load_weather_table, save_weather_table

        save_weather_table(sampled, tmp_path)
        with pytest.raises(ResolutionMismatchError):
            load_weather_table(tmp_path, expected_resolution=5)
