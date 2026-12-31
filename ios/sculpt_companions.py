# Copyright (C) 2026 Pilipala. SPDX-License-Identifier: GPL-3.0-only
"""Offline Blender 5.2 character workshop. Run using Python 3.13 with bpy,
NumPy, Pillow and SciPy installed, e.g. python ios/sculpt_companions.py 1 4 --save.
Builds an editable sculpt with skinning, atlas UVs and groomed silhouette.
No Blender dependency on the device or in CI. The gift (slot 0) is separate.
"""
from pathlib import Path
import argparse
import base64
import struct
import zlib

import bpy
from PIL import Image
import numpy as np
from mathutils.bvhtree import BVHTree
from scipy.interpolate import CubicSpline, PchipInterpolator
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components

BASE = Path(__file__).resolve().parent
RES = BASE / 'Sources/MarcoMovieIOS/Resources'
STUDIO = BASE / '.build/MarcoStudio'
STUDIO.mkdir(parents=True, exist_ok=True)
NAMES = ['Gift','Riff','Prism','Bass','Flash','Vega','Boo','Volt','Echo']
SKIN = 10
MATTE, FUR = 0, 3
pi = np.pi
# Y is up, Z toward the viewer in the application's coordinates.
def blender(a):
    return np.asarray(a)[..., [0,2,1]] * [1,-1,1]


def world(a):
    return np.asarray(a)[..., [0,2,1]] * [1,1,-1]


def unit(a):
    return a / np.maximum(np.linalg.norm(a, axis=-1, keepdims=True), 1e-6)


def vec(x,y,z):
    return np.stack(np.broadcast_arrays(x,y,z), -1)


def rgb(c):
    return np.array(list(bytes.fromhex(c)), float) if isinstance(c,str) else np.asarray(c)


def lerp(c,d,w):
    return rgb(c) + (rgb(d) - rgb(c)) * np.clip(w,0,1)[...,None]


def fade(x,l,r):
    t = np.clip((x-l)/(r-l),0,1)
    return t*t*(3-2*t)


def grid(p, closed=True):
    rows, cols = p.shape[:2]
    a = np.arange((rows-1)*cols).reshape(rows-1,cols)
    b = np.roll(a,-1,1)
    if not closed:
        a,b = a[:,:-1], b[:,:-1]
    return np.stack([a,b,b+cols,a+cols],-1).reshape(-1,4)


def merge(p,faces):
    cage.append((p.reshape(-1,3),faces))


def sweep(keys,ratio=1.,steps=20,sides=16):
    """Curved tapered strokes for sculpting and for the fur guides."""
    pts = np.asarray(keys,float)
    q = np.linspace(0,len(pts)-1,steps)
    path = CubicSpline(np.arange(len(pts)),pts[:,:3],bc_type='natural')(q)
    r = PchipInterpolator(np.arange(len(pts)),pts[:,3])(q)[:,None,None]
    tangent = unit(np.gradient(path,axis=0))
    axis = unit(np.cross(tangent, [0,0,1]))
    other = unit(np.cross(tangent,axis))
    t = (np.arange(sides)*2*pi/sides)[None,:,None]
    p = path[:,None,:] + r*(np.cos(t)*axis[:,None,:]+ratio*np.sin(t)*other[:,None,:])
    # Close the ends even on bent, asymmetric limbs.
    return p, grid(p)


def stroke(keys,ratio=1):
    keys = np.asarray(keys,float)
    d = unit(keys[1,:3]-keys[0,:3])
    e = unit(keys[-1,:3]-keys[-2,:3])
    keys = np.vstack([np.r_[keys[0,:3]-d*keys[0,3]*.6,.01],keys,np.r_[keys[-1,:3]+e*keys[-1,3]*.64,.01]])
    p,f = sweep(keys,ratio,steps=29)
    p[0] = p[0].mean(0)
    p[-1] = p[-1].mean(0)
    merge(p,f)


def form(rows,detail=None):
    # A single uninterrupted section drawing for the entire body.
    keys = np.asarray(rows)
    y = np.linspace(keys[0,0],keys[-1,0],78)[:,None]
    w,d,x0,z0 = np.moveaxis(PchipInterpolator(keys[:,0],keys[:,1:])(y),-1,0)
    a = np.arange(80)[None,:]*pi/40
    x = x0 + w*np.sin(a)
    z = z0 + d*np.cos(a)
    if detail:
        x,y,z = detail(x,y,z,a)
    p = vec(x,y,z)
    p[0] = p[0].mean(0)
    p[-1] = p[-1].mean(0)
    merge(p,grid(p))


def mesh_object(name,p,faces):
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(blender(p).reshape(-1,3).tolist(),[],faces.tolist())
    mesh.update()
    obj = bpy.data.objects.new(name,mesh)
    bpy.context.collection.objects.link(obj)
    return obj


def focus(obj):
    bpy.ops.object.select_all(action='DESELECT')
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj


