"""MarcoBuddy character studio | Blender 5.2, NumPy, SciPy.
Run offline with Python 3.13 and bpy 5.2, numpy and scipy. No Blender
dependencies are required by prepare_ios.py, the app or the CI build.
Set BUDDY to the cast index (1..8) and BUDDY_OUT to a scratch directory.
Cast order: sprout duck, berry rabbit, aviator bear, lime dragon, penguin,
checker ghost, cloud elephant, spring whale. Keep slot numbers stable.
Copy buddy-N.mesh.b64 to Resources/companions/marco_companion_N.mesh.b64.
For portraits render 0_0_2_1 at SIZE=640 SAMPLES=16 and downsample to
256x256. Slot 6 retains the original illustration as the profile avatar.
EXPORT=1 writes the mobile rig. SAVE=1 saves the animated .blend instead.
Additional arguments: yaw_pitch_closeup_frame, e.g. -35_5_0_60.
"""

import sys, os, math
import bpy
import numpy as np
from mathutils import Matrix, Vector
from scipy.interpolate import CubicSpline, PchipInterpolator
from pathlib import Path
from math import pi, sin, cos
from bpy import data as D, context as C, ops as O

O.wm.read_factory_settings(use_empty=True)
out = Path(os.environ.get("BUDDY_OUT", Path(__file__).resolve().parent / ".build" / "buddy-studio"))
out.mkdir(exist_ok=True, parents=True)
rng = np.random.default_rng(907)


def vec(x, y, z):
    return np.stack(np.broadcast_arrays(x, y, z), axis=-1)


def unit(x):
    return x / np.maximum(1e-9, np.linalg.norm(x, axis=-1, keepdims=True))


def blend(x):
    return np.array(x)[..., [0, 2, 1]] * [0.01, -0.01, 0.01]


def color(c):
    s = np.array(list(bytes.fromhex(c))) / 255
    return tuple(np.where(s < 0.04045, s / 12.92, ((s + 0.055) / 1.055) ** 2.4)) + (1.0,)


def node(t, n):
    return t.nodes.new("ShaderNode" + n)


def mat(name, c, r=0.55, metal=0, grain=0, fuzz=0):
    m = D.materials.new(name)
    m.use_nodes = True
    t = m.node_tree
    s = t.nodes.get("Principled BSDF")
    m.diffuse_color = color(c)
    s.inputs["Base Color"].default_value = color(c)
    s.inputs["Roughness"].default_value = r
    s.inputs["Metallic"].default_value = metal
    s.inputs["Sheen Weight"].default_value = fuzz
    if grain:
        tex = node(t, "TexNoise")
        tex.inputs["Scale"].default_value = grain
        tex.inputs["Detail"].default_value = 4
        bump = node(t, "Bump")
        bump.inputs["Strength"].default_value = 0.46
        bump.inputs["Distance"].default_value = 0.008
        t.links.new(tex.outputs["Fac"], bump.inputs["Height"])
        t.links.new(bump.outputs[0], s.inputs["Normal"])
    return m


def silk(name, q, m, parent):
    return geo(name, q, grid(q, False), m, parent)


def put(o, par, pos):
    pos = shape(pos)
    C.collection.objects.link(o)
    o.parent = par
    o.location = blend(pos) - (par["centre"] if par else np.zeros(3))
    o["centre"] = blend(pos).tolist()
    return o


def pivot(name, pos, par=None):
    o = put(D.objects.new(name, None), par, pos)
    o.empty_display_size = 0.055
    return o


def geo(name, p, f, m, par):
    data = D.meshes.new(name)
    data.from_pydata(blend(shape(p.reshape((-1, 3)))).tolist(), [], np.array(f).tolist())
    data.update()
    data.polygons.foreach_set("use_smooth", np.ones(len(data.polygons), bool))
    data.materials.append(m)
    return put(D.objects.new(name, data), par, (0, 0, 0))


def grid(q, wrap=True, reverse=False):
    n, m = q.shape[:2]
    a = np.arange((n - 1) * m).reshape(n - 1, m)
    b = np.roll(a, -1, 1)
    if not wrap:
        a, b = a[:, :-1], b[:, :-1]
    f = np.stack([a, b, b + m, a + m], -1).reshape(-1, 4)
    return f[:, ::-1] if reverse else f


def oval(p, r, n=40, w=60):
    lon = np.arange(w)[None, :] * 2 * pi / w
    lat = np.linspace(-pi / 2 + 0.0001, pi / 2 - 0.0001, n)[:, None]
    return np.array(p) + np.array(r) * vec(np.sin(lon) * np.cos(lat), np.sin(lat), np.cos(lon) * np.cos(lat))


def ball(name, p, r, m, par):
    q = oval(p, r, 24, 36)
    return geo(name, q, grid(q), m, par)


def loft(rows, n=62, w=96, amin=-pi, amax=pi):
    k = np.array(rows, dtype=float)
    y = np.linspace(k[0, 0], k[-1, 0], n)[:, None]
    x, z, a, b = np.moveaxis(PchipInterpolator(k[:, 0], k[:, 1:])(y), -1, 0)
    th = np.linspace(amin, amax, w, endpoint=(amax - amin < 6.281))[None, :]
    return vec(x + a * np.sin(th), y, z + b * np.cos(th))


def pipe(name, pts, r, m, par, sides=12, n=42):
    pts = np.array(pts, dtype=float)
    ts = np.arange(len(pts))
    v = np.linspace(0, len(pts) - 1, n)
    p = CubicSpline(ts, pts, bc_type="natural")(v)
    t = unit(np.gradient(p, axis=0))
    a = unit(np.cross(t[0], np.eye(3)[np.argmin(abs(t[0]))]))
    U = []
    for di in t:
        a = unit(a - di * (di @ a))
        U.append(a)
    U = np.array(U)
    V = np.cross(t, U)
    rad = PchipInterpolator(ts, r)(v) if np.ndim(r) else np.full(len(v), r)
    angle = np.arange(sides)[None, :, None] * 2 * pi / sides
    q = p[:, None, :] + (U[:, None, :] * np.cos(angle) + V[:, None, :] * np.sin(angle)) * rad[:, None, None]
    if m:
        geo(name, q, grid(q), m, par)
    return q


# All objects are authored in one rest space, Y up and +Z facing the user.
# The same weights bend the source surfaces for Cycles and for SceneKit.

buddy = int(os.environ.get("BUDDY", "6"))
assert 1 <= buddy <= 8
floaty = buddy in (6, 8)
floor_y = -107 if floaty else -120
center_y = [0, 12, 18, 10, 13, 9, 22, 9, 19][buddy]


def shape(p):
    x, y, z = np.moveaxis(np.asarray(p, dtype=float), -1, 0)
    # The whale swims nearly horizontal, the penguin has a low, wide stance.
    if buddy == 8:
        return vec(x * 1.09, y * 0.84, z * 1.16)
    if buddy == 5:
        return vec(x * 1.07, np.where(y < 0, y, y * 0.91), z)
    return vec(x, y, z)


def step(lo, hi, x):
    t = np.clip((x - lo) / (hi - lo), 0, 1)
    return t * t * (3.0 - 2.0 * t)


def tint(c):
    return np.array(color(c)[:3])


def mix(a, b, t):
    return a + (b - a) * np.asarray(t)[..., None]


def swatch(hexcode, rough=0.52, sheen=0.025, metal=0):
    return mat(hexcode, hexcode, rough, metal, 0, sheen)


def paint(o, linear):
    d = o.data
    attr = d.color_attributes.new(name="Pigment", type="FLOAT_COLOR", domain="POINT")
    attr.data.foreach_set(
        "color", np.column_stack([linear.reshape(-1, 3), np.ones(len(d.vertices))]).astype("f").ravel()
    )
    m = d.materials[0].copy()
    d.materials[0] = m
    t = m.node_tree
    c = node(t, "VertexColor")
    c.layer_name = "Pigment"
    t.links.new(c.outputs["Color"], t.nodes.get("Principled BSDF").inputs["Base Color"])
    return o


def squash(name, p, r, m, par, tilt=0):
    q = oval([0, 0, 0], r, 36, 48)
    a = math.radians(tilt)
    q = q @ np.array([[cos(a), sin(a), 0], [-sin(a), cos(a), 0], [0, 0, 1]]) + p
    return geo(name, q, grid(q), m, par)


def arch(name, p, r, m, par, u, v):
    a = np.linspace(0, 2 * pi, 61)[:, None]
    return pipe(name, p + np.cos(a) * u + np.sin(a) * v, r, m, par, 14, 90)


def skin(name, p, r, m, par, sx=1, sz=1):
    # Rounded cross sections sharing a continuous contour down the limb.
    q = pipe(name, p, r, None, par, 44, 54)
    mid = q.mean(axis=1, keepdims=True)
    q = mid + (q - mid) * [sx, 1, sz]
    return geo(name, q, grid(q), m, par)


hips = pivot("Pelvis", (0, -71, -4))
spine = pivot("Sternum", (0, -57, 0), hips)
head = pivot("Neck", (0, 0, 0), spine)
tail = pivot("Tail", (0, -58, -32), hips)
ears = []
brows = []
lids = []
lower = []
gaze = []
arms = []
legs = []
jaw = pivot("Lower lip", (0, 21, 53), head)
smile_ctrl = pivot("Smile", (0, 25, 53), head)
for s in [-1, 1]:
    ears.append(pivot("Ear", (s * 34, 86, 0), head))
    brows.append(pivot("Brow", (s * 26, 67, 43), head))
    shoulder = pivot("Shoulder", (s * 47, -14, -1), spine)
    elbow = pivot("Elbow", (s * 59, -39, 6), shoulder)
    wrist = pivot("Wrist", (s * 63, -55, 12), elbow)
    arms.append((shoulder, elbow, wrist))
    hip = pivot("Hip", (s * 23, -72, -5), hips)
    knee = pivot("Knee", (s * 26, -92, 2), hip)
    ankle = pivot("Ankle", (s * 27, -108, 3), knee)
    legs.append((hip, knee, ankle))
