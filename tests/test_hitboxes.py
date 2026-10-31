"""The body each combatant is in the physics, which a shot, a sight line and a rocket meet.

A walking combatant is met as its character's body; anybody else is met as a
capsule placed where the match says they are.  The people are bodies a sight
line passes through, and a shot passes through the shooter and the dead.
"""

from __future__ import annotations

import numpy as np
import pytest
from OpenGLContext.physics import CharacterCapabilities

from twig_bb import arena, collision, hitboxes, weapons

#: Metres a hit distance may be off by.  A Jolt world computes rays in float32,
#: whose step at 10 m is 1e-6 m, and a ray meeting a capsule takes a few steps.
NEAR = 1e-5


@pytest.fixture
def physics():
    service = collision.standalone()
    yield service
    service.close()


def match(*names):
    made = arena.Arena(weapons=weapons.default_table())
    for index, name in enumerate(names):
        made.add(name, position=(10.0 * index, 0.0, 0.0), name=name.title())
    return made


class TestStagingTheLiving:

    def test_everyone_alive_but_the_one_left_out_is_staged(self, physics):
        found = hitboxes.Hitboxes.of(physics).stage(match('a', 'b', 'c'), without='a')
        assert sorted(found.values()) == ['b', 'c']

    def test_the_dead_are_not_staged(self, physics):
        made = match('a', 'b')
        made.damage('b', 500, by='a')
        assert hitboxes.Hitboxes.of(physics).stage(made, without='a') == {}

    def test_a_staged_body_is_where_the_combatant_is(self, physics):
        made = match('a', 'b')
        hitboxes.Hitboxes.of(physics).stage(made, without='a')
        hit = physics.raycast((0, 1, 0), (1, 0, 0))
        assert hit.distance == pytest.approx(10.0 - hitboxes.RADIUS, abs=NEAR)

    def test_a_combatant_that_moves_is_met_where_they_moved_to(self, physics):
        made = match('a', 'b')
        boxes = hitboxes.Hitboxes.of(physics)
        boxes.stage(made, without='a')
        made.combatant('b').position = np.array([0.0, 0.0, 20.0])
        found = boxes.stage(made, without='a')
        assert physics.raycast((0, 1, 0), (1, 0, 0), skip=found.ignore) is None
        hit = physics.raycast((0, 1, 0), (0, 0, 1), skip=found.ignore)
        assert found[hit.body] == 'b'

    def test_staging_again_keeps_the_same_body(self, physics):
        made = match('a', 'b')
        boxes = hitboxes.Hitboxes.of(physics)
        first = boxes.stage(made, without='a')
        second = boxes.stage(made, without='a')
        assert list(first) == list(second)

    def test_a_combatant_of_an_earlier_match_loses_their_body(self, physics):
        boxes = hitboxes.Hitboxes.of(physics)
        boxes.stage(match('a', 'b'), without='a')
        boxes.stage(match('a', 'c'), without='a')
        hit = physics.raycast((0, 1, 0), (1, 0, 0))
        assert hit.distance == pytest.approx(10.0 - hitboxes.RADIUS, abs=NEAR)
        assert len(boxes.everybody()) == 1

    def test_one_physics_has_one_set_of_hitboxes(self, physics):
        assert hitboxes.Hitboxes.of(physics) is hitboxes.Hitboxes.of(physics)


class TestWhoIsIgnored:

    def test_the_one_left_out_is_ignored_by_a_cast(self, physics):
        made = match('a', 'b')
        boxes = hitboxes.Hitboxes.of(physics)
        shooter = physics.add_character(position=(0, 0, 0))
        boxes.adopt('a', shooter)
        found = boxes.stage(made, without='a')
        assert physics.raycast((-5, 1, 0), (1, 0, 0)).body is shooter.body
        assert physics.raycast((-5, 1, 0), (1, 0, 0), skip=found.ignore).body in found

    def test_a_combatant_left_out_who_is_a_capsule_has_no_body_to_ignore(self, physics):
        boxes = hitboxes.Hitboxes.of(physics)
        found = boxes.stage(match('a', 'b'), without='a')
        assert found.ignore == []
        assert len(boxes.everybody()) == 1

    def test_the_dead_are_ignored_by_a_cast(self, physics):
        made = match('a', 'b', 'c')
        made.damage('b', 500, by='a')
        found = hitboxes.Hitboxes.of(physics).stage(made, without='a')
        assert physics.raycast((0, 1, 0), (1, 0, 0), skip=found.ignore).body in found

    def test_everybody_is_ignored_by_a_sight_line(self, physics):
        made = match('a', 'b', 'c')
        boxes = hitboxes.Hitboxes.of(physics)
        boxes.stage(made, without='a')
        assert physics.line_of_sight((0, 1, 0), (25, 1, 0), skip=boxes.everybody())
        assert not physics.line_of_sight((0, 1, 0), (25, 1, 0))


class TestWalkersAreMetAsTheirCharacters:

    def character(self, physics, feet):
        return physics.add_character(position=feet, capabilities=CharacterCapabilities(
            radius=hitboxes.RADIUS, standHeight=hitboxes.HEIGHT))

    def test_an_adopted_character_is_the_body_staged_for_its_combatant(self, physics):
        made = match('a', 'b')
        walker = self.character(physics, (10.0, 0.0, 0.0))
        boxes = hitboxes.Hitboxes.of(physics)
        boxes.adopt('b', walker)
        assert list(boxes.stage(made, without='a').items()) == [(walker.body, 'b')]

    def test_an_adopted_combatant_gets_no_capsule_of_its_own(self, physics):
        made = match('a', 'b')
        walker = self.character(physics, (10.0, 0.0, 0.0))
        boxes = hitboxes.Hitboxes.of(physics)
        boxes.adopt('b', walker)
        boxes.stage(made, without='a')
        assert len(boxes.everybody()) == 1

    def test_a_capsule_made_before_adoption_is_taken_away(self, physics):
        made = match('a', 'b')
        boxes = hitboxes.Hitboxes.of(physics)
        capsule = next(iter(boxes.stage(made, without='a')))
        boxes.adopt('b', self.character(physics, (10.0, 0.0, 0.0)))
        assert not capsule.alive

    def test_a_released_combatant_is_a_capsule_again(self, physics):
        made = match('a', 'b')
        walker = self.character(physics, (10.0, 0.0, 0.0))
        boxes = hitboxes.Hitboxes.of(physics)
        boxes.adopt('b', walker)
        boxes.release('b')
        assert next(iter(boxes.stage(made, without='a'))) is not walker.body

    def test_a_character_nobody_adopted_is_ignored_by_a_cast(self, physics):
        made = match('a', 'b')
        stranger = self.character(physics, (5.0, 0.0, 0.0))
        found = hitboxes.Hitboxes.of(physics).stage(made, without='a')
        assert stranger.body in found.ignore
        assert physics.raycast((0, 1, 0), (1, 0, 0), skip=found.ignore).body in found

    def test_adopting_replaces_the_previous_character(self, physics):
        boxes = hitboxes.Hitboxes.of(physics)
        old = self.character(physics, (10.0, 0.0, 0.0))
        new = self.character(physics, (10.0, 0.0, 0.0))
        boxes.adopt('b', old)
        boxes.adopt('b', new)
        assert list(boxes.stage(match('a', 'b'), without='a')) == [new.body]
