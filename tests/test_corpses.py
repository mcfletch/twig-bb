"""Killed bots fall as ragdolls, thrown by the blow that killed them."""

from __future__ import annotations

import numpy as np
import pytest
from OpenGLContext.physics.proxy import Proxy

from twig_bb import arena as arenamod
from twig_bb import characters, collision, combat, corpses, match, projectiles, weapons

HZ = 60.0
FACING_Z = (0.0, 1.0, 0.0, 0.0)


@pytest.fixture(scope='module')
def cast():
    return characters.Cast(['a', 'b', 'c'])


@pytest.fixture
def world():
    physics = collision.standalone()
    physics.add_static(None, proxy=Proxy.box((40.0, 1.0, 40.0)), translation=(0.0, -0.5, 0.0))
    yield physics
    physics.close()


@pytest.fixture
def fallen(world, cast):
    made = corpses.Corpses(world, cast, weapons=weapons.default_table(),
                           projectiles=projectiles.default_table())
    yield made
    made.clear()


def run(physics, made, seconds):
    for _ in range(int(round(seconds * HZ))):
        made.update(1.0 / HZ)
        physics.frame(1.0 / HZ)
        made.draw()


def hips(made, id):
    return made.of(id).ragdoll.bone('hips').position.copy()


class Combatant:
    def __init__(self, position):
        self.position = np.asarray(position, dtype='d')


class Match:
    """What a killing blow reads of the arena: where each combatant stands."""

    def __init__(self, **where):
        self.where = {id: Combatant(at) for id, at in where.items()}

    def combatant(self, id):
        return self.where.get(id)


# -- the blow -----------------------------------------------------------------

def test_hitscan_rounds_push_along_the_shot_at_where_they_landed():
    table = weapons.default_table()
    shotgun = table.by_key('shotgun')
    events = [arenamod.Fired(shooter='p', weapon='shotgun', origin=(0.0, 1.5, -5.0),
                             direction=(0.0, 0.0, 1.0))]
    events += [arenamod.Impact(point=(0.0, 1.2, -0.3), normal=(0.0, 0.0, -1.0), target='a',
                               by='p', weapon='shotgun')] * 3
    events.append(arenamod.Death(target='a', by='p'))
    blow = corpses.killing_blow(events, 'a', Match(a=(0, 0, 0), p=(0, 0, -5)), table)
    assert blow.impulse == pytest.approx((0.0, 0.0, 3 * float(shotgun.impulse)))
    assert blow.point == pytest.approx((0.0, 1.2, -0.3))
    assert not blow.velocity.any()


def test_a_burst_throws_the_body_away_from_its_centre():
    table = projectiles.default_table()
    rocket = table.by_key('rocket')
    centre = (1.0, 0.2, 0.0)
    events = [arenamod.Detonated(point=centre, kind='rocket', by='p'),
              arenamod.Damaged(target='a', amount=200, by='p', point=centre),
              arenamod.Death(target='a', by='p')]
    blow = corpses.killing_blow(events, 'a', Match(a=(0, 0, 0)), projectiles=table)
    assert blow.impulse is None
    assert blow.velocity[0] < 0.0 and blow.velocity[1] > 0.0
    assert float(np.linalg.norm(blow.velocity)) < float(rocket.knockback)


def test_a_death_with_no_shot_is_an_empty_blow():
    events = [arenamod.Damaged(target='a', amount=100, by='', cause='lava'),
              arenamod.Death(target='a', by='', cause='lava')]
    blow = corpses.killing_blow(events, 'a', Match(a=(0, 0, 0)), weapons.default_table(),
                                projectiles.default_table())
    assert blow.impulse is None and not blow.velocity.any()


# -- the fall -----------------------------------------------------------------

def test_a_death_makes_the_figure_a_ragdoll_out_of_its_crowd(fallen, cast, world):
    figure = cast.of('a')
    crowd = figure.crowd
    assert fallen.fall('a', corpses.Blow(), (0.0, 0.0, 0.0), FACING_Z)
    assert figure.ragdoll is fallen.of('a') and figure.crowd is None
    assert figure.model.mixer not in [member.mixer for member in crowd.members]
    run(world, fallen, 0.2)
    assert world.ragdolls == (figure.ragdoll.ragdoll,)
    # The dead figure still chooses clips and no longer poses itself.
    posed = []
    figure.model.update = posed.append
    try:
        assert figure.update(characters.Motion(dead=True), 1.0 / HZ)[0] == 'die'
    finally:
        del figure.model.update
    assert posed == []


def test_the_ragdoll_stands_where_the_body_stood_and_faces_its_way(fallen):
    """Placed by the body Transform's own matrix: the figure's +z turned a quarter to +x."""
    assert fallen.fall('a', corpses.Blow(), (2.0, 0.0, 3.0), (0.0, 1.0, 0.0, np.pi / 2))
    place = fallen.of('a').placement
    assert place[3, :3] == pytest.approx((2.0, 0.0, 3.0))
    assert place[2, :3] == pytest.approx((1.0, 0.0, 0.0), abs=1e-9)


