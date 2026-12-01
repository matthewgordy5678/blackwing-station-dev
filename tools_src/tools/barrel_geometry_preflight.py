"""Read-only geometry diagnostics for Blackwing's offline barrel stream writer."""
import math


def audit_surface(positions, indices, source_normals_present):
    """Report exact zero area in source coordinates, without changing any vertex."""
    zero = []
    for offset in range(0, len(indices), 3):
        a, b, c = (positions[i] for i in indices[offset:offset+3])
        u = tuple(y-x for x,y in zip(a,b))
        v = tuple(y-x for x,y in zip(a,c))
        cross = tuple(u[j]*v[k]-u[k]*v[j] for j,k in ((1,2),(2,0),(0,1)))
        if not all(math.isfinite(x) for x in cross):
            raise ValueError('Non-finite triangle cross product')
        if cross == (0.0,0.0,0.0):
            zero.append(offset//3)
    return {'source_normals_present': source_normals_present, 'zero_area_triangles': len(zero),
            'zero_area_triangle_indices': zero}


def warnings_for(manifest):
    lines = []
    for surface in manifest['surfaces']:
        audit = surface['geometry_preflight']
        warnings = []
        if not audit['source_normals_present']:
            warnings.append('no source normals')
        if audit['zero_area_triangles']:
            warnings.append(f"{audit['zero_area_triangles']} zero-area triangles retained")
        if warnings:
            lines.append(f"{surface['material']}: {'; '.join(warnings)}")
    return lines
