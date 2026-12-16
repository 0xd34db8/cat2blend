"""Headless Blender 5.1 verification suite for cat2blend."""

import sys
from collections import Counter
from pathlib import Path

import bpy
from bpy_extras import anim_utils

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scripts.cat2blend import import_cat_file
from scripts.anim2blend import assign_slotted_action


def reset_scene():
    bpy.ops.wm.read_factory_settings(use_empty=True)


def verify_model(filepath: str, label: str):
    print(f"\n================ VERIFYING MODEL: {label} ================")
    res = import_cat_file(filepath)
    meshes = [o for o in bpy.data.objects if o.type == 'MESH']
    armatures = [o for o in bpy.data.objects if o.type == 'ARMATURE']
    total_bones = sum(len(a.data.bones) for a in armatures)
    total_verts = sum(len(m.data.vertices) for m in meshes)
    total_polys = sum(len(m.data.polygons) for m in meshes)
    print(
        f"[MODEL] {label}: meshes={len(meshes)} armatures={len(armatures)} "
        f"bones={total_bones} verts={total_verts} polys={total_polys} "
        f"materials={len(bpy.data.materials)} images={len(bpy.data.images)}"
    )
    assert len(meshes) > 0, f"{label}: expected non-zero meshes"
    assert len(armatures) > 0, f"{label}: expected non-zero armatures"
    assert total_bones > 0, f"{label}: expected non-zero bones"
    assert total_verts > 0 and total_polys > 0, f"{label}: expected non-zero geometry"
    return res, meshes, armatures


def verify_motions(filepath: str, prefix: str, label: str, target_armature):
    print(f"\n================ VERIFYING MOTIONS: {label} ================")
    res = import_cat_file(filepath, action_prefix=prefix, motion_only=True)
    report = res['anim_report']
    actions = [a for a in bpy.data.actions if a.name.startswith(prefix)]

    assert len(actions) > 0, f"{label}: expected non-zero actions with prefix {prefix!r}"

    total_fcurves = 0
    populated_actions = 0
    zero_kf_entries = []
    failed_entries = []
    header_sigs = Counter()
    header_notes = []
    first_populated_pair = None

    for rec in report:
        sig = (rec['magic'], hex(rec['type1']) if rec['type1'] is not None else None, hex(rec['type2']) if rec['type2'] is not None else None, rec['keyfr_len'])
        header_sigs[sig] += 1
        if rec['header_notes']:
            header_notes.append((rec['name'], rec['header_notes']))
        if not rec['valid'] or rec['error']:
            failed_entries.append((rec['name'], rec['error']))
            continue
        act = rec['action']
        slot = rec['slot']
        assert act is not None and len(act.slots) > 0, f"{label}: action {rec['action_name']} missing slot"
        cb = anim_utils.action_get_channelbag_for_slot(act, slot)
        assert cb is not None, f"{label}: action {act.name} missing channelbag for slot {slot.identifier}"
        fc_cnt = len(cb.fcurves)
        total_fcurves += fc_cnt
        if fc_cnt > 0:
            populated_actions += 1
            if first_populated_pair is None:
                first_populated_pair = (act, slot)
        else:
            zero_kf_entries.append((rec['name'], hex(rec['type2']), rec['frm_cnt'], rec['bone_cnt']))

    assert total_fcurves > 0, f"{label}: expected non-zero channelbag F-curves"
    assert first_populated_pair is not None, f"{label}: expected at least one populated action"

    # Verify Slotted Action binding onto the imported armature works without crashing.
    test_act, test_slot = first_populated_pair
    assign_slotted_action(target_armature, test_act, test_slot)
    assert target_armature.animation_data.action == test_act
    assert target_armature.animation_data.action_slot == test_slot

    print(
        f"[MOTION] {label}: total_entries={len(report)} actions={len(actions)} "
        f"populated={populated_actions} zero_kf={len(zero_kf_entries)} "
        f"failed={len(failed_entries)} total_fcurves={total_fcurves}"
    )
    print(f"[MOTION] {label} header signatures: {dict(header_sigs)}")
    print(f"[MOTION] {label} bound test action {test_act.name!r} -> slot {test_slot.identifier!r} OK")
    if zero_kf_entries:
        print(f"[MOTION] {label} zero-keyframe entries ({len(zero_kf_entries)}): {zero_kf_entries}")
    if header_notes:
        print(f"[MOTION] {label} header differences ({len(header_notes)}): {header_notes}")
    if failed_entries:
        print(f"[MOTION] {label} FAILED entries ({len(failed_entries)}): {failed_entries}")

    return {
        'report': report,
        'actions': actions,
        'populated_actions': populated_actions,
        'zero_kf_entries': zero_kf_entries,
        'failed_entries': failed_entries,
        'total_fcurves': total_fcurves,
        'header_sigs': header_sigs,
        'header_notes': header_notes,
    }


def main():
    reset_scene()
    verify_model(r"A:\ART\SenranKagura\ev\model\wpn01_L.cat", "ev/model/wpn01_L.cat")

    reset_scene()
    _, _, pl_armatures = verify_model(r"A:\ART\SenranKagura\ev\model\pl01_00_L.cat", "ev/model/pl01_00_L.cat")
    target_arm = pl_armatures[0]

    ev_stats = verify_motions(
        r"A:\ART\SenranKagura\ev\motion\pl01_act.cat",
        "ev_",
        "ev/motion/pl01_act.cat",
        target_arm,
    )
    brn_stats = verify_motions(
        r"A:\ART\SenranKagura\brn\motion\pl01_act.cat",
        "brn_",
        "brn/motion/pl01_act.cat",
        target_arm,
    )

    assert len(ev_stats['failed_entries']) == 0, f"EV failed entries: {ev_stats['failed_entries']}"
    assert len(brn_stats['failed_entries']) == 0, f"BRN failed entries: {brn_stats['failed_entries']}"
    print("\nALL BLENDER 5.1 VERIFICATION CHECKS PASSED.")


if __name__ == '__main__':
    main()
