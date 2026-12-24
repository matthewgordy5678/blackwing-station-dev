"""Compile operator PBR material sidecars from private, already exported images.

No game paths are written. Derived material responses are estimates, not recovered
original texture data. DDS output uses the same row keys as the shared FF maker.
"""
import argparse
import copy
import hashlib
import io
import json
import re
import struct
from pathlib import Path
import numpy as np
from PIL import Image, ImageFilter
from texture_pow2_mips import make_mip_chain, mip_sizes, parse_dds_mips

FORMATS = {"BC1": ("DXT1", 128, 8), "BC3": ("DXT5", 128, 16), "BC5": ("BC5", 148, 16), "BC7": (None, 148, 16)}
SLOTS = ("albedo", "normal", "roughness", "occlusion")


def read(path):
    return Path(path).read_bytes().decode("utf-8-sig")


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


W4 = np.array([0,4,9,13,17,21,26,30,34,38,43,47,51,55,60,64], np.int32)

def bc7_blocks(image):
    """BC7 blocks of one level, mode 6 only (one line of 16 RGBA steps per 4x4 block). Pillow reads BC7 but cannot write it"""
    a=np.asarray(image.convert("RGBA"),np.float32)
    h,w=a.shape[:2]
    a=np.pad(a,((0,-h%4),(0,-w%4),(0,0)),"edge")
    px=a.reshape(a.shape[0]//4,4,a.shape[1]//4,4,4).transpose(0,2,1,3,4).reshape(-1,16,4)
    out=np.empty((len(px),16),np.uint8)
    for s in range(0,len(px),16384):
        out[s:s+16384]=_mode6(px[s:s+16384])
    return out.tobytes()

def _ends(e):
    """8 bit ends -> 7 bits per channel and the shared lowest bit that fits best"""
    best=None
    for p in (0,1):
        q=np.clip(np.rint((e-p)/2),0,127).astype(np.int32)
        err=((q*2+p-e)**2).sum(1)
        if best is None:best=[q,np.zeros(len(e),np.int32),err]
        else:
            m=err<best[2]
            best[0][m],best[1][m]=q[m],p
    return best[0],best[1]

def _mode6(px):
    mean=px.mean(1,keepdims=True)
    d=px-mean
    axis=np.linalg.eigh(np.einsum("nij,nik->njk",d,d))[1][:,:,-1]
    t=np.einsum("nij,nj->ni",d,axis)
    e0,e1=(mean[:,0]+axis*v[:,None] for v in (t.min(1),t.max(1)))
    best=None
    for turn in range(3):
        q0,p0=_ends(np.clip(e0,0,255))
        q1,p1=_ends(np.clip(e1,0,255))
        c0,c1=q0*2+p0[:,None],q1*2+p1[:,None]
        pal=((64-W4)[None,:,None]*c0[:,None]+W4[None,:,None]*c1[:,None]+32)>>6
        err=((px[:,:,None]-pal[:,None])**2).sum(-1)
        idx=err.argmin(-1)
        total=np.take_along_axis(err,idx[...,None],-1)[...,0].sum(-1)
        new=(q0,q1,p0,p1,idx,total)
        if best is None:best=[x.copy() for x in new]
        else:
            m=total<best[5]
            for x,y in zip(best,new):x[m]=y[m]
        if turn==2:break
        w=W4[idx]/64                                       # the ends that suit these steps best (least squares)
        aa,bb,ab=((1-w)**2).sum(1),(w**2).sum(1),((1-w)*w).sum(1)
        det=aa*bb-ab*ab
        ok=det>1e-4
        x0,x1=np.einsum("ni,nij->nj",1-w,px),np.einsum("ni,nij->nj",w,px)
        det=np.where(ok,det,1)[:,None]
        e0=np.where(ok[:,None],(x0*bb[:,None]-x1*ab[:,None])/det,e0)
        e1=np.where(ok[:,None],(x1*aa[:,None]-x0*ab[:,None])/det,e1)
    q0,q1,p0,p1,idx,_t=best
    m=idx[:,0]>7                                           # the first step has one bit less: turn the line round
    q0[m],q1[m]=q1[m].copy(),q0[m].copy()
    p0[m],p1[m]=p1[m].copy(),p0[m].copy()
    idx[m]=15-idx[m]
    bits=np.zeros((len(px),128),np.uint8)
    bits[:,6]=1
    at=7
    for c in range(4):
        for q in (q0,q1):
            bits[:,at:at+7]=(q[:,c,None]>>np.arange(7))&1
            at+=7
    bits[:,at],bits[:,at+1]=p0,p1
    at+=2
    for i in range(16):
        n=3 if i==0 else 4
        bits[:,at:at+n]=(idx[:,i,None]>>np.arange(n))&1
        at+=n
    return np.packbits(bits,axis=1,bitorder="little")

def _bc7_header(w,h,levels,size):
    head=struct.pack("<4s7I44x",b"DDS ",124,0x81007|(0x20000 if levels>1 else 0),h,w,size,0,levels)
    head+=struct.pack("<II4s5I",32,4,b"DX10",0,0,0,0,0)+struct.pack("<5I",0x401008 if levels>1 else 0x1000,0,0,0,0)
    return head+struct.pack("<5I",98,3,0,1,0)

def dds_bytes(image, fmt):
    """Emit the complete mip pyramid, including block-rounded sub-4x4 levels."""
    mode, offset, block = FORMATS[fmt]
    levels, _ = make_mip_chain(image.convert("RGB" if fmt == "BC5" else "RGBA"))
    if fmt == "BC7":
        data = [bc7_blocks(level) for level in levels]
        return b"".join([_bc7_header(*levels[0].size, len(levels), len(data[0]))] + data)
    parts = []
    for level in levels:
        buf = io.BytesIO()
        level.save(buf, "DDS", pixel_format=mode)
        data = buf.getvalue()
        if not parts:
            header = bytearray(data[:offset])
            # The Pillow encoder uses a generic pitch field. For BC data the
            # DDSD_LINEARSIZE field is the entire compressed top level.
            struct.pack_into("<I", header, 20, len(data) - offset)
            if len(levels) > 1:
                flags = struct.unpack_from("<I", header, 8)[0] | 0x20000
                struct.pack_into("<I", header, 8, flags)
                struct.pack_into("<I", header, 28, len(levels))
                struct.pack_into("<I", header, 108, 0x401008)
            if fmt == "BC5":
                struct.pack_into("<I", header, 128, 83)  # DXGI_FORMAT_BC5_UNORM
            parts.append(header)
        w, h = level.size
        assert len(data) - offset == ((w + 3)//4) * ((h + 3)//4) * block
        parts.append(data[offset:])
    return b"".join(parts)


def validate_dds(path, fmt, size, nonflat=True):
    """Check actual payload length, declared format/mips and decode base pixels."""
    info = parse_dds_mips(str(path))
    levels = mip_sizes(*size)
    _, offset, block = FORMATS[fmt]
    expected = offset + sum(((w+3)//4) * ((h+3)//4) * block for w, h in levels)
    if (Path(path).stat().st_size != expected or info["mip_levels"] != len(levels)
            or not info["format"].startswith(fmt) or (info["width"], info["height"]) != size):
        raise ValueError(f"Invalid BC surface {path}: {info}")
    with Image.open(path) as decoded:
        decoded.load()
        extrema = decoded.getextrema()
        if nonflat and not any(a != b for a,b in extrema[:2 if fmt=="BC5" else 1]):
            raise ValueError(f"Flat derived map: {path}")
    return info


def surface(name):
    tokens = set(re.split("[^a-z]+", name.lower()))
    for group, pattern, rough in [
        ("fabric",r"cloth|vest|shirt|cloak|trous|pants|tunic|fabric|robe|cape|scarf",.79),
        ("leather",r"boot|belt|leather|glove|gllove|strap|shoe|pouch",.57),
        ("skin",r"face|skin|hand|head|hair|eye|body",.62),
        ("hard",r"metal|helm|armor|armour|droid|steel|saber|lego|blade|plate",.36)]:
        if any(re.match(pattern, t) for t in tokens):
            return group, rough
    return "matte", .67


def estimated_maps(albedo, name):
    """Subtle relief. Tile-safe microstructure also handles uniform palette swatches."""
    w,h = albedo.size
    kind,base = surface(name)
    gray = albedo.convert("L")
    value = np.asarray(gray, np.float32)/255
    blur = np.asarray(gray.filter(ImageFilter.GaussianBlur(1.4)),np.float32)/255
    relief = np.clip((value-blur)*1.45,-.4,.4)
    # Modulate roughness and cavity by detail instead of treating dark paint as holes.
    x = np.arange(w,dtype=np.float32)[None,:]*(2*np.pi/w)
    y = np.arange(h,dtype=np.float32)[:,None]*(2*np.pi/h)
    seed = int(hashlib.sha256(name.encode()).hexdigest()[:8],16)
    rng = np.random.default_rng(seed)
    phase = rng.uniform(0,2*np.pi,5)
    nx,ny = max(1,w//5),max(1,h//5)
    if kind == "fabric":
        grain = np.cos(nx*x+phase[0])*np.cos(ny*y+phase[1])
    elif kind == "hard":
        grain = .55*np.sin(ny*y+phase[0])+ .35*np.sin(x*2+y*max(1,h//3)+phase[1])
    else:
        grain = (np.cos(nx*x+phase[0])*np.sin(ny*y+phase[1])+
                 .55*np.sin(max(1,nx//2)*x+max(1,ny//3)*y+phase[2]))
    fine = rng.uniform(-1,1,(h,w)).astype(np.float32)
    grain = np.clip(grain*.75 + fine*.25,-1,1)
    height = relief + grain*{"fabric":.10,"hard":.038,"skin":.046}.get(kind,.07)
    dx = (np.roll(height,1,axis=1)-np.roll(height,-1,axis=1))*.85
    dy = (np.roll(height,1,axis=0)-np.roll(height,-1,axis=0))*.85
    length = np.sqrt(dx*dx+dy*dy+1)
    xy = np.stack([dx/length,dy/length,1/length],axis=-1)*.5+.5
    rough = np.clip(base-.18*relief+.085*grain,.15,.95)
    ao = np.clip(.99 - .50*np.maximum(-relief,0) - .085*np.maximum(-grain,0),.62,1)
    def img(a):
        return Image.fromarray(np.rint(a*255).astype(np.uint8)).convert("RGB")
    return {"normal":img(xy),"roughness":img(rough),"occlusion":img(ao)},kind


def compile_row(row, directory, source=None, colour=None):
    """colour="BC7": the better, bigger format for the colour picture. Without it BC1, or BC3 where it is see-through"""
    name = row["name"]
    if not re.fullmatch(r"[a-zA-Z0-9_]+",name):
        raise ValueError("Unexpected material filename")
    directory.mkdir(parents=True,exist_ok=True)
    result=copy.deepcopy(row)
    with Image.open(row["albedo"]["path"]) as original:
        color = original.convert("RGBA")
    images,kind=estimated_maps(color,name)
    images["albedo"]=color
    record={"surface":kind,"size":list(color.size),"slots":{}}
    for channel in SLOTS:
        source_path = Path((source or {}).get(channel) or row[channel]["path"])
        shared = source_path.name.startswith("bw_flat_")
        derived = channel!="albedo" and (shared or not source_path.is_file())
        if channel!="albedo" and not derived:
            with Image.open(source_path) as original:
                images[channel]=original.convert("RGB").resize(color.size,Image.Resampling.LANCZOS)
        image = images[channel]
        fmt = ("BC5" if channel=="normal" else colour if channel=="albedo" and colour else
               "BC3" if channel=="albedo" and image.getextrema()[3][0]<255 else "BC1")
        f = directory/(name+"_"+channel+".dds")
        data=dds_bytes(image,fmt)
        f.write_bytes(data)
        info=validate_dds(f,fmt,image.size,nonflat=derived)
        result[channel]["path"]=str(f.resolve())
        if channel=="roughness" and derived:
            result[channel]["invert"]=False
        record["slots"][channel]={"source":"derived" if derived else "authored",
            "input":str(row["albedo"]["path"] if derived else source_path),
            "format":fmt,"mips":info["mip_levels"],"sha256":hashlib.sha256(data).hexdigest()}
    return result,record

def iw6_material(name, pictures, out, colour=None):
    """One Call of Duty: Ghosts material -> four DDS files through compile_row, and what each came from.
    pictures = {colormap / normalmap / specularmap: (picture name, file, "ok" | "placeholder" | "missing")}, see import_sources.ghosts_pictures;
    occlusionmap (a grey picture) is for other games, bw_port brings their materials into this same shape.
    Ghosts keeps a normal in two channels and its gloss in the alpha of the specular picture. A material without its colour
    picture is NOT made: it is returned as (None, record) with the reason"""
    out=Path(out)
    state={k:v[2] for k,v in pictures.items()}
    state.setdefault("colormap","missing")
    flags=[f"{k}: {v}" for k,v in sorted(state.items()) if v!="ok"]
    if state["colormap"]!="ok":
        return None,{"flags":flags,"slots":{},"states":state}
    prep=out/"_prepared"
    prep.mkdir(parents=True,exist_ok=True)
    row={"name":name,"albedo":{"path":str(pictures["colormap"][1])}}
    for k in SLOTS[1:]:row[k]={"path":str(prep/"none"),"invert":False}
    source={}
    if state.get("normalmap")=="ok":
        with Image.open(pictures["normalmap"][1]) as im:
            source["normal"]=prep/(name+"_normal.png")
            full_normal(im).save(source["normal"])
    if state.get("specularmap")=="ok":
        with Image.open(pictures["specularmap"][1]) as im:
            gloss=im.convert("RGBA").getchannel("A")
            if gloss.getextrema()==(255,255):
                flags.append("specularmap: no gloss in its alpha, roughness is an estimate")
            else:
                source["roughness"]=prep/(name+"_roughness.png")
                gloss.point(lambda v:255-v).save(source["roughness"])
    if state.get("occlusionmap")=="ok":
        source["occlusion"]=pictures["occlusionmap"][1]
    row,record=compile_row(row,out,source,colour)
    flags+=[f"{k}: estimated, no picture" for k,v in record["slots"].items() if v["source"]=="derived"]
    record.update(flags=flags,states=state)
    return row,record


def full_normal(image):
    """a two channel normal (BC5 file, or x in the alpha and y in green) -> x y z as RGB; a complete one stays"""
    a=np.asarray(image.convert("RGBA"),np.float32)/127.5-1
    if a[...,3].std()>.02 and a[...,0].std()<.004:x,y=a[...,3],a[...,1]          # DXT5nm
    elif a[...,2].mean()<.2 or a[...,2].std()<1e-6:x,y=a[...,0],a[...,1]        # BC5: blue is empty
    else:return image.convert("RGB")
    z=np.sqrt(np.clip(1-x*x-y*y,0,1))
    return Image.fromarray(np.rint((np.stack([x,y,z],-1)*.5+.5)*255).astype(np.uint8))


def compile_pack(pack,made,out):
    from bw_test_scheduler import snapshot, verdict
    import custom_ff_core as core
    from types import SimpleNamespace
    ok,why=verdict(snapshot(),True)
    if not ok:raise RuntimeError(why)
    book=SimpleNamespace()
    book.j=json.loads(read(made.parent/"_book.json"))
    # Only use image references in the owner's existing conversion catalogue.
    roots={Path(x[0]).parent.parent for x in book.j.get("key",[]) if x}
    def authored(model,names):
        refs={}
        for original,entry in book.j["material"].items():
            if not any(entry.get(k) for k in ("normalMap","glossMap","occMap")):continue
            key=core.material_name(model,original)
            if key not in names:continue
            for slot,field in (("normal","normalMap"),("roughness","glossMap"),("occlusion","occMap")):
                base=book.j["image"].get((entry.get(field) or "").lower(),{}).get("baseImage")
                if not base:continue
                for directory in roots:
                    candidate=(directory/base).resolve()
                    if candidate.is_relative_to(directory.resolve()) and candidate.is_file():
                        refs.setdefault(key,{})[slot]=candidate
                        break
        return refs
    rows=[];provenance={}
    for i,c in enumerate(json.loads(read(pack))["characters"]):
        if i and i%10==0:
            print(f"{i} operators / {len(rows)} materials",flush=True)
            ok,why=verdict(snapshot(),True)
            if not ok:raise RuntimeError(why)
        meta=json.loads(read(made/c["slug"]/"character.json"))
        if (c["idx"],c["model"])!=(meta["idx"],meta["model"]):raise ValueError("conversion mismatch")
        inputs=authored(c["model"],{r["name"] for r in meta["rows"]})
        for row in meta["rows"]:
            if row["name"] in provenance:raise ValueError("duplicate material")
            result,record=compile_row(row,out/"textures",inputs.get(row["name"]))
            record.update(idx=c["idx"],model=c["model"])
            rows.append(result)
            provenance[row["name"]]=record
    data=dict(materials=rows,provenance=provenance,pack_sha256=digest(pack),offline_only=True)
    (out/"materials.json").write_text(json.dumps(data,indent=2),encoding="utf8")
    return len(rows)



def verify_pack(path, pack, made, check_loader=False):
    """Reconcile source rows with every encoded channel and its provenance."""
    from collections import Counter
    if check_loader:
        from custom_ff_core import _rgba
    data=json.loads(read(path))
    if data["pack_sha256"]!=digest(pack):
        raise ValueError("Active manifest changed, rebuild the sidecar")
    source={}
    for c in json.loads(read(pack))["characters"]:
        for r in json.loads(read(made/c["slug"]/"character.json"))["rows"]:
            if r["name"] in source:raise ValueError("Duplicate source material")
            source[r["name"]]=(c["idx"],r)
    names=[r["name"] for r in data["materials"]]
    if set(names)!=set(source) or len(names)!=len(source) or set(data["provenance"])!=set(names):
        raise ValueError("Incomplete or duplicate material set")
    formats=Counter(); modes=Counter(); flat_albedo=0
    for row in data["materials"]:
        name=row["name"]
        record=data["provenance"][name]
        idx,original=source[name]
        if idx!=record["idx"]:raise ValueError("Mismatched operator")
        with Image.open(original["albedo"]["path"]) as color:
            size=color.size
            flat_albedo+=int(all(a==b for a,b in color.convert("RGB").getextrema()))
        for slot in SLOTS:
            f=Path(row[slot]["path"])
            meta=record["slots"][slot]
            fmt=meta["format"]
            if f.suffix.lower()!=".dds" or "bw_flat_" in f.name or digest(f)!=meta["sha256"]:
                raise ValueError(f"Invalid replacement {f}")
            if slot=="normal" and fmt!="BC5":raise ValueError("BC5 normal required")
            if slot=="roughness" and meta["source"]=="derived" and row[slot].get("invert"):
                raise ValueError("Derived roughness must not be inverted")
            validate_dds(f,fmt,size,nonflat=slot!="albedo")
            if check_loader and _rgba(str(f)).size!=size:raise ValueError("Unexpected loader size")
            formats[fmt]+=1
            modes[meta["source"]]+=1
    return dict(materials=len(names),channels=sum(formats.values()),formats=dict(formats),
                provenance=dict(modes),uniform_source_colors=flat_albedo,
                loader_checked=check_loader,placeholder_paths=0,offline_only=True)

if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    for arg in ("pack","made","out"):parser.add_argument(arg,type=Path)
    args=parser.parse_args()
    print("Verified material rows",compile_pack(**vars(args)))