def sculpt():
    vs, fs, count = [], [], 0
    for p,f in cage:
        vs.append(p)
        fs.append(f+count)
        count += len(p)
    obj = mesh_object('01 • Silhouette',np.vstack(vs),np.vstack(fs))
    focus(obj)
    # Fuse the strokes in Blender's OpenVDB volume before smoothing and
    # reducing the result. The lids follow their own soft bone weights.
    obj.data.remesh_voxel_size = 1.62
    obj.data.use_remesh_preserve_volume = True
    bpy.ops.object.voxel_remesh()
    for kind in ['SMOOTH','DECIMATE']:
        mod = obj.modifiers.new(kind, kind)
        if kind == 'SMOOTH':
            mod.factor = .81
            mod.iterations = 7
        else:
            mod.ratio = min(1.,28900 / len(obj.data.vertices))
        bpy.ops.object.modifier_apply(modifier=mod.name)
    mesh = obj.data
    p = np.empty(3*len(mesh.vertices),np.float32)
    mesh.vertices.foreach_get('co',p)
    p = world(p.reshape(-1,3))
    mesh.calc_loop_triangles()
    f = np.empty(3*len(mesh.loop_triangles),np.int32)
    mesh.loop_triangles.foreach_get('vertices',f)
    f = f.reshape(-1,3)
    bpy.data.objects.remove(obj,do_unlink=True)
    graph = coo_matrix((np.ones(len(f)*3),(f.ravel(),f[:,[1,2,0]].ravel())),shape=(len(p),len(p)))
    n,ids = connected_components(graph,directed=False)
    if n > 1:
        sizes = np.bincount(ids)
        assert (sizes.sum()-sizes.max()) < 30, (idx,sizes)
        keep = ids==sizes.argmax()
        f = (np.cumsum(keep)-1)[f[keep[f[:,0]]]]
        p = p[keep]
    normal = unit(np.cross(p[f[:,1]]-p[f[:,0]],p[f[:,2]]-p[f[:,0]]))
    ns = np.zeros_like(p)
    for i in range(3):
        np.add.at(ns,f[:,i],normal)
    return p, f, unit(ns)


# Coordinates on the three original costume plates. Body, skull, two arms,
# tail, lids and the two ear tips can move independently. Frames store
# atlas, center x/y, height, left/right eye and approximate eye radius.
FRAMES = {
    1:(0,532,717,1160,(439,516),(636,516),43),
    2:(1,368,393,730,(296,271),(450,271),32),
    3:(1,975,393,730,(904,273),(1057,260),32),
    4:(1,1579,391,741,(1499,258),(1636,253),30),
    5:(2,286,354,640,(215,218),(351,220),27),
    6:(2,826,350,552,(765,304),(897,298),29),
    7:(2,1336,348,660,(1341,253),(1341,253),55),
    8:(2,1905,325,560,(1846,242),(1964,242),30),
}
# Each rail is a horizontal cross-section in illustration space. Entries
# are y, left, right, half depth, optional forward offset. Positive Z
# always faces the viewer. Depth is modelled independently of the atlas.
RIBS = {
 1:[(306,510,563,25),(336,425,654,132),(388,367,709,183),(475,310,761,204),
    (538,293,780,196),(597,316,756,187),(654,372,698,148),(697,436,624,114),
    (737,370,655,135,-22),(825,358,640,143,-32),(901,341,630,142,-34),
    (965,332,629,141,-31),(1038,335,617,124,-29),(1090,412,576,62,-22),(1100,483,493,6,-22)],
 2:[(88,365,376,14),(112,280,459,82),(172,228,513,129),(243,209,533,142),
    (310,213,529,144),(361,246,497,126),(399,295,447,80),(419,287,456,84,-16),
    (478,263,470,100,-14),(557,242,484,109,-10),(606,247,477,99,-11),
    (642,318,435,65,-16),(657,368,375,6,-19)],
 3:[(107,957,974,7),(131,895,1048,82),(175,844,1094,123),(249,829,1113,139),
    (314,837,1125,130),(365,872,1096,106),(400,922,1053,64),(419,882,1065,83,-12),
    (493,853,1084,103,-8),(552,837,1097,111,-5),(602,840,1089,100,-6),
    (641,923,1010,49,-14),(648,964,976,10,-16)],
 4:[(79,1551,1582,8),(112,1482,1680,98),(183,1428,1708,129),(245,1412,1725,131),
    (310,1411,1723,127),(361,1465,1689,110),(392,1517,1635,71),(415,1474,1655,77,-9),
    (479,1464,1670,78,-22),(558,1438,1685,98,-18),(616,1462,1673,84,-25),
    (641,1527,1606,43,-33),(653,1563,1576,9,-29)],
 5:[(79,274,288,8),(111,205,371,78),(165,157,410,115),(228,134,430,136),(271,144,426,129),
    (311,172,401,109),(342,213,353,77),(361,187,371,87,-13),
    (422,184,367,88,-7),(494,174,360,91,-3),(545,169,360,80,-12),(576,245,308,37,-11),(582,263,278,6,-11)],
 6:[(93,812,828,12),(128,749,888,72),(189,702,940,112),(260,671,969,138),
    (317,665,974,142),(386,664,977,146),(441,675,979,146),(499,662,993,158),
    (542,638,1009,167),(568,655,990,163),(580,673,980,142),(587,811,850,17)],
 7:[(86,1322,1340,8),(113,1261,1406,69),(172,1209,1463,109),(237,1192,1480,125),
    (292,1198,1483,122),(338,1222,1452,92),(371,1274,1406,65),(389,1250,1422,76,-20),
    (445,1235,1444,88,-24),(512,1231,1455,92,-23),(565,1234,1459,78,-22),
    (594,1295,1390,41,-17),(601,1334,1356,7,-19)],
 8:[(122,1900,1918,12),(149,1836,1973,69),(192,1799,2010,94),(240,1784,2027,105),
    (281,1798,2012,96),(324,1831,1981,70),(343,1852,1958,47),
    (375,1834,1973,65,-9),(449,1819,1991,73,-14),(492,1831,1986,65,-15),
    (522,1876,1941,34,-15),(532,1899,1911,7,-13)]
}


