bl_info = {"name": "Atlas Push", "blender": (4, 0, 0), "category": "Import-Export",
           "description": "Save, then push this .blend to a game (see blender_push.py)"}
import bpy, subprocess, sys, os, json
from pathlib import Path

PUSH = Path(os.environ.get("ATLAS_PUSH_PY", r"C:\Users\delig\Desktop\app dev\ai-hub-atlas\blender_push.py"))


class ATLAS_OT_push(bpy.types.Operator):
    bl_idname = "atlas.push"
    bl_label = "Push to Game"

    def execute(self, context):
        if not bpy.data.filepath:
            self.report({"ERROR"}, "Save the .blend first")
            return {"CANCELLED"}
        bpy.ops.wm.save_mainfile()
        game = context.scene.atlas_push_game
        blend = Path(bpy.data.filepath)
        # Synced blend (<root>/<game>/sync/<asset>.blend): go through atlas_sync so a changed source is never overwritten.
        if blend.parent.name == "sync" and (blend.parent / "state.json").is_file():
            r = subprocess.run(["python", str(PUSH.with_name("atlas_sync.py")), "sync", f"{blend.parent.parent.name}/{blend.stem}"],
                               capture_output=True, text=True, creationflags=0x08000000 if os.name == "nt" else 0)
            msg = (r.stdout or r.stderr).strip()[-300:]
            if ": import" in msg:
                msg += " | source was newer: use File > Revert to reload"
            self.report({"ERROR"} if r.returncode else {"INFO"}, msg)
            return {"CANCELLED"} if r.returncode else {"FINISHED"}
        r = subprocess.run([sys.executable if False else "python", str(PUSH), "push", game, bpy.data.filepath],
                           capture_output=True, text=True, creationflags=0x08000000 if os.name == "nt" else 0)
        if r.returncode:
            self.report({"ERROR"}, (r.stderr or r.stdout)[-300:])
            return {"CANCELLED"}
        res = json.loads(r.stdout)
        self.report({"INFO"}, f"Pushed {res['changed']}" if res.get("applied") else f"Nothing to push ({res.get('reason')})")
        return {"FINISHED"}


class ATLAS_OT_rollback(bpy.types.Operator):
    bl_idname = "atlas.push_rollback"
    bl_label = "Undo Last Push"

    def execute(self, context):
        r = subprocess.run(["python", str(PUSH), "rollback", context.scene.atlas_push_game],
                           capture_output=True, text=True, creationflags=0x08000000 if os.name == "nt" else 0)
        self.report({"INFO"} if not r.returncode else {"ERROR"}, (r.stdout or r.stderr)[-200:])
        return {"FINISHED"}


class ATLAS_PT_push(bpy.types.Panel):
    bl_label = "Atlas Push"
    bl_space_type, bl_region_type, bl_category = "VIEW_3D", "UI", "Atlas"

    def draw(self, context):
        self.layout.prop(context.scene, "atlas_push_game")
        self.layout.operator("atlas.push", icon="EXPORT")
        self.layout.operator("atlas.push_rollback", icon="LOOP_BACK")


classes = (ATLAS_OT_push, ATLAS_OT_rollback, ATLAS_PT_push)


def register():
    bpy.types.Scene.atlas_push_game = bpy.props.StringProperty(name="Game", default="pangpang")
    for c in classes:
        bpy.utils.register_class(c)


def unregister():
    for c in reversed(classes):
        bpy.utils.unregister_class(c)
    del bpy.types.Scene.atlas_push_game
