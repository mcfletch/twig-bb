"""The map as one thing a footstep, a shot and a line of sight all meet.

A level's drawn geometry and the geometry it is *solid* in are the same
triangles read two ways, and this is the second reading: one static trimesh
body in a :class:`~OpenGLContext.physics.service.Physics`, which is what the
characters walk on and what :mod:`twig_bb.combat` casts against.

**It carries what each of those triangles is made of.**  A ray cast reports the
triangle it met, and on its own that is a number; paired with the
:class:`~twig_bb.worldgeometry.SurfaceIndex` built from the same batches in
the same order, it is the surface — which is what lets an impact on metal spark
where one on stone puffs, and what an impact sound is chosen by.  The two are
built together and kept together for exactly that reason: a mesh and an index
that can be handed around separately are a mesh and an index that will one day
describe different maps.

The only dynamic bodies are the corpses' ragdoll bones, so the physics has no
worker thread and no scenery colliders: :func:`definition` is the
configuration a context declares, and :func:`standalone` is the same service
without a context, which is what a test or a tool steps by hand.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any, Optional

from OpenGLContext.physics.body import Body
from OpenGLContext.physics.proxy import Proxy
from OpenGLContext.physics.service import Physics
from OpenGLContext.physics.settings import PhysicsDefinition

from .frameclock import FrameClock
from .surfaces import SurfaceStyle
from .worldgeometry import SurfaceIndex

log = logging.getLogger(__name__)

__all__ = ['GRAVITY', 'STEP_HZ', 'MapCollision', 'definition', 'from_geometry', 'from_map',
           'standalone']

#: Metres per second squared, downwards.  The world's gravity rather than the
#: map's: a map states its own in :mod:`twig_bb.maploader` and the
#: navigator applies it, while the physics world only has to be built with
#: something sane for anything simulated in it directly.
GRAVITY = 9.81

#: Steps a second of the physics world, and so of every character in it: the
#: physics frame steps the player and the walkers once for each of the world's
#: fixed steps, so a walk or a jump traces the same path at any frame rate.
#: The shots, sight lines and push volumes are queries and take no steps.
STEP_HZ = 60.0


def definition() -> PhysicsDefinition:
    """The physics a context for this game declares.

    Inline, so the world is stepped in the frame hook with no thread to order
    against; ``colliders='none'`` because the map is added by
    :func:`from_geometry` and nothing else in the scene is solid.  The
    world's step carries the characters' stand-ins, the push volumes and the
    corpses' ragdolls (:mod:`twig_bb.corpses`), at the rate the characters
    walk at, :data:`STEP_HZ`.  A
    frame takes at most :attr:`FrameClock.MAX_STEP` seconds of steps, the
    longest step the rules' clock gives, so the characters and the rules lose
    the same time to a slow frame.
    """
    return PhysicsDefinition(mode='inline', colliders='none', tickHz=STEP_HZ,
                             maxCatchUp=FrameClock.MAX_STEP,
                             gravity=(0.0, -GRAVITY, 0.0))


def standalone() -> Physics:
    """A physics service with no context, to step by hand and to close when finished."""
    return Physics(definition())


@dataclass(frozen=True)
class MapCollision:
    """A map's physics, the body holding it, and its surfaces."""

    #: The physics service.  It holds the map and the walkers' bodies; the
    #: people a shot can meet are bodies in it too (see :mod:`twig_bb.hitboxes`).
    physics: Physics
    #: The static body that is the map.
    body: Body
    #: What each triangle of that body is made of.
    surfaces: SurfaceIndex

    def style_at(self, hit: Any) -> Optional[SurfaceStyle]:
        """The surface a ray hit met, or None if it did not meet the map.

        None covers all three ways there is no answer — no hit at all, a hit on
        something other than the level, and a hit on a shape that has no
        triangles to name.  Every caller does the same thing with each: falls
        back to a plain effect.
        """
        if hit is None or hit.body is not self.body:
            return None
        return self.surfaces.style_at(hit.triangle)

    def close(self) -> None:
        """Take the map out of the physics it was added to."""
        self.body.remove()


def from_map(loaded: Any, physics: Optional[Physics] = None) -> Optional[MapCollision]:
    """The collision of a loaded map, or None if it has nothing solid."""
    return from_geometry(loaded.world, physics)


def from_geometry(geometry: Any, physics: Optional[Physics] = None) -> Optional[MapCollision]:
    """The collision of built world geometry, or None if nothing in it is solid.

    ``physics`` is the service to add the map to, a new :func:`standalone` one
    where none is given.

    None rather than an empty world, because a map with no floor cannot be
    walked in at all and the caller's answer to that is to stay in free-fly
    rather than to walk on nothing.
    """
    mesh = geometry.collision_mesh()
    if mesh is None:
        return None
    points, triangles = mesh
    if physics is None:
        physics = standalone()
    body = physics.add_static(None, Proxy.trimesh(points, triangles))
    return MapCollision(physics=physics, body=body,
                        surfaces=geometry.collision_surfaces())
