# Copyright (C) 2026 Pilipala. SPDX-License-Identifier: GPL-3.0-only
"""Rebuild the bundled articulated meshes with Python 3, numpy and scipy.

Coordinates are in the 256-unit original portrait frame, extended down to
the feet. UVs on the face use the unmodified built-in portrait. The profiles
below describe the individual silhouettes, not a depth map or a billboard.
"""
from pathlib import Path
import base64
import struct
import zlib
from collections import defaultdict

import numpy as np
from scipy.interpolate import PchipInterpolator, CubicSpline

OUT = Path(__file__).resolve().parent / "Sources/MarcoMovieIOS/Resources/companions"
OUT.mkdir(exist_ok=True)
BODY, HEAD, LEFT, RIGHT, EAR_L, EAR_R, HAIR, LIDS, TAIL, SPARKS = range(10)
MATTE, PRINT, SHINE, PLUSH, PILE, SATIN = range(6)
pi = np.pi


def unit(v):
    return v / np.maximum(1e-7, np.linalg.norm(v, axis=-1, keepdims=True))


def xyz(x, y, z):
    return np.stack(np.broadcast_arrays(x, y, z), axis=-1)


def color(value):
    return np.array(list(bytes.fromhex(value)), float) if isinstance(value, str) else np.asarray(value)


def emit(p, normal, indices, tint, joint, kind=MATTE, uv=None):
    p = p.reshape(-1, 3)
    n = normal.reshape(-1, 3)
    uv = p[:, :2] / 256 if uv is None else uv.reshape(-1, 2)
    c = np.broadcast_to(color(tint), p.shape)
    v = np.empty((len(p), 36), np.uint8)
    world = (p - [128,177,0]) * [1,-1,1]
    v[:, :32] = np.c_[world, n * [1,-1,1], uv].astype("<f4").view(np.uint8)
    v[:, 32:35] = np.clip(c, 0, 255)
    v[:, 35] = 255
    batches[joint, kind].append((v, indices.reshape(-1,3)[:,::-1].reshape(-1)))


def surface(p, tint, joint, kind=MATTE, uv=None, flip=False):
    a, b = p.shape[:2]
    indices = np.arange(a * b).reshape(a, b)[:-1, :-1].ravel()[:, None]
    faces = indices + [0, 1, b, 1, b + 1, b]
    normal = unit(np.cross(np.gradient(p, axis=1), np.gradient(p, axis=0)))
    if flip:
        normal *= -1
        faces = faces[:, ::-1]
    emit(p, normal, faces, tint, joint, kind, uv)
    return normal


def groom(p, n, count, length, tint, joint, printed, direction=1.0):
    # Root, bent midpoint, tapered tip. Follow the surface and comb the
    # guards outwards along the cheeks. Break up the silhouette in clusters.
    rows, cols = p.shape[:2]
    uv = rng.uniform(0.015, 0.985, (count, 2)) * [rows - 1, cols - 1]
    (r, c) = uv.astype(int).T
    s, t = (uv % 1).T[:, :, None]

    def sample(m):
        return ((m[r, c] * (1 - t) + m[r, c + 1] * t) * (1 - s) +
                (m[r + 1, c] * (1 - t) + m[r + 1, c + 1] * t) * s)
    root, normal = sample(p), unit(sample(n))
    x, y, z = root.T
    if printed:
        mask = (y < 116) | (y > 194) | (abs(x - 128) > 54)
        if index == 4:
            mask &= ((x > 166) | (y > 187) | (x < 46))
        if index in (5, 7):
            mask &= (abs(x - 128) > 67) | (y > 190)
        root, normal, x, y = root[mask], normal[mask], x[mask], y[mask]
    k = len(root)
    if k == 0:
        return
    swirl = np.sin((x + 0.64 * y) * 0.23) * 0.36
    flow = xyz(0.7 * np.tanh((x - 128) / 28) + swirl, direction + swirl * 0.6, 0.1)
    flow = unit(flow - normal * np.sum(flow * normal, axis=1, keepdims=True))
    noise = rng.normal(0, 0.20, root.shape)
    reach = length * rng.uniform(0.48, 1.3, (k, 1))
    tangent = unit(0.66 * normal + flow + noise)
    width = unit(np.cross(tangent, xyz(0, 0, 1))) * rng.uniform(0.28, 0.69, (k, 1))
    bend = root + (tangent * 0.46 + normal * 0.18) * reach
    end = root + (tangent + flow * 0.24) * reach
    root = root - normal * 0.45
    points = np.stack([root - width, root + width, bend - width * 0.55, bend + width * 0.55, end], axis=1)
    faces = np.arange(k)[:, None] * 5 + [0, 1, 2, 2, 1, 3, 2, 3, 4]
    rgb = color(tint) * rng.uniform(0.86, 1.16, (k, 1, 1)) * np.array([0.87, 0.87, 1.02, 1.02, 1.15])[None, :, None]
    emit(points, np.repeat(unit(normal + noise), 5, axis=0), faces, rgb.reshape(-1, 3), joint,
         PILE if printed else PLUSH, np.repeat(root[:, :2] / 256, 5, axis=0))


