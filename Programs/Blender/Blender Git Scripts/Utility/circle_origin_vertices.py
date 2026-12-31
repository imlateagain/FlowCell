# Description: Set each selected mesh object's origin to the center of its largest reliably detected circle.
import bpy
import numpy as np
from mathutils import Matrix, Vector


def _circle_from_three(a, b, c):
    u, v = b - a, c - a
    normal = np.cross(u, v)
    nn = float(normal @ normal)
    if nn < 1e-16:
        return None
    center = a + (np.cross(v, normal) * float(u @ u) + np.cross(normal, u) * float(v @ v)) / (2 * nn)
    return center, normal / np.sqrt(nn), float(np.linalg.norm(center - a))


def _largest_circle(points):
    points = np.unique(np.asarray(points, dtype=np.float64), axis=0)
    if len(points) < 12:
        raise ValueError('No reliable circle found: at least 12 distinct vertices are required.')
    extent = float(np.linalg.norm(np.ptp(points, axis=0)))
    if extent <= 1e-9:
        raise ValueError('No reliable circle found in the mesh.')
    tolerance = extent * 0.00001
    rng = np.random.default_rng(745329)
    best = None
    for _ in range(9000):
        circle = _circle_from_three(*points[rng.choice(len(points), 3, replace=False)])
        if circle is None:
            continue
        center, normal, radius = circle
        if radius < extent * 0.02 or radius > extent * 0.75 or (best and radius < best['radius'] * 0.995):
            continue
        diff = points - center
        height = diff @ normal
        distances = np.sqrt(np.maximum(0, np.einsum('ij,ij->i', diff, diff) - height * height))
        mask = (np.abs(height) <= tolerance) & (np.abs(distances - radius) <= tolerance)
        selected = points[mask]
        if len(selected) < 32:
            continue
        # A full circle must surround its center, rather than merely matching a short arc.
        centered = selected - center
        axis = centered[0] / np.linalg.norm(centered[0])
        other = np.cross(normal, axis)
        angles = np.sort(np.mod(np.arctan2(centered @ other, centered @ axis), 2 * np.pi))
        largest_gap = float(np.max(np.diff(np.r_[angles, angles[0] + 2 * np.pi])))
        if largest_gap > np.pi / 2:
            continue
        # Fit a plane and least-squares circle to all supported vertices.
        mean = selected.mean(axis=0)
        _, _, vh = np.linalg.svd(selected - mean, full_matrices=False)
        x, y, n = vh
        coords = np.column_stack(((selected - mean) @ x, (selected - mean) @ y))
        design = np.column_stack((2 * coords[:, 0], 2 * coords[:, 1], np.ones(len(coords))))
        sol = np.linalg.lstsq(design, np.sum(coords * coords, axis=1), rcond=None)[0]
        fitted_center = mean + x * sol[0] + y * sol[1]
        fitted_radius = float(np.sqrt(max(0.0, sol[2] + sol[0] ** 2 + sol[1] ** 2)))
        residual = np.abs(np.linalg.norm(coords - sol[:2], axis=1) - fitted_radius)
        if max(residual) > tolerance * 1.5 or max(abs((selected - mean) @ n)) > tolerance * 1.5:
            continue
        if best is None or fitted_radius > best['radius']:
            best = {'center': fitted_center, 'normal': n, 'radius': fitted_radius, 'vertices': len(selected)}
    if best is None:
        raise ValueError('No reliable circle found. The object was not changed.')
    return best


def run_flowcell_action(context=None, data=None):
    context = context or bpy.context
    if context.mode != 'OBJECT':
        raise ValueError('Use Circle Origin Vertices in Object Mode.')
    objects = list(context.selected_objects)
    if not objects:
        raise ValueError('Select at least one mesh object.')
    plans = []
    for obj in objects:
        if obj.type != 'MESH' or obj.data.users != 1 or obj.parent or obj.children or obj.constraints or obj.modifiers or obj.data.shape_keys:
            raise ValueError(f'{obj.name}: this action requires an independent mesh without modifiers, constraints, shape keys, children, or linked mesh data. No objects were changed.')
        if abs(obj.matrix_world.determinant()) < 1e-12:
            raise ValueError(f'{obj.name}: object transform is singular. No objects were changed.')
        points = np.asarray([list(obj.matrix_world @ vertex.co) for vertex in obj.data.vertices])
        circle = _largest_circle(points)
        origin = np.asarray(obj.matrix_world.translation[:])
        # A circular edge has no unique height for an extruded ring: retain the origin's axial position.
        center = circle['center'] + circle['normal'] * np.dot(origin - circle['center'], circle['normal'])
        target = Vector(center.tolist())
        local_delta = obj.matrix_world.inverted().to_3x3() @ (target - obj.matrix_world.translation)
        plans.append((obj, target, local_delta, circle))
    for obj, target, local_delta, circle in plans:
        obj.data.transform(Matrix.Translation(-local_delta))
        obj.matrix_world.translation = target
        obj.data.update()
    context.view_layer.update()
    return {'status': 'FINISHED', 'changed': len(plans), 'message': 'Set origin to the largest detected circle: ' + ', '.join(obj.name for obj, _, _, _ in plans)}
