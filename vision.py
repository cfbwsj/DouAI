"""Offline corner reader. The camera should face one row of upright indices."""
from io import BytesIO
from pathlib import Path
from threading import Lock

import cv2
import numpy as np
import torch
from PIL import Image, ImageOps, UnidentifiedImageError
from fastapi import HTTPException, Request
from fastapi.concurrency import run_in_threadpool

from glyph import classifier, LABELS
from rules import parse

limit = 4 * 1024 * 1024
lock = Lock()
network = None


def decode(data):
    try:
        with Image.open(BytesIO(data),formats=("JPEG","PNG","WEBP")) as src:
            if src.width*src.height > 6_000_000 or min(src.size)<12:
                raise ValueError("请使用清晰的近照，图片最多 600 万像素")
            image = ImageOps.exif_transpose(src).convert("RGB")
            image.thumbnail((2000,1400))
            return np.asarray(image)
    except (UnidentifiedImageError,OSError,Image.DecompressionBombError) as exc:
        raise ValueError("无法读取照片，请用 JPG、PNG 或 WebP") from exc


def regions(image):
    gray = cv2.cvtColor(image, cv2.COLOR_RGB2GRAY)
    # Black and red print both have low green-channel luminance.
    light = np.minimum(gray,image[:,:,1])
    white = int(np.percentile(light,94))
    if white < 108:
        return [], bool(np.max(light)>145 or np.std(light)>22)
    _,mask=cv2.threshold(light,int(white*.65),255,cv2.THRESH_BINARY_INV)
    count,labels,stats,_=cv2.connectedComponentsWithStats(mask,8)
    result=[]
    for j in range(1,count):
        x,y,w,h,area=map(int,stats[j])
        if h < max(10,gray.shape[0]//85) or not .13<w/h<1.58 or not .1<area/(w*h)<.95:
            continue
        if x==0 or y==0 or x+w==gray.shape[1] or y+h==gray.shape[0]:
            continue
        pad=max(2,h//8)
        border=light[max(0,y-pad):y+h+pad,max(0,x-pad):x+w+pad]
        if np.mean(border>white*.74)<.29:
            continue
        patch=(labels[y:y+h,x:x+w]==j).astype(np.uint8)*255
        ink=image[y:y+h,x:x+w][patch!=0].mean(axis=0)
        result.append(dict(x=x,y=y,w=w,h=h,red=bool(ink[0]-ink[1]>40),
                           patch=cv2.resize(patch,(24,24),interpolation=cv2.INTER_AREA)))
        if len(result)>400:
            raise ValueError("牌桌细节过多，请缩小到一排点数")
    return result, bool(np.std(light)>22 and np.mean(mask)>1)


def combine(items):
    # Handle black/red JOKER printed vertically before selecting the dominant row.
    used=set()
    merged=[]
    for a in items:
        if a["label"]!="J":
            continue
        col=sorted([b for b in items if abs(b["x"]+b["w"]/2-a["x"]-a["w"]/2)<a["h"]*.55
                    and 0<=b["y"]-a["y"]<a["h"]*8],key=lambda b:b["y"])[:5]
        if "".join(b["label"] for b in col)=="J0KER":
            used.update(map(id,col))
            merged.append(dict(a,label="D" if a["red"] else "X",score=min(b["score"] for b in col)))
    items=merged+[v for v in items if id(v) not in used and v["label"] not in "ER?"]
    if not items:
        return [],False
    def row(a):
        return [b for b in items if abs((b["y"]+b["h"]/2)-(a["y"]+a["h"]/2))<.65*a["h"]
                and (.57<b["h"]/a["h"]<1.55 or b["label"] in "XD")]
    line=max((row(a) for a in items),key=lambda seq:(len(seq),-min(a["y"] for a in seq)))
    line.sort(key=lambda b:b["x"])
    out=[]
    ambiguous=len(line)!=len(items)
    for a in line:
        if a["label"]=="0" and out and out[-1]["label"]=="1" and a["x"]-out[-1]["x"]<1.2*a["h"]:
            prev=out.pop()
            out.append(dict(prev,label="T",score=min(prev["score"],a["score"]),w=a["x"]+a["w"]-prev["x"]))
        else:
            out.append(a)
    if any(a["label"] in "10" for a in out):
        ambiguous=True
    return [a for a in out if a["label"] not in "10"],ambiguous


@torch.inference_mode()
def recognize(data):
    global network
    with lock:
        image=decode(data)
        items, ink=regions(image)
        if not items:
            return dict(cards="",detections=[],safe=False,empty=not ink)
        if network is None:
            model=classifier()
            model.load_state_dict(torch.load(Path(__file__).parent/"models"/"ranks.pt",
                                              weights_only=True,map_location="cpu"))
            network=model.eval()
        batch=torch.from_numpy(np.stack([a.pop("patch") for a in items])).unsqueeze(1).float()/255
        scores,indices=network(batch).softmax(1).max(1)
        for a,s,i in zip(items,scores.tolist(),indices.tolist()):
            a.update(label=LABELS[i],score=round(s,4))
        line,ambiguous=combine(items)
        cards="".join(a["label"] for a in line)
        safe=(bool(line) and not ambiguous and len(line)+cards.count("T")==len(items)
              and all(a["score"]>=.97 for a in line))
        try:
            parse(cards)
        except ValueError:
            safe=False
        return dict(cards=cards,detections=line,safe=safe,empty=False)


async def scan(request: Request):
    data=bytearray()
    async for chunk in request.stream():
        if len(data)+len(chunk)>limit:
            raise HTTPException(413,"照片过大，请缩小到 4 MiB 内")
        data.extend(chunk)
    return await run_in_threadpool(recognize,data)