def test_the_blow_moves_the_body_the_way_it_was_struck(fallen, world):
    fallen.fall('a', corpses.Blow(), (0.0, 0.0, 0.0), FACING_Z)
    run(world, fallen, 0.1)
    chest = fallen.of('a').ragdoll.bone('chest').position
    start = hips(fallen, 'a')
    fallen.end('a')
    fallen.fall('a', corpses.Blow(impulse=np.array([160.0, 0.0, 0.0]), point=chest),
                (0.0, 0.0, 0.0), FACING_Z)
    run(world, fallen, 1.0)
    moved = hips(fallen, 'a') - start
    assert moved[0] > 0.3 and abs(moved[2]) < moved[0]


def test_a_burst_throws_the_whole_body(fallen, world):
    fallen.fall('a', corpses.Blow(velocity=np.array([0.0, 2.0, -4.0])), (0.0, 0.0, 0.0),
                FACING_Z)
    start = hips(fallen, 'a')
    run(world, fallen, 0.5)
    moved = hips(fallen, 'a') - start
    assert moved[2] < -1.0


def test_the_body_settles_on_the_floor(fallen, world):
    fallen.fall('a', corpses.Blow(), (0.0, 0.0, 0.0), FACING_Z)
    run(world, fallen, 6.0)
    figure = fallen.of('a')
    assert figure.settled and not figure.following
    heights = figure.ragdoll.poses().position[:, 1]
    assert heights.min() > -0.05 and heights.max() < 0.6


def test_the_budget_freezes_the_oldest_corpse(fallen, world):
    fallen.limit = 2
    for id in ('a', 'b', 'c'):
        assert fallen.fall(id, corpses.Blow(), (2.0 * 'abc'.index(id), 0.0, 0.0), FACING_Z)
        run(world, fallen, 0.05)
    assert len(fallen) == 3 and fallen.simulated == 2
    assert not fallen.of('a').ragdoll.alive
    assert fallen.of('b').ragdoll.alive and fallen.of('c').ragdoll.alive
    assert len(world.ragdolls) == 2
    fallen.limit = 0
    assert fallen.simulated == 0 and not world.ragdolls


def test_no_budget_plays_the_death_clip(world, cast):
    made = corpses.Corpses(world, cast, limit=0)
    assert not made.fall('a', corpses.Blow(), (0.0, 0.0, 0.0), FACING_Z)
    assert cast.of('a').ragdoll is None and cast.of('a').crowd is not None


def test_a_respawn_ends_the_corpse_and_gives_the_figure_back(fallen, world, cast):
    figure = cast.of('a')
    crowd = figure.crowd
    fallen.fall('a', corpses.Blow(), (0.0, 0.0, 0.0), FACING_Z)
    run(world, fallen, 0.5)
    ragdoll = fallen.of('a')
    fallen.end_all(['a'])
    run(world, fallen, 0.05)
    assert not ragdoll.ragdoll.alive and not world.ragdolls
    assert figure.ragdoll is None and figure.crowd is crowd
    assert figure.model.mixer in [member.mixer for member in crowd.members]
    assert 'a' not in fallen
    assert world.counts.bodies == 1


def test_shots_and_sight_pass_through_a_corpse(fallen, world):
    fallen.fall('a', corpses.Blow(), (0.0, 0.0, 0.0), FACING_Z)
    run(world, fallen, 3.0)
    lying = fallen.of('a').ragdoll.bone('chest').position
    hit = world.raycast(lying + (0.0, 2.0, 0.0), (0.0, -1.0, 0.0), 5.0)
    assert hit is not None and hit.body not in fallen.of('a').ragdoll.bones
    assert combat.sight_is_clear(world, lying + (-2.0, 0.0, 0.0), lying + (2.0, 0.0, 0.0))


def test_a_death_in_the_events_becomes_a_corpse_and_its_walker_goes(fallen, world):
    class Body:
        rotation = FACING_Z

    class Walking:
        def __init__(self):
            self.forgotten = []

        def of(self, _id):
            return type('W', (), {'velocity': np.array([3.0, 0.0, 0.0])})()

        def forget(self, id):
            self.forgotten.append(id)

    walking = Walking()
    events = [arenamod.Death(target='a', by='p'), arenamod.Death(target='nobody', by='p')]
    assert fallen.observe(events, Match(a=(0.0, 0.0, 0.0)), {'a': Body()}, walking) == ['a']
    assert walking.forgotten == ['a']
    start = hips(fallen, 'a')
    run(world, fallen, 0.4)
    assert hips(fallen, 'a')[0] - start[0] > 0.3      # it keeps the speed it was running at


def test_the_match_setup_carries_the_ragdoll_limit(tmp_path):
    setup = match.MatchSetup(ragdolls=3)
    path = match.save(setup, str(tmp_path / 'match.json'))
    assert match.recall(path).ragdolls == 3
    with pytest.raises(ValueError):
        match.validate(match.MatchSetup(ragdolls=-1))