base = ["", "ffcb4c", "ffbdc6", "be805b", "9bdb8d", "34435b", "f9fcff", "b1a0eb", "80d4ed"][buddy]
coat = swatch(base, 0.395, 0.13)
skin_shader = coat.node_tree.nodes["Principled BSDF"]
skin_shader.inputs["Sheen Roughness"].default_value = 0.44
skin_shader.inputs["Specular IOR Level"].default_value = 0.46
skin_shader.inputs["Anisotropic"].default_value = 0.68
skin_shader.inputs["Subsurface Weight"].default_value = 0.102
skin_shader.inputs["Coat Weight"].default_value = 0.15
skin_shader.inputs["Coat Roughness"].default_value = 0.35
# Wide satin lobe plus a soft, directional thread glint. Surface directions
# come from the deformed mesh, so folds catch light as the camera moves.
weave = coat.node_tree
sheen = node(weave, "BsdfAnisotropic")
sheen.inputs["Color"].default_value = (0.145, 0.165, 0.19, 1) if buddy == 6 else (0.113, 0.131, 0.148, 1)
sheen.inputs["Roughness"].default_value = 0.412 if buddy == 6 else 0.416
sheen.inputs["Anisotropy"].default_value = 0.49
sheen.inputs["Tangent"].default_value = (0, 0, 1)
add = node(weave, "AddShader")
weave.links.new(skin_shader.outputs[0], add.inputs[0])
weave.links.new(sheen.outputs[0], add.inputs[1])
weave.links.new(add.outputs[0], weave.nodes["Material Output"].inputs["Surface"])
skin_shader.inputs["Subsurface Scale"].default_value = 0.045
skin_shader.inputs["Subsurface Radius"].default_value = (1, 0.84, 0.78)
softWhite = swatch("fff5de")
dark = swatch("2b2232", 0.33)
plum = swatch("302a3c", 0.41)
plum.node_tree.nodes["Principled BSDF"].inputs["Specular IOR Level"].default_value = 0.25
apricot = swatch("fc9259", 0.48)
peach = swatch("ff897a", 0.38)
lip = swatch("351c20", 0.63)
lip.node_tree.nodes["Principled BSDF"].inputs["Specular IOR Level"].default_value = 0.09
metal = swatch("baafa6", 0.41, 0, 0.78)
spark = swatch("fffdfa", 0.23)
spark.node_tree.nodes["Principled BSDF"].inputs["Emission Color"].default_value = (1.0, 1.0, 1.0, 1.0)
spark.node_tree.nodes["Principled BSDF"].inputs["Emission Strength"].default_value = 0.65
gold = swatch("ffbe48", 0.33, 0.03, 0.33)
# Radius profile: hairless flowing silhouettes, including a single ghost cloak.
shells = [
    [
        (-94, 1, 1),
        (-90, 29, 25),
        (-76, 50, 43),
        (-56, 56, 49),
        (-24, 53, 47),
        (-6, 51, 45),
        (19, 60, 54),
        (42, 63, 57),
        (66, 59, 53),
        (91, 45, 41),
        (104, 25, 24),
        (109, 0.25, 0.25),
    ],
    [
        (-92, 0.2, 0.2),
        (-87, 25, 24),
        (-69, 47, 44),
        (-39, 51, 46),
        (-11, 45, 41),
        (4, 54, 47),
        (29, 66, 57),
        (48, 66, 59),
        (70, 60, 54),
        (91, 45, 42),
        (104, 24, 23),
        (108, 0.2, 0.2),
    ],
    [
        (-95, 0.2, 0.2),
        (-87, 35, 27),
        (-64, 52, 46),
        (-36, 51, 46),
        (-10, 46, 43),
        (10, 59, 50),
        (31, 67, 56),
        (51, 66, 56),
        (76, 59, 52),
        (95, 42, 40),
        (107, 22, 23),
        (110, 0.2, 0.2),
    ],
    [
        (-95, 0.2, 0.2),
        (-88, 34, 30),
        (-64, 56, 52),
        (-33, 60, 53),
        (-7, 57, 50),
        (30, 61, 54),
        (54, 61, 54),
        (75, 56, 50),
        (95, 40, 39),
        (105, 22, 22),
        (108, 0.2, 0.2),
    ],
    [
        (-99, 0.2, 0.2),
        (-93, 38, 27),
        (-80, 56, 46),
        (-54, 63, 53),
        (-18, 61, 52),
        (22, 58, 52),
        (47, 58, 53),
        (72, 53, 48),
        (94, 40, 36),
        (106, 20, 18),
        (109, 0.2, 0.2),
    ],
    [
        (-99, 0.2, 0.2),
        (-94, 39, 32),
        (-93, 62, 49),
        (-89, 70, 56),
        (-83, 68, 55),
        (-56, 61, 51),
        (-20, 59.5, 49),
        (11, 57.5, 49),
        (39, 56, 49),
        (54, 54.9, 48),
        (76, 52.5, 44),
        (94, 41, 38),
        (108, 25, 23),
        (112, 0.2, 0.2),
    ],
    [
        (-94, 0.2, 0.2),
        (-88, 35, 29),
        (-64, 52, 45),
        (-39, 52, 46),
        (-9, 46, 42),
        (9, 56, 50),
        (34, 63, 56),
        (54, 62, 54),
        (79, 53, 47),
        (95, 39, 35),
        (107, 17, 17),
        (109, 0.2, 0.2),
    ],
    [
        (-94, 0.2, 0.2),
        (-86, 38, 31),
        (-63, 58, 54),
        (-40, 67, 60),
        (-6, 72, 66),
        (28, 72, 66),
        (52, 68, 61),
        (78, 57, 52),
        (99, 38, 34),
        (107, 21, 20),
        (110, 0.2, 0.2),
    ],
]
profile = np.array(shells[buddy - 1])
curve = PchipInterpolator(profile[:, 0], profile[:, 1:], extrapolate=True)


def relief(x, y):
    # Sculpt facial planes into the hull. The ogee profile of the cloth falls
    # in longitudinal folds, leaving cheek volume in front of the eye sockets.
    if buddy != 6:
        return 0.0

    def lens(cx, cy, rx, ry):
        return np.exp(-(((np.abs(x) - cx) / rx) ** 2) - ((y - cy) / ry) ** 2)

    fold = 1.72 * np.cos(x * 0.171 + 0.48 * np.sin(y * 0.037)) + 0.78 * np.sin(x * 0.196 + y * 0.041)
    return (
        2.52 * lens(34, 28, 18, 13)
        - 3.62 * lens(25, 48, 11.5, 14)
        - 2.55 * lens(0, 23, 17, 9)
        + 1.44 * lens(0, 60, 10, 14)
        + fold * step(20, -18, y)
        + 3.05 * lens(42, -12, 10, 25)
        - 1.65 * lens(33, -15, 6, 27)
    )


def front(x, y):
    w, d = np.moveaxis(curve(y), -1, 0)
    return d * np.sqrt(np.clip(1 - (x / w) ** 2, 0.001, 1)) + relief(x, y)


v = np.linspace(0, pi, 130)[:, None]
y = profile[0, 0] + (profile[-1, 0] - profile[0, 0]) * (0.5 - 0.5 * np.cos(v))
w, d = np.moveaxis(curve(y), -1, 0)
u = np.linspace(-pi, pi, 220, endpoint=False)[None, :]
q = vec(w * np.sin(u), y, d * np.cos(u))
if buddy == 6:
    a = np.clip((-y - 4) / 85, 0, 1) ** 1.55 * step(0, 52, w)
    q[:, :, 2] += relief(q[:, :, 0], y) * step(0, 18, q[:, :, 2])
    # Curved pleats run around the body, softening toward the face.
    grain = 7 * u + 1.22 * np.sin(u * 3 + y * 0.023) + 0.24 * np.sin(u * 4 - y * 0.041)
    pleat = (3.75 * np.sin(grain + 0.45) + 1.04 * np.sin(2 * grain - 0.34)) * step(24, -44, y)
    q[:, :, 2] += pleat * np.cos(u)
    q[:, :, 0] += pleat * np.sin(u)
    # Extend an unbroken bell-shaped mantle from the cheeks into the hem.
    wings = step(18, -48, y) * step(-107, -69, y)
    focus = np.exp(-(((np.cos(u) - 0.27) / 0.41) ** 2))
    q[:, :, 0] += (22 * focus + 4) * np.sin(u) * wings
    q[:, :, 2] += (12 * focus - 5 * np.cos(6 * u)) * wings
    q[:, :, 2] -= 7.9 * np.exp(-(((np.cos(u) - 0.56) / 0.095) ** 2)) * step(6, -25, y) * step(-95, -48, y)
    q[:, :, 1] -= 7 * focus * wings
    q[:, :, 0] *= 1 + 0.077 * np.sin(6 * u) * a
    q[:, :, 2] *= 1 + 0.09 * np.sin(6 * u) * a
    q[:, :, 1] += a * (7 * np.sin(5 * u + 0.38) + 1.3 * np.cos(9 * u))
if buddy == 8:
    q[:, :, 2] -= 14 * np.exp(-(((y + 46) / 31) ** 2)) * np.maximum(0, -np.cos(u)) ** 3
x, y, z = q.transpose(2, 0, 1)
pigment = np.broadcast_to(tint(base), q.shape)
facebase = coat
if buddy != 6:
    bib = np.hypot(x / (58 if buddy in (8, 5) else 39), (y + 52) / (57 if buddy in (8, 5) else 37))
    if buddy == 5:
        bib = np.minimum(bib, np.hypot((abs(x) - 19) / 31, (y - 30) / 46))
        bib = np.minimum(bib, np.hypot(x / 48, (y - 1) / 54))
    pigment = mix(pigment, tint("fffaef"), step(1.025, 0.94, bib) * step(0, 25, z))
    if buddy == 5:
        facebase = softWhite
eyeY = 47.0 if buddy == 6 else 45
eyeX = {6: 25.6, 3: 30, 7: 30, 5: 24}.get(buddy, 27)
rouge = np.exp(-(((abs(x) - eyeX - 9) / 9.58) ** 2) - ((y - eyeY + 19.5) / 9.32) ** 2) * step(0, 26, z)
pigment = mix(pigment, tint("ff9566" if buddy == 6 else "ff7972"), rouge * 0.88)
if buddy == 6:
    # Soft ambient occlusion under the cuff and tongue. This is a vertex
    # gradient, also visible in the app; it contains no image of the face.
    top = np.exp(-np.square((y - 72 + 21 * (x / 57) ** 2) / 9.5))
    mouth = np.exp(-np.square((x - 4) / 12) - np.square((y - 4) / 8)) * step(15, 45, z)
    socket = np.hypot((abs(x) - eyeX) / 10.3, (y - eyeY) / 12.9)
    shade = np.exp(-(((socket - 0.95) / 0.23) ** 2)) * step(18, 26, z) * step(39, 54, y)
    pigment = pigment * (1 - 0.34 * shade - 0.54 * top - 0.65 * mouth - 0.097 * step(22, 52, x))[..., None]
