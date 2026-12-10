"""Tests for maritime.weather. Implements [S1], [S3], [P1] verification.

The loader's job is to VALIDATE the file, not to trust it. A cached ERA5
snapshot is an input from outside the system, and the failure this project is
built to avoid -- a plausible number in the wrong unit or the wrong convention
-- can arrive through data just as easily as through code. Task 1 pinned the
convention in our arithmetic; these tests pin it at the boundary where real
data enters.
"""

from __future__ import annotations

import math

import numpy as np
import pytest
import xarray as xr

from maritime.units import SeaSector, relative_wave_angle_deg, sea_sector
from maritime.weather import WeatherState
from maritime.weather.errors import (
    MissingVariableError,
    OutOfScopeVariableError,
    UnexpectedUnitsError,
    WeatherWindowExceededError,
)
from maritime.weather.loader import load_era5
from maritime.weather.synthetic import DEFAULT_LAND_BOX_DEG, synthetic_era5


@pytest.fixture
def cached_snapshot(tmp_path):
    """A synthetic ERA5 file on disk, standing in for the cached download."""
    path = tmp_path / "era5_corridor.nc"
    synthetic_era5(seed=0).to_netcdf(path)
    return path


class TestSyntheticGenerator:
    def test_10_same_seed_produces_identical_data(self):
        """Non-determinism here would make every downstream test flaky."""
        first = synthetic_era5(seed=7)
        second = synthetic_era5(seed=7)
        for name in ("u10", "v10", "swh", "mwd"):
            np.testing.assert_array_equal(
                first[name].values, second[name].values, err_msg=name
            )

    def test_10a_different_seed_produces_different_data(self):
        # Guards against a generator that ignores its seed entirely, which
        # would make the determinism test above pass vacuously.
        assert not np.array_equal(
            synthetic_era5(seed=1)["u10"].values,
            synthetic_era5(seed=2)["u10"].values,
        )

    def test_latitude_is_descending_like_real_era5(self):
        # ERA5 runs north to south. Code assuming ascending mirrors the world.
        latitude_deg = synthetic_era5()["latitude"].values
        assert np.all(np.diff(latitude_deg) < 0)

    def test_carries_the_four_required_variables_and_no_others(self):
        assert set(synthetic_era5().data_vars) == {"u10", "v10", "swh", "mwd"}

    def test_wave_height_is_never_negative(self):
        swh = synthetic_era5()["swh"].values
        assert np.all(swh[~np.isnan(swh)] >= 0.0)

    def test_wave_direction_is_on_the_compass_rose(self):
        mwd = synthetic_era5()["mwd"].values
        finite = mwd[~np.isnan(mwd)]
        assert np.all((finite >= 0.0) & (finite < 360.0))


class TestLandMasking:
    def test_06_wave_height_is_nan_over_land(self):
        """Real ERA5 leaves wave fields undefined over land. So must this."""
        dataset = synthetic_era5()
        lat_min, lat_max, lon_min, lon_max = DEFAULT_LAND_BOX_DEG
        over_land = dataset.sel(
            latitude=slice(lat_max, lat_min), longitude=slice(lon_min, lon_max)
        )
        assert np.all(np.isnan(over_land["swh"].values))

    def test_06a_wind_is_NOT_nan_over_land(self):
        """The asymmetry is real and load-bearing.

        ERA5 defines wind over land but not waves. If wind were also NaN here,
        the tests would not exercise the case that actually matters: a cell
        with usable wind and unusable waves.
        """
        dataset = synthetic_era5()
        lat_min, lat_max, lon_min, lon_max = DEFAULT_LAND_BOX_DEG
        over_land = dataset.sel(
            latitude=slice(lat_max, lat_min), longitude=slice(lon_min, lon_max)
        )
        assert not np.any(np.isnan(over_land["u10"].values))

    def test_06b_all_water_grid_has_no_nan_at_all(self):
        dataset = synthetic_era5(land_box_deg=None)
        assert not np.any(np.isnan(dataset["swh"].values))


