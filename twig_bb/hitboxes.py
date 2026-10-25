"""The body each combatant is in the physics, which a shot, a sight line and a rocket meet.

A shot has to be able to meet a person, so a person is a body in the same
:class:`~OpenGLContext.physics.service.Physics` the map is in.  A combatant that
walks is met as its :class:`~OpenGLContext.physics.character.Character`'s body,
which the physics already places where the walker stands.  Anybody else is a
capsule of the walkers' own proportions, placed where the match says they are
each time they are staged, so what you can hit is what can walk.

What a cast passes through is a list of bodies: the shooter, the dead, and
characters nobody has claimed.  A sight line passes through every person, since
people do not block anybody's view of anybody else.
"""

from __future__ import annotations

import weakref
from typing import Any, ClassVar, Optional

import numpy as np
from OpenGLContext.physics.body import Body
from OpenGLContext.physics.character import Character
from OpenGLContext.physics.proxy import Proxy
from OpenGLContext.physics.service import Physics

from . import avatar

__all__ = ['HEIGHT', 'RADIUS', 'Hitboxes', 'Staged']

#: The capsule a combatant without a character is met as: the walkers' own.
HEIGHT = avatar.HEIGHT
RADIUS = avatar.RADIUS

_UP = np.array([0.0, 1.0, 0.0])


class Staged(dict):
    """``{body: combatant id}`` for the combatants a cast may meet.

    :attr:`ignore` lists the bodies of everybody else, which is what the cast
    passes through.
    """

    def __init__(self, bodies: dict[Body, str], ignore: list[Body]) -> None:
        super().__init__(bodies)
        self.ignore = ignore


class Hitboxes:
    """The bodies of one physics service's combatants, by id."""

    #: One for each physics service, gone with it.
    _of: ClassVar[weakref.WeakKeyDictionary[Physics, Hitboxes]] = weakref.WeakKeyDictionary()

    def __init__(self, physics: Physics) -> None:
        self.physics = physics
        self._characters: dict[str, Character] = {}
        self._capsules: dict[str, Body] = {}
        #: Where each capsule was last placed, so a combatant who has not moved costs no command.
        self._placed: dict[str, np.ndarray] = {}
        self._shape = Proxy.capsule(max(HEIGHT - 2.0 * RADIUS, 1e-3), RADIUS)

    @classmethod
    def of(cls, physics: Physics) -> Hitboxes:
        """The hitboxes of ``physics``, made on first use."""
        found = cls._of.get(physics)
        if found is None:
            found = cls._of[physics] = cls(physics)
        return found

    # -- who is which body ----------------------------------------------------
    def adopt(self, id: str, character: Character) -> None:
        """Meet ``id`` as ``character``'s body from now on, in place of a capsule."""
        self._drop_capsule(id)
        self._characters[id] = character

    def release(self, id: str) -> None:
        """Meet ``id`` as a capsule again."""
        self._characters.pop(id, None)

    def _drop_capsule(self, id: str) -> None:
        capsule = self._capsules.pop(id, None)
        self._placed.pop(id, None)
        if capsule is not None:
            capsule.remove()

    def _capsule(self, id: str, feet: np.ndarray) -> Body:
        """A capsule standing at ``feet`` for ``id``."""
        centre = feet + _UP * (HEIGHT * 0.5)
        body = self._capsules.get(id)
        if body is None:
            body = self._capsules[id] = self.physics.add_kinematic(
                None, self._shape, translation=tuple(centre))
        elif not np.array_equal(self._placed[id], centre):
            body.set_transform(tuple(centre))
        self._placed[id] = centre
        return body

    # -- staging --------------------------------------------------------------
    def stage(self, arena: Any, without: str = '') -> Staged:
        """The bodies of every living combatant in ``arena`` but ``without``.

        Capsules are placed where the match has their combatants now; a
        combatant the match no longer has loses theirs.
        """
        ids = arena.ids()
        for gone in [id for id in self._capsules if id not in ids]:
            self._drop_capsule(gone)
        bodies: dict[Body, str] = {}
        for id in ids:
            one = arena.combatant(id)
            if id == without or one is None or not one.alive:
                continue
            character = self._characters.get(id)
            if character is not None:
                bodies[character.body] = id
            else:
                bodies[self._capsule(id, np.asarray(one.position, dtype='d'))] = id
        return Staged(bodies, [body for body in self.everybody() if body not in bodies])

    def everybody(self) -> list[Body]:
        """Every body that is a person: capsules, adopted characters and any other character."""
        found = [character.body for character in self._characters.values()]
        found.extend(self._capsules.values())
        known = set(found)
        found.extend(character.body for character in self.physics.characters
                     if character.body not in known)
        return found


def staged(physics: Physics, arena: Any, without: Optional[str] = None) -> Staged:
    """The bodies of the living combatants of ``arena`` in ``physics``, but ``without``."""
    return Hitboxes.of(physics).stage(arena, without or '')
