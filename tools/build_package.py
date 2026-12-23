"""Rebuild a distributable source archive, never from live job directories."""
from pathlib import Path
import zipfile, sys, os

BASE=Path(__file__).resolve().parents[1]
original=Path(sys.argv[1])
target=BASE/"BrainDead-Track2.zip"
with zipfile.ZipFile(original) as kit, zipfile.ZipFile(target,"w",zipfile.ZIP_DEFLATED,compresslevel=3) as dest:
    for item in kit.infolist():
        p=Path(item.filename)
        assert not p.is_absolute() and p.parts[0]=="kit" and ".." not in p.parts
        assert not any("api-keys" in x or x==".env.team" or x=="jobs" for x in p.parts)
        dest.writestr(item,kit.read(item))
    for pat in ("kit/braindead/*.py","tools/*.py","tests/*.py","README.md","sample15.txt","BAO_CAO_KY_THUAT.md","run.ps1","test-nhanh-vnpt.ps1","KIEM_THU_NHANH.md",".gitignore"):
        for path in sorted(BASE.glob(pat)):
            dest.write(path,path.relative_to(BASE).as_posix())
with zipfile.ZipFile(target) as f:
    assert f.testzip() is None
    names=f.namelist()
    assert len([n for n in names if n.endswith("/instruction.md")])==106
print(target, target.stat().st_size)
