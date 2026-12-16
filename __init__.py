"""Blender 5.0+ Extension / Add-on and Python API for Tamsoft .cat containers."""

from pathlib import Path

import bpy
from bpy.props import BoolProperty, CollectionProperty, StringProperty
from bpy_extras.io_utils import ImportHelper

from .scripts.cat2blend import import_cat_file, main
from .scripts.anim2blend import create_slotted_action, assign_slotted_action

__all__ = [
    'import_cat_file',
    'main',
    'create_slotted_action',
    'assign_slotted_action',
    'IMPORT_SCENE_OT_tamsoft_cat',
    'register',
    'unregister',
]


class IMPORT_SCENE_OT_tamsoft_cat(bpy.types.Operator, ImportHelper):
    """Import Tamsoft .cat models (.tmd), textures, and slotted .tmo animations."""

    bl_idname = "import_scene.tamsoft_cat"
    bl_label = "Import Tamsoft (.cat)"
    bl_description = "Import Tamsoft .cat models (.tmd), textures, and slotted .tmo animations"
    bl_options = {'REGISTER', 'UNDO'}

    filename_ext = ".cat"

    filter_glob: StringProperty(
        default="*.cat",
        options={'HIDDEN'},
    )
    directory: StringProperty(
        subtype='DIR_PATH',
        options={'HIDDEN'},
    )
    files: CollectionProperty(
        name="File Path",
        type=bpy.types.OperatorFileListElement,
        options={'HIDDEN', 'SKIP_SAVE'},
    )

    motion_only: BoolProperty(
        name="Motion Only",
        description="Skip mesh and texture parsing (required for Burst Re:Newal .cat motion containers)",
        default=False,
    )
    action_prefix: StringProperty(
        name="Action Prefix",
        description="Optional prefix prepended to imported Blender Action names (e.g. 'ev_', 'brn_')",
        default="",
    )
    use_active_armature: BoolProperty(
        name="Use Active Armature",
        description="Bind imported motion actions to the active armature object when available",
        default=True,
    )

    def execute(self, context):
        # Support both multi-file file browser selection and single-filepath CLI/operator calls.
        if self.files and self.directory:
            paths = [Path(self.directory) / elem.name for elem in self.files if elem.name]
        else:
            paths = [Path(self.filepath)] if self.filepath else []

        if not paths:
            self.report({'ERROR'}, "No .cat file selected")
            return {'CANCELLED'}

        target_armature = None
        if (
            self.use_active_armature
            and context.active_object is not None
            and context.active_object.type == 'ARMATURE'
        ):
            target_armature = context.active_object

        total_meshes = 0
        total_armatures = 0
        total_actions = 0

        for cat_path in paths:
            try:
                res = import_cat_file(
                    str(cat_path),
                    action_prefix=self.action_prefix,
                    motion_only=self.motion_only,
                    target_armature=target_armature,
                )
            except Exception as exc:
                self.report({'ERROR'}, f"Failed importing {cat_path.name}: {exc}")
                return {'CANCELLED'}

            total_meshes += len(res.get('meshes', ()))
            total_armatures += len(res.get('armatures', ()))
            total_actions += len(res.get('actions', ()))

        self.report(
            {'INFO'},
            f"Imported {len(paths)} .cat file(s): {total_meshes} mesh(es), "
            f"{total_armatures} armature(s), {total_actions} action(s)",
        )
        return {'FINISHED'}


def menu_func_import(self, context):
    self.layout.operator(IMPORT_SCENE_OT_tamsoft_cat.bl_idname, text="Tamsoft (.cat)")


def register():
    try:
        bpy.utils.unregister_class(IMPORT_SCENE_OT_tamsoft_cat)
    except RuntimeError:
        pass
    bpy.utils.register_class(IMPORT_SCENE_OT_tamsoft_cat)
    # Remove any prior registration before appending so register() stays idempotent.
    bpy.types.TOPBAR_MT_file_import.remove(menu_func_import)
    bpy.types.TOPBAR_MT_file_import.append(menu_func_import)


def unregister():
    bpy.types.TOPBAR_MT_file_import.remove(menu_func_import)
    try:
        bpy.utils.unregister_class(IMPORT_SCENE_OT_tamsoft_cat)
    except RuntimeError:
        pass