paint(geo("Contour", q, grid(q), coat, spine), pigment)
for j, s in enumerate([-1, 1]):
    # Small glassy black eyes set into the cheeks with inset mobile lids.
    ex = s * eyeX
    ey = eyeY
    center = np.array([ex, ey, front(ex, ey) - (2.40 if buddy == 6 else 3.65)])
    eye = pivot("Iris", center, head)
    gaze.append(eye)
    q = oval((0, 0, 0), (10.47, 14.7 if buddy == 6 else 12.48, 7.25), 40, 50)
    q[:, :, 2] -= s * q[:, :, 0] * 0.36
    geo("Eye", center + q, grid(q), plum, eye)
    ball("Catchlight", center + [-2.8 * s, 4.45, 7.4], (1.97, 2.3, 0.94), spark, eye)
    for upper in [True, False]:
        lid = pivot("Upper lid" if upper else "Lower lid", center, head)
        (lids if upper else lower).append(lid)
        lat = np.linspace(-0.006, pi * 0.497, 25)[:, None] * (1 if upper else -1)
        lon = np.linspace(-pi * 0.58, pi * 0.58, 48)[None, :]
        q = vec(10.5 * np.sin(lon) * np.cos(lat), 12.9 * np.sin(lat), 8.5 * np.cos(lon) * np.cos(lat))
        q[:, :, 2] -= s * q[:, :, 0] * 0.36
        if not upper:
            q = q[::-1]
        geo("Lid", q + center, grid(q, False), facebase, lid)
        if upper:
            pipe("Lash", q[0] + center + [0, 0, 0.22], 0.74, dark, lid, 10, 55)
    if buddy != 6:
        paddle = buddy in (1, 5, 8)
        end = 72 if paddle else 63
        scale = {3: 1.1, 4: 1.09, 5: 0.83, 8: 0.84}.get(buddy, 1.0)
        arm = loft(
            [
                (-68, s * end, 18, 0.12, 0.12),
                (-67, s * end, 18, 5 * scale, 6),
                (-63, s * end, 17, 9 * scale, 11),
                (-56, s * (end - 1), 16, 12 * scale, 15),
                (-42, s * 62, 10, 14 * scale, 17),
                (-27, s * 56, 5, 16 * scale, 17),
                (-15, s * 50, 0, 13 * scale, 15),
                (-9, s * 47, -1, 7, 8),
                (-7, s * 45, -1, 0.12, 0.12),
            ]
        )
        if paddle:
            arm[:, :, 0] += (s * 4) * step(-43, -67, arm[:, :, 1])
        geo("Arm", arm, grid(arm), coat, arms[j][0])
    if not floaty:
        skin(
            "Calf",
            [
                (s * 22, -62, -4),
                (s * 23, -78, -3),
                (s * 26, -91, 0),
                (s * 27, -103, 3),
                (s * 27, -108, 4),
                (s * 27, -112, 5),
            ],
            [3, 21, 18, 15.9, 11, 0.5],
            coat,
            legs[j][0],
        )
        foot = apricot if buddy in (1, 5) else coat
        squash("Paw", (s * 27, -109, 11), (20, 11, 26 if paddle else 23), foot, legs[j][2])
        squash("Pad", (s * 27, -118, 12), (10, 2, 11), softWhite, legs[j][2])


# Expression controls are small, inset solids on the actual curved face.
def smile(width, depth, level=25):
    u = np.linspace(-0.996, 0.996, 65)[None, :]
    t = np.linspace(0, 1, 21)[:, None]
    lipy = level + 3.3 * u * u
    x = width * u
    y = lipy - (1 - u * u) ** 0.52 * (depth * t - 1.5)
    if buddy == 6:
        y = level + 6.6 * u * u - 4.5 + (1 - u * u) ** 0.43 * (4.9 - 9.6 * t)
    p = vec(x, y, front(x, y) + 0.85)
    silk("Smile", p, lip, smile_ctrl)
    pipe("Lip edge", p[0], 0.61, lip, smile_ctrl, 10, 70)
    if buddy != 6:
        a = np.linspace(-0.97, 0.97, 45)[None, :]
        b = np.linspace(0, 1, 17)[:, None]
        x = width * 0.56 * a
        y = (
            level
            + 3.3 * (0.56 * a) ** 2
            - (1 - (0.56 * a) ** 2) ** 0.69 * (depth - 1.55)
            + b * depth * 0.37 * (1 - a * a) ** 0.65
        )
        silk("Tongue", vec(x, y, front(x, y) + 1.19), peach, smile_ctrl)


if buddy == 6:
    smile(18.75, 12.6, 24.3)
    tongue = swatch("ff6735", 0.52)
    q = loft(
        [
            (4.0, 0, 52, 0.07, 0.05),
            (4.55, 0, 52.7, 4.31, 2.55),
            (6.34, 0, 53.2, 7.25, 3.9),
            (9, 0, 53.45, 9.65, 4.52),
            (14.5, 0, 53.04, 11.12, 5.72),
            (18, 0, 52, 10.18, 4.6),
            (20.6, 0, 50, 8.48, 3.16),
            (21.4, 0, 48, 4.47, 1.86),
            (22.55, 0, 46.4, 0.15, 0.1),
        ],
        52,
        76,
    )
    x, y, z = np.moveaxis(q, -1, 0)
    q[:, :, 1] += step(12, 21, y) * (1.31 - 2.35 * np.exp(-((x / 3.9) ** 2)))
    q[:, :, 2] -= 1.46 * np.exp(-((x / 1.36) ** 2)) * step(7, 15, y) * step(50, 55, z)
    q[:, :, 2] -= 0.013 * x * x
    geo("Tongue", q, grid(q), tongue, jaw)

elif buddy in (1, 5):
    squash("Beak lower", (0, 22, front(0, 22) + 3), (10.5, 5.9, 8.6), apricot, jaw)
    squash("Beak upper", (0, 28, front(0, 28) + 3.7), (13, 5.8, 10.9), swatch("ffab33"), head)
elif buddy == 3:
    squash("Muzzle", (0, 31, 54), (20, 15, 6.6), softWhite, head)
    squash("Nose", (0, 36, 61), (7.7, 5, 3.1), dark, head)
    for s in [-1, 1]:
        pipe(
            "Smile",
            [(0, 33, 61), (s * 0.4, 29, 61), (s * 6, 26.5, 61), (s * 10, 29, 60)],
            [0.83, 0.8, 0.7, 0.3],
            dark,
            smile_ctrl,
        )
elif buddy != 7:
    smile({4: 14, 2: 11, 8: 18}[buddy], {4: 10, 2: 8, 8: 12}[buddy])


def knit(rows, palette, par, tilt=0):
    # A rolled checker cuff, separate from the domed crown. Yarns form
    # interlocking loops along the local tangents of the curved knitting.
    p = np.array(rows)
    N = 20

    def cap(t, h):
        a = 2 * pi * (t - 0.431 + 0.24 * step(3, 4, h)) / N
        y, r, d = np.moveaxis(PchipInterpolator(np.arange(len(p)), p)(h), -1, 0)
        ripple = 0.16 * np.cos(t * 12 * pi) + 0.12 * np.sin(pi * h) ** 2
        x = (r + ripple) * np.sin(a)
        z = -3 + (d + ripple) * np.cos(a)
        bulge = 3.25 * np.sin(pi * step(0.83, 1.88, h)) + 1.08 * np.sin(pi * step(2.03, 3.05, h))
        bulge += 3.6 * step(4.41, 6.22, h) * step(8.96, 6.3, h)
        y -= 2.51 * step(1.76, 1, h) * step(0.52, 1, h)
        y = y + 0.46 * np.sin(6 * a - 0.4)
        # Follow an actual circular return at the bottom of the roll.

        hf = step(1.92, 1.42, h)
        axis = (h - 1.02) * pi * 0.80
        y = y * (1 - hf) + hf * (73.48 + 10.75 * (1.0 - np.cos(axis)) + 0.31 * np.sin(5 * a))
        extra = hf * ((53.9 + 8.21 * np.sin(axis)) - r - bulge)
        x += np.sin(a) * extra
        z += np.cos(a) * extra
        x += np.sin(a) * bulge
        z += np.cos(a) * bulge
        sag = 1 - 0.29 * step(1, 3, h) - 0.71 * step(4, 8.7, h)
        return vec(
            x + 0.03 * (y - 91),
            y
            + 3.88
            + tilt * x
            - 26.45 * np.sin(a) ** 2 * sag
            - 0.64 * np.cos(4 * a - 0.6)
            + 1.02 * np.sin(a * 2) * sag,
            z,
        )

    t = (np.arange(N)[:, None] + np.linspace(0.001, 0.999, 9)).reshape(1, -1)
    h = (np.arange(len(p) - 1)[:, None] + np.linspace(0.001, 0.999, 8)).reshape(-1, 1)
    band = cap(t, h)
    mat0 = mat("Knit", "fff8e6", 0.8, 0, 140, 0.08)

    def check(t, h):
        c = np.where((t.astype(int) + h.astype(int) + (h >= 4)) % 2 == 0, 0.0, 1.0)
        return mix(tint(palette[0]), tint(palette[1]), c)

    paint(geo("Knit", band, grid(band), mat0, par), check(t, h) * 0.62)
    # Build tubular yarn directly on the cap, including the rear seam.
    # Identical loops are retained for mobile. Sample fewer steps around
    # each strand at export to keep the model inside 16-bit mesh batches.
    for k in range(0, len(p) - 1):
        if k == 3:
            continue
        ncols = [7, 7, 7, 0, 6, 6, 5, 4, 3, 2][k]
        nrows = [4, 7, 6, 0, 5, 4, 4, 3, 3, 2][k]
        w = 2 * pi * p[k, 1] / (N * ncols)
        m = mat("Cable knit", "faf5ee", 0.8, 0, 60, 0.15)
        lon, lat = np.meshgrid((np.arange(ncols * N) + 0.5) / ncols, k + (np.arange(nrows) + 0.53) / nrows)
        lon, lat = lon.ravel()[:, None], lat.ravel()[:, None]
        # The thread dips under the next loop at both ends.
        a = np.linspace(-1, 1, 13)[None, :]
        u = lon + (0.165 * np.sin(a * pi * 1.26) + a * 0.46) / ncols
        v = lat + (0.76 - 1.34 * a * a) / nrows
        v = v.clip(k + 0.002, k + 0.998)
        mid = cap(u, v)
        du = unit(cap(u + 0.001, v) - cap(u - 0.001, v))
        dv = unit(cap(u, v + 0.0005) - cap(u, v - 0.0005))
        normal = unit(np.cross(du, dv))
        mid += normal * (0.41 + 0.33 * np.sin(a * 2 * pi) - 0.68 * a**6 + rng.normal(0, 0.036, v.shape))[..., None]
        if os.environ.get("EXPORT"):
            mid = mid[:, ::2]
            normal = normal[:, ::2]
        axis = unit(np.gradient(mid, axis=1))
        tangent = unit(np.cross(normal, axis))
        normal = unit(np.cross(axis, tangent))
        sides = 4 if os.environ.get("EXPORT") else 7
        th = np.arange(sides)[None, None, :, None] * (2 * pi / sides)
        rad = np.clip(0.358 * w, 0.38, 0.958)
        pts = mid[:, :, None, :] + rad * (normal[:, :, None, :] * np.cos(th) + tangent[:, :, None, :] * np.sin(th))
        idx = grid(pts[0])
        f = np.vstack([idx + j * pts.shape[1] * sides for j in range(len(pts))])
        obj = geo("Yarn", pts.reshape(-1, 3), f, m, par)
        obj["loops"] = len(pts)
        obj["stride"] = pts.shape[1] * sides
        contact = 0.98 - 0.54 * np.exp(-(((lat - 1.01) / 0.28) ** 2)) - 0.18 * np.exp(-(((lat - 4.0) / 0.32) ** 2))
        dyes = check(lon, lat) * contact[..., None] * rng.uniform(0.79, 1.08, (len(pts), 1, 1))
        paint(obj, np.broadcast_to(dyes, (len(pts), pts.shape[1] * sides, 3)))