def coordinates(v):
    return (np.asarray(v)-[cx,cy,0])*[scale,-scale,scale]


def rail(points,flat=1):
    rows = np.array(points,dtype=float)
    rows[:,:3] = coordinates(rows[:,:3])
    rows[:,3] *= scale
    stroke(rows,flat)


def repeat(points,center,flat=1):
    for sign in [-1,1]:
        rail([(center+sign*h,y,z,r) for h,y,z,r in points],flat)


def face(x,y,z,a):
    u,v = x/scale+cx, cy-y/scale
    front = np.maximum(0,np.cos(a))
    def lobe(h,k,rx,ry):
        return np.exp(-((u-h)/rx)**2-((v-k)/ry)**2)
    d = np.zeros_like(u)
    for h,k in [eyeL,eyeR][:1 if idx==7 else 2]:
        dist = np.sqrt(((u-h)/radius)**2 + ((v-k)/(radius*.97))**2)
        d += radius*(.4*np.exp(-(dist/.78)**2)-.21*np.exp(-((dist-1.03)/.3)**2))
        d += radius*.40*lobe(h,k-radius*1.12,radius*1.4,radius*.5)
        d += radius*.4*lobe(h+.64*np.sign(h-cx)*radius,k+1.32*radius,radius*1.55,radius*.65)
    if idx==1:
        d += 51*lobe(538,564,71,52)+30*lobe(492,589,39,27)+30*lobe(579,589,40,27)
        d += .53*radius*np.exp(-((v-454+abs(u-534)*.31-41)/32)**2-((abs(u-534)-104)/72)**2)
        d += 21*lobe(536,645,97,44)
    if idx==2:
        d += 39*lobe(371,310,56,27)+18*lobe(375,351,68,40)
        d += 25*fade(v,207,225)*fade(v,324,307)*fade(abs(u-370),176,148)
    if idx==3:
        d += 37*lobe(984,298,43,30)+21*lobe(983,337,113,38)
    if idx==4:
        d += 28*lobe(1573,289,39,24)+15*lobe(1574,361,61,26)-14*lobe(1574,331,49,14)
        d += 27*lobe(1485,159,81,72)
    if idx==5:
        d += 30*lobe(282,245,43,25)+19*lobe(282,286,60,43)
        d += 16*fade(v,146,167)*fade(v,254,238)
    if idx==6:
        d += 33*lobe(834,396,34,31)-20*lobe(832,368,52,15)
        d += 26*fade(v,266,227)*fade(v,106,195)
        # A continuous scalloped skirt with radial folds, also on the back.
        cuff = fade(v,391,550)
        wave = (np.sin(9*a+1.2)+.23*np.sin(18*a+2))*cuff
        return (x+scale*wave*9*np.sin(a),y+scale*cuff*(14*wave-15*np.cos(a)),
                z+scale*(d*front+wave*13*np.cos(a)))
    if idx==7:
        d += 14*lobe(1338,248,65,55)-12*lobe(1336,326,47,16)
        d += 40*(lobe(1264,149,58,48)+lobe(1411,149,58,48))
    if idx==8:
        d += 30*lobe(1906,273,34,23)+18*lobe(1906,304,49,23)
        d += 16*lobe(1853,211,39,14)+16*lobe(1960,211,39,14)
    return x,y,z+d*scale*front**.7


