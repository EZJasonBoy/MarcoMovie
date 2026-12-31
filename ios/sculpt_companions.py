# Copyright (C) 2026 Pilipala. SPDX-License-Identifier: GPL-3.0-only
"""Rebuild the bundled articulated meshes with Python 3, numpy, scipy, scikit-image and Pillow.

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
        textured = printed and front
        paint = 'ffffff' if textured else tint
        n = surface(p, paint, joint, PRINT if textured else MATTE, flip=not front)
        if hair:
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
                sweep([(x,y,4),(x-side*7,y+9,6),(x-side*34,y+h,3)],[0.5,8,13],fur,ear)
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


# Rest silhouettes are authored in the portrait's pixel space. Each torso row
# gives height, midline, half breadth, half depth and forward displacement.
# The two following splines trace shoulder, elbow, carpus and paw in 3D.
SKIN = 10
poses = {
    1: ([(175,128,22,21,-10),(194,128,41,35,-7),(214,129,50,43,-6),(236,127,53,48,-4),
         (258,125,49,45,-4),(277,123,51,43,-3),(292,122,46,37,-7),(305,121,12,12,-10)],
        [(89,225,0,19),(74,244,4,18),(65,261,14,17),(63,275,26,16),(66,281,33,14)],
        [(169,222,2,16),(190,239,3,18),(204,257,10,16),(195,268,27,15),(180,265,35,14)],
        [(95,322,24),(158,322,11)]),
    2: ([(175,128,20,25,-5),(203,128,40,37,-4),(220,128,42,40,-2),(242,130,46,43,2),
         (266,132,52,50,4),(283,132,53,49,3),(297,131,45,39,1),(308,130,15,16,-2)],
        [(92,226,0,16),(77,246,9,15),(74,265,21,14),(82,276,37,13),(91,276,46,12)],
        [(164,223,1,16),(184,237,7,15),(204,238,17,15),(219,220,28,13),(225,204,36,16)],
        [(101,322,9),(165,321,22)]),
    3: ([(182,128,23,22,-4),(207,126,41,39,-6),(222,128,46,41,-5),(245,130,46,44,0),
         (265,134,51,49,3),(281,136,52,47,2),(298,137,42,33,0),(304,137,18,15,-2)],
        [(91,223,3,18),(76,232,7,17),(57,234,18,17),(41,218,27,15),(34,194,34,14),(39,171,39,17)],
        [(163,222,0,17),(187,238,7,16),(201,249,18,15),(209,263,26,14),(211,271,29,14)],
        [(95,310,36),(169,321,8)]),
    4: ([(170,126,20,20,-5),(199,128,39,38,-2),(219,125,50,42,0),(241,124,48,45,4),
         (258,120,46,43,6),(272,113,49,41,4),(286,112,44,35,0),(296,110,18,16,-3)],
        [(84,224,0,18),(65,236,1,17),(47,248,-6,16),(33,254,-11,15),(25,254,-15,13)],
        [(165,224,7,17),(178,240,17,17),(193,247,37,16),(211,244,60,19),(219,239,67,17)],
        [(62,297,-39),(154,315,48)]),
    5: ([(184,128,23,24,-9),(203,128,40,38,-9),(216,127,47,42,-5),(236,128,43,40,-5),
         (254,132,40,39,-5),(268,137,44,41,-4),(286,139,48,42,-2),(300,140,35,31,-5),(308,140,11,9,-8)],
        [(89,226,1,16),(72,244,2,16),(64,257,9,14),(76,266,22,13),(87,261,31,14)],
        [(164,222,0,16),(184,239,6,15),(198,258,17,14),(207,272,24,13),(211,278,29,12)],
        [(117,322,22),(166,322,3)]),
    6: ([(155,128,38,37,0),(186,128,68,65,0),(210,128,70,66,0),(231,126,71,64,-2),
         (253,120,75,64,-4),(277,116,80,60,-11),(307,118,87,56,-18),(319,120,76,45,-21),(324,120,9,8,-22)],
        [(77,217,0,19),(53,232,9,17),(31,229,18,16),(21,211,23,13),(19,201,22,10)],
        [(177,217,1,21),(195,227,2,18),(213,242,11,16),(224,260,24,14),(225,268,32,11)], []),
    7: ([(182,128,27,21,-6),(209,130,44,44,-6),(225,131,50,44,-6),(244,134,50,43,-3),
         (267,133,54,48,1),(282,133,56,48,1),(297,131,43,31,0),(306,131,11,10,0)],
        [(88,231,0,17),(71,252,1,18),(72,268,16,16),(83,270,34,14),(96,256,45,15)],
        [(174,228,0,18),(194,240,3,17),(210,255,11,16),(217,271,21,15),(216,281,27,14)],
        [(100,321,24),(168,322,6)]),
    8: ([(170,128,21,21,-3),(198,128,39,35,-4),(216,128,44,39,-1),(230,128,43,40,1),
         (249,128,38,36,2),(266,128,37,35,0),(283,128,31,27,-5),(293,128,10,9,-8)],
        [(93,222,1,14),(76,236,4,13),(56,244,12,12),(42,244,18,11),(35,240,22,11)],
        [(163,222,1,14),(180,235,3,13),(197,240,12,12),(212,235,18,11),(220,227,22,11)],
        [(96,300,-14),(157,310,-6)])
}


def fade(x, start, finish):
    a = np.clip((x-start) / (finish-start), 0, 1)
    return a*a*(3-2*a)


def blend(a, b, width):
    w = np.clip(0.5 + (a-b)/(2*width), 0, 1)
    return a + (b-a)*w - width*w*(1-w), w


def axial_field(x, y, z, profile, head=False):
    # Distance to an asymmetric spline loft. Ease the jaw into the nape
    # behind it, keeping the muzzle and under-chin crease in the foreground.
    rows = np.asarray(profile, dtype=float)
    low, high = rows[0,0], rows[-1,0]
    curve = PchipInterpolator(rows[:,0],rows[:,1:])
    mid, w, depth, forward = np.moveaxis(curve(y.clip(low,high)), -1, 0)
    if head:
        mid, w = (mid+w)/2, (w-mid)/2
    u = (x-mid)/w
    if head:
        forward = forward + face_relief(x,y)*np.maximum(0, 1-u*u)**0.33 * fade(z,0,33)
    v = (z-forward)/depth
    distance = (np.sqrt(u*u+v*v)-1)*np.minimum(w,depth)
    over = np.maximum(low-y,y-high)
    return np.maximum(distance,over).astype('f')


def limb_field(p, controls):
    # Sweep a continuously tapering, curved centreline. Local evaluation
    # bounds keep the full-resolution field affordable in the authoring tool.
    seq = np.linspace(0,1,len(controls))
    path = PchipInterpolator(seq,controls)(np.linspace(0,1,16))
    d = np.full(p.shape[:-1], 128., 'f')
    start = np.min(path[:,:3],axis=0)-44
    end = np.max(path[:,:3],axis=0)+44
    mask = np.all((p >= start) & (p <= end),axis=-1)
    q = p[mask]
    res = d[mask]
    for a,b in zip(path,path[1:]):
        v = (b-a)[:3].astype('f')
        r = q-a[:3].astype('f')
        t = (np.einsum('ij,j->i',r,v)/max(0.001,np.dot(v,v))).clip(0,1)
        delta = r-t[:,None]*v
        dist = np.sqrt(np.einsum('ij,ij->i',delta,delta))-a[3]-t*(b[3]-a[3])
        res = np.minimum(res,dist)
    d[mask] = res
    return d


def sculpt():
    from skimage.measure import marching_cubes
    from scipy.ndimage import map_coordinates, gaussian_filter
    from scipy.sparse import coo_matrix
    profile, arm_l, arm_r, feet = poses[index]
    step = 2.5
    origin = np.array([-14,43,-95],dtype='f')
    dims = (115,125,87)
    grid = np.moveaxis(np.indices(dims,dtype='f'),0,-1)*step+origin
    x,y,z = np.moveaxis(grid,-1,0)
    if index == 6:
        # Single moving fabric shell. Wave the hem across the full width
        # (including its underside) and taper each fold towards the chest.
        drop = fade(y,212,300)
        phase = (x-116)*.096 + .013*(y-308) + .012*z
        spine_y = y + drop*(10*np.cos(phase)+4*np.sin(phase*.5)+10)
        spine_z = z + drop*(6*np.cos(phase+1.3)+4*np.sin(phase*.5))
        profile = [(101,128,24,18,0),(120,128,54,49,0),(144,128,68,65,0)] + profile[1:]
        nose = face_relief(x,y)*fade(z,20,65)*fade(y,217,195)
        trunk = axial_field(x,spine_y,spine_z-nose,profile)
    else:
        trunk = axial_field(x,y,z,profile)
    left, right = limb_field(grid,arm_l),limb_field(grid,arm_r)
    arms = np.minimum(left,right)
    # Sculpt thumb pads and short fingertip clefts into the surface of each paw.
    if index != 6:
        for side, path in [(-1,arm_l),(1,arm_r)]:
            px,py,pz,r = path[-1]
            up = py<225
            sign = -1 if up else 1
            for j in (-1,0,1):
                finger = np.sqrt((x-px-j*r*.53)**2+(y-py-sign*(.68-.15*abs(j))*r)**2+(z-pz-.44*r)**2)-r*.485
                arms = blend(arms,finger,3.2)[0]
            thumb = np.sqrt((x-px+side*r*.83)**2+(y-py+sign*3)**2+(z-pz-r*.48)**2)-r*.50
            arms = blend(arms,thumb,4.5)[0]
    for side,(px,py,pz) in zip([-1,1],feet):
        hip = (profile[-2][1]+side*(18 if index==8 else 23),profile[-3][0], -5)
        radius = 13 if index==8 else 19
        knee = (px-side*4, py-18, pz*.25)
        if index==4 and side<0:
            knee=(84,292,-22)
        field = limb_field(grid,[(*hip,radius+5),(*knee,radius),(px,py-4,pz-2,radius*.79)])
        # Rotate both the anklet and the sole with the stride.
        a = side*(.42 if index!=4 else .6)
        u = ((x-px)*np.cos(a)-(z-pz)*np.sin(a))/radius
        v = ((x-px)*np.sin(a)+(z-pz)*np.cos(a))/radius
        h = (y-py)/radius
        if index==4 and side>0:
            h,v = h*.73-v*.68,h*.68+v*.73
        paw = (np.sqrt((u/1.16)**2+(h/.78)**2+(v/1.48)**2)-1)*radius
        for j in [-1,0,1]:
            toe = (np.sqrt(((u-j*.56)/.47)**2+(h/.62)**2+((v-1.01+abs(j)*.15)/.53)**2)-1)*radius*.5
            paw = blend(paw,toe,2.)[0]
        foot = blend(field,paw,8.)[0]
        if index!=4:
            foot = np.maximum(foot,y-332)
        trunk = blend(trunk,foot,12.)[0]
    head = np.full_like(trunk,200.) if index==6 else axial_field(x,y,z,heads[index],True)
    core, neck = blend(trunk, head, 12.)
    joined, sleeve = blend(core,arms,6+12*fade(y,261,218))
    skin = gaussian_filter(joined, .64)
    points, faces, normals, _ = marching_cubes(skin,level=0.,allow_degenerate=False)
    p = points*step+origin
    n = -normals
    first = p[faces[:1000]]
    if (np.cross(first[:,1]-first[:,0],first[:,2]-first[:,0])*n[faces[:1000,0]]).sum() < 0:
        faces = faces[:,::-1]
    # Smooth only the high frequency stair steps; keep the carved paw grooves.
    a,b,c = faces.T
    adjacency = coo_matrix((np.ones(len(a)*3),(np.r_[a,b,c],np.r_[b,c,a])),shape=(len(p),len(p))).tocsr()
    from scipy.sparse.csgraph import connected_components
    if connected_components(adjacency,directed=False,return_labels=False) != 1:
        raise ValueError(f"Disconnected anatomy in character {index}")
    count = np.maximum(1,np.asarray(adjacency.sum(1)))
    for amount in [.38,-.25,.32]:
        p += amount*(adjacency@p/count-p)
        n = unit(n+adjacency@n/count)
    def sample(field, pos=p):
        return map_coordinates(field,((pos-origin)/step).T, order=1, mode='nearest')
    x,y,z = p.T
    arm = fade(sample(sleeve),.05,.95)*fade(abs(x-128),24,58)
    arm = np.maximum(arm, fade(sample(core)-sample(arms),0,8)*fade(y,221,246))
    arm *= np.maximum(fade(y,213,244),fade(abs(x-128),52,73))
    w_head = (1-arm) * (fade(y,260,214) if index==6 else
                         np.maximum(fade(sample(neck),.05,.95),fade(y,230,185)))
    # Hand-painted influence ramps are independent of anatomy for the two
    # raised hands. The elbows can bend without affecting the face.
    weights = np.c_[w_head,arm*np.sign(x-128)]
    weights[:] = np.clip(weights,-1,1)
    dark = np.zeros(len(p))
    for reach, strength in [(5,.13),(13,.19),(29,.23),(51,.09)]:
        dark += strength*np.maximum(0, 1-sample(skin,p+n*reach)/reach)
    ao = np.clip(1.0-dark, .40, 1.0)
    return p,n,faces,weights,ao
def dye(p, n, weights, ao):
    # Project the existing portrait over the face and blend its material into
    # longer fibres below the jaw. The belly and inner paw are coat patterns.
    from PIL import Image
    x,y,z = p.T
    arms = abs(weights[:,1])
    chest = (1-arms)*fade(z, 7,36)
    axis = PchipInterpolator(*np.array(poses[index][0])[:,:2].T)(y.clip(205,293))
    u = x-axis
    belly = ['', '615c60','bef4da','8dcaf5','ffd0a7','ddbae7','f4f5fc','e5ce9f','696995'][index]
    base = np.tile(color(coats[index]), (len(x),1)).astype(float)
    bib = np.sqrt((u/(32 if index!=8 else 22))**2 + ((y-254)/50)**2)
    marks = fade(bib,1.22,.44)*chest
    if index==4:
        marks = chest*fade(y+abs(u)*1.18 + 4*np.cos(u*.44), 287,271)
    if index==5:
        marks = chest*fade(y+abs(u)*.85,275,251)
    if index==6:
        marks = fade(y,228,301)
    if index==7:
        arms = np.maximum(arms,fade(z,39,52)*fade(-u,20,30))
    if index in (1,7):
        # Cut the shape of the biker jacket and the mechanic's vest directly
        # on the torso. Sleeveless armholes and curved lower hems expose fur.
        jacket = fade(abs(u),22+.18*(y-228),27+.18*(y-228))*fade(y,292,283)
        jacket *= (1-arms)*fade(y,198,217)
        base = base*(1-jacket[:,None])+jacket[:,None]*color('252331' if index==1 else '70523b')
        marks *= (1-jacket)
    base += (color(belly)-base)*marks[:,None]
    if index in (3,4,5,8):
        socks = fade(y,302,328) * fade(n[:,2],-.5,.8)
        base += (color(belly)-base)*socks[:,None]*.45
    if index==2:
        for side in [-1,1]:
            for cx,cy,r in [(40,251,4),(46,261,3),(38,266,2.7),(42,274,3.1),(32,257,2)]:
                spot = fade((u-side*cx)**2+(y-cy)**2, (r+1.8)**2, r*r*.5)*fade(z,-1,19)
                base += (color('299f8a')-base)*spot[:,None]
    if index==6:
        folds = np.sin((x-116)*.096 + .013*(y-308) + .012*z)
        base *= (1-.13*fade(y,216,320)*(.65+.6*folds))[:,None]
    texture = np.asarray(Image.open(OUT.parent/'avatars'/f'avatar_punk_{index}.png').convert('RGB'))
    ink = texture[np.int32(y.clip(0,255)),np.int32(x.clip(0,255))]
    brush = fade(z,1,22)*fade(y,215,200)*(1-arms)
    if index==6:
        brush = fade(z,0,14)*fade(y,247,217)*(1-arms)
    base += (ink-base)*brush[:,None]
    occlusion = (.78+.22*ao)*fade(y,223,180) + ao*fade(y,180,223)
    if index==6:
        occlusion = 1 - (1-occlusion)*.36
    if index!=6:
        shadow = .26*np.exp(-((y-212)/13)**2) * fade(z,0,30)
        occlusion *= (1-shadow)
    return np.clip(base * occlusion[:,None],0,255)


def paint_coat(p,n,faces,weights,ao):
    shades = dye(p,n,weights,ao)
    # Keep a texture on the rigid face for the high frequency eye, mouth and
    # fur detail. Both sides of this material seam share positions and normals.
    on_face = (p[:,2]>1) & (p[:,1]<(219 if index==6 else 196)) & (weights[:,0]>.99999)
    front = on_face[faces].all(axis=1)
    for use_print in (True,False):
        subset = faces[front == use_print]
        indices, remap = np.unique(subset.ravel(),return_inverse=True)
        if use_print:
            emit(p[indices], n[indices], remap, 'ffffff',HEAD,PRINT)
        else:
            emit(p[indices],n[indices],remap,shades[indices],SKIN,MATTE,weights[indices])
    if index==6:
        return
    # Sample triangle area rather than the UV grid. Necks, wrists and flexing
    # elbows carry the same strand density, colour and bind weights as the skin.
    a,b,c = np.moveaxis(p[faces],1,0)
    area = np.linalg.norm(np.cross(b-a,c-a),axis=1)
    area *= .16+.84*fade((a[:,2]+b[:,2]+c[:,2])/3,-32,14)
    samples = [0,29500,12700,7100,32100,32500,0,14100,13000][index]
    tri = faces[rng.choice(len(faces),samples,p=area/area.sum())]
    bary = rng.dirichlet([1,1,1],samples)
    def values(arr):
        return np.einsum('ijk,ij->ik',arr[tri],bary)
    root = values(p)
    normal = unit(values(n))
    tint = values(shades)
    bind = values(weights)
    x,y,z = root.T
    u = abs(x-128)
    bare = (y < 195 - .19*u + 3*np.cos(x*.35)) & (y>112)&(u<58)&(z>0)
    if index in [2,5,7]:
        bare |= (y<185)&(u<74)&(z>0)
    if index==4:
        bare |= (x<178)&(y<190)&(z>0)
    arm = abs(bind[:,1])
    if index in [1,7]:
        bare |= (y>209)&(y<291)&(u>20)&(arm<.55)
    if index==7:
        bare |= (y>209)&(y<291)&(arm<.55)
    if index==3:
        bare |= (y<198)&(u<64)&(z>0)
    bare |= (abs(x-128)<41)&(y<201)&(z>0)&(index==7)
    bare |= (arm>.75)&(y>255)&(z>22)&(index==7)
    bare |= (x>203)&(z>71)&(index==4)
    keep = ~bare
    root, normal, tint, bind = (m[keep] for m in (root,normal,tint,bind))
    x,y,z = root.T
    k=len(root)
    swirl = .27*np.sin(x*.19+y*.09) + .12*np.sin(x*.36-y*.23)
    chest = fade(y,193,218)*fade(y,311,280)
    flow = xyz((.74-.49*chest)*np.tanh((x-128)/37)+swirl,1+.22*swirl,.17)
    flow = unit(flow-normal*np.sum(flow*normal,axis=1,keepdims=True))
    length = [0,8,2.7,2.5,8,10,0,3.8,4.5][index]
    reach = length * (.9+.24*np.cos(y*.3+x*.2)) * rng.uniform(.62,1.34,k)
    reach *= 1-.41*fade(y,290,330)
    noise = rng.normal(0,.17,root.shape)
    tangent = unit(.59*normal+flow+noise)
    width = unit(np.cross(tangent, normal*.48+[0,0,.69])) * rng.uniform(.32,.85,(k,1))
    bend = root+(tangent*.44+normal*.21)*reach[:,None]
    tip = root + (tangent+.19*flow)*reach[:,None]
    root -= normal*.52
    points = np.stack([root-width,root+width,bend-width*.56,bend+width*.56,tip],axis=1)
    rgb = tint[:,None,:]*rng.uniform(.79,1.16,(k,1,1))*np.array([.74,.74,1.,1.,1.22])[None,:,None]
    for start in range(0,k,12000):
        part = slice(start,start+12000)
        f = np.arange(len(points[part]))[:,None]*5 + [0,1,2,2,1,3,2,3,4]
        emit(points[part],np.repeat(unit(normal[part]+noise[part]),5,axis=0),f,
             rgb[part].reshape(-1,3),SKIN,PLUSH,np.repeat(bind[part],5,axis=0))


def body():
    p,n,faces,weights,ao = sculpt()
    paint_coat(p,n,faces,weights,ao)
    fur = coats[index]
    accessories(fur)
    for side in ([0] if index==7 else [-1,1]):
        x=128+side*33
        y=[0,150,151,149,147,144,152,146,155][index]
        w=30 if index==7 else 16
        oval(x,y,94,w,w*.95,4,fur,LIDS,MATTE)
        sweep([(x-w,y-2,96),(x,y+3,99),(x+w,y-2,96)],[.2,1.8,.2],'231d29',LIDS)


def accessories(fur):
    # Tail centre lines follow the hip and counterbalance each character's pose.
    tails = {
        1: ([(111,280,-26),(60,302,-42),(31,286,-38),(21,257,-28),(25,246,-22)],[11,18,18,12,.6]),
        2: ([(141,281,-24),(189,298,-21),(214,289,-9),(223,278,-3),(224,265,0)],[22,16,10,5,.5]),
        4: ([(120,273,-21),(164,284,-34),(195,280,-37),(210,267,-33)],[16,21,16,.1]),
        5: ([(148,290,-19),(187,312,-27),(222,307,-32),(241,283,-30),(240,262,-21)],[12,16,14,11,1]),
        7: ([(118,285,-20),(74,302,-24),(42,290,-17),(35,273,-19)],[16,13,9,.6]),
    }
    if index in tails:
        path,radii = tails[index]
        sweep(path,radii,fur,TAIL,strands=1750 if index in [1,4,5] else 120)
    if index in (1,7):
        # Stitched asymmetric lapels, piping and hardware laid along the actual
        # jacket contours, with the cyclops's near arm in front of the fabric.
        for side in [-1,1]:
            def x(off):
                return (127 if index==1 else 132)+side*off
            if index==1:
                outer=[(x(41),207,21),(x(46),225,24),(x(34),235,36),(x(43),241,29),
                       (x(27),262,42),(x(15),281,45)]
                inner=[(x(28),208,35),(x(26),224,43),(x(23),234,48),(x(22),241,49),
                       (x(17),262,49),(x(14),281,46)]
            else:
                outer=[(x(41),213,23),(x(44),225,23),(x(39),241,32),(x(42),266,34),(x(40),285,30)]
                inner=[(x(30),214,34),(x(23),228,41),(x(22),241,44),(x(21),266,49),(x(19),286,44)]
            edge = np.linspace(0,1,len(outer))
            t=np.linspace(0,1,39)
            left,right = [PchipInterpolator(edge,line)(t)[:,None,:] for line in (outer,inner)]
            u=np.linspace(0,1,8)[None,:,None]
            fold = left*(1-u)+right*u + [0,0,1]*np.sin(u*pi)*2.5
            fabric = '46434c' if index==1 else '765742'
            surface(fold,fabric,BODY,SATIN,flip=side==1)
            sweep(inner,[1]*len(inner),'99929c' if index==1 else 'd3aa7f',BODY,SHINE)
            if index==1 or side>0:
                for j in (10,21,28):
                    px,py,pz = fold[j,4]
                    oval(px,py,pz+1,2.3,2.3,2,'d9d4c6',BODY)
        if index==7:
            # Cross-body tool strap, bronze buckle and a stitched envelope pocket.
            sweep([(94,219,28),(103,237,42),(132,256,55),(163,271,47),(178,285,32)],
                  [5,6,6,6,4],'513931',BODY,MATTE,.38)
            sweep([(117,239,54),(110,249,54),(123,257,57),(130,247,57),(117,239,54)],[1.8]*5,'e2aa63',BODY,SHINE)
            loft([(259,156,182,1,43),(265,151,189,7,46),(285,152,189,7,42),(293,158,182,3,40)],
                 'a36c3b',BODY)
            sweep([(152,269,52),(167,275,55),(187,269,52)],[1.2,2.4,1.2],'e6b977')
            oval(169,275,57,3,3,2,'ffcf75',BODY)
    if index in (1,5,8):
        z0 = {1:49,5:47,8:44}[index]
        sweep([(84,207,18),(101,216,z0-8),(128,220,z0),(155,216,z0-8),(172,207,18)],
              [5,7,7,7,5],'26202c',BODY,SHINE)
        for j in range(-2,3):
            x = 128 + 17*j
            if index==5:
                sweep([(x,219-j*j*1.6,z0+5-4*j*j),(x,224-j*j*1.6,z0+11-4*j*j),
                       (x,229-j*j*1.8,z0+15-4*j*j)],[4,3,.2],'c3b7ca',BODY,SHINE)
            else:
                oval(x,220-j*j*1.5,z0+7-4*j*j,3.4,3.4,3.4,'c3b7ca',BODY)
    if index==2:
        for side,joint in [(-1,LEFT),(1,RIGHT)]:
            for j in [0,1]:
                x = 128+side*(47+j*11)
                sweep([(x,231+j*10,2),(x+side*8,225+j*11,1),(x+side*17,215+j*11,-1)],
                      [10,7,.25],'79c9b5',joint)
        for j in range(-6,7):
            t = np.linspace(0,pi*2,15)
            path = xyz(128+7*j+5*np.sin(t),221-.33*j*j+(3 if j%2 else 4)*np.cos(t),48-.68*j*j+2*np.sin(t))
            sweep(path,[1.55]*len(t),'737782' if j%2 else 'c4c8ca',BODY,SHINE)
        for y in (218,224):
            t=np.linspace(0,2*pi,19)
            sweep(xyz(219+14*np.cos(t),y+5*np.cos(t),28+15*np.sin(t)),[2.5]*19,'ed5095',RIGHT,SATIN)
    if index==3:
        # A soft wrist cuff below the raised headphone hand.
        t=np.linspace(0,2*pi,25)
        sweep(xyz(34+14*np.cos(t),196+3*np.cos(t),33+15*np.sin(t)),[3.3]*25,'22375e',LEFT)
        sweep([(208,174,-3),(200,218,-2),(195,266,2),(189,294,20),(167,282,44)],[1.8]*5,'363244')
        for j,h in enumerate([4,8,14,7,4]):
            x=120+6*j
            sweep([(x,260-h,54),(x,260,56),(x,260+h,55)],[1,2.1,1],'def3ff',steps=8)
    if index==4:
        # A wind-swept folded silk kerchief, with a cut-back fork behind the shoulder.
        sweep([(76,202,23),(91,214,37),(121,221,54),(151,216,46),(175,202,12)],
              [5,9,9,10,4],'126674',BODY,SATIN)
        sweep([(86,205,28),(101,217,49),(122,224,60),(153,217,53),(167,208,28)],
              [1,2,2,2,1],'6adecb',BODY,SATIN)
        for j in (0,1):
            p=[(92,214,14),(66,218,4),(41,207+j*14,-5),(14+j*9,202+j*26,-14)]
            sweep(p,[7,10,9,1],'118c96' if j==0 else '0b535e',BODY,SATIN,.38)
        oval(216,240,84,9,6,3,'bd424a',RIGHT,MATTE)
        for x in (207,218,229):
            oval(x,249 if x!=218 else 252,81,3,3,2,'a73c4b',RIGHT,MATTE)
    if index==5:
        t=np.linspace(0,2*pi,25)
        sweep(xyz(199+16*np.cos(t),261-6*np.cos(t),20+17*np.sin(t)),[4]*25,'47314e',RIGHT)
        for j in (-1,0,1):
            oval(205+8*j,260-3*j,38-abs(j)*2,2.5,2.5,2.5,'d5c4dd',RIGHT)
        star(128,232,63,12,BODY,'ffdbc5')
    if index==8:
        star(128,225,56,11,BODY,'79e1f6')
        for side, joint in [(-1,LEFT),(1,RIGHT)]:
            # One tensioned wing membrane, not separate feathers. Pin the
            # scallops to the tips of the finger bones.
            t=np.linspace(0,1,55)[:,None]
            v=np.linspace(0,1,23)[None,:]
            inner=xyz(128+side*(38+45*t),219-37*np.sin(t*pi)+7*t,-15+3*t)
            outer=xyz(128+side*(36+87*t),297-87*t-18*np.abs(np.sin(3*t*pi)),-17-8*t)
            membrane = inner*(1-v[:,:,None])+outer*v[:,:,None]
            membrane[:,:,2] -= 6*np.sin(pi*v)*np.abs(np.sin(3*t*pi))
            surface(membrane,'514675',joint,flip=side<0)
            edge=inner[::9].reshape(-1,3)
            sweep(edge,[5,5,4,4,3,2,1],'292644',joint)
            for j in [1,2,3]:
                rib = membrane[j*18,::2]
                sweep(rib,np.linspace(3,.4,len(rib)),'292644',joint)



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
    # 36 bytes per vertex. Position, normal, UV (SKIN uses head and signed arm weight), RGBA8.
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
    import sys
    for index in (map(int,sys.argv[1:]) if sys.argv[1:] else range(9)):
        batches = defaultdict(list)
        rng = np.random.default_rng(86420+index)
        if index:
            portrait()
            body()
        else:
            gift()
        export()