if buddy == 6:
    knit(
        [
            (80, 47, 43),
            (74.8, 55, 50),
            (91.4, 61.3, 57.5),
            (107, 53.9, 49.7),
            (105, 46, 41),
            (117, 43.9, 40.2),
            (126, 41.5, 36),
            (132, 35, 30),
            (137, 25, 23),
            (141, 14, 13),
            (142, 0.47, 0.42),
        ],
        ("fff6e5", "151413"),
        head,
        -0.024,
    )
    # Bent wire and rolled eye, seated on the right side of the fold.
    pinpath = [
        (27, 94, 49.6),
        (23, 96, 51.1),
        (23.4, 99, 50.2),
        (26.5, 100.8, 49.1),
        (30, 98.3, 47.9),
        (39, 91.7, 44.7),
        (49, 83.4, 36.6),
        (52.1, 80, 32.7),
        (51.8, 78.2, 33),
        (50, 78.4, 35.3),
        (41, 84, 42.4),
        (31, 91, 48),
        (27, 94, 49.6),
    ]
    pinpath = [(x, y + 2.2, z + 0.43) for x, y, z in pinpath]
    arch(
        "Coil",
        np.array([26, 99.2, 51.33]),
        1.27,
        metal,
        head,
        np.array([3.47, 0, -1.59]),
        np.array([0, 3.74, -0.76]),
    )
    pipe("Safety pin", pinpath, 1.03, metal, head, 14, 100)
    pipe(
        "Clasp",
        [(52.4, 81.2, 33.3), (51.7, 81.1, 35), (46.9, 83.9, 39.8), (45.8, 85, 40.5)],
        [1.1, 2.04, 2.08, 0.7],
        metal,
        head,
        22,
        32,
    )


def scarf(c, level, rx, rz, s):
    m = swatch(c, 0.75, 0.09)
    for a, b in [(-4, 8), (5, 7.7)]:
        t = np.linspace(-pi, pi, 124)
        pipe(
            "Scarf",
            vec(rx * np.sin(t), level + a + 3.5 * np.sin(t + 1.6) + 2.2 * np.cos(2 * t), rz * np.cos(t)),
            b,
            m,
            spine,
            22,
            104,
        )
    for j in range(2):
        p = vec(s * 41, level + 1, rz * 0.75)
        tip = p + vec(s * (20 - 15 * j), -29 - 9 * j, -4 + j * 8)
        skin(
            "Ribbon",
            [p, p + [s * (10 - j * 6), -10, 1 + j * 4], tip + [0, 5, 0], tip],
            [3, 8.5, 7.9, 0.37],
            m,
            spine,
            1,
            0.49,
        )
    squash("Ribbon knot", (s * 41, level, rz * 0.76), (11, 9, 9), m, spine)


def tuft(p, s, v, m, j):
    r = np.array(p)
    p2 = np.array(v)
    skin(
        "Leaf",
        [r, r + p2 * 0.37 + [0, 7, 0], r + p2 * 0.81 + [0, 3, 0], r + p2],
        [s * 0.24, s, s * 0.59, 0.36],
        m,
        ears[j],
        1,
        0.67,
    )


def crown_badge(p, r, m, par):
    a = np.linspace(0, 2 * pi, 80, endpoint=False)[None, :] + pi / 2
    lat = np.linspace(-pi / 2 + 0.001, pi / 2 - 0.001, 24)[:, None]
    d = (0.76 - 0.168 * np.sin(5 * a + pi / 2)) * np.cos(lat)
    geo(
        "Badge",
        p + vec(r * d * np.cos(a), r * d * np.sin(a), 0.33 * r * np.sin(lat)),
        grid(a + lat, True, True),
        m,
        par,
    )


if buddy == 1:
    # A little duck courier. A sprout, striped strap and working satchel clasp.
    tuft([0, 104, 2], 9, [-24, 19, 0], swatch("81be34"), 0)
    tuft([0, 104, 2], 10, [29, 26, -5], swatch("69ad45"), 1)
    for j in [-1, 1]:
        squash("Nostril", (3.6 * j, 31.8, 64), (1.02, 0.76, 1.42), swatch("a04d18"), head)
    t = np.linspace(-pi, pi, 120)
    strap = vec(53 * np.sin(t), -46 + 36 * np.sin(t), 50.5 * np.cos(t))
    pipe("Strap", strap, 3.9, swatch("b97741"), spine, 16, 125)
    bag = swatch("dd7840")
    squash("Satchel", (-34, -67, 39), (25, 19.5, 10), bag, spine, -19)
    squash("Satchel flap", (-32, -63, 45), (23, 12, 6), swatch("f3984f"), spine, -18)
    squash("Clasp", (-31, -69, 50), (4.6, 4.6, 1.9), gold, spine)
    for j in [-1, 0, 1]:
        squash("Tail", (j * 10, -64, -43), (10, 12, 26 - 3 * abs(j)), coat, tail, j * 13)
elif buddy == 2:
    # Strawberry bunny with one flopped ear and a seed-embroidered bonnet.
    for j, s in enumerate([-1, 1]):
        par = ears[j]
        envelope = loft(
            [
                (72, s * 29, -3, 0.1, 0.1),
                (89, s * 32, -4, 15, 11),
                (123, s * 39, -4, 15, 12),
                (143, s * 42, -4, 12, 9),
                (153, s * 42, -4, 6, 5),
                (155, s * 42, -4, 0.3, 0.2),
            ],
            76,
            64,
        )
        u, v, w = envelope.transpose(2, 0, 1)
        colour = mix(
            tint(base),
            tint("f68699"),
            step(1.0, 0.91, np.hypot((u - s * (32 + 0.18 * (v - 89))) / 8, (v - 122) / 26)) * step(0, 3, w),
        )
        if j == 0:
            f = step(110, 155, v)
            ang = 2.29 * f
            radius = 14.6
            envelope[:, :, 0] -= 9 * f
            envelope[:, :, 1] = np.minimum(v, 110) + np.where(
                v > 110, radius * np.sin(ang) + 3 * f + np.sin(ang) * (w + 4), 0.0
            )
            envelope[:, :, 2] = -4 + radius * (1.0 - np.cos(ang)) + np.cos(ang) * (w + 4)
        paint(geo("Ear", envelope, grid(envelope), coat, par), colour)
    fruit = swatch("ea4056")
    squash("Cap", (14, 95, 31), (25, 17, 24), fruit, head, 10)
    for i in range(4):
        a = 2 * pi * i / 4
        squash(
            "Leaf", (15 + 9 * cos(a), 110, 29 + 9 * sin(a)), (10, 4.3, 7.1), swatch("619d45"), head, 15 * cos(a)
        )
    for z in [1, 2]:
        for a in np.arange(6) * pi / 6 + z * 0.23:
            v = 6 if z == 2 else -3
            squash("Seed", (14 + 23.5 * cos(a), 96 + v, 31 + 23.4 * sin(a)), (1.4, 2.2, 1.9), softWhite, head)
    squash("Tail", (0, -66, -41), (21, 20, 20), softWhite, tail)
    squash("Nose", (0, 35, 59), (4.3, 2.5, 2.36), swatch("a74360"), head)
    for s in [-1, 1]:
        squash("Ribbon", (s * 10, -15, 44), (12.6, 10, 6), fruit, spine, s * 18)
    squash("Bell", (0, -15, 51), (6, 7, 4), gold, spine)
elif buddy == 3:
    # Cinnamon bush pilot. The goggles bend around the crown.
    scarf("2ca393", -10, 46, 43, -1)
    for j, s in enumerate([-1, 1]):
        squash("Ear", (s * 46, 88, 0), (22, 22, 13), coat, ears[j])
        squash("Inner ear", (s * 47, 89, 7), (13.5, 13.5, 8), swatch("e7a68a"), ears[j])
        p = vec(s * 23, 87, 42)
        u = vec(20, 0, -s * 5)
        v = vec(0, 16, -7)
        arch("Rim", p, 4.8, swatch("623f35"), head, u, v)
        arch("Rim", p + [0, 1, 3.1], 2.4, gold, head, u * 0.98, v * 0.98)
        squash("Lens", p, (19, 16, 7.1), swatch("295056", 0.23, 0.16, 0.2), head)
        pipe("Glint", [p + [-10, 5, 6], p + [-5, 9, 5.8], p + [3, 10.5, 5]], [0.36, 1.52, 0.42], softWhite, head)
        pipe(
            "Strap",
            [(s * 41, 85, 38), (s * 57, 76, 20), (s * 57, 75, -18), (s * 42, 77, -37), (s * 0.15, 72, -51)],
            5.1,
            swatch("694333"),
            head,
        )
    pipe("Bridge", [(-6, 88, 48), (0, 90, 49), (6, 87, 48)], 3.6, gold, head)
    squash("Tail", (0, -71, -41), (15, 14, 12), coat, tail)
elif buddy == 4:
    # A little dinosaur with a fan of rounded plates and a tapered counterweight.
    fern = swatch("33896a")
    saffron = swatch("f5a843")
    for i, (y, z) in enumerate([(97, 3), (91, -27), (62, -49), (33, -55), (2, -49), (-28, -52), (-57, -48)]):
        p = vec(0, y, z)
        d = vec(0, 21 - 7 * i if i < 3 else -3, -6 if i == 0 else -19)
        skin(
            "Shell plate",
            [p - d * 0.5, p, p + d * 0.68, p + d],
            [6, 15, 11, 0.36],
            saffron if i % 2 == 0 else fern,
            head if i < 4 else spine,
            0.72,
        )
    for j, s in enumerate([-1, 1]):
        squash("Horn", (s * 35, 96, 13), (10, 18, 10), softWhite, ears[j], -23 * s)
        for m in range(3):
            x = s * (42 + m * 4)
            y = 26 + m * 7
            squash("Spot", (x, y, front(x, y)), (2.83, 3.3, 2.96), fern, head)
    squash("Muzzle", (0, 40, 51), (21, 9, 8), coat, head)
    for s in [-1, 1]:
        squash("Nostril", (s * 7.3, 41, 58.3), (1.8, 2.1, 1.1), fern, head)
    skin(
        "Tail",
        [(0, -56, -24), (6, -68, -49), (35, -76, -77), (70, -68, -66), (82, -52, -47), (81, -46, -38)],
        [18, 26, 18, 11, 6, 0.34],
        coat,
        tail,
    )
    for j, (x, y, z) in enumerate([(20, -57, -76), (41, -60, -75), (62, -59, -70)]):
        squash("Shell plate", (x, y, z), (8.5, 10, 7.7), saffron, tail, -20)
