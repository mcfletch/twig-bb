"""Killed bots fall as ragdolls, thrown by the blow that killed them.

The rules say who died and what hit them; this turns that into a body. A
bot's figure leaves its build's crowd, becomes an
:class:`~OpenGLContext.character.ragdoll.RagdollFigure` standing where it was
killed, and :meth:`~OpenGLContext.character.ragdoll.RagdollFigure.knock_down`
gives it the killing blow: a hitscan round's impulse on the bone nearest
where the round met the hitbox, or a burst's throw on every bone, plus the
speed the bot was moving at. Its motors fade over :data:`FALL_BLEND` while
the death clip still shapes the fall, and then it is limp.

A corpse lasts as long as its owner is dead. The figure is the combatant's
own, so a respawn takes the ragdoll out of the world and puts the figure back
in its crowd. :class:`~OpenGLContext.character.ragdoll.RagdollBudget` holds
the number simulated at once to :attr:`Corpses.limit`; past it the oldest
corpse keeps the pose it reached and stops costing the physics anything. A
limit of 0, a figure with no humanoid skeleton and a physics engine without
ragdolls all leave the death clip to play, as it does without this module.

Corpse bones collide with the level and with the living, and are not
queryable: shots, projectiles, sight lines and blasts pass through them, so
hit detection is the same with or without corpses. The dead bot's walker is
taken out of the world when its corpse falls, so the ragdoll does not land on
its owner's capsule; a respawn places a new one.

The player has no drawn body (the view is first person), so a player's death
is :mod:`twig_bb.deathcam`'s and no ragdoll falls.
"""

from __future__ import annotations

import logging
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from typing import Any, Optional

import numpy as np
from OpenGLContext.character.ragdoll import RagdollBudget, RagdollFigure, RagdollRig
from OpenGLContext.physics.engine import EngineUnavailable

from . import arena as arenamod
from . import blast

log = logging.getLogger(__name__)

__all__ = ['Blow', 'Corpses', 'DEFAULT_LIMIT', 'FALL_BLEND', 'killing_blow', 'placement']

#: How many corpses are simulated at once unless the match setup says otherwise.
DEFAULT_LIMIT = 6

#: Seconds over which a corpse's motors fade from full strength to none.
FALL_BLEND = 0.25

#: Metres between a burst's centre and a damage report's point that still name one burst.
SAME_POINT = 1e-3


@dataclass(frozen=True)
class Blow:
    """What a killing blow does to a body.

    ``impulse`` (N s) lands at ``point``, where a round met the hitbox;
    ``velocity`` (m/s) is added to every bone, a burst's throw.
    """

    impulse: Optional[np.ndarray] = None
    point: Optional[np.ndarray] = None
    velocity: np.ndarray = field(default_factory=lambda: np.zeros(3))


def killing_blow(events: Sequence[Any], target: str, match: Any,
                 weapons: Any = None, projectiles: Any = None) -> Blow:
    """The blow that killed ``target``, read from one tick's ``events``.

    Hitscan rounds that met the target from its killer in the tick give an
    impulse of the weapon's ``impulse`` each, along the shot's direction, at
    the last round's point. A burst whose centre is where the last damage
    report puts it throws the body as it throws the living: away from the
    centre, at the projectile's ``knockback`` scaled by its falloff. A death
    with neither (the lava, a fall) is an empty blow.
    """
    death = next((event for event in events
                  if isinstance(event, arenamod.Death) and event.target == target), None)
    killer = '' if death is None else death.by
    rounds = [event for event in events if isinstance(event, arenamod.Impact)
              and event.target == target and event.by == killer and event.weapon]
    if rounds and weapons is not None:
        weapon = weapons.by_key(rounds[-1].weapon)
        if weapon is not None and float(weapon.impulse) > 0.0:
            point = np.asarray(rounds[-1].point, dtype='d')
            heading = _heading(events, killer, rounds[-1].weapon, match, point)
            return Blow(impulse=heading * float(weapon.impulse) * len(rounds), point=point)
    hurt = [event for event in events if isinstance(event, arenamod.Damaged)
            and event.target == target and event.point is not None]
    if hurt and projectiles is not None:
        centre = np.asarray(hurt[-1].point, dtype='d')
        for burst in events:
            if not isinstance(burst, arenamod.Detonated):
                continue
            if float(np.linalg.norm(np.asarray(burst.point, dtype='d') - centre)) > SAME_POINT:
                continue
            kind = projectiles.by_key(burst.kind)
            if kind is None:
                continue
            return Blow(velocity=_thrown(match, target, centre, kind,
                                         direct=burst.target == target))
    return Blow()


