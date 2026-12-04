"""Compare named joint hierarchies; no animation or native format conversion."""
def compare_skeletons(source, target):
    def validate(joints):
        if not isinstance(joints, dict) or not joints:
            raise ValueError('Expected nonempty joint-to-parent mapping')
        for name, parent in joints.items():
            if not isinstance(name, str) or not name or (parent is not None and parent not in joints):
                raise ValueError('Invalid joint or missing parent')
            seen = {name}
            while parent is not None:
                if parent in seen:
                    raise ValueError('Joint hierarchy cycle')
                seen.add(parent)
                parent = joints[parent]
    validate(source); validate(target)
    shared = sorted(source.keys() & target.keys())
    missing = sorted(source.keys() - target.keys())
    mismatches = [name for name in shared if source[name] != target[name]]
    return {'exact_name_mapping': {name: name for name in shared}, 'missing_target_joints': missing,
            'parent_mismatches': mismatches, 'hierarchy_match': not missing and not mismatches,
            'retarget_verified': False}