class TestLoader:
    def test_roundtrips_a_cached_file(self, cached_snapshot):
        loaded = load_era5(cached_snapshot)
        np.testing.assert_allclose(
            loaded["swh"].values, synthetic_era5(seed=0)["swh"].values
        )

    def test_06c_PRESERVES_nan_rather_than_filling_it(self, cached_snapshot):
        """The dataset must not sanitise real data.

        WeatherState refuses NaN; the dataset keeps it. Filling here would
        invent wave heights for dry land and hand the grid builder in Task 3
        no way to tell water from not-water.
        """
        assert np.any(np.isnan(load_era5(cached_snapshot)["swh"].values))

    def test_07_missing_variable_names_the_variable(self, tmp_path):
        path = tmp_path / "no_mwd.nc"
        synthetic_era5().drop_vars("mwd").to_netcdf(path)
        with pytest.raises(MissingVariableError, match="mwd"):
            load_era5(path)

    def test_08_WRONG_UNITS_FAIL_LOUDLY(self, tmp_path):
        """The [C1] bug class arriving through data instead of code.

        A file whose wind is in knots, read as metres per second, produces a
        working system that is wrong by a factor of two. Nothing downstream
        can detect it.
        """
        path = tmp_path / "knots.nc"
        dataset = synthetic_era5()
        dataset["u10"].attrs["units"] = "knots"
        dataset.to_netcdf(path)
        with pytest.raises(UnexpectedUnitsError, match="u10"):
            load_era5(path)

    def test_08a_accepts_equivalent_spellings_of_the_same_unit(self, tmp_path):
        """'m s-1' and 'm s**-1' are the same physical unit.

        Rejecting a spelling variant would be a false alarm, and a check that
        cries wolf gets switched off. Rejecting KNOTS is the point; rejecting
        punctuation is not.
        """
        path = tmp_path / "spelling.nc"
        dataset = synthetic_era5()
        dataset["u10"].attrs["units"] = "m s-1"
        dataset.to_netcdf(path)
        load_era5(path)

    def test_09_time_window_shorter_than_requested_is_rejected(
        self, cached_snapshot
    ):
        """Seeds the WEATHER_WINDOW_EXCEEDED path that [C2] will need."""
        with pytest.raises(WeatherWindowExceededError):
            load_era5(
                cached_snapshot,
                required_start="2024-01-01T00:00:00",
                required_end="2024-03-01T00:00:00",
            )

    def test_09a_time_window_within_coverage_is_accepted(self, cached_snapshot):
        load_era5(
            cached_snapshot,
            required_start="2024-01-01T00:00:00",
            required_end="2024-01-01T12:00:00",
        )

    def test_13_missing_file_is_rejected(self, tmp_path):
        with pytest.raises(FileNotFoundError):
            load_era5(tmp_path / "not_here.nc")

    def test_14_OCEAN_CURRENTS_ARE_REJECTED(self, tmp_path):
        """[S3]: currents are out of scope for Phase 1.

        Enforced at ingest because that is the cheapest place. If a currents
        field can be loaded, someone will eventually use it 'since we are in
        there anyway', which is the exact wording [S3] prohibits.
        """
        path = tmp_path / "with_currents.nc"
        dataset = synthetic_era5()
        dataset["uo"] = dataset["u10"] * 0.1
        dataset.to_netcdf(path)
        with pytest.raises(OutOfScopeVariableError, match="uo"):
            load_era5(path)

    def test_accepts_valid_time_as_the_time_coordinate(self, tmp_path):
        """Newer CDS output names the time coordinate 'valid_time'.

        Which one the current service emits is UNVERIFIED -- no real download
        has been made. Accepting both costs three lines and removes a failure
        that would otherwise appear the moment credentials arrive.
        """
        path = tmp_path / "valid_time.nc"
        synthetic_era5().rename({"time": "valid_time"}).to_netcdf(path)
        assert "time" in load_era5(path).dims