def anatomy():
    rows = [[(cy-y)*scale,(r-l)*scale/2,d*scale,((r+l)/2-cx)*scale,(off or [0])[0]*scale]
            for y,l,r,d,*off in RIBS[idx][::-1]]
    form(rows,face)
    if idx==1:
        repeat([(144,395,-23,81),(213,345,-37,69),(260,278,-33,37),(282,242,-25,6)],535,.69)
        for a,b in [(522,43),(571,28),(625,12)]:
            repeat([(190,a,1,49),(239,a+5,9,24),(254+b*.48,a+15,7,3)],535,.87)
        for x,y,side in [(477,239,-28),(518,184,-11),(550,161,9),(580,211,26),(600,264,26)]:
            rail([(529+side,345,57,42),(x,287,62,36),(x-4,y+19,46,17),(x+6,y,34,2)])
        rail([(400,749,1,62),(333,786,31,54),(307,861,63,47),(341,825,114,41),(380,799,145,35)])
        rail([(621,775,-39,53),(655,848,-17,55),(689,921,8,48),(691,981,24,39),(680,1050,51,48),(659,1092,64,20)])
        for j in range(3):
            rail([(649+j*26,1032,68,17),(639+j*27,1075,77,16),(631+j*29,1096-j*5,71,9)])
        rail([(419,1000,-45,86),(392,1064,4,83),(417,1131,-36,65),(390,1197,-42,50),(355,1235,6,51),(319,1237,50,39)])
        rail([(539,1018,-65,79),(578,1073,1,81),(627,1130,-38,60),(663,1217,-37,53),(700,1246,10,55),(749,1256,48,39)])
        for x,y in [(345,1242),(711,1253)]:
            for j in [-1,0,1]:
                rail([(x+j*42,y,-3,33),(x+j*47,y-2,57,34),(x+j*51,y+5,84-12*abs(j),24)])
        rail([(516,1014,-119,66),(698,1010,-157,73),(838,945,-158,97),(903,824,-115,88),(876,749,-71,55),(804,730,-49,13)])
    if idx==2:
        for x,y,r in [(370,48,46),(236,86,33),(502,86,33),(195,167,31),(548,167,31),(174,248,30),(571,248,30),(187,301,26),(553,301,26),(215,354,21),(527,354,21)]:
            rail([(370+.64*(x-370),244+.64*(y-244),-18,r+6),(x,y,-26,r*.45),(x+(x-370)*.06,y+(y-244)*.072,-23,3)])
        for x,y,z in [(371,73,93),(284,130,105),(369,126,140),(457,130,105)]:
            rail([(x,y+50,z-24,24),(x,y+21,z+13,18),(x,y,z+19,4)])
        rail([(297,440,-8,51),(244,450,2,39),(186,432,28,37),(150,392,48,48)])
        for x,y in [(98,369),(117,339),(155,324),(199,352)]:
            rail([(153,401,49,23),(x,y+15,56,18),(x,y,57,10)])
        rail([(441,441,-15,43),(475,479,13,35),(519,548,45,34),(530,582,65,28)])
        for x,y in [(505,596),(528,618),(551,598)]:
            rail([(527,563,69,16),(x,y-9,80,12),(x,y,80,5)])
        rail([(359,597,-58,46),(479,634,-80,47),(563,606,-65,34),(614,557,-41,19),(617,503,-14,5)])
        for x,y in [(579,550),(600,523),(554,574)]:
            rail([(x+15,y+44,-53,20),(x,y,-21,5)])
        for x,y in [(255,410),(250,470),(241,525),(224,582),(491,435),(521,475)]:
            rail([((370+x*3)/4,y+29,-7,28),(x,y,0,5)])
    if idx==3:
        # Headband is intentionally hollow between the horns.
        rail([(783,247,-10,23),(795,141,-16,14),(865,68,-17,18),(967,51,-18,19),(1061,70,-16,19),(1137,144,-14,14),(1164,234,-5,24)],1.65)
        for x,y,s in [(801,290,-1),(1154,260,1)]:
            rail([(x,y-63,-3,35),(x,y,-2,42),(x+s*3,y+52,2,36)],1.97)
        rail([(859,155,31,32),(847,134,47,24),(845,102,55,4)])
        rail([(1052,132,40,31),(1065,115,53,22),(1070,82,58,5)])
        rail([(895,423,2,48),(807,424,23,41),(762,383,61,38),(746,330,74,31),(758,306,86,20)])
        rail([(1062,432,2,45),(1102,467,9,34),(1164,512,34,44)])
        for x,y in [(1204,462),(1235,526),(1209,557),(1175,572)]:
            rail([(1151,514,33,22),(x,y,56,13)])
        rail([(1007,579,-51,37),(1103,641,-61,30),(1157,635,-47,8)])
        rail([(1160,309,15,9),(1166,355,25,4),(1168,366,26,15)])
    if idx==4:
        for x,y,s in [(1410,136,-1),(1695,125,1)]:
            rail([(x-s*48,y+49,-29,58),(x,y,-21,57),(x+40*s,y-49,-12,24),(x+50*s,y-63,-13,4)],.58)
        rail([(1572,131,51,48),(1540,70,41,31),(1494,47,19,4)])
        rail([(1619,115,23,34),(1610,62,25,18),(1588,32,9,3)])
        rail([(1582,108,86,40),(1500,145,143,45),(1451,215,137,32),(1444,309,119,4)])
        rail([(1491,431,7,48),(1429,433,38,42),(1372,410,82,42)])
        for x,y in [(1341,353),(1304,400),(1336,439),(1365,451)]:
            rail([(1380,411,77,26),(x,y,101,14)])
        rail([(1636,439,-4,37),(1708,506,10,33),(1702,549,39,39)])
        rail([(1574,581,-64,55),(1709,619,-83,59),(1817,598,-58,61),(1827,516,-35,48),(1761,444,-20,6)])
        rail([(1611,412,43,25),(1669,419,48,25),(1722,404,41,4)])
        rail([(1635,410,53,21),(1692,450,54,22),(1714,476,46,5)])
    if idx==5:
        repeat([(89,156,-27,52),(135,112,-29,33),(163,65,-22,5)],286,.64)
        repeat([(113,221,0,26),(161,245,3,14),(176,238,2,3)],286)
        repeat([(99,263,0,37),(147,278,6,19),(166,294,7,4)],286)
        for x,y in [(319,43),(258,66),(350,72)]:
            rail([(283,142,23,38),(x-15,y+38,33,22),(x,y,19,4)])
        rail([(216,390,-1,36),(156,392,7,36),(112,436,19,30),(161,484,53,26)])
        rail([(350,389,0,35),(391,459,13,32),(405,510,24,28),(407,551,40,31)])
        rail([(281,539,-60,47),(398,571,-68,38),(464,539,-61,64),(485,470,-45,57),(470,410,-24,9)])
    if idx==6:
        rail([(697,416,-4,36),(666,450,21,31),(619,478,37,12)])
        rail([(948,418,-5,32),(994,383,14,32),(1037,332,25,14)])
        rail([(822,252,-13,102),(820,183,-13,108),(820,137,-8,82),(818,94,-6,19)])
        repeat([(119,296,-2,37),(152,243,2,19),(135,195,0,23),(115,163,0,18)],820,1.8)
    if idx==7:
        for x,y in [(1210,78),(1288,58),(1361,38),(1403,67),(1453,82),(1177,148),(1494,148),(1169,204),(1501,204),(1162,289),(1513,289),(1188,339),(1488,340)]:
            rail([(1336+.68*(x-1336),237+.64*(y-237),-12,34),(x,y,-11,9),(x+.079*(x-1336),y+.076*(y-237),-7,2)])
        rail([(1263,402,-16,34),(1207,455,18,30),(1259,442,78,32)])
        rail([(1410,404,-10,38),(1484,455,4,31),(1464,517,18,24)])
        rail([(1274,531,1,32),(1216,557,79,46),(1197,593,91,30)])
    if idx==8:
        for s in [-1,1]:
            rail([(1905+92*s,199,-36,50),(1905+128*s,156,-46,51),(1905+152*s,98,-55,35),(1905+180*s,55,-56,9)],.53)
            rail([(1905+60*s,397,0,32),(1905+94*s,423,24,28),(1905+76*s,417,60,32)])
            rail([(1905+34*s,474,-4,36),(1905+29*s,528,-3,22),(1905+26*s,568,16,20)])
            rail([(1905+96*s,264,1,23),(1905+132*s,271,11,7)])
        rail([(1901,150,32,20),(1919,102,30,4)])
    if idx in (2,3,4,5,7):
        legs = {2:(370,587,731,85,45),3:(966,591,730,94,42),4:(1557,582,733,102,45),
                5:(271,528,650,95,40),7:(1348,551,655,82,38)}
        x,y,sole,stance,r = legs[idx]
        for s in [-1,1]:
            h = x+s*stance
            rail([(x+s*stance*.7,y,-8,1.21*r),(h,y+(sole-y)*.52,-19,r*.95),(h,sole-19,3,r*.91),(h+10*s,sole-12,39,r*.8)])
            for j in [-1,0,1]:
                k = h+11*s+j*r*.83
                rail([(h+10*s,sole-22,18,22),(k,sole-12,47-abs(j)*7,r*.55),(k+5*j,sole+4,69-abs(j)*10,r*.32)])