def _heading(events: Sequence[Any], shooter: str, weapon: str, match: Any,
             point: np.ndarray) -> np.ndarray:
    """The direction of ``shooter``'s last shot with ``weapon``, or from them to ``point``."""
    fired = [event for event in events if isinstance(event, arenamod.Fired)
             and event.shooter == shooter and event.weapon == weapon]
    if fired:
        return np.asarray(fired[-1].direction, dtype='d')
    one = match.combatant(shooter)
    if one is not None:
        along = point - np.asarray(one.position, dtype='d')
        length = float(np.linalg.norm(along))
        if length > 1e-9:
            return along / length
    return np.zeros(3)


def _thrown(match: Any, target: str, centre: np.ndarray, kind: Any,
            direct: bool) -> np.ndarray:
    """A burst's throw on ``target``'s body, as :mod:`twig_bb.blast` throws the living."""
    one = match.combatant(target)
    if one is None:
        return np.zeros(3)
    chest = np.asarray(one.position, dtype='d') + np.array([0.0, blast.CHEST_HEIGHT, 0.0])
    distance = float(np.linalg.norm(chest - centre))
    share = 1.0 if direct else blast.falloff(distance, float(kind.splashRadius),
                                             float(kind.splashFalloff))
    return blast.away(centre, chest) * float(kind.knockback) * share


def placement(position: Sequence[float], rotation: Sequence[float]) -> np.ndarray:
    """The row-vector world matrix of a body at ``position`` turned by axis-angle ``rotation``."""
    x, y, z, angle = (float(value) for value in rotation)
    axis = np.array([x, y, z])
    length = float(np.linalg.norm(axis))
    matrix = np.eye(4)
    if length > 1e-12 and angle:
        u = axis / length
        c, s = np.cos(angle), np.sin(angle)
        cross = np.array([[0.0, -u[2], u[1]], [u[2], 0.0, -u[0]], [-u[1], u[0], 0.0]])
        column = c * np.eye(3) + s * cross + (1.0 - c) * np.outer(u, u)
        matrix[:3, :3] = column.T
    matrix[3, :3] = np.asarray(position, dtype='d')[:3]
    return matrix


@dataclass
class _Corpse:
    """One fallen figure: the cast's figure, its ragdoll, and the crowd it left."""

    figure: Any
    ragdoll: Any
    crowd: Any