class TestCdsArchive:
    """What CDS actually returns, verified against a real download.

    A request spanning more than one ERA5 stream comes back as a ZIP with one
    member per stream, regardless of download_format -- and the two members
    are on DIFFERENT GRIDS. None of this was assumed correctly before a real
    probe on 2026-08-03; the loader could not even open the result.
    """

    @pytest.fixture
    def archive(self, tmp_path):
        from maritime.weather.synthetic import synthetic_cds_archive

        return synthetic_cds_archive(tmp_path / "cds.zip")

    def test_detects_an_archive_versus_a_bare_netcdf(self, archive, tmp_path):
        from maritime.weather.archive import is_cds_archive

        plain = tmp_path / "plain.nc"
        synthetic_era5().to_netcdf(plain)

        assert is_cds_archive(archive)
        assert not is_cds_archive(plain)

    def test_merge_yields_all_four_variables_on_the_wind_grid(self, archive):
        from maritime.weather.archive import merge_cds_archive

        merged = merge_cds_archive(archive)
        assert set(merged.data_vars) == {"u10", "v10", "swh", "mwd"}
        # Wind grid is the fine one: 20 degrees at 0.25 gives 81 points.
        assert merged.sizes["latitude"] == 81
        assert merged.sizes["longitude"] == 81

    def test_TRUE_WAVE_RESOLUTION_IS_RECORDED(self, archive):
        """The attribute Task 3 must read before choosing an H3 resolution.

        Interpolation moves the wave data onto a finer grid. It does not
        create wave information. Without this attribute, the merged file
        silently claims a precision it does not have, and Task 3 would size
        the H3 grid against the apparent resolution rather than the real one.
        """
        from maritime.weather.archive import merge_cds_archive

        merged = merge_cds_archive(archive)
        assert merged.attrs["true_wave_resolution_deg"] == 0.5
        assert merged.attrs["grid_resolution_deg"] == 0.25
        assert merged.attrs["wave_grid_interpolated"] == 1

    def test_valid_time_is_renamed_and_bookkeeping_coords_dropped(self, archive):
        from maritime.weather.archive import merge_cds_archive

        merged = merge_cds_archive(archive)
        assert "time" in merged.dims
        assert "valid_time" not in merged.dims
        assert "number" not in merged.coords
        assert "expver" not in merged.coords

    def test_merged_output_passes_full_loader_validation(self, archive, tmp_path):
        """Closes the loop: what fetch writes is what load accepts."""
        from maritime.weather.archive import merge_cds_archive

        merged_path = tmp_path / "merged.nc"
        merge_cds_archive(archive).to_netcdf(merged_path)
        loaded = load_era5(merged_path)
        assert set(loaded.data_vars) == {"u10", "v10", "swh", "mwd"}

    def test_archive_missing_a_stream_is_rejected(self, tmp_path):
        import zipfile

        incomplete = tmp_path / "wind_only.zip"
        member = tmp_path / "data_stream-oper_stepType-instant.nc"
        synthetic_era5()[["u10", "v10"]].to_netcdf(member)
        with zipfile.ZipFile(incomplete, "w") as zf:
            zf.write(member, member.name)

        from maritime.weather.archive import merge_cds_archive

        with pytest.raises(ValueError, match="wave"):
            merge_cds_archive(incomplete)

    def test_interpolated_wave_direction_stays_on_the_compass_rose(self, archive):
        """Guards the circular interpolation.

        A bearing interpolated as a plain number can leave [0,360) or land on
        a meaningless value at the wrap point. If this ever fails, the vector
        round-trip in archive._interpolate_waves_onto has broken.
        """
        from maritime.weather.archive import merge_cds_archive

        mwd = merge_cds_archive(archive)["mwd"].values
        finite = mwd[~np.isnan(mwd)]
        assert finite.size > 0
        assert np.all((finite >= 0.0) & (finite < 360.0))