elif buddy == 5:
    # Little DJ with a padded headset, hinged ear cups and enamel music notes.
    coral = swatch("f56346")
    cream = swatch("ffe7b7")
    t = np.linspace(-0.05, pi + 0.05, 84)
    pipe("Headband", vec(60 * np.cos(t), 53 + 68 * np.sin(t), 0), 6.8, coral, head, 22, 86)
    pipe("Cushion", vec(60 * np.cos(t), 49 + 65 * np.sin(t), 0), 5.3, cream, head, 22, 86)
    for j, s in enumerate([-1, 1]):
        squash("Pad", (s * 55, 46, 0), (12, 27, 29), cream, ears[j])
        squash("Shell", (s * 66, 46, 0), (13, 24, 25), coral, ears[j])
        squash("Badge", (s * 76, 46, 0), (5, 17, 17), gold, ears[j])
        squash("Note", (s * 81, 41, 4), (1.7, 4.1, 5.1), softWhite, ears[j])
        pipe("Stem", [(s * 81, 41, 0), (s * 81, 53, 0), (s * 81, 55, -6)], 1.47, softWhite, ears[j])
    scarf("f56842", -16, 61, 52, 1)
    skin("Tail", [(0, -68, -33), (0, -83, -50), (0, -94, -66)], [18, 16, 0.25], coat, tail, 1.65, 0.76)
elif buddy == 7:
    # Lavender elephant, cloud-shaped ears and an upward curled trunk.
    for j, s in enumerate([-1, 1]):
        squash("Ear", (s * 60, 44, -10), (35, 44, 15), coat, ears[j], -s * 20)
        squash("Ear lobe", (s * 59, 25, -10), (28, 30, 14), coat, ears[j])
        squash("Inner ear", (s * 67, 46, -4), (22, 31, 13), swatch("f5b8d3"), ears[j], -s * 19)
        skin(
            "Tusk",
            [(s * 13, 27, 48), (s * 17, 19, 55), (s * 19, 13, 60), (s * 19, 14, 65)],
            [5.8, 5.6, 3.6, 0.28],
            softWhite,
            head,
        )
    pipe(
        "Trunk",
        [(0, 48, 41), (0, 36, 54), (-2, 20, 63), (-6, 6, 70), (-15, 5, 77), (-22, 12, 80), (-23, 19, 81)],
        [8, 14, 11.3, 9.1, 7.7, 7, 8.3],
        coat,
        jaw,
        32,
        70,
    )
    squash("Trunk tip", (-23, 19, 81), (6.2, 2.29, 6), swatch("78629c"), jaw)
    cap = swatch("387890")
    squash("Cap", (6, 99, 9), (38, 16, 34), cap, head, -11)
    squash("Cap", (10, 113, 11), (8, 6, 8), gold, head)
    crown_badge(vec(-2, 98, 43), 12, gold, head)
    scarf("49668c", -10, 47, 42, 1)
    pipe("Tail", [(0, -57, -36), (6, -63, -55), (15, -78, -57), (21, -84, -54)], 2.9, coat, tail)
    squash("Tassel", (21, -85, -54), (5, 7, 6), swatch("9c77ad"), tail)
elif buddy == 8:
    # Sky whale. Water plume, dorsals, forked fluke and side freckles.
    blue = swatch("379ccf")
    for j, s in enumerate([-1, 1]):
        p = vec(s * 4, 100, 0)
        skin(
            "Fountain",
            [p, p + [s * 3, 15, 0], p + [s * 12, 26, 0], p + [s * 24, 28, -2], p + [s * 32, 21, 0]],
            [6, 4, 6, 9, 0.32],
            blue,
            ears[j],
        )
        squash("Droplet", (s * 42, 114 - s * 4, 0), (4.8, 6.4, 4.8), blue, ears[j], s * 29)
        for dx, dy in [(0, 0), (7, 9), (10, -2)]:
            x = s * (46 + dx)
            y = 31 + dy
            squash("Freckle", (x, y, front(x, y) - 0.8), (3.5, 3.5, 3.5), softWhite, head)
    skin(
        "Tail",
        [(0, -35, -35), (26, -51, -65), (60, -40, -81), (74, -20, -72), (76, -4, -65)],
        [24, 26, 19, 12, 9],
        coat,
        tail,
    )
    for s in [-1, 1]:
        skin(
            "Fluke",
            [(76, -8, -65), (79 + s * 10, 2, -66), (82 + s * 19, 13, -62), (80 + s * 29, 17, -55)],
            [6, 11, 11, 0.32],
            blue,
            tail,
            1,
            0.71,
        )
    for i in range(3):
        x = (i - 1) * 14
        y = np.linspace(-39, -19, 28)
        pipe("Shell pleat", vec(x, y, front(x, y) + 0.27), 0.83, swatch("cfdedd"), spine)
    crown_badge(vec(38, 67, 46), 12, swatch("ffbd41"), head)

scene = C.scene
scene.render.fps = 24
scene.frame_start = 1
scene.frame_end = 144


def smooth(a, b, t):
    q = min(1, max(0, (t - a) / (b - a)))
    return q * q * (3 - 2 * q)


def beat(a, b, c, d, t):
    return smooth(a, b, t) * (1 - smooth(c, d, t))


def bump(a, b, c, t):
    return beat(a, b, b, c, t)


channels = {}


def pose(node, angles=(0, 0, 0), offset=(0, 0, 0), size=(1, 1, 1)):
    if node not in channels:
        channels[node] = np.array(node.location)
    node.location = channels[node] + blend(offset)
    node.rotation_euler = np.radians(angles)
    node.scale = size


def mouth_pose(v, yawn=False):
    pose(smile_ctrl, size=(1 - 0.22 * v if yawn else 1 + 0.04 * v, 1, 1 + 0.19 * v))


def eyelids(j, k):
    # Recess each shutter into the skull at rest.
    for lid, sign in [(lids[j], -1), (lower[j], 1)]:
        pose(lid, (sign * 82 * (1 - k), 0, 0), (0, 0, -16 * (1 - k) ** 2.1 - 4.42 * k))
    gaze[j].scale = (1.0, max(0.04, 1.0 - k), max(0.08, 1.0 - k**1.9))
    gaze[j].location = Vector(channels[gaze[j]]) + Vector(blend([0, 0, -7.1 * k * k]))


def performance(f):
    global frame
    frame = f
    t = (frame - 1) / 24
    B = lambda *a: beat(*a, t)
    M = lambda *a: bump(*a, t)
    breath = sin(t * 2 * pi / 3 - 0.6)
    left = B(0.19, 0.26, 0.63, 0.72)
    right = B(0.64, 0.745, 1.12, 1.29)
    notice = B(0.24, 0.65, 0.82, 1.37)
    tilt = B(0.7, 1.15, 1.44, 1.98)
    perk = M(0.27, 0.42, 1.23) + 0.63 * M(0.9, 1.34, 1.7)
    bow = M(1.44, 1.76, 2.07) + 0.48 * M(3.3, 3.68, 4.18)
    reach = B(1.7, 2.22, 3.18, 3.79)
    flex = B(1.79, 2.25, 3.25, 3.78)
    palm = B(1.91, 2.39, 3.26, 3.93)
    bounce = M(1.84, 2.1, 2.45)
    wave = sin(2 * pi * (t - 2.19) * 2.21) * B(2.1, 2.32, 3.13, 3.55)
    follow = sin(2 * pi * (t - 2.25) * 2.21) * B(2.19, 2.4, 3.14, 3.61)
    pride = B(3.54, 4.08, 4.75, 5.71)
    curious = sin(2 * pi * t / 6)
    height = 1.6 * reach + 1.35 * bounce - 5 * bow
    lateral = -3.4 * reach + 1.8 * notice + 1.6 * pride
    if floaty:
        height += 5.4 * sin(t * pi * 4 / 6) + 2.9 * (1 - cos(t * pi * 4 / 6))
        lateral += 2.1 * sin(t * pi / 3)
    pose(hips, (0, 0, 1.4 * curious - 3 * reach), (lateral, height, 0))
    pose(
        spine,
        (
            -1.5 + 1.36 * breath + 8 * bow,
            1.8 * curious - 2.8 * reach + 1.4 * pride,
            -4 * notice + 7 * reach - 4 * pride,
        ),
        (0, 0.75 * breath, 0),
        (1 + 0.008 * breath, 1 + 0.012 * breath, 1 + 0.012 * breath),
    )
    pose(
        head,
        (
            1.1 + 2 * breath - 5 * perk + 6 * bow + 2 * flex - 6.5 * pride,
            2.1 * curious - 14 * tilt + 5 * flex + 5 * pride,
            -14 * notice + 14 * tilt - 6 * reach + 5 * pride,
        ),
        (0, 1.3 * breath + 0.75 * perk, 0.9 * bow),
    )
    pose(tail, (6 * sin(4.18 * t) + 5 * bow, 8 * sin(4.18 * t - 0.35) + 11 * reach, 11 * curious + 4 * reach))
    smile = B(1.71, 2.32, 3.19, 3.98) + 0.22 * notice
    mouth_pose(smile)
    pose(jaw, (11.5 * smile + 0.35 * breath, 0, 0), (0, -1 * smile, 0))
    for j, s in enumerate([-1, 1]):
        # Eyes lead each head turn. The second upper lid follows by a fraction.
        dt = t - 0.016 * j
        blink = max([bump(v, v + 0.072, v + 0.21, dt) for v in [0.486, 1.653, 3.578, 5.19]])
        wink = B(4.1, 4.21, 4.43, 4.63) if j == 0 else 0
        shut = max(blink, wink)
        squint = smile * 0.16 + pride * 0.09
        pose(
            gaze[j],
            (
                -3 * perk + 7 * bow + 0.9 * breath,
                0,
                -13 * left + 10 * right + 6 * notice - 8 * tilt + 2.8 * reach + 0.6 * curious,
            ),
        )
        eyelids(j, shut)
        pose(
            brows[j],
            (0, s * (4 * smile - 3 * shut) + 4 * tilt, 0),
            (0, (4.8 if j else 2.3) * perk + 2 * reach - 2 * shut + 1.4 * pride, 0),
        )
        flick = M(0.12 + j * 0.07, 0.22 + j * 0.07, 0.47 + j * 0.07) + M(
            3.8 + 0.1 * j, 3.91 + 0.1 * j, 4.2 + 0.1 * j
        )
        pose(
            ears[j],
            (
                3.5 * breath + 12 * flick - 3 * smile,
                s * (1.5 * breath + 9 * bow - 4 * tilt - 8 * flick),
                -s * 6 * flick,
            ),
        )
        sh, el, wr = arms[j]
        if j == 1:
            pose(
                sh, (-7 + 1.8 * breath - 11 * flex + 5 * bow, -8 - 91 * reach - 4 * bounce - 8 * wave, -5 * reach)
            )
            pose(el, (-4 + 1.1 * breath - 11 * reach, -3 - 41 * flex - 14 * wave, 0))
            pose(wr, (-3 - 5 * palm, -2 - 14 * palm - 20 * follow, 3 - 5 * flex))
        else:
            pose(sh, (-6 + 1.16 * breath - 4 * reach, 6 - 3 * bow, 2 * tilt))
            pose(el, (-7 - 3 * breath - 9 * pride, 3 - 5 * pride, 3))
            pose(wr, (-4 + 3 * bow, -5 + 3 * breath - 6 * pride, 5))
        hip, leg, ankle = legs[j]
        # Countertranslations at the ankles maintain the same foot contacts.
        if buddy == 6:
            ripple = sin(2 * pi * t / 3 - 0.65 * s) + 0.24 * sin(4 * pi * t / 3) + s * reach
            crest = reach if j else 0.0
            flutter = follow if j else 0.0
            pose(
                sh,
                (-5 * crest, -s * (14 * crest + 4 * flutter), 1.7 * ripple),
                (
                    s * (2 * ripple + 10 * crest - 4 * flutter),
                    4 * ripple + 13.6 * crest + 5.8 * wave * j,
                    5 * crest + 1.8 * ripple,
                ),
            )
            continue
        pose(hip, (-6.8 * bow, 0, 0), (-lateral * 0.27, -height * 0.19, 0))
        pose(leg, (6.8 * bow, 0, 0), (-0.43 * lateral, -height * 0.22, 1.8 * bow))

        ankle.scale = (1, 1, 1)
        foot = Matrix.Translation(ankle["centre"])
        lock = (hips.matrix_basis @ hip.matrix_basis @ leg.matrix_basis).inverted() @ foot
        ankle.location = lock.translation
        ankle.rotation_euler = lock.to_euler()


