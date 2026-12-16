from pathlib import Path
from math import pi
from struct import unpack

import bpy
from bpy_extras import anim_utils

# Use package imports with fallback when scripts/ is directly on sys.path.
try:
    from .cat import Catcat, CTY_ANIM
    from .model import Animh
    from .cathash import bhashlist, load_bhashes
except ImportError:
    from cat import Catcat, CTY_ANIM
    from model import Animh
    from cathash import bhashlist, load_bhashes

load_bhashes()  # Ensure bone hash table is populated.

TFRM_LOC_X = 0
TRFM_LOC_Y = 1
TRFM_LOC_Z = 2
TRFM_ROT_X = 3
TRFM_ROT_Y = 4
TRFM_ROT_Z = 5
TRFM_SCA_X = 6
TRFM_SCA_Y = 7
TRFM_SCA_Z = 8

# Map the 9 tmo1 transform tracks to Blender pose-bone RNA paths and axis indices.
_CURVE_TARGETS = (
    ('location', 0),
    ('location', 1),
    ('location', 2),
    ('rotation_euler', 0),
    ('rotation_euler', 1),
    ('rotation_euler', 2),
    ('scale', 0),
    ('scale', 1),
    ('scale', 2),
)


def create_slotted_action(name: str, target_obj: bpy.types.Object | None = None):
    """Create a Blender 5.1 Slotted Action + channelbag for an Armature/Object."""
    action = bpy.data.actions.new(name=name)
    slot_name = target_obj.name if target_obj is not None else name
    slot = action.slots.new(id_type='OBJECT', name=slot_name)
    channelbag = anim_utils.action_ensure_channelbag_for_slot(action, slot)
    return action, slot, channelbag


def assign_slotted_action(target_obj: bpy.types.Object, action: bpy.types.Action, slot) -> None:
    """Assign a Slotted Action and bind action_slot safely on Blender 5.1."""
    anim_data = target_obj.animation_data or target_obj.animation_data_create()
    anim_data.action = action
    # Blender 5.1.1: assigning action_slot when already auto-bound can crash;
    # only update when unbound or pointing to a different slot.
    if anim_data.action_slot != slot:
        if anim_data.action_slot is not None:
            anim_data.action_slot_handle = slot.handle
        else:
            anim_data.action_slot = slot