def loft(profile, tint, joint=HEAD, printed=False, hair=0, length=6, comb=1, detail=None, steps=36):
    # Profile rows contain height, left and right contour, depth and depth offset.
    y = np.linspace(profile[0][0], profile[-1][0], steps)[:, None]
    l, r, d, z0 = np.moveaxis(PchipInterpolator(np.array(profile)[:, 0], np.array(profile)[:, 1:])(y), -1, 0)
    for front in [True, False]:
        a = np.linspace(-pi / 2, pi / 2, 65 if printed and front else 27)[None, :]
        x = (l + r) / 2 + (r - l) * np.sin(a) / 2
        z = z0 + d * np.cos(a) * (1 if front else -1)
        if detail and front:
            z += detail(x, y) * np.cos(a) ** 0.65
        p = xyz(x, y, z)
        if index == 6 and joint == HEAD:
            # Extend the robe continuously below the original portrait.
            fall = np.clip((y - 209) / 37, 0, 1) ** 1.3
            p[:,:,1] += fall * (67 + 10 * np.cos(8 * a))
            p[:,:,2] += fall * (6 * np.cos(a * 8) - 1)
        textured = printed and front
        paint = 'ffffff' if textured else tint
        uv = None
        if index == 6 and joint == HEAD:
            uv = xyz(128+(x-128)*(1-fall*.29), y,0)[:,:,:2]/256
        n = surface(p, paint, joint, PRINT if textured else MATTE, uv=uv, flip=not front)
        if hair and not (index == 6 and joint == HEAD):
            groom(p, n, hair if front else hair // 4, length, paint, joint, textured, comb)


def sweep(points, radii, tint, joint=BODY, kind=MATTE, flat=1.0, steps=28, strands=0):
    t = np.linspace(0, 1, len(points))
    a = np.linspace(0, 1, steps)
    path = CubicSpline(t, points)(a)
    r = PchipInterpolator(t, radii)(a)[:, None, None]
    tangent = unit(np.gradient(path, axis=0))
    axis = unit(np.cross(tangent, [0, 0, 1]))
    cross = unit(np.cross(tangent, axis))
    angle = np.linspace(0, 2 * pi, 19)[None, :, None]
    p = path[:, None, :] + r * (np.cos(angle) * axis[:, None, :] + flat * np.sin(angle) * cross[:, None, :])
    n = surface(p, tint, joint, kind)
    if strands:
        groom(p, n, strands, 5, tint, joint, False)


def oval(x, y, z, w, h, d, tint, joint=HEAD, kind=SHINE):
    a = np.linspace(-pi / 2, pi / 2, 17)[:, None]
    b = np.linspace(-pi, pi, 29)[None, :]
    p = xyz(x + w * np.cos(a) * np.sin(b), y + h * np.sin(a), z + d * np.cos(a) * np.cos(b))
    surface(p, tint, joint, kind)


def mirror(profile, side):
    return profile if side < 0 else [(y, 256 - r, 256 - l, d, z) for y, l, r, d, z in profile]


def face_relief(x, y):
    # Raised muzzle, brow, inset sockets, rounded cheeks and nose pad.
    u = abs(x - 128)
    def bulge(cx, cy, width, height):
        return np.exp(-((u - cx) / width) ** 2 - ((y - cy) / height) ** 2)
    if index == 7:
        return 16 * bulge(0, 146, 27, 26) + 9 * bulge(35, 88, 30, 25)
    brow = 11 * bulge(33, 132, 23, 10)
    snout = 15 * bulge(0, 168, 24, 19) + 7 * bulge(0, 164, 11, 6)
    eyes = 9 * bulge(33, 150, 12, 12) - 3 * bulge(33, 148, 20, 20)
    if index == 6:
        return eyes + 13 * bulge(0, 197, 15, 12)
    if index in [2, 5]:
        return 16 * bulge(36, 145, 30, 19) + snout
    return snout + eyes + brow * (1 if index in (1, 8) else 0.4) + 8 * bulge(43, 175, 21, 14)


# Hand traced outer boundaries are inset a few units under the guard hairs.
heads = {
    1: [(81,99,157,3,0),(91,79,176,36,0),(121,55,201,59,0),(147,48,208,65,0),(157,43,213,64,0),(162,52,204,62,0),(178,46,210,56,0),(191,57,199,48,0),(204,77,179,35,0),(214,111,145,5,0)],
    2: [(75,115,140,5,0),(86,81,175,37,0),(104,63,193,53,0),(140,49,207,68,0),(172,57,199,61,0),(197,76,180,42,0),(211,108,148,21,0),(213,126,130,1,0)],
    3: [(78,123,133,5,0),(88,91,165,39,0),(111,71,185,57,0),(148,62,194,66,0),(175,65,191,61,0),(195,82,174,42,0),(209,110,146,17,0),(211,126,130,1,0)],
    4: [(67,112,144,6,0),(81,73,183,41,0),(123,49,207,63,0),(150,43,213,67,0),(176,46,210,60,0),(197,69,187,42,0),(211,98,158,22,0),(214,117,139,4,0)],
    5: [(75,111,145,5,0),(89,80,176,40,0),(123,53,203,61,0),(151,43,213,67,0),(160,51,205,64,0),(178,47,209,57,0),(197,68,188,43,0),(211,103,153,23,0),(214,115,141,4,0)],
    6: [(101,100,156,19,0),(120,74,182,49,0),(144,60,196,65,0),(182,59,197,68,0),(209,56,200,66,0),(229,47,209,64,0),(246,41,215,62,0)],
    7: [(72,104,152,6,0),(86,77,179,42,0),(117,60,196,57,0),(143,54,202,68,0),(160,43,213,64,0),(171,57,199,61,0),(187,53,203,53,0),(202,76,180,39,0),(219,111,145,16,0),(221,124,132,1,0)],
    8: [(89,115,141,6,0),(107,83,173,39,0),(133,67,189,56,0),(157,61,195,66,0),(165,53,203,64,0),(172,61,195,61,0),(178,55,201,55,0),(193,76,180,40,0),(208,108,148,22,0),(210,127,129,1,0)]
}
coats = ['', '373439', '80c7b4', '4983bf', 'ef625d', '9f79be', 'eeeef6', '51ab79', '373452']


def portrait():
    fur = coats[index]
    for side, ear in [(-1, EAR_L), (1, EAR_R)]:
        if index in (1, 4, 5, 8):
            profile = {
                1: [(67,43,46,1,1),(77,40,67,13,0),(92,42,85,20,1),(116,50,81,17,0),(139,65,74,2,0)],
                4: [(60,40,49,3,0),(72,34,78,12,0),(90,37,83,18,0),(112,50,77,14,0),(125,63,69,2,0)],
                5: [(61,47,51,1,0),(73,43,72,10,0),(90,43,88,21,0),(110,49,85,17,0),(134,65,76,3,0)],
                8: [(42,29,33,1,0),(56,30,58,9,0),(84,31,87,16,0),(110,35,94,19,0),(135,49,87,13,0),(150,67,74,2,0)]
            }[index]
            loft(mirror(profile, side), fur, ear, True, 680 if index != 8 else 80, 6, -1,
                 lambda x,y: -12 * np.exp(-((abs(x - 128) - 72) / 14)**2 - ((y - 96) / 24)**2))
        if index == 2:
            for y, u, h in [(64,58,34),(101,80,27),(135,89,26),(155,86,22),(177,72,18)]:
                x = 128 + side * u
                sweep([(x,y,4),(x-side*7,y+9,6),(x-side*21,y+h,3)],[0.5,8,13],fur,ear)
        if index == 3:
            loft(mirror([(68,78,80,1,9),(80,74,86,5,10),(94,79,97,9,12),(105,87,93,1,10)],side),
                 fur,ear,True)
            loft(mirror([(110,54,56,2,0),(121,42,61,11,0),(147,32,64,27,2),(174,39,63,18,0),(183,53,60,3,0)],side),
                 '262733',ear,True)
            oval(128+side*83,150,-2,12,30,18,'33323a',ear)
        if index == 7:
            for j,(x,y) in enumerate([(65,55),(49,83),(38,160),(48,190),(62,204)]):
                X = 128 + side * (128-x)
                h = 33 if j<2 else -16
                sweep([(X,y,1),(X-side*9,y+h*.5,2),(X-side*28,y+h,0)],[0.5,10,16],
                      '79be89' if j<2 else '46926d',ear)
    loft(heads[index], fur, HEAD, True, [0,7500,2300,2600,6800,7350,0,2300,3200][index],
         [0,10,4,4,8,11,3,4,5][index], detail=face_relief, steps=66)
    if index == 1:
        loft([(29,130,132,1,7),(46,121,133,6,14),(61,111,145,15,21),(78,106,151,21,32),
              (95,119,137,12,47),(101,127,129,1,51)],'80af21',HAIR,True,1250,8,-1)
        for side in [-1,1]:
            sweep([(128+side*8,86,35),(128+side*17,61,24),(128+side*19,41,15)],[8,5,0.2],'9eca38',HAIR)
    if index == 2:
        loft([(51,126,128,1,4),(62,120,134,6,5),(82,111,144,16,10),(94,121,135,4,17)],fur,HAIR,True)
        # Wraparound translucent-looking visor and projecting temple pieces.
        for side in [-1,1]:
            loft(mirror([(129,54,66,4,16),(142,53,68,9,19),(155,56,72,5,17)],side),'cb2265',HEAD,True)
    if index == 3:
        sweep([(43,119,0),(64,78,0),(96,58,0),(128,52,0),(160,58,0),(192,78,0),(213,119,0)],
              [5,7,8,8,8,7,5],'29272a',HEAD,SHINE)
        sweep([(210,175,9),(210,186,11),(210,194,13)],[1,1,1],'aba598',EAR_R,SHINE)
        star(210,196,14,9,EAR_R,'dad1bd')
    if index == 4:
        # Individual locks, swept from the side part over the brow.
        for j,(x,y,k) in enumerate([(38,129,9),(51,157,12),(66,182,13),(107,138,10),(141,113,8),(172,87,6)]):
            sweep([(151,73,33),(129+j*4,63+j,51),((x+122+j*3)/2,y*.36+43,68),(x,y,66)],
                  [4,k,k,0.25],['201e21','323133','262325','302c2b','232123','312e31'][j],HAIR,SHINE,0.54)
        for j in [0,1]:
            sweep([(145,71,46),(127+20*j,55,42),(95+46*j,47,37)],[8,5,0.2],'292927',HAIR,SHINE)
    if index == 5:
        loft([(51,136,138,1,15),(66,123,138,7,26),(83,103,153,13,39),(97,112,146,9,49)],fur,HAIR,True,1200,8,-1)
    if index == 6:
        loft([(38,116,140,5,1),(47,94,162,29,3),(67,76,180,48,3),(88,66,190,61,4),
              (109,56,198,67,6),(118,55,199,70,8),(129,57,196,63,-2)],'3e3c39',HAIR,True,1100,3,-1)
    if index == 7:
        loft([(28,138,140,1,6),(42,127,142,9,7),(63,108,151,19,14),(81,92,163,23,21),(99,107,142,2,25)],fur,HAIR,True,500,4,-1)
        for side in [-1,1]:
            # Padded, raised goggle rims follow the painted frame.
            x=128+side*36
            loft([(69,x-8,x+8,5,29),(82,x-21,x+21,20,37),(99,x-26,x+26,26,39),
                  (115,x-19,x+19,17,39),(122,x-7,x+7,2,40)],'3c3e37',HEAD,True)
    if index == 8:
        sweep([(121,98,18),(129,84,19),(135,70,17)],[12,7,0.1],fur,HAIR)
    if index in (1,4,8):
        for y in ([87,123] if index==8 else [104]):
            x=224 if index==8 else 213
            ring(x,y,13,7,EAR_R)

def ring(x,y,z,size,joint):
    t = np.linspace(0,pi*2,15)
    sweep(xyz(x+size*np.sin(t),y+size*np.cos(t),z+4*np.sin(t)),[1.8]*len(t),'d5c9b4',joint,SHINE)


def star(x,y,z,r,joint,paint):
    t = np.linspace(0, 2*pi, 11)
    radius = np.where(np.arange(11) % 2, 0.48*r, r)
    path = xyz(x+radius*np.sin(t), y-radius*np.cos(t), z)
    surface(np.stack([path, path * 0.5 + [x*.5,y*.5,z*.5+2],np.tile([x,y,z+4],(11,1))]), paint,joint,SATIN)


def body():
    fur = coats[index]
    plush = index in [1,4,5]
    shirt = {1:'25242b',7:'62534b'}.get(index,fur)
    if index != 6:
        w = [0,63,59,55,65,61,64,57,49][index]
        loft([(188,110,146,13,-2),(211,88,168,32,0),(245,132-w,124+w,43,0),
              (278,128-w,128+w,50,0),(302,142-w,114+w,39,0),(313,108,148,21,0),
              (315,126,130,2,0)],shirt,BODY,False,4100 if plush else 1550,6 if plush else 3)
        for side in [-1,1]:
            X = 128 + side*34
            loft([(289,X-9,X+9,14,2),(307,X-19,X+19,25,11),(322,X-24,X+24,31,14),
                  (331,X-20,X+20,26,13),(333,X-6,X+6,5,13)],fur,BODY,False,520 if plush else 160,4)
            for toe in range(-1,2):
                oval(X+toe*10,321,42-abs(toe)*2,6,6,4,color(fur)*1.08,BODY,MATTE)
        belly = {1:'464449',2:'a1d9c3',3:'77aade',4:'ff9990',5:'be97d5',7:'cdc2a7',8:'565178'}[index]
        loft([(222,124,132,4,35),(244,104,152,9,42),(278,96,160,10,44),
              (298,106,150,7,39),(306,123,133,3,31)],belly,BODY,False,1350 if plush else 550,4)
    for side,joint in [(-1,LEFT),(1,RIGHT)]:
        def X(v):
            return 128+side*v
        reach = [0,70,66,64,73,68,86,66,60][index]
        sweep([(X(35),213,0),(X(reach-13),231,2),(X(reach),257,12),(X(reach),274,23),(X(reach-2),284,28)],
              [6,16,17,14,0.4],shirt if index==1 else fur,joint,strands=1050 if plush else (0 if index==6 else 460))
        if index!=6:
            for j in [-1,0,1]:
                oval(X(reach+j*8),275-abs(j)*3,30,6.6,9,7,fur,joint,MATTE)
        if index in [1,7]:
            lapel = '424047' if index == 1 else '867666'
            sweep([(X(39),206,24),(X(31),226,41),(X(23),249,52),(X(10),282,56)],
                  [2,10,8,0.3],lapel,BODY,SHINE,0.22)
            for j in range(3):
                oval(X(32-j*5),225+j*14,45+j*6,2.5,2.5,2.5,'dccbb1',BODY)
        if index==8:
            for j,edge in enumerate([(110,213),(99,263),(78,290)]):
                x,y=edge
                sweep([(X(40),234,-8),(X(70),218+j*14,-18),(X(x),y,-22)],
                      [9,18,0.1],'494363',joint,MATTE,0.26)
                sweep([(X(40),234,-5),(X(70),202+j*14,-13),(X(x),y,-21)],[4,3,0.4],'292541',joint)
    if index in (1,5,8):
        sweep([(81,210,12),(101,219,38),(128,222,47),(155,219,38),(175,210,12)],
              [5,8,8,8,5],'201f29',BODY,SHINE)
        for j in range(-2,3):
            x = 128 + 17*j
            oval(x,222-j*j*1.4,55-4*j*j,3.8,3.8,4,'b4a6bf',BODY)
    if index == 3:
        # Headphone cable and a little embroidered sound wave.
        sweep([(49,174,-4),(51,226,-3),(76,267,38),(96,260,50)],[2,2,2,1],'33333a')
        for j,h in enumerate([4,8,13,7,4]):
            x=116+6*j
            sweep([(x,267-h,54),(x,267,55),(x,267+h,55)],[1,2,1],'e5f5ff',steps=8)
    if index == 8:
        star(128,226,58,9,BODY,'79e1f6')
    if index==2:
        for j in range(-6,7):
            ring(128+7*j,226-0.4*j*j,47-.7*j*j,4,BODY)
    if index in (1,4,5,7,8):
        sweep([(157,289,-20),(197,297,-28),(219,280,-26),(224,255,-21),(215,241,-19)],
              [7,13,16,11,.2],fur,TAIL,strands=1200 if plush else 240)
    for side in ([0] if index==7 else [-1,1]):
        x=128+side*33
        y=[0,150,151,149,147,144,152,146,155][index]
        w=30 if index==7 else 16
        oval(x,y,94,w,w*.95,4,fur,LIDS,MATTE)
        sweep([(x-w,y-2,96),(x,y+3,99),(x+w,y-2,96)],[.2,1.8,.2],'231d29',LIDS)


def gift():
    # Soft-sided bonbon box with a separate cap and folded satin ribbon.
    red, gold = 'e73948','ffbc34'
    def box(x,y,z,w,h,d,r,paint,joint):
        a=np.linspace(-pi,pi,97)[None,:]
        b=np.linspace(-pi/2,pi/2,41)[:,None]
        def soft(v):
            return np.sign(v)*abs(v)**r
        p=xyz(x+w*soft(np.sin(a))*soft(np.cos(b)),y+h*soft(np.sin(b)),z+d*soft(np.cos(a))*soft(np.cos(b)))
        surface(p,paint,joint,SATIN)
    box(128,215,0,92,83,73,0.27,red,BODY)
    box(128,215,0,16,83.5,74,.25,gold,BODY)
    box(128,144,0,104,28,83,.30,'fb4b50',HEAD)
    box(128,144,0,18,28.6,84,.26,gold,HEAD)
    for side, joint in [(-1,LEFT),(1,RIGHT)]:
        x=128+side*48
        oval(x,211,74,17,22,8,'451627',BODY)
        oval(x-4,205,82,5.6,6.3,2,'ffffff',BODY)
        oval(x+6,216,82,2,2,1,'ffe6bd',BODY)
        oval(x+side*11,237,73,14,6,2,'ff887c',BODY,MATTE)
        sweep([(x-11,183,75),(x,179+side*3,76),(x+10,182,75)],[1,3,.5],'862731',BODY)
        oval(128+side*48,302,-6,24,17,35,'9c2841',BODY,SATIN)
        sweep([(128+side*82,222,2),(128+side*102,238,14),(128+side*108,253,34)],
              [8,10,5],red,joint)
        oval(128+side*106,253,35,15,17,14,'fff2da',joint,MATTE)
        # Ribbon loops with a folded upper edge, central pinch and two tails.
        path=[(128+side*u,y,z) for u,y,z in [(0,102,4),(22,77,-6),(61,53,-12),(76,68,-3),(71,95,9),(37,104,19),(0,102,17)]]
        t=np.linspace(0,1,53)
        v=np.linspace(-1,1,13)[None,:]
        p=CubicSpline(np.linspace(0,1,len(path)),path)(t)[:,None,:]
        edge=unit(np.cross(np.gradient(p,axis=0),[0,0,1]))
        cloth=p+xyz(0,0,1)*((16+9*np.sin(t*pi))*v.T).T[:,:,None] + edge*(8*v+4*v*v)[:,:,None]
        surface(cloth,gold,HEAD,SATIN)
        sweep([(128,104,17),(128+side*48,112,55),(128+side*82,120,68),(128+side*85,151,89)],
              [5,12,11,8],gold,HEAD,SATIN,.25)
        for i in range(3):
            star(128+side*(38+i*30),126+(i%2)*32,100,7+i*2,SPARKS,'ffe388')
    box(128,99,23,23,20,21,0.6,'ffce53',HEAD)
    sweep([(108,246,76),(128,257,78),(148,246,76)],[1.2,4.2,1.2],'592032',BODY)
    oval(128,256,82,7,2,1,'ff8692',BODY,MATTE)
    for side in [-1,1]:
        oval(128+side*48,211,85,18,23,3,red,LIDS,MATTE)


def export():
    # MCM1, then groups of joint, material, vertex count, triangle index count.
    # 36 byte interleaved vertex: position, normal, uv, RGBA8.
    output = bytearray(b'MCM1')
    for (joint, kind), parts in sorted(batches.items()):
        while parts:
            total, vertices, indices = 0, [], []
            while parts and len(parts[0][0]) + total <= 65535:
                v, i = parts.pop(0)
                vertices.append(v)
                indices.append(i + total)
                total += len(v)
            assert total
            v, i = np.vstack(vertices), np.concatenate(indices)
            assert i.min() >= 0 and i.max() < total and len(i)%3 == 0
            assert np.isfinite(v[:,:32].copy().view('<f4')).all()
            output += struct.pack('<BBHI', joint, kind, total, len(i))
            output += v.tobytes() + i.astype('<u2').tobytes()
    file = OUT / f'marco_companion_{index}.mesh.b64'
    file.write_bytes(base64.encodebytes(zlib.compress(output, 9)))
    print(index, len(output))


if __name__ == '__main__':
    for index in range(9):
        batches = defaultdict(list)
        rng = np.random.default_rng(86420+index)
        if index:
            portrait()
            body()
        else:
            gift()
        export()
