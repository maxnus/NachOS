"""The build planner's time grid: its intervals over a horizon."""

import itertools
from typing import Any

import pytest

from planner_support import TERRAN_MODEL
from sc2nachos import GameTime
from sc2nachos.extensions.planner import GridSegment, TimeGrid
from sc2nachos.ids import UnitTypeId


class TestTimeGrid:
    def test_the_default_doubling_grid_has_57_intervals_over_10_minutes(self) -> None:
        """Intervals of 34 game steps until 544 steps, doubling from there up to intervals of 544 steps."""
        edges = [edge.steps for edge in TimeGrid.doubling().edges(GameTime(minutes=10))]
        interval_steps = [later - earlier for earlier, later in itertools.pairwise(edges)]

        assert len(interval_steps) == 57
        assert all(float(edge).is_integer() for edge in edges)
        assert edges[:3] == pytest.approx([0, 34, 68])
        assert edges[15:18] == pytest.approx([510, 544, 612])
        assert [edges[index] for index in (24, 32, 40)] == pytest.approx([1088, 2176, 4352])
        assert edges[-3:] == pytest.approx([12512, 13056, 13440])
        assert sorted({round(steps) for steps in interval_steps}) == [34, 68, 136, 272, 384, 544]

    def test_a_worker_takes_a_whole_number_of_the_doubling_grids_intervals_while_they_are_shorter_than_it(self) -> None:
        worker_steps = GameTime(seconds=TERRAN_MODEL.unit_items[UnitTypeId.SCV].build_seconds).steps
        edges = [edge.steps for edge in TimeGrid.doubling().edges(GameTime(minutes=10))]

        assert worker_steps == pytest.approx(272)
        for one_after_another in range(17):
            assert any(edge == pytest.approx(one_after_another * worker_steps) for edge in edges)

    def test_a_doubling_grid_takes_its_initial_intervals_length_and_count_and_its_most_doublings(self) -> None:
        grid = TimeGrid.doubling(
            initial_interval_duration=GameTime(seconds=2), initial_interval_count=22, max_interval_doublings=4
        )
        edges = [edge.seconds for edge in grid.edges(GameTime(minutes=10))]
        interval_seconds = [later - earlier for earlier, later in itertools.pairwise(edges)]

        assert len(interval_seconds) == 63
        assert edges[:3] == pytest.approx([0.0, 2.0, 4.0])
        assert edges[22:24] == pytest.approx([44.0, 48.0])
        assert edges[-3:] == pytest.approx([544.0, 576.0, 600.0])
        assert sorted({round(seconds, 6) for seconds in interval_seconds}) == [2.0, 4.0, 8.0, 16.0, 24.0, 32.0]

    def test_a_doubling_grid_of_no_doublings_is_uniform(self) -> None:
        grid = TimeGrid.doubling(initial_interval_duration=GameTime(seconds=5), max_interval_doublings=0)
        assert grid.edges(GameTime(seconds=22)) == TimeGrid.uniform(GameTime(seconds=5)).edges(GameTime(seconds=22))

    @pytest.mark.parametrize(
        "arguments",
        [
            {"initial_interval_duration": GameTime.ZERO},
            {"initial_interval_count": 0},
            {"initial_interval_count": 15},
            {"max_interval_doublings": -1},
        ],
        ids=["a length of 0", "no initial intervals", "an odd count", "negative doublings"],
    )
    def test_a_doubling_grid_that_cannot_be_laid_out_raises(self, arguments: dict[str, Any]) -> None:
        with pytest.raises(ValueError):
            TimeGrid.doubling(**arguments)

    def test_a_segments_intervals_follow_while_the_next_ends_by_its_time_and_the_last_is_cut_at_the_horizon(
        self,
    ) -> None:
        grid = TimeGrid(
            segments=[
                GridSegment(interval_duration=GameTime(seconds=10), end=GameTime(seconds=25)),
                GridSegment(interval_duration=GameTime(seconds=4), end=GameTime.INFINITE),
            ]
        )
        edges = [edge.seconds for edge in grid.edges(GameTime(seconds=33))]
        assert edges == pytest.approx([0.0, 10.0, 20.0, 24.0, 28.0, 32.0, 33.0])

    def test_past_the_last_segment_one_interval_runs_to_the_horizon(self) -> None:
        grid = TimeGrid(segments=[GridSegment(interval_duration=GameTime(seconds=10), end=GameTime(seconds=20))])
        edges = [edge.seconds for edge in grid.edges(GameTime(seconds=50))]
        assert edges == pytest.approx([0.0, 10.0, 20.0, 50.0])

    @pytest.mark.parametrize(
        "segments",
        [
            [],
            [
                GridSegment(interval_duration=GameTime(seconds=2), end=GameTime(seconds=10)),
                GridSegment(interval_duration=GameTime(seconds=4), end=GameTime(seconds=10)),
            ],
        ],
        ids=["no segments", "a segment not after the one before"],
    )
    def test_a_grid_that_cannot_be_laid_out_raises(self, segments: list[GridSegment]) -> None:
        with pytest.raises(ValueError):
            TimeGrid(segments=segments)

    def test_a_segment_of_intervals_not_longer_than_0_raises(self) -> None:
        with pytest.raises(ValueError, match="interval"):
            GridSegment(interval_duration=GameTime.ZERO, end=GameTime.INFINITE)

    @pytest.mark.parametrize("horizon", [GameTime.ZERO, GameTime.INFINITE])
    def test_a_horizon_not_longer_than_0_or_infinite_raises(self, horizon: GameTime) -> None:
        with pytest.raises(ValueError, match="horizon"):
            TimeGrid.doubling().edges(horizon)
