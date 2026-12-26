"""Read-only rectangular opening. mm in, exact decimal volume conversions out."""
import json
from decimal import Decimal as D

FIELDS = ("length_mm", "width_mm", "thickness_mm")
TOOL = {"type":"function","function":{"name":"stencil_rectangle",
    "description":"矩形直壁钢网开口，长、宽、厚度全部以毫米输入。计算面积比、短边宽厚比及理论体积。",
    "parameters":{"type":"object","properties":{k:{"type":"number"} for k in FIELDS},
                  "required":list(FIELDS),"additionalProperties":False}}}


def unique(pairs):
    if len(pairs)!=len(dict(pairs)):
        raise ValueError("duplicate")
    return dict(pairs)


def rectangle(values):
    if not isinstance(values,dict) or set(values)!=set(FIELDS):
        raise ValueError("fields")
    if any(type(v) not in (int,float,D) for v in values.values()):
        raise ValueError("number")
    l,w,t=(D(str(values[k])) for k in FIELDS)
    if not all(x.is_finite() and D("0.000001")<=x<=1000 and x.as_tuple().exponent>=-6 for x in (l,w,t)):
        raise ValueError("range")
    area=l*w
    wall=2*(l+w)*t
    volume=area*t
    def fmt(x):
        return format(x.normalize(),"f")
    return {"area_mm2":fmt(area),"wall_mm2":fmt(wall),"area_ratio":fmt(area/wall),
            "aspect_ratio":fmt(min(l,w)/t),"volume_mm3":fmt(volume),
            "volume_um3":fmt(volume*10**9),"volume_uL":fmt(volume),
            "volume_nL":fmt(volume*1000),"release":False}


def execute(call,expected):
    if (not call.get("id") or call.get("name")!="stencil_rectangle"
            or not isinstance(call.get("arguments"),str) or len(call["arguments"])>300):
        raise ValueError("tool")
    values=json.loads(call["arguments"],object_pairs_hook=unique,parse_float=D)
    if set(values)!=set(FIELDS) or any(D(str(expected[k]))!=values[k] for k in FIELDS):
        raise ValueError("dimensions")
    return rectangle(values)
