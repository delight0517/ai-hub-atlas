"""Offline RGB brush journal. Array index is chronological order."""
from pathlib import Path
import json
from PIL import Image, ImageDraw, ImageFont
from psd_tools import PSDImage
from psd_tools.api.layers import PixelLayer
from art_permission import GrantStore, guarded_call

def replay(doc, font):
    size = tuple(doc['size'])
    layers = {k: Image.new('RGBA', size) for k in doc['palette']}
    painted = set()
    for e in doc['events']:
        name = e['layer']
        d = ImageDraw.Draw(layers[name])
        color = doc['palette'][name]
        if e['tool'] == 'type':
            d.text(tuple(e['at']), e['text'], font=ImageFont.truetype(str(font), e['size']),
                   anchor='mm', fill=color, stroke_width=3, stroke_fill='#191622')
            continue
        if e['tool'] not in ('brush','erase') or len(e['points']) < 2 or e['width'] < 1:
            raise ValueError('Expected brush path')
        if e['tool']=='erase':
            color = (0,0,0,0)
        else:
            painted.add(name)
        pts = list(map(tuple,e['points']))
        w = e['width']
        d.line(pts,color,w,joint='curve')
        for x,y in (pts[0],pts[-1]):
            d.ellipse((x-w//2,y-w//2,x+(w-1)//2,y+(w-1)//2),color)
    if not painted:
        raise ValueError('Missing brush paths')
    return layers

def verify(doc,font,path):
    psd = PSDImage.open(path)
    expected = replay(doc,font)
    if psd.size != tuple(doc['size']) or [l.name for l in psd]!=list(expected):
        raise ValueError('Layer mismatch')
    for layer in psd:
        if layer.offset!=(0,0) or not layer.visible or layer.opacity!=255 or layer.has_mask() or layer.blend_mode.value!=b'norm':
            raise ValueError(layer.name)
        im = expected[layer.name]
        if layer.topil().convert('RGBa').tobytes()!=im.convert('RGBa').tobytes():
            raise ValueError('Replay mismatch '+layer.name)
    return psd

def export(journal,font,path,*,case=None,stage="pilot",original=None):
    from method_review import gate
    if not original or not case:
        raise ValueError("Atlas review and original required")
    doc = json.loads(Path(journal).read_text(encoding='utf8'))
    tools = {e["tool"] for e in doc["events"]}
    inputs = {"journal":journal}
    if "type" in tools:
        inputs["font"] = font
    finish = gate(case, stage, "journal", original, inputs, "new-document", tools, path)
    def paint():
        psd = PSDImage.new('RGBA',tuple(doc['size']))
        for name,im in replay(doc,font).items():
            PixelLayer.frompil(im,psd,name)
        with open(path,'xb') as stream:
            psd.save(stream)
        result = verify(doc,font,path)
        finish()
        return result
    return guarded_call(GrantStore(),dict(task='offline-brush',document=str(path),action='brush'),paint)