# Animation is solved on the Blender hierarchy in local joint space. Carry
# the complete parent chain into each sampled 3x4 rest-to-posed matrix.

carriers = [
    hips,
    spine,
    head,
    *[v[0] for v in arms],
    *[v[1] for v in arms],
    *[v[2] for v in arms],
    tail,
    tail,
    head,
    *[v[0] for v in legs],
    *[v[1] for v in legs],
    *[v[2] for v in legs],
]
bones = carriers + ears + gaze + brows + lids + lower + [jaw, smile_ctrl]
assert len(bones) == 30


def nod(node, angles=(0, 0, 0), offset=(0, 0, 0)):
    node.rotation_euler = np.array(node.rotation_euler) + np.radians(angles)
    node.location = np.array(node.location) + blend(offset)


def shut_eye(j, k):
    eyelids(j, k)
    nod(brows[j], (0, 0, 0), (0, -1.55 * k, 0))


def plant(j, offset=(0, 0, 0)):
    hip, shin, ankle = legs[j]
    pos = np.array(ankle["centre"]) + blend(offset)
    lock = (hips.matrix_basis @ hip.matrix_basis @ shin.matrix_basis).inverted() @ Matrix.Translation(pos)
    ankle.location = lock.translation
    ankle.rotation_euler = lock.to_euler()


def flourish(t):
    intent = beat(0.12, 0.43, 0.67, 0.94, t)
    sway = sin(4 * pi * t) * intent
    lift = bump(0.17, 0.46, 0.79, t)
    if buddy == 1:
        # Announce a delivery with two quick little wing flaps.
        nod(jaw, (21 * intent, 0, 0), (0, -3 * intent, 0))
        nod(head, (-9 * intent, 4 * sway, 0))
        for j, s in enumerate([-1, 1]):
            nod(arms[j][0], (-12 * lift, -s * (39 * intent + 18 * sway), 0))
            nod(ears[j], (12 * sway, 0, 6 * intent))
    elif buddy == 2:
        # Listen with one ear, tuck both paws toward the chin.
        nod(head, (8 * intent, 11 * intent, 5 * intent))
        nod(ears[0], (-32 * intent, 13 * sway, 0))
        nod(ears[1], (13 * sway, -16 * lift, 0))
        for j, s in enumerate([-1, 1]):
            nod(arms[j][0], (-68 * intent, s * 17 * intent, 0))
            nod(arms[j][1], (-27 * intent, 0, -s * 22 * intent))
    elif buddy == 3:
        # Pilot salute.
        nod(spine, (-5 * intent, 0, 8 * intent))
        nod(arms[1][0], (-26 * intent, -101 * intent, 0))
        nod(arms[1][1], (-7 * intent, -43 * intent, 0))
        nod(arms[1][2], (0, -12 * intent, 0))
    elif buddy == 4:
        # Look behind, with a delayed tail swish.
        nod(spine, (6 * lift, 0, -19 * intent))
        nod(head, (-5 * lift, 0, -26 * intent))
        nod(tail, (7 * intent, 8 * intent, 19 * intent + 18 * sway))
        nod(arms[0][0], (-19 * intent, 31 * lift, 0))
    elif buddy == 5:
        # Alternate the shoulders on the beat.
        nod(hips, (0, 0, 6 * sway), (6 * sway, 4 * abs(sway), 0))
        nod(head, (8 * abs(sway), 12 * sway, -8 * sway))
        for j, s in enumerate([-1, 1]):
            nod(arms[j][0], (-9 * intent, -s * 28 * intent + 23 * sway, 0))
    elif buddy == 6:
        # Peek up from a dip. The hem swings in the opposite direction.
        nod(hips, (0, 0, 0), (6 * sway, 15 * lift - 6 * bump(0.03, 0.15, 0.29, t), 0))
        nod(head, (-5 * intent, 9 * sway, 0))
        nod(jaw, (-7 * lift, 0, 0), (0, 2 * lift, 0))
        for j, s in enumerate([-1, 1]):
            nod(
                arms[j][0],
                (-8 * intent, -s * (15 * intent + 5 * sway), 0),
                (s * 8 * lift, 7 * lift + s * 6 * sway, 4 * lift),
            )
            nod(legs[j][0], (0, 0, 0), (-6 * sway, -s * 7 * sway - 7 * lift, 0))
    elif buddy == 7:
        # Trumpet: tip of trunk follows the chin.
        nod(head, (-13 * intent, -6 * sway, 0))
        nod(jaw, (-27 * intent, 12 * sway, 0))
        for j, s in enumerate([-1, 1]):
            nod(ears[j], (0, 0, s * (19 * intent + 12 * sway)))
    else:
        # Bank, pitch up, then dive back to rest.
        nod(hips, (-8 * sway, 12 * intent, 0), (-7 * sway, 13 * lift, 0))
        nod(tail, (-16 * sway, 13 * intent, 0))
        for j, s in enumerate([-1, 1]):
            nod(arms[j][0], (-8 * intent, -s * 29 * intent + 27 * sway, 0))
            nod(ears[j], (17 * sway, s * 15 * sway, 0))


def clip(t, k):
    performance(1.0)
    floaty = buddy in (6, 8)
    if k == 0:
        b = sin(pi * t) ** 2
        delta = sin(2 * pi * t) * b
        nod(spine, (1.8 * b, 1.4 * delta, 1.7 * delta), (0, 1.25 * b, 0))
        nod(head, (2.2 * b, 0.73 * b, 3.9 * delta), (0, 0.73 * b, 0))
        nod(tail, (3 * delta, 6 * delta, 7 * b))
        if floaty:
            nod(hips, (0, 0, 0), (0, 8 * b, 0))
            for j in range(2):
                nod(legs[j][0], (0, 0, 0), (0, (j * 2 - 1) * 6 * delta - 3 * b, 0))
        for j in range(2):
            nod(gaze[j], (1.8 * b, 0, 6 * delta))
            nod(ears[j], (4.1 * delta, (-1) ** j * b * 3, 0))
            shut_eye(j, bump(0.62, 0.663, 0.739, t - j * 0.006))
    elif k in (1, 3):
        # Enter and exit the performance by easing local controls. Never blend
        # whole world matrices through a large rotation (the joints would shrink).
        start, end = (1.49, 3.93) if k == 1 else (0, 1.6)
        rest = {o: (np.array(o.location), np.array(o.rotation_euler), np.array(o.scale)) for o in bones}
        performance((start + t * (end - start)) * 24 + 1)
        if k == 3:
            wink = beat(0.47, 0.53, 0.63, 0.77, t)
            shut_eye(0, wink)
            nod(brows[1], (0, 3 * wink, 0), (0, 4 * wink, 0))
            nod(tail, (0, 10 * wink, -9 * wink))
            flourish(t)
        a = beat(0, 0.115, 0.82, 1, t)
        for o, (l, r, z) in rest.items():
            o.location = l + (np.array(o.location) - l) * a
            o.rotation_euler = r + (np.array(o.rotation_euler) - r) * a
            o.scale = z + (np.array(o.scale) - z) * a
        if not floaty:
            for j in range(2):
                plant(j)
    elif k in (2, 6):
        u = np.clip((t - 0.20) / 0.53, 0, 1)
        lift = 4 * u * (1 - u)
        crouch = bump(0, 0.122, 0.20, t) + 0.8 * bump(0.73, 0.813, 1, t)
        nod(hips, (0, 0, 0), (0, 21 * lift - 7 * crouch, 0))
        nod(spine, (11 * crouch - 5 * lift, 0, 0))
        nod(head, (-5 * lift, 2 * lift, 0))
        nod(tail, (-14 * lift, 0, 6 * crouch))
        mouth_pose(lift)
        nod(jaw, (12 * lift, 0, 0))
        for j, s in enumerate([-1, 1]):
            nod(arms[j][0], (8 * crouch, -s * ((12 if buddy == 6 else 39) * lift), 0))
            nod(arms[j][1], (-7 * crouch, -s * 18 * lift, 0))
            nod(legs[j][0], (-12 * crouch + 13 * lift, 0, 0))
            nod(legs[j][1], (23 * crouch + 18 * lift, 0, 0))
            nod(ears[j], (-18 * lift, -s * 10 * crouch, 0))
            if not floaty:
                plant(j, (0, 26 * lift, -9 * lift))
            shut_eye(j, max(bump(0.05, 0.12, 0.23, t), bump(0.715, 0.76, 0.87, t)))
    elif k == 4:
        val = t * 2 - 1
        nod(head, (0, 4 * val, 28 * val))
        nod(spine, (0, 0, 11 * val))
        for j in range(2):
            nod(gaze[j], (0, 0, 11 * val))
    elif k == 5:
        for j in range(2):
            shut_eye(j, beat(0.015 + j * 0.038, 0.32, 0.47, 0.99, t))
        nod(head, (1.8 * sin(pi * t), 0, 0))
    elif k == 7:
        curl = 1 - smooth(0.13, 0.61, t)
        stretch = bump(0.29, 0.61, 0.94, t)
        lift = bump(0.44, 0.685, 1, t)
        nod(hips, (0, 0, 0), (0, -19 * curl + (17 if floaty else 3) * lift, 0))
        nod(spine, (18 * curl - 8 * stretch, 0, 0))
        nod(head, (19 * curl - 9 * lift, -12 * curl, 8 * stretch))
        nod(tail, (15 * curl, 18 * lift, 20 * curl))
        yawn = bump(0.22, 0.47, 0.75, t)
        nod(jaw, (12 * yawn, 0, 0))
        mouth_pose(yawn, True)
        for j, s in enumerate([-1, 1]):
            sh, el, wr = arms[j]
            dt = t - j * 0.033
            reach = bump(0.32, 0.602, 0.946, dt)
            if buddy == 6:
                nod(
                    sh,
                    (-15 * curl - 7 * reach, s * 11 * curl - s * 12 * reach, 0),
                    (s * (8 * reach - 12 * curl), 19 * reach, 9 * curl),
                )
            else:
                nod(sh, (-68 * curl - 19 * reach, s * 23 * curl - s * 102 * reach, 0))
            nod(el, (-16 * curl, -s * 24 * reach, 0))
            nod(wr, (10 * yawn, -s * 13 * reach, 0))
            nod(ears[j], (-18 * curl, s * 18 * curl, 0))
            nod(brows[j], (0, 0, 0), (0, 3 * yawn, 0))
            shut_eye(j, max(1 - smooth(0.18, 0.45, dt), bump(0.41, 0.52, 0.68, dt), bump(0.73, 0.77, 0.85, dt)))
            nod(legs[j][0], ((-8 if floaty else -36) * curl, 0, 0))
            nod(legs[j][1], (65 * curl, 0, 0))
            if not floaty:
                plant(j)
    elif k == 8:
        stride = t * pi * (4 if floaty else 6)
        wt = beat(0, 0.15, 0.78, 1, t)
        wave = sin(stride) * wt
        lift = wt * (7 * sin(stride) if floaty else 4 * abs(sin(stride)))
        yaw = beat(0.08, 0.42, 0.72, 1, t)
        chest = beat(0.04, 0.33, 0.68, 1, t)
        look = beat(0, 0.22, 0.59, 1, t)
        nod(hips, (0, 0, 49 * yaw - 4 * wave), (3.8 * wave, lift, 0))
        nod(spine, (0, 1.7 * wave, 6 * wave + 42 * chest - 49 * yaw))
        nod(head, (2 * wave, 0, 32 * look - 42 * chest))
        nod(tail, (0, 0, -13 * wave))
        for j, s in enumerate([-1, 1]):
            nod(gaze[j], (0, 0, 9 * beat(0, 0.09, 0.27, 0.58, t)))
            nod(arms[j][0], (s * 19 * wave, -s * 32 * wave if floaty else 0, 0))
            nod(arms[j][1], (-11 * max(0, -s * wave), 0, 0))
            up = max(0, -s * wave)
            nod(legs[j][0], (s * (7 if floaty else 21) * wave, 0, 0))
            nod(legs[j][1], (19 * up, 0, 0))
            if not floaty:
                foot = np.array(legs[j][2]["centre"])
                target = hips.matrix_basis @ Vector(foot + blend([0, 10 * up - lift, 11 * s * cos(stride) * wt]))
                plant(j, world(np.array(target) - foot))
                nod(legs[j][2], (6 * up, 0, 49 * yaw))
            shut_eye(j, bump(0.056, 0.114, 0.211, t - 0.012 * j))