# Bone order is shared with CompanionRig. The palette stores the strongest four
# influences on each vertex, including the groom, with integer weights summing to 255.
PIVOT = [41,36,34,36,37,34,68,38,32]
BONES = ('Body','Look','Paw.L','Paw.R','Tail','Eyes','Crest')


def paint_weights(p):
    x,y,z = p.T
    u,v = x/scale+cx, cy-y/scale
    neck = [0,698,403,407,401,349,397,379,349][idx]
    head = fade(v, neck+28/scale,neck-15/scale)
    # The outstretched fingers can be higher than the chin.
    margin = [0,185,141,139,134,110,141,108,93][idx]
    out = fade(abs(u-cx),margin*.65,margin*1.15)
    cutoff = [0,1104,623,587,576,580,486,541,451][idx]
    arm = out*fade(v,neck-32/scale,neck+7/scale)*fade(v,cutoff+20/scale,cutoff-8/scale)*fade(z,-18,9)
    if idx in (2,3,4,6):
        reach = fade(cx-u,163,216) if idx != 6 else fade(u-cx,139,178)
        arm = np.maximum(arm, reach*fade(z,0,23)*fade(v,neck-58/scale,neck-22/scale)*fade(v,cutoff,cutoff-15/scale))
    if idx == 1:
        arm = np.maximum(arm,fade(cx-u,87,164)*fade(z,14,32)*fade(v,688,787)*fade(v,934,822))
        # The cuff, thumb and palm sit in front of the jacket.
        cuff = fade(u,605,662)*fade(v,746,908)*fade(v,1115,1061)*fade(z,-8,15)
        arm = np.maximum(arm,cuff)
    if idx == 2:
        fingers = fade(cx-u,124,164)*fade(v,290,328)*fade(v,505,435)*fade(z,-2,10)
        arm = np.maximum(arm,fingers)
    if idx == 4:
        arm *= np.where(x<0,fade(v,530,465),1)
    if idx == 7:
        arm *= fade(v,507,453)
    tail = fade(x,22,72)*fade(y,-16,-77)*fade(z,-2,-24) if idx in (1,2,3,4,5) else 0*x
    if idx == 8:
        wing = fade(abs(x),40,92)*fade(z,4,-8)*fade(y,32,10)
        arm = np.maximum(wing,arm*.29)
    head = head*(1-arm)*(1-tail)
    arm *= (1-tail)
    blink = np.zeros_like(x)
    for h,k in (eyeL,eyeR):
        r = np.hypot((u-h)/(radius*1.35),(v-k)/(radius*1.09))
        blink = np.maximum(blink,fade(r,1.55,.68)*fade(z,15,41))
    if idx in (2,5):
        blink *= .17  # keep the rims of the glasses rigid
    crest = fade(y,82,124)*fade(abs(x),80,42)
    if idx in (3,6):
        crest *= .13
    blink *= 1-crest
    return np.column_stack([np.maximum(0,1-head-arm-tail),head*(1-crest-blink),
                            arm*(x<0),arm*(x>=0),tail,head*blink,head*crest])