def read_anim(
    f,
    obj_name,
    coll_name,
    offset,
    *,
    action_prefix: str = "",
    target_armature: bpy.types.Object | None = None,
    block_len: int | None = None,
):
    print('---===', obj_name, '===---')
    print(obj_name, coll_name, hex(offset))

    action_name = f"{action_prefix}{obj_name}" if action_prefix else obj_name
    entry = {
        'name': obj_name,
        'action_name': action_name,
        'valid': False,
        'error': None,
        'header_notes': [],
        'magic': None,
        'type1': None,
        'type2': None,
        'keyfr_len': None,
        'frm_cnt': 0,
        'bone_cnt': 0,
        'fcurv_cnt': 0,
        'fcurve_count': 0,
        'keyframe_count': 0,
        'action': None,
        'slot': None,
    }

    header = Animh(f, offset)
    entry['magic'] = getattr(header, 'magic', None)
    if not header.valid:
        entry['error'] = f"Invalid tmo1 header magic: {entry['magic']!r}"
        return entry

    entry['type1'] = header.type1
    entry['type2'] = header.type2
    entry['keyfr_len'] = header.keyfr_len
    entry['frm_cnt'] = header.frm_cnt
    entry['bone_cnt'] = header.bone_cnt
    entry['fcurv_cnt'] = header.fcurv_cnt

    if header.ainfo_cnt != 1 or any(v != 0 for v in header.extra_hdr):
        entry['header_notes'].append(
            f"extra_hdr ainfo_cnt={header.ainfo_cnt} u20_30={[hex(v) for v in header.extra_hdr]}"
        )
    if header.fcurv_cnt != header.bone_cnt * 9:
        entry['header_notes'].append(
            f"fcurv_cnt={header.fcurv_cnt} != bone_cnt*9 ({header.bone_cnt * 9})"
        )

    curvs = []
    # read bones list
    print('-read bones in use-')
    f.seek(offset + header.bonel_adr, 0)
    for _ in range(header.bone_cnt):
        gcur = {'hsh': unpack('<I', f.read(4))[0], 'fcurvs': []}
        curvs.append(gcur)

    # read curves info for each bone (clamped if fcurv_cnt < bone_cnt * 9)
    print('-read curves for bones-')
    f.seek(offset + header.fcurv_adr, 0)
    curve_groups = min(len(curvs), header.fcurv_cnt // 9)
    for idx in range(curve_groups):
        fc = curvs[idx]['fcurvs']
        for _ in range(9):
            find, fstr, fcnt, ffin = unpack('<IIII', f.read(16))
            trfm = {'ind': find, 'str': fstr, 'cnt': fcnt, 'fin': ffin, 'kf': []}
            fc.append(trfm)

    # read keyframes info
    print('-read bones keyframes-')
    total_keyframes = 0
    for idx in range(curve_groups):
        fc = curvs[idx]['fcurvs']
        for i in range(9):
            gi = fc[i]
            if gi['cnt'] == 0:
                continue
            rel_start = header.keyfr_adr + gi['ind'] * header.keyfr_len
            rel_end = rel_start + gi['cnt'] * header.keyfr_len
            if block_len is not None and rel_end > block_len:
                entry['error'] = (
                    f"Keyframe range out of bounds: {hex(rel_end)} > block_len {hex(block_len)}"
                )
                return entry
            f.seek(offset + rel_start, 0)
            for _ in range(gi['cnt']):
                if header.keyfr_len == 0x4:
                    ki, kv = unpack('<Hh', f.read(4))
                    kind = float(ki)
                    kval = float(kv) / 32768 * pi
                    # FIXME: check needed in scale — 4-byte scale tracks are stored at 1/100 scale.
                    if 5 < i < 9:
                        kval *= 100
                else:  # 0x8
                    ki, _b1, _b2, kv = unpack('<Hbbf', f.read(8))
                    kind = float(ki)
                    kval = kv
                gi['kf'].append((kind, kval))
                total_keyframes += 1
    print('--------------parsing done---------------')

    print('-----------building animation -----------')
    # Blender 5.0+ Slotted Actions replace action.fcurves / action.groups / action.id_root.
    act, slot, channelbag = create_slotted_action(action_name, target_armature)
    fcurve_count = 0

    for idx in range(curve_groups):
        g = curvs[idx]
        if g['hsh'] in bhashlist:
            bonehash = bhashlist[g['hsh']]
        else:
            bonehash = hex(g['hsh'])

        for i in range(9):
            flst = g['fcurvs'][i]
            if flst['cnt'] == 0:  # skip empty list
                continue

            prop_name, axis = _CURVE_TARGETS[i]
            data_path = f'pose.bones["{bonehash}"].{prop_name}'
            fc = channelbag.fcurves.new(data_path=data_path, index=axis, group_name=bonehash)

            # Bulk-load (frame, value) pairs via foreach_set as required for Blender 5.1 channelbags.
            kf_pairs = flst['kf']
            flat_co = []
            for fr, val in kf_pairs:
                flat_co.append(fr)
                flat_co.append(val)
            fc.keyframe_points.add(len(kf_pairs))
            fc.keyframe_points.foreach_set("co", flat_co)
            fc.update()
            fcurve_count += 1

    if target_armature is not None:
        assign_slotted_action(target_armature, act, slot)

    entry['valid'] = True
    entry['fcurve_count'] = fcurve_count
    entry['keyframe_count'] = total_keyframes
    entry['action'] = act
    entry['slot'] = slot
    print('-------------building done---------------')
    return entry


# recursion
def search_anim(cat, coll_name, *, action_prefix: str = "", target_armature=None):
    results = []
    for itm in cat.items:
        if type(itm) == Catcat:
            results.extend(
                search_anim(
                    itm,
                    coll_name,
                    action_prefix=action_prefix,
                    target_armature=target_armature,
                )
            )
        elif itm.ftype == CTY_ANIM:
            try:
                res = read_anim(
                    itm.f,
                    itm.name,
                    coll_name,
                    itm.pos,
                    action_prefix=action_prefix,
                    target_armature=target_armature,
                    block_len=itm.l,
                )
            except Exception as exc:
                res = {
                    'name': itm.name,
                    'action_name': f"{action_prefix}{itm.name}" if action_prefix else itm.name,
                    'valid': False,
                    'error': str(exc),
                    'header_notes': [],
                    'magic': None,
                    'type1': None,
                    'type2': None,
                    'keyfr_len': None,
                    'frm_cnt': 0,
                    'bone_cnt': 0,
                    'fcurv_cnt': 0,
                    'fcurve_count': 0,
                    'keyframe_count': 0,
                    'action': None,
                    'slot': None,
                }
            results.append(res)
    return results


def main(fn, *, action_prefix: str = "", target_armature=None):
    # Use pathlib.Path instead of os.path for Windows compatibility.
    path = Path(fn)
    coll_name = path.stem

    with path.open('rb') as f:
        print('')
        print('>>>>>>>>>>>>parsing', path, '<<<<<<<<<<<<<')
        cat = Catcat(f, motion_only=True)
        print('extracting animations ---------------------')
        search_anim(cat, coll_name, action_prefix=action_prefix, target_armature=target_armature)

    return {'FINISHED'}