class TestWaveConventionDefence:
    """The only automated check that can catch an inverted wave convention.

    Task 1's guards verify our arithmetic. They cannot verify what the DATA
    means: a mutation that flipped every wave direction by 180 degrees at
    ingest passed all 91 tests, because every test derived its expectation
    from the loaded value and flipped along with it.

    Physics breaks that circularity. Wind raises waves, so wave direction and
    wind direction broadly agree in a wind-driven sea.
    """

    def test_flipped_wave_direction_IS_REJECTED(self, tmp_path):
        """The mutation that previously passed everything."""
        from maritime.weather.errors import WaveConventionError

        path = tmp_path / "flipped.nc"
        dataset = synthetic_era5()
        dataset["mwd"] = (dataset["mwd"] + 180.0) % 360.0
        dataset.to_netcdf(path)

        with pytest.raises(WaveConventionError, match="OPPOSED"):
            load_era5(path)

    def test_correctly_oriented_data_is_accepted(self, cached_snapshot):
        load_era5(cached_snapshot)

    def test_error_names_the_oceanographic_convention_as_the_likely_cause(
        self, tmp_path
    ):
        """The message must point at the actual cause, not just the symptom.

        ERA5's 2D wave spectra genuinely use the opposite convention, so
        'you probably grabbed a field in the oceanographic convention' is the
        first thing to check, and saying so saves a long hunt.
        """
        from maritime.weather.errors import WaveConventionError

        path = tmp_path / "flipped.nc"
        dataset = synthetic_era5()
        dataset["mwd"] = (dataset["mwd"] + 180.0) % 360.0
        dataset.to_netcdf(path)

        with pytest.raises(WaveConventionError) as raised:
            load_era5(path)
        assert "oceanographic" in str(raised.value)

    def test_FIXTURE_HAS_ENOUGH_WIND_SEA_TO_EXERCISE_THE_CHECK(self):
        """Stops the flip test above from silently becoming vacuous.

        The alignment check only judges cells with wind at or above
        ALIGNMENT_MIN_WIND_MPS, and stays silent below ALIGNMENT_MIN_SAMPLES.
        If the synthetic fixture ever drifts calmer -- a smaller wind
        amplitude, a coarser grid, fewer timesteps -- the check would quietly
        skip, and test_flipped_wave_direction_IS_REJECTED would pass without
        ever testing anything.

        The margin here is not large: the default fixture clears the sample
        floor by roughly 2x, so this guard is doing real work rather than
        restating an obvious fact.
        """
        import numpy as np

        from maritime.units import uv_to_speed_and_dir_from_array
        from maritime.weather.loader import (
            ALIGNMENT_MIN_SAMPLES,
            ALIGNMENT_MIN_WIND_MPS,
        )

        dataset = synthetic_era5()
        speed_mps, _ = uv_to_speed_and_dir_from_array(
            dataset["u10"].values, dataset["v10"].values
        )
        qualifying = int(
            (
                (speed_mps >= ALIGNMENT_MIN_WIND_MPS)
                & ~np.isnan(dataset["mwd"].values)
            ).sum()
        )
        assert qualifying >= ALIGNMENT_MIN_SAMPLES, (
            f"synthetic fixture has only {qualifying} cells at or above "
            f"{ALIGNMENT_MIN_WIND_MPS} m/s, below the {ALIGNMENT_MIN_SAMPLES} "
            "needed. The convention check would skip and the flip test would "
            "pass vacuously. Raise the wind amplitude in synthetic_era5."
        )

    def test_sparse_wind_data_is_not_judged(self):
        """Too little wind-sea to judge means stay silent, not guess.

        A near-calm dataset carries no information about the convention. A
        check that fired anyway would be noise, and noisy checks get disabled.
        """
        from maritime.weather.loader import check_wind_wave_alignment

        dataset = synthetic_era5(resolution_deg=20.0)
        dataset["u10"] = dataset["u10"] * 0.0
        dataset["v10"] = dataset["v10"] * 0.0
        check_wind_wave_alignment(dataset)  # must not raise


class TestFetchCredentialHandling:
    """The live download cannot be tested without credentials.

    What CAN be tested is everything around it: the cache short-circuit, and
    the quality of the failure a developer hits on day one. Both matter more
    than they look -- the credential error is the first wall anyone meets, and
    the correct fix is not guessable.
    """

    @staticmethod
    def _without_credentials(monkeypatch, home):
        monkeypatch.setenv("HOME", str(home))
        monkeypatch.setenv("USERPROFILE", str(home))
        for name in ("CDSAPI_URL", "CDSAPI_KEY", "CDSAPI_RC"):
            monkeypatch.delenv(name, raising=False)

    def test_12_missing_credentials_gives_actionable_setup_instructions(
        self, tmp_path, monkeypatch
    ):
        from maritime.weather.errors import CredentialsMissingError
        from maritime.weather.fetch import fetch_era5

        self._without_credentials(monkeypatch, tmp_path)

        with pytest.raises(CredentialsMissingError) as raised:
            fetch_era5(output_path=tmp_path / "era5.nc")

        message = str(raised.value)
        assert ".cdsapirc" in message
        assert "cds.climate.copernicus.eu" in message
        assert "url:" in message and "key:" in message
        assert "licence" in message.lower(), "licences did not migrate; must say so"

    def test_12a_does_NOT_advise_the_dead_pre_2024_credential_format(
        self, tmp_path, monkeypatch
    ):
        """Regression guard against reintroducing the retired format.

        Before September 2024 the key line combined a numeric user id with the
        API key. That form no longer works, and advising it would send a
        developer to configure something that fails with an opaque auth error.

        The assertion targets the dead format LITERAL rather than the word
        'UID', so the message stays free to warn about the old form in prose
        without tripping this test. An earlier version of this test could not
        tell 'advises UID' from 'warns against UID' and failed on its own
        warning text.
        """
        from maritime.weather.errors import CredentialsMissingError
        from maritime.weather.fetch import fetch_era5

        self._without_credentials(monkeypatch, tmp_path)

        with pytest.raises(CredentialsMissingError) as raised:
            fetch_era5(output_path=tmp_path / "era5.nc")

        message = str(raised.value)
        assert "key: UID" not in message
        assert "UID:APIKEY" not in message
        # The current format must be present verbatim.
        assert "key: <your-personal-access-token>" in message

    def test_cached_file_short_circuits_without_needing_credentials(
        self, cached_snapshot, monkeypatch
    ):
        """[S1]: fetch once, cache locally.

        A cached snapshot must be usable with no credentials at all --
        otherwise every developer needs a CDS account to run anything.
        """
        from maritime.weather.fetch import fetch_era5

        self._without_credentials(monkeypatch, cached_snapshot.parent)
        assert fetch_era5(output_path=cached_snapshot) == cached_snapshot

    def test_cached_file_is_still_validated(self, tmp_path, monkeypatch):
        """A corrupt cache must not silently become the basis of everything."""
        from maritime.weather.errors import MissingVariableError
        from maritime.weather.fetch import fetch_era5

        path = tmp_path / "truncated.nc"
        synthetic_era5().drop_vars("swh").to_netcdf(path)
        self._without_credentials(monkeypatch, tmp_path)

        with pytest.raises(MissingVariableError):
            fetch_era5(output_path=path)

    def test_request_excludes_currents_per_S3(self):
        from maritime.weather.fetch import ERA5_VARIABLES

        joined = " ".join(ERA5_VARIABLES).lower()
        assert "current" not in joined
        assert "velocity" not in joined

    def test_targets_the_post_migration_endpoint(self):
        from maritime.weather.fetch import CDS_API_URL

        assert CDS_API_URL == "https://cds.climate.copernicus.eu/api"


