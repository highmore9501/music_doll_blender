# Template for a UE editor Python job that builds the Kawaii AnimBlueprint.
# Copy this file to D:\kr_import\ue_jobs\<job_name>.py, replace the two placeholders below,
# then wait for D:\kr_import\ue_jobs\out\<job_name>.json.
import importlib
import sys
import traceback

SKILL_SCRIPTS = r"H:\music_doll_blender\skills\unreal-kawaii-physics-abp\scripts"
CONFIG_PATH = r"<absolute path to kawaii_groups config.json>"

try:
    if SKILL_SCRIPTS not in sys.path:
        sys.path.insert(0, SKILL_SCRIPTS)
    import ue_build_kawaii_abp as builder
    importlib.reload(builder)  # pick up edits when the editor process has cached the module
    result = builder.build_from_config(CONFIG_PATH)
except Exception:
    result = {"ok": False, "error": traceback.format_exc()}