def wings():
    """Loft Echo's pleated membranes around the metacarpal ridges."""
    top = [(1583,441),(1596,386),(1634,332),(1690,297),(1745,278),(1793,345),(1888,363)]
    bottom = [(1583,443),(1626,410),(1660,432),(1691,494),(1700,456),(1728,437),
              (1777,477),(1785,450),(1813,426),(1888,420)]
    t = np.linspace(0,1,32)[:,None]
    x = np.linspace(1583,1888,104)[None,:]
    y0,y1 = (PchipInterpolator(*zip(*points))(x) for points in (top,bottom))
    y = y0*(1-t)+y1*t
    z = -59+23*((x-1720)/138)**2+13*np.sin(t*pi)
    for tip in [1583,1691,1777]:
        z += 13*np.exp(-((x-tip*t-1745*(1-t))/8)**2)
    for side in [-1,1]:
        p = coordinates(vec(1905+side*(1905-x),y,z))
        n = unit(np.cross(np.gradient(p,axis=0),np.gradient(p,axis=1)))*(-side)
        f = grid(p,False)
        f = np.vstack([f[:,[0,1,2]],f[:,[0,2,3]]])
        yield p.reshape(-1,3), f if side>0 else f[:,::-1], n.reshape(-1,3)


def projection(p,f,n):
    # Only the foremost surfaces can receive the face. Determine occlusion in
    # the bind pose, never per frame. Pull fringe UVs into the coat for mipmaps.
    from scipy.ndimage import binary_closing, binary_fill_holes, distance_transform_edt
    im = np.asarray(Image.open(RES/'companions'/f'coat_{atlas}.png').convert('RGB'))
    h,w = im.shape[:2]
    r,g,b = im.astype(np.int16).transpose(2,0,1)
    if idx == 1:
        backdrop = (r>157)&(b>176)&(b>g+11)&(b+6>r)
    else:
        backdrop = (r>215)&(g>200)&(b>190)&(r-b>7)&(r-b<41)&(r>=g)&(g>=b)
        if idx==6:
            backdrop &= (r>242)&(r-b>=16)
            backdrop &= ~((abs(np.arange(w)-820)<135)&(np.arange(h)[:,None]<558))
    mask = binary_fill_holes(binary_closing(~backdrop,iterations=3))
    valid = distance_transform_edt(mask) > (6 if idx==1 else 3)
    _, (row,col) = distance_transform_edt(~valid,return_indices=True)
    u,v = p[:,0]/scale+cx, cy-p[:,1]/scale
    i,j = np.clip(v.astype(int),0,h-1),np.clip(u.astype(int),0,w-1)
    u = np.where(valid[i,j],u,col[i,j]+.5)
    v = np.where(valid[i,j],v,row[i,j]+.5)
    target = np.stack([u/w,v/h],axis=-1)
    tree = BVHTree.FromPolygons(p.tolist(),f.tolist(),all_triangles=True)
    def visible(x,y,z):
        hit = tree.ray_cast((x,y,280),(0,0,-1))[0]
        return hit is None or hit.z-z<2.8
    seen = np.array([visible(*pt) for pt in p]) & (n[:,2]>-.12)
    tex = seen[f].sum(axis=-1)>=2
    sample = im[v.astype(int),u.astype(int)].astype(float)
    return target,tex,sample


def dye(p,n,sample):
    x,y,z = p.T
    dyes = ['','453e43','72bdae','4384cc','da554a','995cb3','faf5f1','64ab6d','403957']
    c = rgb(dyes[idx])+np.zeros_like(p)
    if idx in (1,7):
        c = lerp(c,'343139' if idx==1 else '554033',fade(y,1,-11)*fade(y,-104,-82)*fade(abs(x),63,41))
    if idx==1:
        c = lerp(c,'b5d72e',fade(y,91,112)*fade(abs(x),37,19))
    if idx==3:
        c = lerp(c,'262534',np.maximum(fade(y,109,128),fade(abs(x),53,64)*fade(y,6,27)))
    if idx==6:
        check = (np.floor(np.arctan2(x,z)*4.85)+np.floor(y/21))%2
        c = lerp(c,lerp('302e32','e4dacd',check),fade(y,39,56))
    if idx==8:
        c = lerp(c,'75486f',fade(abs(x),45,78)*fade(y,25,-3))
    # Blend the foreshortened material at the seam only. Never stamp the
    # eyes or face a second time on the back of the skull.
    return lerp(c,sample,fade(n[:,2],-.54,.07)*fade(z,-63,-12))


