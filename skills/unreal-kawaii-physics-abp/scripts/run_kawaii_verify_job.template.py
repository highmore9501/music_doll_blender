# Template for a UE editor Python job that verifies a built Kawaii AnimBlueprint.
# Copy this file to D:\kr_import\ue_jobs\<job_name>.py and fill CONFIG_PATH.
import importlib
import sys
import traceback

SKILL_SCRIPTS = r"H:\music_doll_blender\skills\unreal-kawaii-physics-abp\scripts"
CONFIG_PATH = r"<absolute path to the same kawaii_groups config.json used to build>"

try:
    if SKILL_SCRIPTS not in sys.path:
        sys.path.insert(0, SKILL_SCRIPTS)
    import ue_verify_kawaii_abp as verifier
    importlib.reload(verifier)
    result = verifier.verify_from_config(CONFIG_PATH)
except Exception:
    result = {"ok": False, "error": traceback.format_exc()}
