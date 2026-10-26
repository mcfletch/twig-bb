"""A body for everybody the rules move, so nobody walks through a wall.

Everyone in a match walks in **the player's own capsule**: the same
move-and-slide, the same step height, the same slopes, the same ground snap.
An opponent climbs a step because the controller does, slides along a wall it
meets at an angle because the controller does, and falls off a ledge because
the controller does — so anywhere a player can go one can follow, and the only
difference between them is the pace.

A capsule is what makes that true and a ray probe is not. A probe is a line and
a level is not: a line misses the corner, the thin brush and the riser it was
not aimed at, it says nothing about what is *under* a body, and something
pushing a body out of geometry while its heading pushes it back in resolves at
frame rate into a shudder. :meth:`Walkers.place` goes through
:meth:`~omi_physics.character.CharacterController.safe_bind`, so a body put
where a level's geometry is gets dug back out of it.

Each walker is a :class:`~OpenGLContext.physics.character.Character` of the
physics service, so a shot meets it as a body.  The rules *steer* a walker once
a frame, from ``OnIdle``; the service's physics frame, which runs after
``OnIdle``, steps it at the world's fixed rate with the latest steer, as it
steps the player.  What the rules read back is where the latest step put it.

Walkers walk through one another: each is made in the pass group
:data:`PASS_GROUP`, so two bots meeting in a corridor one body wide pass rather
than wedge.  The player's character is in no group, so the player blocks a
walker and a walker blocks the player.

The player's own capsule is *not* one of these. It is driven by a person
through the navigation platform, and giving it a second owner here would be two
things writing one position. What this owns is everybody the rules move.
"""

from __future__ import annotations

import logging
from typing import Any, Optional
from collections.abc import Iterator

import numpy as np
from numpy.typing import ArrayLike

from omi_physics.character import CharacterController
from OpenGLContext.physics.character import Character

from . import hitboxes

log = logging.getLogger(__name__)

__all__ = ['PASS_GROUP', 'Walkers']

#: The pass group every walker is made in, so the walkers walk through one another.
PASS_GROUP = 'walkers'

#: Which way is up, once.
UP = np.array([0.0, 1.0, 0.0])