def groom(p,f,n,c,weights):
    if idx in (2,6):
        return
    # Barycentric area sampling keeps the density independent of decimation.
    rng = np.random.default_rng(187+idx)
    tri = p[f]
    av = n[f].mean(1)
    x,y,z = tri.mean(1).T
    area = np.linalg.norm(np.cross(tri[:,1]-tri[:,0],tri[:,2]-tri[:,0]),axis=1)*.5
    area *= fade(av[:,2],.67,.09)*fade(y,-158,-137)
    if idx == 8:
        area *= fade(abs(x),62,41)
    if idx in (3,7):
        area *= fade(y,133,96)
    if idx==3:
        area *= 1-fade(abs(x),49,64)*fade(y,13,37)
    if idx in (1,7):
        area *= 1-fade(y,5,-12)*fade(y,-107,-81)*fade(abs(x),74,44)
    total = [0,15400,0,8600,14300,14800,0,9300,6100][idx]
    roots = f[rng.choice(len(f),total,p=area/area.sum())]
    bary = rng.dirichlet([1,1,1],total)
    def blend(data):
        return np.einsum('ab,abc->ac',bary,data[roots])
    origin = blend(p)
    normal = unit(blend(n))
    x,y,z = origin.T
    direction = vec(.44*np.tanh(x/38),-.82+1.6*fade(y,60,126),-.17)
    direction = unit(direction+normal*1.24+rng.normal(0,.18,origin.shape))
    length = [0,5.1,0,2.1,4.5,4.6,0,3.1,1.8][idx]*rng.uniform(.6,1.66,total)
    width = unit(np.cross(direction,rng.standard_normal(origin.shape)))*rng.uniform(.18,.59,total)[:,None]
    start = origin-.63*normal
    tip = origin+direction*length[:,None]
    strands = np.stack([start-width,start+width,tip],axis=1).reshape(-1,3)
    color = blend(c)*rng.uniform(.77,1.18,total)[:,None]
    tint = color[:,None,:]*np.array([.85,1,1.21])[None,:,None]
    add(FUR,strands,np.arange(3*total).reshape(-1,3),normal.repeat(3,0),
        np.zeros((3*total,2)),tint.reshape(-1,3),blend(weights).repeat(3,0))


def add(kind,p,f,n,uv,c,weights):
    if not len(f):
        return
    ids,inverse = np.unique(f,return_inverse=True)
    pieces.append((kind,p[ids],inverse.reshape(-1,3),n[ids],uv[ids],c[ids],weights[ids]))


def export():
    buf = bytearray(b'MCM4')
    for kind,p,f,n,uv,c,weights in pieces:
        assert len(p)<65536 and f.max()<len(p) and np.all(np.isfinite(p))
        palette = np.argsort(-weights,axis=1)[:,:4]
        influence = np.take_along_axis(weights,palette,axis=1)
        packed = np.rint(influence*255/influence.sum(axis=1,keepdims=True))
        packed[:,0] += 255-packed.sum(axis=1)
        assert packed.min()>=0 and packed.max()<=255
        geometry = np.column_stack([p,n,uv]).astype('<f4').view('u1')
        color = np.column_stack([c,np.full(len(p),255)]).clip(0,255)
        data = np.column_stack([geometry,color,packed,palette]).astype('u1')
        buf.extend(struct.pack('<BBHI',SKIN,kind,len(p),f.size))
        buf.extend(data.tobytes())
        buf.extend(f.astype('<u2').tobytes())
    out = RES/'companions'/f'marco_companion_{idx}.mesh.b64'
    out.write_bytes(base64.encodebytes(zlib.compress(buf,9)))
    print(NAMES[idx],sum(len(part[2]) for part in pieces),'triangles',out.stat().st_size,'bytes',flush=True)


def make(i,save=False):
    global idx,atlas,cx,cy,eyeL,eyeR,radius,scale,cage,pieces,pivot
    idx = i
    atlas,cx,cy,h,eyeL,eyeR,radius = FRAMES[i]
    scale = (254 if i==8 else 289 if i==6 else 306)/h
    pivot = PIVOT[i]
    cage,pieces = [],[]
    bpy.ops.wm.read_factory_settings(use_empty=True)
    anatomy()
    p,f,n = sculpt()
    if i==8:
        for membrane,faces,normals in wings():
            f = np.vstack([f,faces+len(p)])
            p,n = np.vstack([p,membrane]),np.vstack([n,normals])
    uv,front,sample = projection(p,f,n)
    weights = paint_weights(p)
    c = dye(p,n,sample)
    add(1,p,f[front],n,uv,np.full_like(p,255),weights)
    add(MATTE,p,f[~front],n,uv,c,weights)
    groom(p,f,n,lerp(c,sample,fade(n[:,2],-.08,.32)),weights)
    export()
    if save:
        save_studio()



