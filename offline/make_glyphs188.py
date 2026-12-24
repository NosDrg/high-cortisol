"""Build small optical glyph masks from a synthetic character sheet. Development only."""
from pathlib import Path
import zlib,base64,json,string
from PIL import Image
from functools import lru_cache
root=Path(__file__).resolve().parents[1]
work=root/'offline/glyph-sheets'
chars=(work/'symbols.txt').read_text('utf-8')
@lru_cache(None)
def sheet(font,q):
    return Image.open(work/f's{font}_{q}.png').convert("L")
def mask(font,c,q):
    im=sheet(font,q)
    i=chars.index(c)
    x,y=14+(i%24)*24,16+30*(i//24)
    baseline=max(j for j in range(15,38) if min(im.crop((12,j,30,j+1)).tobytes())<100)+1
    y+=baseline-16
    a=im.crop((x-2,y-14,x+19,y+4))
    result=[]
    for x in range(21):
        col=0
        for j in range(18):
            r=a.getpixel((x,j))
            col|=((r<200)+(r<120)*2+(r<56)*4)<<(3*j)
        result.append(col)
    if not any(result):raise ValueError((font,c,q))
    while not result[0]:result.pop(0)
    while not result[-1]:result.pop()
    return result
if __name__=='__main__':
    sheets={}
    for key in ['13','14','b13','b16','12']:
        glyphs={}
        for c in chars:
            if key in ['b16','12'] and c not in string.ascii_uppercase+string.digits+'-':continue
            patterns=[]
            for q in range(4):
                row=mask(key,c,q)
                if row not in patterns:patterns.append(row)
            glyphs[c]=patterns
        sheets[key]=glyphs
        print(key,len(glyphs),sum(map(len,glyphs.values())))
    data=base64.b64encode(zlib.compress(json.dumps(sheets,separators=(',',':')).encode(),9)).decode()
    out='"""Synthetic DejaVu Sans glyph masks at browser sizes. No business data."""\nMASKS = (\n'
    out+=''.join('    '+repr(data[i:i+96])+'\n' for i in range(0,len(data),96))+')\n'
    (root/'kit/braindead/desk_glyphs.py').write_text(out,'utf-8')