class TestWeatherState:
    def test_accepts_a_valid_state(self):
        state = WeatherState(
            wind_speed_mps=12.0,
            wind_dir_from_deg=270.0,
            wave_height_m=3.5,
            wave_dir_from_deg=250.0,
        )
        assert state.wind_speed_mps == 12.0

    def test_REJECTS_NAN_WAVE_HEIGHT(self):
        """The land-cell NaN must never reach the fuel model."""
        with pytest.raises(ValueError):
            WeatherState(
                wind_speed_mps=12.0,
                wind_dir_from_deg=270.0,
                wave_height_m=math.nan,
                wave_dir_from_deg=250.0,
            )

    def test_rejects_nan_direction(self):
        with pytest.raises(ValueError):
            WeatherState(
                wind_speed_mps=12.0,
                wind_dir_from_deg=270.0,
                wave_height_m=3.5,
                wave_dir_from_deg=math.nan,
            )

    def test_rejects_negative_wave_height(self):
        with pytest.raises(ValueError):
            WeatherState(
                wind_speed_mps=12.0,
                wind_dir_from_deg=270.0,
                wave_height_m=-1.0,
                wave_dir_from_deg=250.0,
            )

    def test_rejects_bearing_off_the_compass_rose(self):
        with pytest.raises(ValueError, match="compass rose"):
            WeatherState(
                wind_speed_mps=12.0,
                wind_dir_from_deg=361.0,
                wave_height_m=3.5,
                wave_dir_from_deg=250.0,
            )

    def test_is_immutable(self):
        state = WeatherState(12.0, 270.0, 3.5, 250.0)
        with pytest.raises(Exception):
            state.wind_speed_mps = 99.0  # type: ignore[misc]


