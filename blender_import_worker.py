"""Runs INSIDE Blender (--background). Usage:
 blender -b --python blender_import_worker.py -- <job.json> <result.json>
job: {"files":[...],"save_blend":"path|''"}"""
import bpy, sys, json, os
job_p, out_p = sys.argv[sys.argv.index("--")+1:][:2]
job = json.load(open(job_p, encoding="utf-8"))
res = []

def imp(path):
    e = os.path.splitext(path)[1].lower()
    if e == ".fbx": bpy.ops.import_scene.fbx(filepath=path, automatic_bone_orientation=True)
    elif e in (".glb", ".gltf"): bpy.ops.import_scene.gltf(filepath=path)
    elif e == ".obj": bpy.ops.wm.obj_import(filepath=path, forward_axis='NEGATIVE_Z', up_axis='Y')
    elif e in (".usd", ".usdc", ".usda"): bpy.ops.wm.usd_import(filepath=path)
    elif e == ".dae": bpy.ops.wm.collada_import(filepath=path)
    elif e == ".stl": bpy.ops.wm.stl_import(filepath=path)
    elif e == ".blend":
        with bpy.data.libraries.load(path, link=False) as (src, dst):
            dst.objects = list(src.objects)
        for o in dst.objects:
            if o is not None: bpy.context.scene.collection.objects.link(o)
    else: raise ValueError("unsupported "+e)

for f in job["files"]:
    before = set(bpy.data.objects.keys())
    r = {"file": f, "ok": False}
    try:
        imp(f)
        new = [bpy.data.objects[n] for n in bpy.data.objects.keys() if n not in before]
        meshes = [o for o in new if o.type == 'MESH']
        mats = {m.name for o in meshes for m in o.data.materials if m}
        nomat = sum(1 for o in meshes if not any(o.data.materials))
        nouv = sum(1 for o in meshes if not o.data.uv_layers)
        tex = missing = 0
        for m in mats:
            mt = bpy.data.materials[m]
            if mt.use_nodes:
                for n in mt.node_tree.nodes:
                    if n.type == 'TEX_IMAGE' and n.image:
                        tex += 1
                        if not os.path.exists(bpy.path.abspath(n.image.filepath)) and not n.image.packed_file: missing += 1
        dims = [max(o.dimensions) for o in meshes] or [0]
        r.update(ok=True, objects=len(new), meshes=len(meshes), armatures=sum(o.type=='ARMATURE' for o in new),
                 materials=len(mats), meshes_without_material=nomat, meshes_without_uv=nouv, textures=tex,
                 missing_textures=missing, verts=sum(len(o.data.vertices) for o in meshes), max_dim=round(max(dims),4),
                 scale_warn=("tiny" if 0 < max(dims) < 0.01 else "huge" if max(dims) > 1000 else ""))
    except Exception as ex:
        r["error"] = (str(ex).strip().splitlines() or [repr(ex)])[-1][:300]
    res.append(r)
if job.get("save_blend"):
    os.makedirs(os.path.dirname(job["save_blend"]), exist_ok=True)
    bpy.ops.wm.save_as_mainfile(filepath=job["save_blend"])
json.dump({"blender": bpy.app.version_string, "results": res}, open(out_p, "w", encoding="utf-8"), indent=1)