class Corpses:
    """The corpses of one match, by combatant id.

    ``physics`` is the match's physics service and ``cast`` its
    :class:`~twig_bb.characters.Cast`. ``weapons`` and ``projectiles`` are
    the tables a killing blow is read from (:func:`killing_blow`).
    """

    def __init__(self, physics: Any, cast: Any, weapons: Any = None,
                 projectiles: Any = None, limit: int = DEFAULT_LIMIT,
                 blend: float = FALL_BLEND) -> None:
        self.physics = physics
        self.cast = cast
        self.weapons = weapons
        self.projectiles = projectiles
        self.blend = float(blend)
        self.budget = RagdollBudget(limit)
        self._corpses: dict[str, _Corpse] = {}
        #: One ragdoll rig per build, built from its first figure; None for a build without one.
        self._rigs: dict[Any, Any] = {}

    # -- settings -----------------------------------------------------------
    @property
    def limit(self) -> int:
        """How many corpses are simulated at once; 0 plays the death clip instead."""
        return self.budget.limit

    @limit.setter
    def limit(self, value: int) -> None:
        self.budget.limit = value

    def __len__(self) -> int:
        return len(self._corpses)

    def __contains__(self, id: str) -> bool:
        return id in self._corpses

    def of(self, id: str) -> Any:
        """The ragdoll figure of ``id``'s corpse, or None."""
        corpse = self._corpses.get(id)
        return None if corpse is None else corpse.ragdoll

    @property
    def simulated(self) -> int:
        """How many corpses are ragdolls in the world now."""
        return len(self.budget)

    # -- the frame ----------------------------------------------------------
    def observe(self, events: Sequence[Any], match: Any, bodies: Any,
                walking: Any = None) -> list[str]:
        """Let every bot killed in ``events`` fall; the ids that became ragdolls.

        ``bodies`` are the bots' body Transforms, whose rotation is the way
        each figure faces; ``walking`` the :class:`~twig_bb.walkers.Walkers`
        whose dead walkers are taken out of the world and whose speeds the
        corpses keep.
        """
        fallen = []
        for event in events:
            if not isinstance(event, arenamod.Death) or event.target not in bodies:
                continue
            one = match.combatant(event.target)
            if one is None:
                continue
            walker = None if walking is None else walking.of(event.target)
            carried = (np.zeros(3) if walker is None
                       else np.asarray(walker.velocity, dtype='d').copy())
            blow = killing_blow(events, event.target, match, self.weapons, self.projectiles)
            if self.fall(event.target, blow, one.position, bodies[event.target].rotation,
                         carried):
                fallen.append(event.target)
                if walking is not None:
                    walking.forget(event.target)
        return fallen

    def fall(self, id: str, blow: Blow, position: Sequence[float],
             rotation: Sequence[float], carried: Any = None) -> bool:
        """Make ``id``'s figure a ragdoll at ``position``, facing by ``rotation``, and strike it.

        ``rotation`` is the body Transform's axis-angle; ``carried`` the
        velocity (m/s) the body was moving at. False, and the death clip
        plays, where the limit is 0, the figure has no art or no humanoid
        skeleton, or the physics has no ragdolls.
        """
        if self.limit <= 0 or id in self._corpses:
            return False
        figure = self.cast.of(id)
        if figure is None or figure.model is None:
            return False
        rig = self._rig_for(figure)
        if rig is None:
            return False
        crowd = figure.crowd
        if crowd is not None:
            crowd.remove(figure.model)
        try:
            ragdoll = RagdollFigure(self.physics, figure.model, rig=rig,
                                    placement=placement(position, rotation), mode='kinematic',
                                    queryable=False)
        except EngineUnavailable:
            log.info('the physics engine has no ragdolls; bodies play their death clip')
            self._rigs[self._build(figure)] = None
            if crowd is not None:
                figure.member = crowd.add(figure.model)
            return False
        figure.crowd, figure.member, figure.ragdoll = None, None, ragdoll
        self._corpses[id] = _Corpse(figure, ragdoll, crowd)
        velocity = np.asarray(blow.velocity, dtype='d')
        if carried is not None:
            velocity = velocity + np.asarray(carried, dtype='d')
        ragdoll.knock_down(impulse=blow.impulse, point=blow.point,
                           velocity=velocity if velocity.any() else None, blend=self.blend)
        self.budget.admit(ragdoll)
        return True

    def update(self, dt: float) -> None:
        """Advance every simulated corpse's animation and target ``dt`` seconds."""
        for ragdoll in self.budget.figures:
            ragdoll.update(dt)

    def draw(self) -> None:
        """Write every simulated corpse's bones into its figure; after the physics frame."""
        for ragdoll in self.budget.figures:
            ragdoll.draw()

    def end(self, id: str) -> bool:
        """Take ``id``'s corpse out of the world and give its figure back to its crowd."""
        corpse = self._corpses.pop(id, None)
        if corpse is None:
            return False
        corpse.ragdoll.remove()
        self.budget.release(corpse.ragdoll)
        figure = corpse.figure
        figure.ragdoll = None
        if corpse.crowd is not None:
            figure.member = corpse.crowd.add(figure.model)
            figure.crowd = corpse.crowd
        return True

    def end_all(self, ids: Iterable[str]) -> None:
        """End the corpses of ``ids``: those who respawned this tick."""
        for id in ids:
            self.end(id)

    def clear(self) -> None:
        """End every corpse, as a match ending does."""
        self.end_all(list(self._corpses))

    def describe(self) -> dict[str, Any]:
        """What this holds, as rows for the developer overlay."""
        return {'corpses': len(self._corpses), 'ragdolls': self.simulated,
                'limit': self.limit}

    # -- building -----------------------------------------------------------
    @staticmethod
    def _build(figure: Any) -> Any:
        """What figures sharing one skeleton share: the build's name, or the figure itself."""
        return getattr(figure, 'build', None) or figure

    def _rig_for(self, figure: Any) -> Any:
        """The ragdoll rig of ``figure``'s build, built once; None where it has none."""
        key = self._build(figure)
        if key not in self._rigs:
            try:
                self._rigs[key] = RagdollRig.from_model(figure.model, mass=80.0)
            except ValueError:
                log.info('%s has no humanoid skeleton; its bodies play their death clip', key)
                self._rigs[key] = None
        return self._rigs[key]