def save_studio():
    """Create a self-contained character scene and a short performance loop."""
    scene = bpy.context.scene
    scene.render.engine = 'CYCLES'
    scene.cycles.samples = 6
    scene.cycles.max_bounces = 2
    scene.view_settings.view_transform = 'Standard'
    scene.render.resolution_x = scene.render.resolution_y = 600
    scene.render.resolution_percentage = 100
    scene.render.film_transparent = True
    scene.world = bpy.data.worlds.new('Skylight')
    scene.world.use_nodes = True
    scene.world.node_tree.nodes['Background'].inputs[1].default_value = .63
    for pos,energy,color in [((-270,-385,370),360000,(1,.85,.74)),((80,170,290),360000,(.65,.8,1))]:
        bpy.ops.object.light_add(type='AREA',location=pos)
        lamp = bpy.context.object
        lamp.rotation_euler = (-lamp.location).to_track_quat('-Z','Y').to_euler()
        lamp.data.energy, lamp.data.size, lamp.data.color = energy,330,color
    bpy.ops.object.camera_add(location=(0,-1150,0))
    scene.camera = bpy.context.object
    scene.camera.rotation_euler = (pi/2,0,0)
    scene.camera.data.lens = 64
    scene.camera.data.sensor_width = 20.1
    scene.camera.data.clip_end = 2000
    bpy.ops.object.armature_add(enter_editmode=True)
    arm = bpy.context.object
    arm.name = NAMES[idx]
    bones = arm.data.edit_bones
    bones.remove(bones[0])
    eye_y = (cy-(eyeL[1]+eyeR[1])/2)*scale
    for i,(x,y,parent) in enumerate([(0,-135,None),(0,-4,0),(-pivot,-19,0),(pivot,-19,0),
                                       (29,-89,0),(0,eye_y,1),(0,84,1)]):
        bone = bones.new(BONES[i])
        bone.head, bone.tail = (x,0,y),(x,0,y+30)
        if parent is not None:
            bone.parent = bones[BONES[parent]]
    bpy.ops.object.mode_set(mode='OBJECT')
    arm.display_type = 'WIRE'
    for kind,p,f,n,uv,c,weights in pieces:
        name = {0:'Undercoat',1:'Costume',3:'Groom'}[kind]
        obj = mesh_object(name,p,f)
        mesh = obj.data
        mesh.polygons.foreach_set('use_smooth',np.ones(len(f),dtype=bool))
        mesh.normals_split_custom_set_from_vertices(blender(n).tolist())
        mat = bpy.data.materials.new(name)
        mat.use_nodes = True
        nodes,link = mat.node_tree.nodes,mat.node_tree.links.new
        if kind==1:
            tex = nodes.new('ShaderNodeTexImage')
            tex.image = bpy.data.images.load(str(RES/'companions'/f'coat_{atlas}.png'))
            tex.image.pack()
            tex.location = (-640,260)
            mapped = uv[f.ravel()].copy()
            mapped[:,1] = 1-mapped[:,1]
            mesh.uv_layers.new(name='Wardrobe').data.foreach_set('uv',mapped.astype('f').ravel())
            shader = nodes.new('ShaderNodeEmission')
            shader.location = (-200,340)
            link(tex.outputs['Color'],shader.inputs['Color'])
            link(shader.outputs[0],nodes['Material Output'].inputs['Surface'])
        else:
            layer = mesh.color_attributes.new(name='Dye',type='FLOAT_COLOR',domain='POINT')
            dye_rgb = np.clip(c/255,0,1)
            linear = np.where(dye_rgb<=.04045,dye_rgb/12.92,((dye_rgb+.055)/1.055)**2.4)
            layer.data.foreach_set('color',np.column_stack([linear,np.ones(len(c))]).astype('f').ravel())
            tex = nodes.new('ShaderNodeVertexColor')
            tex.layer_name = 'Dye'
            tex.location = (-300,270)
            shader = nodes['Principled BSDF']
            link(tex.outputs[0],shader.inputs['Base Color'])
            shader.inputs['Roughness'].default_value = .81
            shader.inputs['Specular IOR Level'].default_value = .1
        obj.data.materials.append(mat)
        for i,key in enumerate(BONES):
            group = obj.vertex_groups.new(name=key)
            strength = np.rint(weights[:,i]*255)
            for q in np.unique(strength):
                if q:
                    group.add(np.flatnonzero(strength==q).tolist(),float(q/255),'REPLACE')
        obj.parent = arm
        obj.modifiers.new('Deform','ARMATURE').object = arm
    scene.frame_start, scene.frame_end = 1,72
    scene.render.fps = 24
    for i in range(0,73,3):
        t = pi*i/72
        reach = np.sin(t)**2
        beat = reach*np.sin(6*t)
        paw = .26*reach+.14*beat
        a = paw if idx in (2,4,8) else .032*beat
        b = paw if idx not in (2,4) else .035*beat
        for key,angles in zip(BONES,[(0,.135*np.sin(2*t),0),(.068*beat,.19*np.sin(2*t),.10*reach),
                                      (0,0,a),(0,0,-b),(0,0,.15*beat),(0,0,0),(0,0,-.097*beat)]):
            joint = arm.pose.bones[key]
            joint.rotation_mode = 'XYZ'
            joint.rotation_euler = angles
            joint.keyframe_insert(data_path='rotation_euler',frame=i+1)
    scene.frame_set(1)
    focus(arm)
    bpy.ops.wm.save_as_mainfile(filepath=str(STUDIO/f'{idx}_{NAMES[idx]}.blend'),compress=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('characters',type=int,nargs='*')
    parser.add_argument('--save',action='store_true',help='Also keep Blender scenes with packed textures')
    args = parser.parse_args()
    for character in args.characters or range(1,9):
        make(character,args.save)