def world(x):
    return np.array(x)[..., [0, 2, 1]] * [100, 100, -100]


def sample_motion():
    P = np.eye(4)
    P[:3, :3] = np.array([[1, 0, 0], [0, 0, -1], [0, 1, 0]]) * 0.01
    inv = np.linalg.inv(P)

    def global_pose(o):
        return global_pose(o.parent) @ np.array(o.matrix_basis) if o else np.eye(4)

    result = []
    for o in bones:
        rest = np.eye(4)
        rest[:3, 3] = -np.array(o["centre"])
        result.append((inv @ global_pose(o) @ rest @ P)[:3])
    return np.stack(result)


counts = [61, 65, 41, 51, 25, 19, 37, 69, 52]


def library():
    samples = []
    for k, N in enumerate(counts):
        for t in np.linspace(0, 1, N):
            clip(t, k)
            samples.extend([0, 0, 0, 0])
            samples.extend(sample_motion().ravel())
    pivots = [v for b in carriers for v in [*world(b["centre"]), 0]]
    data = np.array([30] + counts + [center_y, floor_y] + pivots + samples, "<f4").tobytes()
    return bytearray(b"MCM7" + struct.pack("<I", len(data)) + data)


def weights(name, idx, p):
    # Two-bone smooth binding, continuous through the shoulders, hips, eyelids and neck.
    x, y, z = p.T
    ids = np.full(len(p), idx)
    other = np.zeros_like(ids)
    w = np.zeros(len(p))
    if name.startswith("Contour"):
        other[:] = 2
        w = step(-44, 6, y)
        pelvis = y < -44
        w[pelvis] = step(-44, -80, y[pelvis])
        other[pelvis] = 0
        if buddy == 6:
            # One continuous drape. A raised side draws the adjacent folds with it.
            # No detached palms, shoulder seams, or rigid sleeves.
            w = step(-16, 16, y)
            skirt = y < -16
            ids[skirt] = 1
            other[skirt] = np.where(x[skirt] < 0, 3, 4)
            w[skirt] = (step(-16, -67, y) * step(19, 78, np.abs(x)))[skirt]
    elif name.startswith("Arm"):
        other[:] = idx + 2
        w = step(-24, -53, y)
        distal = y <= -53
        ids[distal] = idx + 2
        other[distal] = idx + 4
        w[distal] = step(-53, -68, y[distal])
    elif name.startswith("Calf"):
        other[:] = idx + 2
        w = step(-79, -96, y)
        distal = y <= -96
        ids[distal] = idx + 2
        other[distal] = idx + 4
        w[distal] = step(-96, -111, y[distal])
        ids[y <= -113] = idx + 4
        w[y <= -113] = 0
    return ids, other, w


def armature():
    meshes = [o for o in D.objects if o.type == "MESH" and o.parent in bones]
    rig = put(D.objects.new("Buddy", D.armatures.new("Buddy")), None, (0, 0, 0))
    C.view_layer.objects.active = rig
    O.object.mode_set(mode="EDIT")
    for i, b in enumerate(bones):
        joint = rig.data.edit_bones.new(str(i))
        joint.head = b["centre"]
        joint.tail = joint.head + Vector((0, 0.08, 0))
    O.object.mode_set(mode="OBJECT")
    for i, b in enumerate(bones):
        c = rig.pose.bones[str(i)].constraints.new("COPY_TRANSFORMS")
        c.target = b
    for o in meshes:
        if not o.name.startswith(("Contour", "Calf", "Arm")):
            continue
        idx = bones.index(o.parent)
        o.parent = None
        o.location = (0, 0, 0)
        p = np.empty(len(o.data.vertices) * 3, "f")
        o.data.vertices.foreach_get("co", p)
        ids, other, w = weights(o.name, idx, world(p.reshape(-1, 3)))
        groups = {i: o.vertex_groups.new(name=str(i)) for i in np.unique(np.r_[ids, other])}
        for k, (i, j, v) in enumerate(zip(ids, other, w)):
            if v < 1:
                groups[i].add([k], 1 - v, "REPLACE")
            if v > 0:
                groups[j].add([k], v, "REPLACE")
        o.modifiers.new("Skin", "ARMATURE").object = rig


