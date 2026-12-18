import unittest
import json
from unittest.mock import patch
import method_review as mr
from tempfile import TemporaryDirectory
from paint_export import *


class Guard(unittest.TestCase):
    def test_order(self):
        with TemporaryDirectory() as tmp:
            src, png, out = [Path(tmp)/n for n in ("in.psd","a.png","out.psd")]
            d = PSDImage.new("RGB",(10,10))
            for i,name in [(1,"paper"),(296,"ink"),(759,"Layer 53")]:
                layer = PixelLayer.frompil(Image.new("RGBA",d.size,(10,20,30,128)),d,name)
                layer.tagged_blocks.set_data(Tag.LAYER_ID,i)
            d.save(src)
            Image.new("RGBA",d.size,(100,90,80,128)).save(png)
            for target, i in [("above",296),("ink",296),("shade",1),("base",759)]:
                with self.assertRaises(ValueError):
                    export({target:png},out,src,protected_id=i)
            overlays = {"shade":png,"base":png}
            directory = Path(tmp)/"sample"
            directory.mkdir()
            with patch.object(mr,"ROOT",Path(tmp)):
                def run():
                    export(overlays,out,src,protected_id=296,case="sample")
                plan = dict(request_ref="fixture#1",request_text="keep ink",requirements="preserve ink",unit="button",
                            original=str(src),original_sha256=mr.digest(src),method="overlay",
                            protection=296,forbidden=["generate","enhance","composite","shade"],
                            allowed_tools=list(overlays),output=str(out),
                            inputs={k:mr.digest(v) for k,v in overlays.items()})
                mr.write(directory/"plan.json",plan)
                with self.assertRaises(ValueError):
                    run()
                self.assertFalse(out.exists())
                plan["forbidden"].pop()
                (directory/"plan.json").write_text(json.dumps(plan))
                run()
                full = Path(tmp)/"full.psd"
                mr.write(directory/"expand.json",dict(unit="panel",output=str(full),inputs=plan["inputs"]))
                def expand():
                    export(overlays,full,src,protected_id=296,case="sample",stage="expand")
                with self.assertRaises((ValueError,FileNotFoundError)):
                    expand()
                self.assertFalse(full.exists())
                a,b = Path(tmp)/"before.png",Path(tmp)/"after.png"
                for path,zoom in [(src,a),(out,b)]:
                    with Image.open(path) as im:
                        im.resize((30,30)).save(zoom)
                review = dict(crop=[0,0,10,10],reviewer="test",region="button rim",edges="continuous rim",
                              spill="none outside",detail="corner retained",requirement_findings="ink intact",
                              pilot=mr.digest(directory/"pilot.json"),zoom=1,decision="pass",open_defects=[],
                              original_zoom=str(a),pilot_zoom=str(b),original_zoom_sha256=mr.digest(a),
                              pilot_zoom_sha256=mr.digest(b))
                mr.write(directory/"review.json",review)
                with self.assertRaises(ValueError):
                    mr.evidence(directory)
                review["zoom"]=3
                (directory/"review.json").write_text(json.dumps(review))
                with patch.object(mr.sys.stdin,"isatty",return_value=True), patch("builtins.print"), patch("builtins.input",return_value="APPROVE "+review["pilot"]):
                    mr.approve("sample")
                with out.open("ab") as f:
                    f.write(b"x")
                with self.assertRaises(ValueError):
                    expand()
                with out.open("rb+") as f:
                    f.truncate(out.stat().st_size-1)
                expand()
                self.assertTrue(full.exists())
            result = PSDImage.open(out)
            self.assertEqual([x.name for x in result],["paper","Atlas base","Atlas shade","ink","Layer 53"])
            self.assertTrue(result[-2].has_mask())
            self.assertFalse(result[-1].visible)

    def test_journal_scope(self):
        import stroke_psd
        with TemporaryDirectory() as tmp, patch.object(mr, "ROOT", Path(tmp)):
            directory = Path(tmp)/"journal"
            directory.mkdir()
            original, journal, out = [directory/n for n in ("source.png","events.json","pilot.psd")]
            Image.new("RGB",(16,16)).save(original)
            mr.write(journal,dict(size=[16,16],palette={"color":"red"},events=[
                dict(tool="brush",layer="color",points=[[2,2],[8,8]],width=2)]))
            def run():
                stroke_psd.export(journal,None,out,case="journal",original=original)
            mr.write(directory/"plan.json",dict(request_ref="fixture#2",request_text="brush only",
                requirements="brush only",unit="edge",original=str(original),
                original_sha256=mr.digest(original),method="journal",protection="new-document",
                forbidden=["generate","enhance","composite"],allowed_tools=["brush"],
                output=str(out),inputs={"journal":mr.digest(journal)}))
            data = journal.read_bytes()
            journal.write_bytes(data+b" ")
            with self.assertRaises(ValueError):
                run()
            self.assertFalse(out.exists())
            journal.write_bytes(data)
            run()
            self.assertEqual(mr.read(directory/"pilot.json")["artifact"],mr.digest(out))
