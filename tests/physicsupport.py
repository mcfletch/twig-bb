"""Physics for the tests that cast against a map: a standalone service and the shapes put in it."""

from __future__ import annotations

import numpy as np
from OpenGLContext.physics.proxy import Proxy

from twig_bb import collision

__all__ = ['body_count', 'quad', 'slab', 'world']


def world():
    """A physics service with no context, stepped by nobody."""
    return collision.standalone()


def body_count(w):
    """How many bodies ``w`` holds, after one frame has published them."""
    w.frame(1.0 / w.definition.tickHz)
    return w.counts.bodies


def quad(w, points, indices):
    """The two-triangle surface of ``points`` as a static body of ``w``."""
    return w.add_static(None, Proxy.trimesh(np.asarray(points, dtype='d'),
                                            np.asarray(indices, dtype='i')))


def slab(w, low, high):
    """A solid box of the given corners, as two triangles per face."""
    low, high = np.asarray(low, dtype='d'), np.asarray(high, dtype='d')
    points = np.array([[low[0], low[1], low[2]], [high[0], low[1], low[2]],
                       [high[0], low[1], high[2]], [low[0], low[1], high[2]],
                       [low[0], high[1], low[2]], [high[0], high[1], low[2]],
                       [high[0], high[1], high[2]], [low[0], high[1], high[2]]],
                      dtype='d')
    faces = [(0, 1, 2), (0, 2, 3), (4, 6, 5), (4, 7, 6), (0, 4, 5), (0, 5, 1),
             (1, 5, 6), (1, 6, 2), (2, 6, 7), (2, 7, 3), (3, 7, 4), (3, 4, 0)]
    return quad(w, points, faces)