class Walkers:
    """One character per combatant the rules move, by id.

    Made lazily: a bot gets a body the first time it is asked to move, seated
    out of whatever geometry it was placed in.  That is deliberate — a match is
    built before there is a physics world to put anybody in, and a table that
    had to be filled in at exactly the right moment is a table that will be
    empty at the wrong one.
    """

    def __init__(self, physics: Any, capabilities: Any,
                 gravity: float = 9.81) -> None:
        self.physics = physics
        #: The proportions and speeds every walker shares.  The player's own,
        #: because a bot that could not go where the player can is a bot that
        #: reads as broken rather than as different.
        self.capabilities = capabilities
        self.gravity = float(gravity)
        self._walkers: dict[str, Character] = {}

    def __len__(self) -> int:
        return len(self._walkers)

    def __contains__(self, id: str) -> bool:
        return id in self._walkers

    def __iter__(self) -> Iterator[str]:
        return iter(self._walkers)

    def of(self, id: str) -> Optional[CharacterController]:
        """The controller walking as ``id``, or None if there is not one yet."""
        walker = self._walkers.get(id)
        return None if walker is None else walker.controller

    def drawn(self, id: str) -> Optional[np.ndarray]:
        """Where the frame draws ``id``'s feet, between its last two steps; None without a body."""
        walker = self._walkers.get(id)
        return None if walker is None else walker.drawn_position

    def place(self, id: str, feet: ArrayLike) -> CharacterController:
        """Put ``id`` in the world standing at ``feet``, out of any geometry.

        Through ``safe_bind``, which depenetrates and then snaps onto the floor
        below: a spawn point that is a little inside a wall, or a little under
        the floor, is a level-authoring fact rather than an error, and this is
        the same thing that keeps the player's own camera out of the ground.

        **From a step height up, and dropped.**  Depenetration answers "which
        way is out" by how deep each contact is, and a capsule whose feet are
        under a thick floor is deepest through the *top*, so resolving it puts
        it under the level rather than on it.  Starting a little above and
        snapping down never has to make that choice: a spawn point is a place
        to *stand*, and standing means on top of the floor rather than in it.
        The lift is the step height because that is already this game's
        statement of how far a body may be off the ground and still be
        walking; anything buried deeper than that falls, which the kill floor
        turns into a respawn rather than into a body vibrating for ever.

        Replaces whatever was walking as ``id``, so a respawn is a fresh body
        rather than the old one teleported with its fall speed intact.
        """
        lifted = np.asarray(feet, dtype='d')[:3] + UP * self.capabilities.stepHeight
        self.forget(id)
        walker = self.physics.add_character(
            capabilities=self.capabilities, gravity=self.gravity, position=lifted,
            pass_group=PASS_GROUP)
        if not walker.teleport(lifted):    # pragma: no cover - no map does it
            # Somewhere with no clear space at all, which no level presents:
            # depenetration walks a capsule out of anything a map is made of.
            # Said out loud rather than left silent, because the alternative
            # symptom is a bot that simply stands still for ever.
            log.warning('%s was placed with no clear space at %s', id, lifted)
        self._walkers[id] = walker
        hitboxes.Hitboxes.of(self.physics).adopt(id, walker)
        return walker.controller

    def forget(self, id: str) -> None:
        """Take somebody's body out of the world.  A match ending, a bot removed."""
        walker = self._walkers.pop(id, None)
        if walker is not None:
            hitboxes.Hitboxes.of(self.physics).release(id)
            walker.remove()

    def clear(self) -> None:
        """Take everybody's body out of the world.  A match ending, a map unloading."""
        for id in list(self._walkers):
            self.forget(id)

    def steer(self, id: str, feet: ArrayLike,
              heading: Optional[ArrayLike]) -> np.ndarray:
        """Set ``id`` walking along ``heading``; returns where they stand now.

        A body is placed at ``feet`` the first time ``id`` is steered.  The
        physics frame moves them; what is returned is where the latest step
        put them, before this steer has moved them at all.

        ``heading`` of None is standing still, which is *not* the same as not
        being stepped: gravity, a slope and whatever a burst threw them with
        all still apply, and a bot standing at the top of a ramp should slide
        down it rather than hang there.
        """
        if id not in self._walkers:
            self.place(id, feet)
        walker = self._walkers[id]
        walker.set_move(np.zeros(3) if heading is None
                        else np.asarray(heading, dtype='d'))
        return walker.position

    def stop(self, id: str) -> None:
        """Have ``id`` stand still from the next step; nothing if they have no body.

        For somebody the rules no longer steer, such as a bot that has died:
        the physics frame goes on stepping every walker, and without this one
        would go on walking with the last heading it was given.
        """
        walker = self._walkers.get(id)
        if walker is not None:
            walker.set_move(np.zeros(3))

    def halt(self) -> None:
        """Have every walker stand still from the next step, while the rules are not run."""
        for id in self._walkers:
            self.stop(id)

    def shove(self, id: str, velocity: ArrayLike) -> bool:
        """Throw somebody, in metres per second; False if they have no body.

        The controller's own impulse, which is what a jump pad uses and what
        the player takes a rocket with — so a bot is blown off a ledge by the
        same machinery, in all three axes rather than only the horizontal.
        """
        walker = self._walkers.get(id)
        if walker is None:
            return False
        walker.apply_impulse(np.asarray(velocity, dtype='d'))
        return True

    def describe(self) -> dict[str, Any]:
        """What this is holding, as rows for the developer overlay."""
        stuck = sum(1 for walker in self._walkers.values() if walker.controller.stuck)
        return {'walkers': len(self._walkers), 'stuck': stuck}
