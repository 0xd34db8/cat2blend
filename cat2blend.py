"""Top-level CLI and Python entrypoint delegating to scripts.cat2blend."""

import sys
from pathlib import Path

# Use package-relative imports when loaded as a Blender extension submodule (bl_ext.*),
# falling back to repo-root sys.path imports only for standalone script/CLI execution.
if __package__:
    from .scripts.cat2blend import import_cat_file, main, _parse_cli_args
    from .scripts.anim2blend import create_slotted_action, assign_slotted_action
else:
    _REPO_ROOT = Path(__file__).resolve().parent
    if str(_REPO_ROOT) not in sys.path:
        sys.path.insert(0, str(_REPO_ROOT))
    from scripts.cat2blend import import_cat_file, main, _parse_cli_args
    from scripts.anim2blend import create_slotted_action, assign_slotted_action

__all__ = [
    'import_cat_file',
    'main',
    'create_slotted_action',
    'assign_slotted_action',
]

if __name__ == '__main__':
    args = _parse_cli_args()
    import_cat_file(
        args.filepath,
        action_prefix=args.action_prefix,
        motion_only=args.motion_only,
    )
