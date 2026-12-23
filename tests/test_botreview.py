"""``twig-bb-bots``: what a take says, what a tick does and what gets written.

The drawing is one method, :meth:`ReviewContext.frame`; everything around it
runs here with a blank picture standing in for the framebuffer.
"""

from __future__ import annotations

import importlib
import os
from typing import Any
from unittest import mock

import numpy as np
import pytest


@pytest.fixture(scope='module')
def botreview() -> Any:
    """The module, with the environment it sets at import put back after.

    It asks for a hidden window with no shadows as it is imported, which is for
    the tool's own process and not for the tests that run after these.
    """
    with mock.patch.dict(os.environ):
        return importlib.import_module('twig_bb.botreview')


def take_named(botreview: Any, name: str) -> Any:
    return next(take for take in botreview.TAKES if take.name == name)


def test_every_take_answers_vectors_and_a_state_throughout(botreview):
    for take in botreview.TAKES:
        for when in np.linspace(0.0, take.seconds, 7):
            velocity, facing, state = take.at(float(when))
            assert velocity.shape == (3,), take.name
            assert facing.shape == (3,), take.name
            assert isinstance(state, dict), take.name


def test_a_walking_take_moves_at_its_speed(botreview):
    velocity, _facing, _state = take_named(botreview, 'run-across').at(0.5)
    assert np.linalg.norm(velocity) == pytest.approx(6.0)


def test_a_jump_leaves_the_ground_and_comes_back(botreview):
    take = take_named(botreview, 'jump')
    assert take.at(0.1)[0][1] > 0 and not take.at(0.1)[2]['grounded']
    assert take.at(1.0)[0][1] < 0 and take.at(1.0)[2]['grounded']


def test_the_frames_kept_are_spread_from_first_tick_to_last(botreview, tmp_path):
    review = botreview.Review(str(tmp_path), frames=4, fps=30.0)
    steps = review.steps(take_named(botreview, 'idle'))
    kept = [index for index, (_dt, keep) in enumerate(steps) if keep]
    assert len(kept) == 4
    assert kept[0] == 0 and kept[-1] == len(steps) - 1
    assert sum(dt for dt, _keep in steps) == pytest.approx(1.6)


def test_a_sheet_always_has_two_moments(botreview, tmp_path):
    assert botreview.Review(str(tmp_path), frames=0).frames == 2


@pytest.fixture
def stage(botreview, tmp_path) -> Any:
    return botreview.Stage(botreview.Review(str(tmp_path)))


def test_a_tick_tells_the_rules_and_keeps_the_bot_on_its_mark(botreview, stage):
    take = take_named(botreview, 'firing')
    stage.ready(take)
    stage.tick(take, 0.05, 1 / 30)
    assert stage.combatant().firing > 0
    np.testing.assert_allclose(stage.combatant().position, botreview.STAGE)


def test_a_tick_lifts_a_jumping_bot_and_never_below_the_floor(botreview, stage):
    take = take_named(botreview, 'jump')
    stage.ready(take)
    stage.tick(take, 0.1, 0.1)
    assert stage.combatant().position[1] == pytest.approx(0.3)
    stage.tick(take, 0.6, 1.0)
    assert stage.combatant().position[1] == 0.0


def test_readying_a_take_brings_the_dead_back(botreview, stage):
    dying = take_named(botreview, 'dying')
    stage.ready(dying)
    stage.tick(dying, 1.0, 1 / 30)
    assert stage.combatant().player.health == 0
    stage.ready(take_named(botreview, 'idle'))
    assert stage.combatant().player.health == stage.combatant().player.max_health


def blank_drawing(botreview: Any, monkeypatch: pytest.MonkeyPatch) -> list[Any]:
    """Run the tool with no window; returns the reviews it was asked to draw"""
    drawn: list[Any] = []

    def build(self: Any) -> None:
        drawn.append(self.review)
        self.stage = botreview.Stage(self.review)

    width, height = botreview.CELL
    monkeypatch.setattr(botreview.ReviewContext, 'build', build)
    monkeypatch.setattr(
        botreview.ReviewContext, 'frame',
        lambda self: np.zeros((height, width, 3), dtype=np.uint8))
    return drawn


def test_the_tool_writes_a_sheet_for_each_take_and_an_index(
        botreview, monkeypatch, tmp_path, capsys):
    blank_drawing(botreview, monkeypatch)
    botreview.main(['--out', str(tmp_path), '--takes', 'idle,dying',
                    '--frames', '2'])
    build = botreview.characters.BUILDS[0]
    assert (tmp_path / ('%s-idle.png' % build)).exists()
    assert (tmp_path / ('%s-dying.png' % build)).exists()
    assert capsys.readouterr().out.count('wrote ') == 3


def test_seconds_overrides_how_long_a_take_runs(botreview, monkeypatch, tmp_path):
    drawn = blank_drawing(botreview, monkeypatch)
    botreview.main(['--out', str(tmp_path), '--takes', 'idle',
                    '--seconds', '0.2', '--frames', '2'])
    assert [take.seconds for take in drawn[0].takes] == [0.2]


def test_naming_no_take_there_is_says_which_there_are(botreview):
    with pytest.raises(SystemExit, match='run-forward'):
        botreview.main(['--takes', 'cartwheel'])


class FakeContext:
    """A window that counts what it is asked to do."""

    def __init__(self) -> None:
        self.asked: list[str] = []

    def pumpWindowEvents(self) -> None:
        self.asked.append('pump')

    def OnDraw(self, force: int = 0) -> None:
        self.asked.append('draw %d' % force)


def test_a_frame_is_drawn_twice_before_it_is_read(botreview, monkeypatch, tmp_path):
    read: list[object] = []
    monkeypatch.setattr(botreview, 'read_back_buffer', lambda alpha, context: read.append(context) or ('pixels', None))
    drawing = botreview.ReviewContext(botreview.Review(str(tmp_path)))
    drawing.context = FakeContext()
    assert drawing.frame() == 'pixels'
    assert read == [drawing.context]
    assert drawing.context.asked == ['pump', 'draw 1', 'draw 1']