if os.environ.get("EXPORT"):
    # Bind-pose export. Keep each expressive control separate from the body rig.
    import struct, zlib, base64
    from mathutils.bvhtree import BVHTree

    buf = library()

    def collect(o, idx):
        d = o.data
        p = np.empty(3 * len(d.vertices), "f")
        d.vertices.foreach_get("co", p)
        p = world(p.reshape(-1, 3))
        normals = np.empty(p.size, "f")
        d.vertices.foreach_get("normal", normals)
        n = unit(world(normals.reshape(-1, 3)))
        if "loops" in o:
            # Independently close each thread loop below the underlying fabric.
            stride = int(o["stride"])
            loops = int(o["loops"])
            sides = 4
            verts = p.reshape(loops, stride, 3)
            normals = n.reshape(loops, stride, 3)
            rgba = np.empty(len(p) * 4, "f")
            d.color_attributes["Pigment"].data.foreach_get("color", rgba)
            colors = rgba.reshape(loops, stride, 4)[:, :, :3]
            f = grid(verts[0].reshape(-1, sides, 3))
            f = np.vstack([f[:, [0, 1, 2]], f[:, [0, 2, 3]]])
            cap = []
            for k in range(1, sides - 1):
                cap.extend([[0, k + 1, k], [stride - sides, stride - sides + k, stride - sides + k + 1]])
            f = np.vstack([f, cap])
            triangles = np.vstack([f + j * stride for j in range(loops)])
            c = colors.reshape(-1, 3)
            c = 255 * np.where(c < 0.0031308, 12.92 * c, 1.055 * np.maximum(0, c) ** (1 / 2.4) - 0.055)
            return 4, p, n, c, triangles, np.column_stack([np.full(len(p), idx), np.zeros((len(p), 2))])
        # Resample parametric grids without changing edges.
        quads = np.empty(len(d.polygons) * 4, "i")
        d.polygons.foreach_get("vertices", quads)
        m = int(max(quads[:4])) - 1
        rows = len(p) // m
        wrap = len(quads) // 4 == (rows - 1) * m
        assert len(p) == m * rows, o.name
        shape = (rows, m, 3)
        keep = 0.52
        if o.name.startswith(("Contour", "Lid", "Eye", "Paw", "Calf", "Arm", "Tongue", "Smile")):
            keep = 0.73
        if o.name.startswith("Knit"):
            keep = 1.0
        a = np.unique(np.rint(np.linspace(0, rows - 1, max(4, round(rows * keep)))).astype(int))
        b = np.unique(np.rint(np.linspace(0, m - 1, max(6, round(m * keep)))).astype(int))
        points = p.reshape(shape)[a][:, b]
        norm = n.reshape(shape)[a][:, b]
        f = grid(points, wrap)
        f = np.vstack([f[:, [0, 1, 2]], f[:, [0, 2, 3]]])
        xy = points.reshape(-1, 3)
        ns = norm.reshape(-1, 3)
        if wrap:
            r0 = np.arange(len(b))
            r1 = r0 + len(xy) - len(b)
            f = np.vstack([f, vec(np.roll(r0, -1), r0, len(xy)), vec(r1, np.roll(r1, -1), len(xy) + 1)])
            # Inset caps remain independent of a trim's central guide curve.
            start = points[0].mean(0)
            end = points[-1].mean(0)
            xy = np.vstack(
                [xy, start + 0.007 * unit(start - points[1].mean(0)), end + 0.007 * unit(end - points[-2].mean(0))]
            )
            ns = np.vstack([ns, unit(xy[-2] - points[1].mean(0)), unit(xy[-1] - points[-2].mean(0))])
        else:
            # Give jacket panels, rotating eyelids and the mouth lining an inner wall.
            r = np.arange(len(xy)).reshape(len(a), len(b))
            rim = np.r_[r[0, :-1], r[:-1, -1], r[-1, :0:-1], r[:0:-1, 0]]
            j = np.roll(rim, -1)
            m = len(xy)
            f = np.vstack([f, f[:, ::-1] + m, vec(j, rim, rim + m), vec(j, rim + m, j + m)])
            xy = np.vstack([xy, xy - 0.27 * ns])
            ns = np.vstack([ns, -ns])

        mat = o.data.materials[0]
        kind = (
            2
            if mat in [plum, metal, gold, spark, dark]
            else (
                4
                if o.name.startswith(
                    (
                        "Knit",
                        "Scarf",
                        "Ribbon",
                        "Strap",
                        "Shell",
                        "Cap",
                        "Leaf",
                        "Headband",
                        "Badge",
                        "Cone",
                        "Bell",
                    )
                )
                else 0
            )
        )
        v = np.broadcast_to(mat.diffuse_color[:3], xy.shape)
        if "Pigment" in d.color_attributes:
            rgba = np.empty(len(p) * 4, "f")
            d.color_attributes["Pigment"].data.foreach_get("color", rgba)
            g = rgba.reshape(rows, m, 4)[a][:, b, :3]
            v = np.vstack((g.reshape(-1, 3), g[0].mean(0), g[-1].mean(0)))
        c = 255 * np.where(v < 0.0031308, 12.92 * v, 1.055 * np.maximum(0, v) ** (1 / 2.4) - 0.055)
        first, second, w = weights(o.name, idx, xy)
        b = np.column_stack([first, second, np.rint(255 * w)])
        return kind, xy, ns, c, f, b

    def pack(kind, p, n, c, f, b):
        assert len(p) < 65536 and f.max() < len(p) and np.isfinite(p).all()
        u = np.column_stack([p, n, np.zeros((len(p), 2))]).astype("<f4").view("u1")
        v = b[:, 2]
        pad = np.zeros((len(p), 2))
        data = np.column_stack(
            [u, np.clip(c, 0, 255), np.full(len(p), 255), 255 - v, v, pad, b[:, :2], pad]
        ).astype("u1")
        assert data.shape == (len(p), 44)
        buf.extend(struct.pack("<BBHI", 10, kind, len(p), f.size))
        buf.extend(data.tobytes())
        buf.extend(f.astype("<u2").tobytes())

    parts = []
    for o in list(D.objects):
        if o.type == "MESH" and o.parent in bones:
            parts.append(collect(o, bones.index(o.parent)))

    def merge(lst):
        _, P, N, K, F, B = zip(*lst)
        offsets = np.cumsum([0] + [len(x) for x in P])
        return (
            np.vstack(P),
            np.vstack(N),
            np.vstack(K),
            np.vstack([j + k for j, k in zip(F, offsets)]),
            np.vstack(B),
        )

    p, n, c, f, b = merge(parts)
    print("Body mesh", len(p), len(f), flush=True)
    tree = BVHTree.FromPolygons(p.tolist(), f.tolist(), all_triangles=True)
    shadow = np.zeros(len(p))
    for k in range(18):
        h = (k + 0.5) / 9 - 1
        r = (1 - h * h) ** 0.5
        d = np.array([np.cos(k * 2.39996) * r, h, np.sin(k * 2.39996) * r])
        factor = n @ d
        ids = np.flatnonzero((factor > 0.1) & (b[:, 0] < 18))
        cast = tree.ray_cast
        distances = np.fromiter((cast(x, d, 32)[3] or 32 for x in p[ids] + n[ids] * 0.35), float)
        shadow[ids] += np.maximum(0, factor[ids]) * (1 - distances / 32)
    ao = 1 - np.minimum(0.58, 0.069 * shadow)
    loc = 0
    for _kind, pts, _, color0, _, _ in parts:
        gain = ao[loc : loc + len(pts)]
        if buddy == 6:
            # Keep the moving eyelid clear of contact shadow at blink time.
            if _kind == 4:
                gain = 0.74 + 0.26 * gain
            if _kind == 0:
                eyeZone = (
                    (np.abs(np.abs(pts[:, 0]) - 25) < 15) & (pts[:, 1] > 33) & (pts[:, 1] < 60) & (pts[:, 2] > 20)
                )
                gain[eyeZone] = 0.87 + 0.13 * gain[eyeZone]
        color0[:] *= gain[:, None]
        loc += len(pts)
    for k in (0, 2, 4):
        group = []
        size = 0
        for part in parts:
            if part[0] != k:
                continue
            if size + len(part[1]) > 63000:
                pack(k, *merge(group))
                group = []
                size = 0
            group.append(part)
            size += len(part[1])
        if group:
            pack(k, *merge(group))
    (out / f"buddy-{buddy}.mesh.b64").write_bytes(base64.encodebytes(zlib.compress(buf, 6)))

else:
    armature()
    for f in range(1, 146):
        performance(f)
        for o in set(bones):
            for attr in ("location", "rotation_euler", "scale"):
                o.keyframe_insert(data_path=attr, frame=f)
    for f, label in [
        (1, "Listen"),
        (21, "Curious"),
        (42, "Anticipation"),
        (59, "Wave"),
        (88, "Settle"),
        (102, "Wink"),
        (132, "Breathe"),
    ]:
        scene.timeline_markers.new(label, frame=f)
    scene.frame_set(1)
    scene = C.scene
    scene.render.engine = "CYCLES"
    prefs = C.preferences.addons["cycles"].preferences
    try:
        prefs.compute_device_type = "OPTIX"
        prefs.refresh_devices()
        if any(dev.type == "OPTIX" for dev in prefs.devices):
            for dev in prefs.devices:
                dev.use = dev.type == "OPTIX"
            scene.cycles.device = "GPU"
    except (TypeError, RuntimeError):
        scene.cycles.device = "CPU"
    scene.cycles.samples = int(os.environ.get("SAMPLES", "6"))
    scene.cycles.max_bounces = 4
    scene.cycles.diffuse_bounces = 2
    scene.cycles.use_denoising = True
    scene.cycles.use_adaptive_sampling = True
    scene.cycles.adaptive_threshold = 0.085
    scene.cycles.use_preview_denoising = True
    scene.view_settings.view_transform = "AgX"
    scene.view_settings.look = "AgX - Medium High Contrast"
    scene.view_settings.exposure = -0.45
    scene.render.resolution_x = scene.render.resolution_y = int(os.environ.get("SIZE", "640"))
    scene.render.resolution_percentage = 100
    scene.render.use_persistent_data = True
    scene.world = D.worlds.new("Lavender cove")
    scene.world.use_nodes = True
    scene.world.node_tree.nodes["Background"].inputs[0].default_value = (0.72, 0.86, 1.0, 1)
    scene.world.node_tree.nodes["Background"].inputs[1].default_value = 0.66

    def light(pt, energy, size, c, focus=(0, 33, 0)):
        O.object.light_add(type="AREA", location=blend(pt))
        obj = C.object
        obj.rotation_euler = (Vector(blend(focus)) - obj.location).to_track_quat("-Z", "Y").to_euler()
        obj.data.energy = energy
        obj.data.color = c
        obj.data.size = size

    light((-325, 323, 325), 555, 3.7, (1.0, 1.0, 1.0))
    light((285, 159, 314), 36, 3.8, (0.78, 0.88, 1.0))
    light((215, 146, -263), 342, 2.7, (0.8, 0.78, 1))
    light((-243, 115, -147), 46, 2.0, (1, 0.81, 0.72))
    light((-29, 4, 355), 12, 1.5, (0.95, 0.89, 1))
    # Long silkbox reflections across the irregular pleats.
    light((-105, 35, 376), 62 if buddy == 6 else 56, 0.91 if buddy == 6 else 0.82, (0.86, 0.96, 1.0))
    C.object.data.shape = "RECTANGLE"
    C.object.data.size_y = 4.25
    O.object.camera_add()
    cam = C.object
    scene.camera = cam
    cam.data.lens = 85
    ground = mat("Cyclorama", "dee9ff", 0.82)
    gs = ground.node_tree.nodes.get("Principled BSDF")
    gs.inputs["Emission Color"].default_value = (0.664, 0.835, 1.57, 1)
    gs.inputs["Emission Strength"].default_value = 2.94
    ring = loft(
        [
            (-154, 0, 0, 0.001, 0.001),
            (-153, 0, 0, 430, 430),
            (-146, 0, 0, 495, 495),
            (-87, 0, 0, 570, 570),
            (75, 0, 0, 620, 620),
            (850, 0, 0, 640, 640),
        ]
    )
    wall = geo("Cove", ring, grid(ring, reverse=True), ground, None)
    wall.location.z = 0.32
    wall.visible_diffuse = False
    wall.visible_shadow = False
    wall.visible_glossy = False

    scene.render.image_settings.file_format = "PNG"

    def camera(angle=0, tilt=0, close=0):
        scene.world.node_tree.nodes["Background"].inputs[1].default_value = 0.34
        cam.data.type = "ORTHO" if close == 2 else "PERSP"
        if close == 2:
            cam.data.ortho_scale = [0, 1.96, 2.31, 1.99, 1.95, 1.99, 2.112, 2.22, 2.13][buddy]
            wall.visible_camera = True
            wall.scale = (2.45, 2.45, 1)
            wall.location = Vector(blend([0, 0, -330]))
            scene.world.node_tree.nodes["Background"].inputs[1].default_value = 0.34
            cam.location = blend([0, [0, 57, 68, 54, 55, 54, 68.5, 48, 62][buddy], 730])
            cam.rotation_euler = (pi / 2, 0, 0)
            return
        a = math.radians(angle)
        t = math.radians(tilt)
        pivot_pt = np.array([0, 65, 0]) if close else np.array([0, center_y, 0])
        wall.scale = (2.45, 2.45, 1)
        wall.visible_camera = tilt > -13
        wall.rotation_euler[2] = a
        wall.location = Vector(blend([-sin(a) * 350, 31, -cos(a) * 350]))
        cam.location = blend(
            pivot_pt + (448 if close else 758) * np.array([sin(a) * cos(t), sin(t), cos(a) * cos(t)])
        )
        cam.rotation_euler = (Vector(blend(pivot_pt)) - cam.location).to_track_quat("-Z", "Y").to_euler()

    def snap(name):
        scene.render.filepath = str(out / (name + ".png"))
        O.render.render(write_still=True)

    camera(0, 0, False)
    if os.environ.get("SAVE"):
        O.wm.save_as_mainfile(filepath=str(out / f"Buddy-{buddy}.blend"), compress=True)
    for shot in sys.argv[1:]:
        a, t, c, *f = map(int, shot.split("_"))
        scene.frame_set(f[0] if f else 1)
        camera(a, t, c)
        snap(f"cast-{buddy}-{shot}")
