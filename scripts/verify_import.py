"""Headless Blender 5.1 verification suite for cat2blend.

Pass target .cat paths via CLI flags (after `--`) or environment variables:
  --ev-model   (or CAT2BLEND_EV_MODELS, pathsep-delimited)
  --ev-motion  (or CAT2BLEND_EV_MOTION)
  --brn-motion (or CAT2BLEND_BRN_MOTION)
"""

import argparse
import os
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


def _create_dummy_armature():
    """Create a minimal single-bone armature when testing motions without a model."""
    arm_data = bpy.data.armatures.new("verify_dummy_arm")
    arm_obj = bpy.data.objects.new("verify_dummy_arm", arm_data)
    bpy.context.scene.collection.objects.link(arm_obj)
    bpy.context.view_layer.objects.active = arm_obj
    with bpy.context.temp_override(
        active_object=arm_obj,
        object=arm_obj,
        selected_objects=[arm_obj],
        selected_editable_objects=[arm_obj],
    ):
        bpy.ops.object.mode_set(mode='EDIT')
        bn = arm_data.edit_bones.new('root')
        bn.head = (0.0, 0.0, 0.0)
        bn.tail = (0.0, 0.0, 0.05)
        bpy.ops.object.mode_set(mode='OBJECT')
    return arm_obj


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
        sig = (
            rec['magic'],
            hex(rec['type1']) if rec['type1'] is not None else None,
            hex(rec['type2']) if rec['type2'] is not None else None,
            rec['keyfr_len'],
        )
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

    # Verify Slotted Action binding onto the target armature works without crashing.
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


def build_parser():
    parser = argparse.ArgumentParser(
        prog="blender --background --factory-startup --python scripts/verify_import.py --",
        description="Verify cat2blend model and motion imports headlessly in Blender 5.1+.",
    )
    parser.add_argument(
        "--ev-model",
        action="append",
        default=[],
        help="Path to an Estival Versus model .cat file (repeatable; env: CAT2BLEND_EV_MODELS)",
    )
    parser.add_argument(
        "--ev-motion",
        default=os.environ.get("CAT2BLEND_EV_MOTION", ""),
        help="Path to an Estival Versus motion .cat file (env: CAT2BLEND_EV_MOTION)",
    )
    parser.add_argument(
        "--brn-motion",
        default=os.environ.get("CAT2BLEND_BRN_MOTION", ""),
        help="Path to a Burst Re:Newal motion .cat file (env: CAT2BLEND_BRN_MOTION)",
    )
    return parser


def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    parser = build_parser()
    args = parser.parse_args(argv)

    ev_models = list(args.ev_model)
    if not ev_models and os.environ.get("CAT2BLEND_EV_MODELS"):
        ev_models = [p for p in os.environ["CAT2BLEND_EV_MODELS"].split(os.pathsep) if p]

    if not ev_models and not args.ev_motion and not args.brn_motion:
        parser.print_help()
        print("\nNo test inputs provided; exiting cleanly.")
        return

    target_arm = None
    for model_path in ev_models:
        reset_scene()
        _, _, armatures = verify_model(model_path, Path(model_path).name)
        target_arm = armatures[0]

    if (args.ev_motion or args.brn_motion) and target_arm is None:
        reset_scene()
        target_arm = _create_dummy_armature()

    if args.ev_motion:
        ev_stats = verify_motions(args.ev_motion, "ev_", Path(args.ev_motion).name, target_arm)
        assert len(ev_stats['failed_entries']) == 0, f"EV failed entries: {ev_stats['failed_entries']}"

    if args.brn_motion:
        brn_stats = verify_motions(args.brn_motion, "brn_", Path(args.brn_motion).name, target_arm)
        assert len(brn_stats['failed_entries']) == 0, f"BRN failed entries: {brn_stats['failed_entries']}"

    print("\nALL BLENDER 5.1 VERIFICATION CHECKS PASSED.")


if __name__ == '__main__':
    main()
