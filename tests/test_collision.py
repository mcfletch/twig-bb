"""The map as something a shot, a footstep and a line of sight all meet.

One static mesh, and — the part these tests are about — a way back from the
triangle a ray reports to the surface that triangle came from.  Without it an
impact on marble and an impact on a grating are the same puff of dust.
"""

from __future__ import annotations

import numpy as np

from OpenGLContext.physics.proxy import Proxy
from OpenGLContext.physics.service import Physics
from OpenGLContext.physics.types import Hit
from OpenGLContext.testing import physics as physicstesting
from physicsupport import body_count

from twig_bb import collision
from twig_bb.surfaces import SurfaceStyle
from twig_bb.worldgeometry import GeometryBuilder, SurfaceIndex


def _quad(x: float, style: SurfaceStyle):
    """One square wall standing across the x axis, in map coordinates."""
    e = 400.0
    positions = np.array([(x, -e, -e), (x, -e, e), (x, e, e), (x, e, -e)], 'f')
    normals = np.tile(np.array([1, 0, 0], 'f'), (4, 1))
    uv = np.array([(0, 0), (1, 0), (1, 1), (0, 1)], 'f')
    return (style, positions, normals, uv, np.array([0, 1, 2, 0, 2, 3], np.uint32))


def _two_walls():
    """A world geometry of two differently-surfaced walls."""
    builder = GeometryBuilder()
    for x, name in ((200.0, 'stone'), (400.0, 'metal')):
        style, positions, normals, uv, indices = _quad(x, SurfaceStyle(name=name))
        builder.add_surface(style, -1, positions, normals, uv, uv, indices)
    return builder.build()


class TestBuildingItFromAMap:

    def test_a_map_with_solid_geometry_becomes_a_world(self):
        built = collision.from_geometry(_two_walls())
        assert isinstance(built.physics, Physics)
        assert physicstesting.holds(built.physics, built.body)
        assert body_count(built.physics) == 1

    def test_a_map_is_added_to_the_physics_it_is_given(self):
        physics = collision.standalone()
        built = collision.from_geometry(_two_walls(), physics)
        assert built.physics is physics
        assert physics.raycast((0, 0, 0), (1, 0, 0)).body is built.body

    def test_the_map_is_one_static_body(self):
        built = collision.from_geometry(_two_walls())
        assert built.body.kind == 'static'

    def test_a_map_taken_away_is_no_longer_met(self):
        built = collision.from_geometry(_two_walls())
        built.close()
        assert built.physics.raycast((0, 0, 0), (1, 0, 0)) is None

    def test_a_map_with_nothing_solid_has_no_collision_at_all(self):
        builder = GeometryBuilder()
        style, positions, normals, uv, indices = _quad(
            200.0, SurfaceStyle(name='fx', solid=False))
        builder.add_surface(style, -1, positions, normals, uv, uv, indices)
        assert collision.from_geometry(builder.build()) is None

    def test_the_index_matches_the_mesh_that_was_staged(self):
        built = collision.from_geometry(_two_walls())
        proxy = built.body.proxy
        assert proxy.kind == 'trimesh'
        assert len(built.surfaces) == len(np.asarray(proxy.params['indices']).reshape((-1, 3)))


class TestWhatASurfaceAHitMet:

    def _cast(self, built, origin, direction):
        return built.physics.raycast(origin, direction)

    def test_a_hit_reports_the_surface_of_the_wall_it_met(self):
        built = collision.from_geometry(_two_walls())
        hit = self._cast(built, (0, 0, 0), (1, 0, 0))
        assert built.style_at(hit).name == 'stone'

    def test_a_hit_on_the_further_wall_reports_the_other_surface(self):
        """The index is not merely returning its first entry."""
        built = collision.from_geometry(_two_walls())
        # Started past the near wall, so the far one is what is met.
        hit = self._cast(built, (300 * 0.0254 + 0.1, 0, 0), (1, 0, 0))
        assert built.style_at(hit).name == 'metal'

    def test_a_hit_on_another_body_has_no_surface(self):
        """A staged combatant capsule is not part of the level."""
        built = collision.from_geometry(_two_walls())
        other = built.physics.add_kinematic(None, Proxy.sphere(0.5), translation=(1.0, 0.0, 0.0))
        hit = self._cast(built, (0, 0, 0), (1, 0, 0))
        assert hit.body is other
        assert built.style_at(hit) is None

    def test_nothing_hit_has_no_surface(self):
        built = collision.from_geometry(_two_walls())
        assert built.style_at(None) is None


class TestTheRecordItself:

    def record(self):
        physics = collision.standalone()
        body = physics.add_static(None, Proxy.sphere(0.5))
        return body, collision.MapCollision(
            physics=physics, body=body,
            surfaces=SurfaceIndex(ends=np.array([2]),
                                  styles=(SurfaceStyle(name='stone'),)))

    def test_it_reports_no_surface_for_a_triangle_outside_the_mesh(self):
        body, built = self.record()
        assert built.style_at(Hit(body=body, point=np.zeros(3), normal=np.zeros(3),
                                  distance=1.0, triangle=9)) is None

    def test_a_triangle_inside_the_mesh_names_its_surface(self):
        body, built = self.record()
        assert built.style_at(Hit(body=body, point=np.zeros(3), normal=np.zeros(3),
                                  distance=1.0, triangle=1)).name == 'stone'

    def test_a_shape_with_no_triangles_has_no_surface(self):
        """A sphere is a surface without parts; there is nothing to name."""
        body, built = self.record()
        assert built.style_at(Hit(body=body, point=np.zeros(3), normal=np.zeros(3),
                                  distance=1.0, triangle=-1)) is None