class TestConventionSurvivesIngestion:
    def test_INGEST_TO_SECTOR_the_convention_holds_end_to_end(
        self, cached_snapshot
    ):
        """The seam Task 1's guards cannot reach.

        Task 1 proved relative_wave_angle_deg is correct given a from-bearing.
        It could not prove that what the loader hands over IS a from-bearing.
        This walks a real value out of a real file, through WeatherState, into
        the sector classifier, and asserts the physical meaning survives.

        ERA5 mwd is meteorological (confirmed against ECMWF documentation),
        so a value of d means waves out of bearing d. A ship on course d
        steams into them; a ship on the reciprocal course runs from them.

        Every wave direction is drawn from the loaded file rather than written
        as a literal, so this exercises the real path: file -> loader -> unit
        conversion -> sector.
        """
        dataset = load_era5(cached_snapshot)
        mwd = dataset["mwd"].values
        usable = mwd[~np.isnan(mwd)]
        assert usable.size > 0, "fixture must contain usable wave data"

        # Sample across the grid rather than trusting a single cell.
        for wave_dir_from_deg in usable[:: max(usable.size // 25, 1)]:
            wave_dir_from_deg = float(wave_dir_from_deg)
            into_the_sea = wave_dir_from_deg
            away_from_it = (wave_dir_from_deg + 180.0) % 360.0

            assert (
                sea_sector(
                    relative_wave_angle_deg(into_the_sea, wave_dir_from_deg)
                )
                is SeaSector.HEAD
            ), f"steaming toward {wave_dir_from_deg} must be a head sea"
            assert (
                sea_sector(
                    relative_wave_angle_deg(away_from_it, wave_dir_from_deg)
                )
                is SeaSector.FOLLOWING
            ), f"steaming away from {wave_dir_from_deg} must be a following sea"

    def test_a_loaded_water_cell_builds_a_valid_WeatherState(
        self, cached_snapshot
    ):
        from maritime.units import uv_to_speed_and_dir_from

        dataset = load_era5(cached_snapshot)
        point = dataset.isel(time=0, latitude=0, longitude=0)
        assert not np.isnan(float(point["swh"]))

        wind_speed_mps, wind_dir_from_deg = uv_to_speed_and_dir_from(
            float(point["u10"]), float(point["v10"])
        )
        state = WeatherState(
            wind_speed_mps=wind_speed_mps,
            wind_dir_from_deg=wind_dir_from_deg,
            wave_height_m=float(point["swh"]),
            wave_dir_from_deg=float(point["mwd"]),
        )
        assert state.wind_speed_mps >= 0.0


class TestAlignmentProvenance:
    """The convention check records what it could actually verify.

    A check that passed and a check that never ran are indistinguishable from
    the outside. Over the approved corridor only ~8.6% of cells qualify and
    roughly half of all region-seasons have no coverage at all, so "it did not
    raise" is a much weaker statement than it appears. These attributes put
    the difference in the file itself rather than only in MOD-002.
    """

    def test_load_records_alignment_provenance(self, cached_snapshot):
        dataset = load_era5(cached_snapshot)
        for key in (
            "alignment_status",
            "alignment_coverage_fraction",
            "alignment_qualifying_cells",
            "alignment_water_cells",
            "alignment_median_separation_deg",
            "alignment_min_wind_mps",
        ):
            assert key in dataset.attrs, f"missing provenance attribute {key}"

    def test_status_is_active_when_there_is_wind_sea(self, cached_snapshot):
        dataset = load_era5(cached_snapshot)
        assert dataset.attrs["alignment_status"] == "active"
        assert 0.0 < dataset.attrs["alignment_coverage_fraction"] <= 1.0
        assert dataset.attrs["alignment_median_separation_deg"] < 90.0

    def test_STATUS_IS_SILENT_ON_CALM_DATA(self, tmp_path):
        """The case this whole hardening exists for.

        A calm file passes validation without the convention ever being
        checked. Without this attribute that is invisible, and someone would
        reasonably assume a loaded file had been verified.
        """
        import numpy as np

        path = tmp_path / "calm.nc"
        dataset = synthetic_era5()
        dataset["u10"] = dataset["u10"] * 0.0
        dataset["v10"] = dataset["v10"] * 0.0
        dataset.to_netcdf(path)

        loaded = load_era5(path)  # must NOT raise
        assert loaded.attrs["alignment_status"] == "silent"
        assert np.isnan(loaded.attrs["alignment_median_separation_deg"])

    def test_threshold_is_recorded_for_provenance(self, cached_snapshot):
        """Files record the threshold they were checked against.

        ALIGNMENT_MIN_WIND_MPS is calibrated and has already moved once, from
        5 to 10 m/s. A file checked under the old value should not be mistaken
        for one checked under the new.
        """
        from maritime.weather.loader import ALIGNMENT_MIN_WIND_MPS

        dataset = load_era5(cached_snapshot)
        assert dataset.attrs["alignment_min_wind_mps"] == ALIGNMENT_MIN_WIND_MPS

    def test_coverage_fraction_matches_the_cell_counts(self, cached_snapshot):
        dataset = load_era5(cached_snapshot)
        expected = (
            dataset.attrs["alignment_qualifying_cells"]
            / dataset.attrs["alignment_water_cells"]
        )
        assert dataset.attrs["alignment_coverage_fraction"] == pytest.approx(expected)
