import argparse
import sys
import tempfile
from pathlib import Path
from math import pi
from struct import unpack

import bpy
from mathutils import Vector

# Use package imports with fallback when scripts/ is directly on sys.path.
try:
    from .cat import Catcat, CTY_MAP, CTY_MSH, CTY_TEX
    from .model import Modelh
    from .cathash import bhashlist, cathash, load_bhashes
    from .anim2blend import search_anim
except ImportError:
    from cat import Catcat, CTY_MAP, CTY_MSH, CTY_TEX
    from model import Modelh
    from cathash import bhashlist, cathash, load_bhashes
    from anim2blend import search_anim

load_bhashes()  # if you want bone hash names

DEFAULT_LOAD_OPTS = {
    'banim': False,
    'merge': False,
    'outmd': True,
    'outmt': True,
    'anims': True,
}
load_opts = dict(DEFAULT_LOAD_OPTS)

# Replace hardcoded Linux '/tmp' with cross-platform tempfile.gettempdir().
pth_top = Path(tempfile.gettempdir())
pth_prog = 'cat2blend'
# IF YOU WANT TO ANIMATE BETTER MERGE BONES (LOOKS MORE GOOD)
merge_bones = False

# hashes of extracted DDS maps
maps = {}

CT_DIR = 0x01
CT_MESH = b'tmd0'
CT_MAPS = 0x2

vlen = 4 * 3  # x,y,z floats
uvlen = 2 * 2  # u,v words

# versions in header
known_a = [0xbf, 0x9f, 0x97]
known_b = [0x74, 0x50]
known_c = [0x0, 0x20]

mesh_start_addr = 0

uvs = []
obj_names = []
tex_names = []

# -----------------------------------
no_draw = False    # -----------------
# -----------------------------------


class Mobj:  # model object
    def __init__(self, start, cnt, index):
        self.ind = index
        self.start = start
        self.cnt = cnt
        self.min_vind = sys.maxsize
        self.max_vind = 0
        self.faces = []
        self.sfaces = []
        self.verts = []  # indeces that included in this object
        self.verts_set = set()

    def calc_reorder(self):
        for f in self.faces:
            self.sfaces.append(
                (
                    f[0] - self.min_vind,
                    f[1] - self.min_vind,
                    f[2] - self.min_vind,
                )
            )


class Mobjs:
    def __init__(self):
        self.objs = []

    def add(self, obj):
        self.objs.append(obj)


# reads X Y and ofcourse Z vertex coordinates
def get_xyz(f):
    x = unpack('<f', f.read(4))[0]
    y = unpack('<f', f.read(4))[0]
    z = unpack('<f', f.read(4))[0]
    return (x, y, z)


# reads uvs in uint16 and translate them to 0.0 - 1.0 with v flipping (D3D vs OGL)
def get_uv(f):
    u = unpack('<h', f.read(2))[0] / 1024       # 1000 * uv_correction
    v = 1.0 - unpack('<h', f.read(2))[0] / 1024  # 1000 * uv_correction
    return (u, v)


def where(f):
    print(hex(f.tell()))


def _get_map_entry(mats, ind):
    """Safely look up a map metadata dict from material texture index ind."""
    if 0 <= ind < len(mats):
        return maps.get(mats[ind])
    return None


def _get_map_image(mats, ind):
    """Safely return the loaded Blender image for material texture index ind."""
    entry = _get_map_entry(mats, ind)
    if entry is not None:
        return entry.get('bim')
    return None


def read_mesh(f, obj_name, col_name, mesh_start_addr):
    # ---INDEPENDENT PARSING (NO BLENDER REQUIRE PART)---
    print('---===', obj_name, '===---')
    header = Modelh(f, mesh_start_addr)
    if not header.valid:
        return {'meshes': [], 'armatures': []}

    # reserve objects
    mobjs = Mobjs()

    print('-create model objects-')
    f.seek(mesh_start_addr + header.vgrp_adr, 0)
    for i in range(header.vgrp_cnt):
        cnt = unpack('<I', f.read(4))[0]
        _skip = unpack('<I', f.read(4))
        start = unpack('<I', f.read(4))[0]
        _skip = unpack('<I', f.read(4))
        mobj = Mobj(start, cnt, i)
        mobjs.add(mobj)

    # get faces (grouped faces)
    print('-read faces-')
    pstr = '<HHH'
    if header.face_len == 4:
        pstr = '<III'

    for mobj in mobjs.objs:
        triangle_size = 3 * header.face_len
        f.seek(mesh_start_addr + header.face_adr + mobj.start * triangle_size, 0)
        for _ in range(mobj.cnt):
            vids = unpack(pstr, f.read(triangle_size))
            mobj.faces.append(vids)
            for k in range(3):
                if vids[k] < mobj.min_vind:
                    mobj.min_vind = vids[k]
                if vids[k] > mobj.max_vind:
                    mobj.max_vind = vids[k]
                if vids[k] not in mobj.verts_set:
                    mobj.verts_set.add(vids[k])
        if mobj.cnt > 0:
            mobj.calc_reorder()
        else:
            mobj.min_vind = 0

    # get bones
    bones = []
    if header.have_bones:
        print('-read bones-')
        f.seek(mesh_start_addr + header.bones_adr, 0)
        print("bone addr:", hex(f.tell()))
        for i in range(header.bones_cnt):
            # skip matrix 4x3 stuff
            f.seek(4 * 12, 1)
            xzy = list(unpack('<fff', f.read(4 * 3)))
            for ind in range(3):  # blender nearest correction
                if abs(xzy[ind]) < 1.0e-7:
                    xzy[ind] = 0.0
            bones.append({
                'head': Vector((xzy[0] * -1.0, -xzy[2] * -1.0, xzy[1] * -1.0)),
                'tmat': Vector((xzy[0], -xzy[2], xzy[1])),
                'chcnt': 0,
            })
            f.seek(4 * 1, 1)
        # get bones hier
        f.seek(mesh_start_addr + header.bonesh_adr, 0)
        print("bone hier addr:", hex(f.tell()))
        for i in range(header.bonesh_cnt):
            hsh = unpack('<I', f.read(4))[0]
            xzy = list(unpack('<fff', f.read(4 * 3)))
            for ind in range(3):  # blender nearest correction
                if abs(xzy[ind]) < 1.0e-7:
                    xzy[ind] = 0.0
            par = unpack('<i', f.read(4))[0]
            _trash = unpack('<i', f.read(4))[0]
            bones[i].update({
                'hash': hsh,
                'dir': Vector((xzy[0], -xzy[2], xzy[1])),
                'pid': par,
                'obj': None,
                'verts': [],
            })
        print("bones count: ", len(bones), hex(len(bones)))

    # get true bones ids & convert to its names
    obj_bones = []  # list of objects with lists of real bone ids
    if header.have_bones:
        print('-read bone objects-')
        bgrp = []
        f.seek(mesh_start_addr + header.bgrp_adr, 0)
        print('true bone count', header.bgrp_cnt, hex(f.tell()))
        for _ in range(header.bgrp_cnt):
            # bug - bra.cat got CSB0 plugged after cnt
            cnt, _bug, adr = unpack('<IIQ', f.read(8 * 2))
            bgrp.append((cnt, adr))
        for b in bgrp:
            bone_ids = []
            # FIXME: some of bones have no sorting block
            f.seek(mesh_start_addr + header.bgrpb_adr + b[1], 0)
            for _ in range(b[0]):
                bid = unpack('<B', f.read(1))[0]
                bone_ids.append(bones[bid]['hash'])
            obj_bones.append(bone_ids)

    print('-read vertices-')
    verts = []
    local_uvs = [[], [], []]  # max 3 bunch of uvs
    weights = []  # if have bones
    vclrs = []    # vertex colors
    bindecs = []  # bone indeces for weights
    bwtest = {}   # key is bone index, value is list of vertex index and its weight
    max_index = 0

    f.seek(mesh_start_addr + header.vert_adr, 0)
    for i in range(header.vert_cnt):
        xzy = list(unpack('<fff', f.read(4 * 3)))
        verts.append((xzy[0], -xzy[2], xzy[1]))
        skip_len = header.vblk_len - 4 * 3 - 2 * 2 * header.uv_cnt
        if header.have_bones:
            w1 = unpack('<B', f.read(1))[0] / 255
            w2 = unpack('<B', f.read(1))[0] / 255
            w3 = unpack('<B', f.read(1))[0] / 255
            w4 = unpack('<B', f.read(1))[0] / 255
            vwhts = (w1, w2, w3, w4)
            weights.append(vwhts)
            vbons = unpack('<BBBB', f.read(4))
            bindecs.append(vbons)
            skip_len -= 0x8
            for j in range(4):
                s = vbons[j]
                ind_wght = ([i], vwhts[j])
                if s not in bwtest:
                    bwtest[s] = [ind_wght]
                else:
                    bwtest[s].append(ind_wght)
                if vbons[j] > max_index:
                    max_index = vbons[j]

        # do not skip colors
        skip_len -= 0x4
        f.seek(skip_len, 1)
        # read colors
        vclrs.append(unpack('<BBBB', f.read(4)))

        for j in range(header.uv_cnt):
            local_uvs[j].append(get_uv(f))

    for k in bwtest:
        print('bone', hex(k), 'count', len(bwtest[k]))
    print('max bone group index: ', max_index, hex(max_index))
    print('vertex count:', header.vert_cnt, ' & len: ', len(verts))

    # load construction order
    ops = []
    f.seek(mesh_start_addr + header.order_adr, 0)
    for _ in range(header.order_cnt):
        ops.append(unpack('<BB', f.read(2)))

    # maps and textures
    global maps
    f.seek(mesh_start_addr + header.tex1_adr, 0)
    print('mats count:', header.tex1_cnt)
    for _ in range(header.tex1_cnt):
        hsh = unpack('<I', f.read(4))[0]
        map_inf = unpack('<HHHH', f.read(8))
        if hsh in maps:
            print('found hash', hex(hsh), 'in map', maps[hsh]['fn'])
            maps[hsh]['ind'] = map_inf[0]
            maps[hsh]['w'] = map_inf[1]
            maps[hsh]['h'] = map_inf[2]
            maps[hsh]['?'] = map_inf[3]
            maps[hsh]['used'] = True
        else:
            print('ALARM!!: THERE IS NO MAP WITH THIS KIND OF HASH:', hex(hsh))

    mats = []
    f.seek(mesh_start_addr + header.tex2_adr, 0)
    print('order mats cnt:', header.tex2_cnt)
    for _ in range(header.tex2_cnt):
        hsh = unpack('<I', f.read(4))[0]
        _tmp = unpack('<HHHH', f.read(8))
        mats.append(hsh)
        if hsh not in maps:
            print('ALARM!!! NOT FOUND MAP HASH', hex(hsh))

    shdrs = []
    print('shader count:', header.shadr_cnt)
    f.seek(mesh_start_addr + header.shadr_adr, 0)
    for _ in range(header.shadr_cnt):
        hsh = unpack('<I', f.read(4))[0]
        nam = f.read(4).decode('utf-8', errors='replace')
        ind, cnt, ind1, cnt1, ffff = unpack('<HHHHI', f.read(12))
        shdrs.append({
            'name': nam, 'ind': ind, 'cnt': cnt,
            'cfg1': ind1, 'cfg2': cnt1, 'cfg34': ffff, 'mat': None,
        })
        if nam == 'SKC0' or nam == 'CSB0':
            print('BASE SHADER with 2 maps: dif, normal')
        elif nam == 'CST0':
            print('WET SHADER with 5 maps: dif, normal, wet +2')
        elif nam == 'CSBB':
            print('SHADER with 7 maps: dif, normal +5 (dif,dif,dif,hei,brk_RR)')
        elif nam == 'HRH0':
            print('HAIR SHADER with 2 maps: dif, normal')
        elif nam in ('BGS0', 'BGS1', 'BGS2', 'BGN0', 'BGG0'):
            print('EXTERNAL OBJECT SHADER with 4 maps: dif, spec, mul, add')
        elif nam == 'EN00':
            print('ENEMY SHADER with 2 masp, dif, normal -additinal maps to chane look')
        elif nam == 'FRR0':
            print('REFLECTION SHADER with 5 maps: dif, spec, gi_mul, dummy, env_refl')
        elif nam == 'MT00':
            print('MATERIAL TRANSITION SHADER with 7 mats: dif1, spc1, mul2, add?, dif2, dummy?, spc2')
        elif nam == 'NRS3':
            print('SKY CLOUD SHADER 4 maps: dif, spec, mul, add')
        elif nam == 'NEO0':
            print('NEON LIGHT SHADER 6 maps: dif,spec,mul,add,n2,n1')
        else:
            print('!!!!UNKNOWN TYPE OF SHADER!!!!! using olny diffuse color')
        print("Shader type:", nam, ind, cnt, 'next hashes')
        if len(mats) >= ind + cnt:
            for j in range(cnt):
                hsh1 = mats[ind + j]
                if hsh1 in maps:
                    print("\t", hex(hsh1), maps[hsh1]['bn'])
                else:
                    print("\t", hex(hsh1), '!!!no map found!!!')
        else:
            print('ERROR: not the same length!!!')

    print("------parsing done--------")

    # ---BLENDER GRAPHICAL CONSTRUCTION PART---
    if no_draw:
        return {'meshes': [], 'armatures': []}

    outlines = {}
    print('-load maps-')
    for m in maps:
        target_path = Path(maps[m]['fn'])
        for im in bpy.data.images:
            if im.filepath and Path(im.filepath) == target_path:
                maps[m]['bim'] = im
                break

        if 'bim' not in maps[m]:
            maps[m]['bim'] = bpy.data.images.load(maps[m]['fn'])

        if load_opts.get('outmt', True) and '_outline_' in maps[m]['bn']:
            print('LOADING OUTLINE MAP', maps[m]['bn'])
            bn_t = maps[m]['bn'].split('_')
            mat = bpy.data.materials.new('outline_' + bn_t[0])
            # Blender 5.1 creates node_tree automatically; avoid triggering Material.use_nodes deprecation.
            if mat.node_tree is None:
                mat.use_nodes = True
            mat.blend_method = 'CLIP'
            mat.use_backface_culling = True
            bsdf = mat.node_tree.nodes['Principled BSDF']
            tim = mat.node_tree.nodes.new('ShaderNodeTexImage')
            tim.image = maps[m]['bim']
            # Use Blender 5.1 named Principled BSDF sockets instead of stale 2.8 indices.
            mat.node_tree.links.new(tim.outputs[0], bsdf.inputs['Base Color'])
            mat.node_tree.links.new(tim.outputs[1], bsdf.inputs['Alpha'])
            outlines[bn_t[0]] = mat

    # create materials
    print('-create materials-')
    for i in range(len(shdrs)):
        ind = shdrs[i]['ind']
        map_entry = _get_map_entry(mats, ind)
        # Guard against untextured meshes (e.g. effect_joint in wpn01_L.cat) with empty mats.
        if map_entry is not None:
            mat_name = obj_name + '_' + map_entry['bn']
        else:
            mat_name = f"{obj_name}_{i:x}"
        if '.' in mat_name:
            mat_name = mat_name.split('.')[0]
        if '_EE' in mat_name:
            mat_name = mat_name.split('_EE')[0]
        mat = bpy.data.materials.new(mat_name)
        if mat.node_tree is None:
            mat.use_nodes = True
        mat.blend_method = 'HASHED'
        mat.alpha_threshold = 0.0
        mat.use_backface_culling = False
        mat.show_transparent_back = False

        if map_entry is not None:
            bsdf = mat.node_tree.nodes['Principled BSDF']
            # Blender 5.1 socket name: 'Specular' -> 'Specular IOR Level'.
            bsdf.inputs['Specular IOR Level'].default_value = 0.0
            tim = mat.node_tree.nodes.new('ShaderNodeTexImage')
            tim.image = map_entry['bim']
            # Blender 5.1 socket names: [0] -> 'Base Color', [19] -> 'Alpha'.
            mat.node_tree.links.new(tim.outputs[0], bsdf.inputs['Base Color'])
            mat.node_tree.links.new(tim.outputs[1], bsdf.inputs['Alpha'])
            mat_norm = ['CSB0', 'SKC0', 'CST0', 'HRH0', 'EN00', 'CSBB']
            mat_spec = [
                'BGS0', 'BGS1', 'BGS2', 'BGS3', 'BGN0', 'BGN1',
                'BGG0', 'BGG1', 'BGG2', 'MT00', 'NRS3', 'NEO0', 'NEB0',
                'WM20', 'LMC0', 'NEC0', 'BGC0', 'MTA3',
            ]

            if load_opts.get('outmt', True):
                mapn_t = map_entry['bn'].split('_')
                if mapn_t[0] in outlines:
                    shdrs[i]['outmt'] = outlines[mapn_t[0]]

            if shdrs[i]['name'] == 'NRSC':
                bsdf.inputs['Specular IOR Level'].default_value = 0.0
                bsdf.inputs['Roughness'].default_value = 0.0
                # Blender 5.1 socket name: 'Emission' -> 'Emission Color'.
                mat.node_tree.links.new(tim.outputs[0], bsdf.inputs['Emission Color'])

            if 'FG0' in shdrs[i]['name']:
                mat.node_tree.links.new(tim.outputs[0], bsdf.inputs['Emission Color'])

            if 'SUN' in shdrs[i]['name']:
                mat.blend_method = 'BLEND'
                bsdf.inputs['Emission Color'].default_value = (1.0, 1.0, 1.0, 1.0)

                if tim.outputs[1].links:
                    mat.node_tree.links.remove(tim.outputs[1].links[0])

                sn_m_sub = mat.node_tree.nodes.new('ShaderNodeMath')
                sn_m_sub.use_clamp = True
                sn_m_sub.operation = 'SUBTRACT'
                sn_m_sub.inputs[1].default_value = 0.1
                mat.node_tree.links.new(sn_m_sub.outputs[0], bsdf.inputs['Alpha'])
                mat.node_tree.links.new(tim.outputs[1], sn_m_sub.inputs[0])

            if 'WTR' in shdrs[i]['name']:
                tspec = mat.node_tree.nodes.new('ShaderNodeTexImage')
                tspec.image = _get_map_image(mats, shdrs[i]['ind'] + 1)
                mat.node_tree.links.new(tspec.outputs[0], bsdf.inputs['Specular IOR Level'])

                sn_n_fin = mat.node_tree.nodes.new('ShaderNodeMixRGB')
                sn_n_fin.blend_type = 'MIX'
                mat.node_tree.links.new(sn_n_fin.outputs[0], bsdf.inputs['Alpha'])
                mat.node_tree.links.new(sn_n_fin.outputs[0], bsdf.inputs['Normal'])

                ns_t_nm1 = mat.node_tree.nodes.new('ShaderNodeTexImage')
                ns_t_nm1.image = _get_map_image(mats, shdrs[i]['ind'] + 2)
                mat.node_tree.links.new(ns_t_nm1.outputs[0], sn_n_fin.inputs[1])

                ns_t_nm2 = mat.node_tree.nodes.new('ShaderNodeTexImage')
                ns_t_nm2.image = _get_map_image(mats, shdrs[i]['ind'] + 3)
                mat.node_tree.links.new(ns_t_nm2.outputs[0], sn_n_fin.inputs[2])

                sn_uv_nml = mat.node_tree.nodes.new('ShaderNodeUVMap')
                sn_uv_nml.uv_map = hex(1) + '_' + obj_name
                mat.node_tree.links.new(sn_uv_nml.outputs[0], ns_t_nm1.inputs[0])
                mat.node_tree.links.new(sn_uv_nml.outputs[0], ns_t_nm2.inputs[0])

                sn_m_div = mat.node_tree.nodes.new('ShaderNodeMath')
                sn_m_div.operation = 'DIVIDE'
                sn_m_div.inputs[1].default_value = 100.0
                mat.node_tree.links.new(sn_m_div.outputs[0], sn_n_fin.inputs[0])
                sn_in_prc = mat.node_tree.nodes.new('ShaderNodeValue')
                sn_in_prc.outputs[0].default_value = 50.0
                mat.node_tree.links.new(sn_in_prc.outputs[0], sn_m_div.inputs[0])

            if shdrs[i]['name'] in mat_norm:
                bsdf.inputs['Specular IOR Level'].default_value = 0.0
                nmap = mat.node_tree.nodes.new('ShaderNodeNormalMap')
                # Blender 5.1 socket name: [20] -> 'Normal'.
                mat.node_tree.links.new(nmap.outputs[0], bsdf.inputs['Normal'])
                tnorm = mat.node_tree.nodes.new('ShaderNodeTexImage')
                tnorm.image = _get_map_image(mats, shdrs[i]['ind'] + 1)
                mat.node_tree.links.new(tnorm.outputs[0], nmap.inputs[1])

            if shdrs[i]['name'] == 'CSBB':
                mat.blend_method = 'CLIP'
                # Blender 5.1 socket name: [18] -> 'Emission Strength'.
                bsdf.inputs['Emission Strength'].default_value = 5.0
                mat.name = mat.name + '_snb'
                if tim.outputs[0].links:
                    mat.node_tree.links.remove(tim.outputs[0].links[0])

                sn_diff = mat.node_tree.nodes.new('ShaderNodeMixRGB')
                sn_diff.blend_type = 'ADD'
                sn_diff.inputs[0].default_value = 1.0
                mat.node_tree.links.new(sn_diff.outputs[0], bsdf.inputs['Base Color'])
                mat.node_tree.links.new(tim.outputs[0], sn_diff.inputs[1])

                sn_m_add = mat.node_tree.nodes.new('ShaderNodeMath')
                sn_m_add.operation = 'ADD'
                sn_m_add.use_clamp = True
                mat.node_tree.links.new(sn_m_add.outputs[0], bsdf.inputs['Alpha'])
                sn_m_lt = mat.node_tree.nodes.new('ShaderNodeMath')
                sn_m_lt.operation = 'LESS_THAN'
                sn_m_lt.use_clamp = True
                sn_m_lt.inputs[1].default_value = 0.0
                mat.node_tree.links.new(sn_m_lt.outputs[0], sn_m_add.inputs[1])
                sn_v_sep = mat.node_tree.nodes.new('ShaderNodeSeparateXYZ')
                mat.node_tree.links.new(sn_v_sep.outputs[1], sn_m_lt.inputs[0])

                sn_c_sub = mat.node_tree.nodes.new('ShaderNodeMixRGB')
                sn_c_sub.blend_type = 'SUBTRACT'
                sn_c_sub.inputs[0].default_value = 1.0
                sn_c_sub.use_clamp = True
                mat.node_tree.links.new(sn_c_sub.outputs[0], bsdf.inputs['Emission Color'])
                mat.node_tree.links.new(sn_c_sub.outputs[0], sn_diff.inputs[2])
                mat.node_tree.links.new(sn_c_sub.outputs[0], sn_m_add.inputs[0])

                sn_im_brk = mat.node_tree.nodes.new('ShaderNodeTexImage')
                sn_im_brk.image = _get_map_image(mats, shdrs[i]['ind'] + 6)
                mat.node_tree.links.new(sn_im_brk.outputs[0], sn_c_sub.inputs[1])

                sn_uv_brk = mat.node_tree.nodes.new('ShaderNodeUVMap')
                sn_uv_brk.uv_map = hex(1) + '_' + obj_name
                mat.node_tree.links.new(sn_uv_brk.outputs[0], sn_im_brk.inputs[0])

                sn_c_lit = mat.node_tree.nodes.new('ShaderNodeMixRGB')
                sn_c_lit.blend_type = 'LIGHTEN'
                sn_c_lit.inputs[0].default_value = 1.0
                sn_c_lit.use_clamp = True
                mat.node_tree.links.new(sn_c_lit.outputs[0], sn_c_sub.inputs[2])

                sn_im_hg0 = mat.node_tree.nodes.new('ShaderNodeTexImage')
                sn_im_hg0.extension = 'EXTEND'
                hg_img = _get_map_image(mats, shdrs[i]['ind'] + 5)
                sn_im_hg0.image = hg_img
                mat.node_tree.links.new(sn_im_hg0.outputs[0], sn_c_lit.inputs[1])
                sn_im_hg1 = mat.node_tree.nodes.new('ShaderNodeTexImage')
                sn_im_hg1.extension = 'EXTEND'
                sn_im_hg1.image = hg_img
                mat.node_tree.links.new(sn_im_hg1.outputs[0], sn_c_lit.inputs[2])

                sn_v_inv = mat.node_tree.nodes.new('ShaderNodeVectorMath')
                sn_v_inv.operation = 'MULTIPLY'
                sn_v_inv.inputs[1].default_value[1] = -1.0
                mat.node_tree.links.new(sn_v_inv.outputs[0], sn_im_hg0.inputs[0])

                sn_v_map = mat.node_tree.nodes.new('ShaderNodeMapping')
                sn_v_map.vector_type = 'TEXTURE'
                mat.node_tree.links.new(sn_v_map.outputs[0], sn_v_inv.inputs[0])
                mat.node_tree.links.new(sn_v_map.outputs[0], sn_im_hg1.inputs[0])
                mat.node_tree.links.new(sn_v_map.outputs[0], sn_v_sep.inputs[0])

                sn_uv_bas = mat.node_tree.nodes.new('ShaderNodeUVMap')
                mat.node_tree.links.new(sn_uv_bas.outputs[0], sn_v_map.inputs[0])

                sn_v_cmb1 = mat.node_tree.nodes.new('ShaderNodeCombineXYZ')
                sn_v_cmb1.inputs[0].default_value = 1.0
                sn_v_cmb1.inputs[2].default_value = 1.0
                mat.node_tree.links.new(sn_v_cmb1.outputs[0], sn_v_map.inputs[3])
                sn_in_wdh = mat.node_tree.nodes.new('ShaderNodeValue')
                sn_in_wdh.outputs[0].default_value = 0.1
                mat.node_tree.links.new(sn_in_wdh.outputs[0], sn_v_cmb1.inputs[1])

                sn_v_cmb = mat.node_tree.nodes.new('ShaderNodeCombineXYZ')
                mat.node_tree.links.new(sn_v_cmb.outputs[0], sn_v_map.inputs[1])
                sn_m_div = mat.node_tree.nodes.new('ShaderNodeMath')
                sn_m_div.operation = 'DIVIDE'
                sn_m_div.inputs[1].default_value = 100.0
                mat.node_tree.links.new(sn_m_div.outputs[0], sn_v_cmb.inputs[1])
                sn_in_prc = mat.node_tree.nodes.new('ShaderNodeValue')
                sn_in_prc.outputs[0].default_value = 50.0
                mat.node_tree.links.new(sn_in_prc.outputs[0], sn_m_div.inputs[0])

            if shdrs[i]['name'] == 'CST0':
                mat.name = mat.name + '_wet'
                if tim.outputs[0].links:
                    mat.node_tree.links.remove(tim.outputs[0].links[0])

                sn_m_sub = mat.node_tree.nodes.new('ShaderNodeMath')
                sn_m_sub.use_clamp = True
                sn_m_sub.operation = 'SUBTRACT'
                sn_m_sub.inputs[0].default_value = 1.0
                mat.node_tree.links.new(sn_m_sub.outputs[0], bsdf.inputs['Specular IOR Level'])

                sn_a_fin = mat.node_tree.nodes.new('ShaderNodeMixRGB')
                sn_a_fin.use_clamp = True
                sn_a_fin.blend_type = 'MIX'
                mat.node_tree.links.new(sn_a_fin.outputs[0], sn_m_sub.inputs[1])
                mat.node_tree.links.new(sn_a_fin.outputs[0], bsdf.inputs['Alpha'])

                sn_c_fin = mat.node_tree.nodes.new('ShaderNodeMixRGB')
                sn_c_fin.use_clamp = True
                sn_c_fin.blend_type = 'MIX'
                mat.node_tree.links.new(sn_c_fin.outputs[0], bsdf.inputs['Base Color'])
                mat.node_tree.links.new(tim.outputs[0], sn_c_fin.inputs[1])
                mat.node_tree.links.new(tim.outputs[1], sn_a_fin.inputs[1])

                sn_c_wsb = mat.node_tree.nodes.new('ShaderNodeMixRGB')
                sn_c_wsb.use_clamp = True
                sn_c_wsb.blend_type = 'MIX'
                mat.node_tree.links.new(sn_c_wsb.outputs[0], sn_c_fin.inputs[2])

                sn_c_wba = mat.node_tree.nodes.new('ShaderNodeMixRGB')
                sn_c_wba.use_clamp = True
                sn_c_wba.blend_type = 'ADD'
                sn_c_wba.inputs[0].default_value = 0.48
                mat.node_tree.links.new(sn_c_wba.outputs[0], sn_a_fin.inputs[2])

                sn_t_wet = mat.node_tree.nodes.new('ShaderNodeTexImage')
                sn_t_wet.image = _get_map_image(mats, shdrs[i]['ind'] + 2)
                mat.node_tree.links.new(sn_t_wet.outputs[0], sn_c_wsb.inputs[2])
                mat.node_tree.links.new(sn_t_wet.outputs[1], sn_c_wsb.inputs[0])
                mat.node_tree.links.new(sn_t_wet.outputs[1], sn_c_wba.inputs[1])

                sn_c_sb = mat.node_tree.nodes.new('ShaderNodeMixRGB')
                sn_c_sb.use_clamp = True
                sn_c_sb.blend_type = 'MIX'
                mat.node_tree.links.new(sn_c_sb.outputs[0], sn_c_wsb.inputs[1])

                sn_t_bra = mat.node_tree.nodes.new('ShaderNodeTexImage')
                sn_t_bra.image = _get_map_image(mats, shdrs[i]['ind'] + 4)
                mat.node_tree.links.new(sn_t_bra.outputs[0], sn_c_sb.inputs[2])
                mat.node_tree.links.new(sn_t_bra.outputs[1], sn_c_sb.inputs[0])
                mat.node_tree.links.new(sn_t_bra.outputs[1], sn_c_wba.inputs[2])

                sn_t_skn = mat.node_tree.nodes.new('ShaderNodeTexImage')
                sn_t_skn.image = _get_map_image(mats, shdrs[i]['ind'] + 3)
                mat.node_tree.links.new(sn_t_skn.outputs[0], sn_c_sb.inputs[1])

                sn_v_bsk = mat.node_tree.nodes.new('ShaderNodeUVMap')
                sn_v_bsk.uv_map = hex(1) + '_' + obj_name
                mat.node_tree.links.new(sn_v_bsk.outputs[0], sn_t_bra.inputs[0])
                mat.node_tree.links.new(sn_v_bsk.outputs[0], sn_t_skn.inputs[0])

                sn_in_wet = mat.node_tree.nodes.new('ShaderNodeValue')
                sn_in_wet.name = 'MAX WET 0-1'
                sn_in_wet.outputs[0].default_value = 0.7
                mat.node_tree.links.new(sn_in_wet.outputs[0], sn_m_sub.inputs[0])

                sn_m_div = mat.node_tree.nodes.new('ShaderNodeMath')
                sn_m_div.operation = 'DIVIDE'
                sn_m_div.inputs[1].default_value = 100.0
                mat.node_tree.links.new(sn_m_div.outputs[0], sn_c_fin.inputs[0])
                mat.node_tree.links.new(sn_m_div.outputs[0], sn_a_fin.inputs[0])
                sn_in_dw = mat.node_tree.nodes.new('ShaderNodeValue')
                sn_in_dw.name = 'DRY-WET 0-100'
                sn_in_dw.outputs[0].default_value = 50
                mat.node_tree.links.new(sn_in_dw.outputs[0], sn_m_div.inputs[0])

            if shdrs[i]['name'] in mat_spec:
                tspec = mat.node_tree.nodes.new('ShaderNodeTexImage')
                tspec.image = _get_map_image(mats, shdrs[i]['ind'] + 1)
                # Blender 5.1 socket name: [5] was legacy Specular.
                mat.node_tree.links.new(tspec.outputs[0], bsdf.inputs['Specular IOR Level'])

                if bsdf.inputs['Base Color'].links:
                    mat.node_tree.links.remove(bsdf.inputs['Base Color'].links[0])

                mix = mat.node_tree.nodes.new('ShaderNodeMixRGB')
                mix.blend_type = 'MULTIPLY'
                mix.inputs[0].default_value = 1.0
                mat.node_tree.links.new(tim.outputs[0], mix.inputs[1])

                t = mat.node_tree.nodes.new('ShaderNodeTexImage')
                t_img = _get_map_image(mats, shdrs[i]['ind'] + 2)
                if t_img is not None:
                    t.image = t_img
                else:
                    print('SKIPING MATERIAL NOT FOUND')
                mat.node_tree.links.new(t.outputs[0], mix.inputs[2])

                suv = mat.node_tree.nodes.new('ShaderNodeUVMap')
                suv.uv_map = hex(1) + '_' + obj_name
                mat.node_tree.links.new(suv.outputs[0], t.inputs[0])

                sn_add = mat.node_tree.nodes.new('ShaderNodeMixRGB')
                sn_add.blend_type = 'ADD'
                sn_add.inputs[0].default_value = 1.0
                mat.node_tree.links.new(mix.outputs[0], sn_add.inputs[1])
                mat.node_tree.links.new(sn_add.outputs[0], bsdf.inputs['Base Color'])

                if 'BGN' in shdrs[i]['name']:
                    if shdrs[i]['cnt'] > 4:
                        sn_add_lump = mat.node_tree.nodes.new('ShaderNodeMixRGB')
                        sn_add_lump.blend_type = 'ADD'
                        sn_add_lump.inputs[0].default_value = 1.0
                        mat.node_tree.links.new(sn_add.outputs[0], sn_add_lump.inputs[1])
                        mat.node_tree.links.new(sn_add_lump.outputs[0], bsdf.inputs['Base Color'])
                        mat.node_tree.links.new(sn_add_lump.outputs[0], bsdf.inputs['Emission Color'])
                        sn_t_lump = mat.node_tree.nodes.new('ShaderNodeTexImage')
                        sn_t_lump.image = _get_map_image(mats, shdrs[i]['ind'] + 4)
                        mat.node_tree.links.new(sn_t_lump.outputs[0], sn_add_lump.inputs[2])

                    mat.node_tree.links.new(sn_add.outputs[0], bsdf.inputs['Emission Color'])
                    sn_m_mal = mat.node_tree.nodes.new('ShaderNodeMath')
                    sn_m_mal.operation = 'MULTIPLY'
                    mat.node_tree.links.new(sn_m_mal.outputs[0], bsdf.inputs['Alpha'])
                    sn_i_cm = mat.node_tree.nodes.new('ShaderNodeVertexColor')
                    sn_i_cm.layer_name = 'Col'
                    mat.node_tree.links.new(sn_i_cm.outputs[1], sn_m_mal.inputs[0])
                    mat.node_tree.links.new(tim.outputs[1], sn_m_mal.inputs[1])

                sn_add_t = mat.node_tree.nodes.new('ShaderNodeTexImage')
                sn_add_t.image = _get_map_image(mats, shdrs[i]['ind'] + 3)
                mat.node_tree.links.new(sn_add_t.outputs[0], sn_add.inputs[2])

                sn_uv_add = mat.node_tree.nodes.new('ShaderNodeUVMap')
                sn_uv_add.uv_map = hex(1) + '_' + obj_name
                mat.node_tree.links.new(sn_uv_add.outputs[0], sn_add_t.inputs[0])

                if "MT00" in shdrs[i]['name']:
                    sn_c_dm = mat.node_tree.nodes.new('ShaderNodeMixRGB')
                    sn_c_dm.use_clamp = True
                    sn_c_dm.blend_type = 'MIX'
                    mat.node_tree.links.new(sn_c_dm.outputs[0], bsdf.inputs['Base Color'])
                    mat.node_tree.links.new(sn_add.outputs[0], sn_c_dm.inputs[2])
                    sn_t_dif2 = mat.node_tree.nodes.new('ShaderNodeTexImage')
                    sn_t_dif2.image = _get_map_image(mats, shdrs[i]['ind'] + 4)
                    mat.node_tree.links.new(sn_t_dif2.outputs[0], sn_c_dm.inputs[1])
                    sn_i_cm = mat.node_tree.nodes.new('ShaderNodeVertexColor')
                    sn_i_cm.layer_name = 'Col'
                    mat.node_tree.links.new(sn_i_cm.outputs[1], sn_c_dm.inputs[0])

                if "MTA" in shdrs[i]['name']:
                    mat.node_tree.links.new(sn_add.outputs[0], bsdf.inputs['Emission Color'])

                if 'NRS' in shdrs[i]['name']:
                    mat.node_tree.links.new(tim.outputs[0], bsdf.inputs['Emission Color'])

                if 'NE' in shdrs[i]['name']:
                    sn_add_em = mat.node_tree.nodes.new('ShaderNodeMixRGB')
                    sn_add_em.blend_type = 'MULTIPLY'
                    sn_add_em.inputs[0].default_value = 1.0
                    mat.node_tree.links.new(sn_add_em.outputs[0], bsdf.inputs['Emission Color'])

                    sn_t_em = mat.node_tree.nodes.new('ShaderNodeTexImage')
                    sn_t_em.image = _get_map_image(mats, shdrs[i]['ind'] + 4)
                    mat.node_tree.links.new(sn_t_em.outputs[0], sn_add_em.inputs[1])

                    sn_t_el = mat.node_tree.nodes.new('ShaderNodeTexImage')
                    sn_t_el.image = _get_map_image(mats, shdrs[i]['ind'] + 5)
                    mat.node_tree.links.new(sn_t_el.outputs[0], sn_add_em.inputs[2])

                    sn_v_add = mat.node_tree.nodes.new('ShaderNodeVectorMath')
                    sn_v_add.operation = 'ADD'
                    mat.node_tree.links.new(sn_v_add.outputs[0], sn_t_el.inputs[0])

                    suv = mat.node_tree.nodes.new('ShaderNodeUVMap')
                    suv.uv_map = hex(2) + '_' + obj_name
                    mat.node_tree.links.new(suv.outputs[0], sn_v_add.inputs[0])

                    sn_v_com = mat.node_tree.nodes.new('ShaderNodeCombineXYZ')
                    mat.node_tree.links.new(sn_v_com.outputs[0], sn_v_add.inputs[1])
                    sn_m_div = mat.node_tree.nodes.new('ShaderNodeMath')
                    sn_m_div.operation = 'DIVIDE'
                    sn_m_div.inputs[1].default_value = 100.0
                    if shdrs[i]['name'][2] == 'O':
                        mat.node_tree.links.new(sn_m_div.outputs[0], sn_v_com.inputs[1])
                    else:
                        mat.node_tree.links.new(sn_m_div.outputs[0], sn_v_com.inputs[0])
                    sn_in_dw = mat.node_tree.nodes.new('ShaderNodeValue')
                    sn_in_dw.name = 'BLINC-SIGN'
                    sn_in_dw.outputs[0].default_value = 50
                    mat.node_tree.links.new(sn_in_dw.outputs[0], sn_m_div.inputs[0])

                if 'WM20' in shdrs[i]['name']:
                    bsdf.inputs['Roughness'].default_value = 0.04
                    sn_m_msp = mat.node_tree.nodes.new('ShaderNodeMath')
                    sn_m_msp.operation = 'SUBTRACT'
                    sn_m_msp.use_clamp = True
                    mat.node_tree.links.new(sn_m_msp.outputs[0], bsdf.inputs['Specular IOR Level'])
                    mat.node_tree.links.new(tspec.outputs[0], sn_m_msp.inputs[1])

                    sn_t_rn = mat.node_tree.nodes.new('ShaderNodeTexImage')
                    sn_t_rn.image = _get_map_image(mats, shdrs[i]['ind'] + 4)
                    mat.node_tree.links.new(sn_t_rn.outputs[0], sn_m_msp.inputs[0])
                    mat.node_tree.links.new(sn_uv_add.outputs[0], sn_t_rn.inputs[0])

                if 'LMC0' in shdrs[i]['name']:
                    sn_t_rn = mat.node_tree.nodes.new('ShaderNodeTexImage')
                    sn_t_rn.image = _get_map_image(mats, shdrs[i]['ind'] + 4)
                    mat.node_tree.links.new(sn_t_rn.outputs[0], bsdf.inputs['Emission Color'])

                    sn_v_add = mat.node_tree.nodes.new('ShaderNodeVectorMath')
                    sn_v_add.operation = 'ADD'
                    mat.node_tree.links.new(sn_v_add.outputs[0], sn_t_rn.inputs[0])

                    suv = mat.node_tree.nodes.new('ShaderNodeUVMap')
                    suv.uv_map = hex(2) + '_' + obj_name
                    mat.node_tree.links.new(suv.outputs[0], sn_v_add.inputs[0])

                    sn_v_com = mat.node_tree.nodes.new('ShaderNodeCombineXYZ')
                    mat.node_tree.links.new(sn_v_com.outputs[0], sn_v_add.inputs[1])
                    sn_m_div = mat.node_tree.nodes.new('ShaderNodeMath')
                    sn_m_div.operation = 'DIVIDE'
                    sn_m_div.inputs[1].default_value = 100.0
                    if shdrs[i]['name'][2] == 'O':
                        mat.node_tree.links.new(sn_m_div.outputs[0], sn_v_com.inputs[1])
                    else:
                        mat.node_tree.links.new(sn_m_div.outputs[0], sn_v_com.inputs[0])
                    sn_in_dw = mat.node_tree.nodes.new('ShaderNodeValue')
                    sn_in_dw.name = 'BLING-SIGN'
                    sn_in_dw.outputs[0].default_value = 50
                    mat.node_tree.links.new(sn_in_dw.outputs[0], sn_m_div.inputs[0])

            if shdrs[i]['name'] == 'FRR0':
                bsdf.inputs['Metallic'].default_value = 0.8
                bsdf.inputs['Roughness'].default_value = 0.25
                tspec = mat.node_tree.nodes.new('ShaderNodeTexImage')
                tspec.image = _get_map_image(mats, shdrs[i]['ind'] + 1)
                mat.node_tree.links.new(tspec.outputs[0], bsdf.inputs['Specular IOR Level'])

                if bsdf.inputs['Base Color'].links:
                    mat.node_tree.links.remove(bsdf.inputs['Base Color'].links[0])

                mix = mat.node_tree.nodes.new('ShaderNodeMixRGB')
                mix.blend_type = 'MULTIPLY'
                mat.node_tree.links.new(mix.outputs[0], bsdf.inputs['Base Color'])
                mat.node_tree.links.new(tim.outputs[0], mix.inputs[1])

                t = mat.node_tree.nodes.new('ShaderNodeTexImage')
                t.image = _get_map_image(mats, shdrs[i]['ind'] + 2)
                mat.node_tree.links.new(t.outputs[0], mix.inputs[2])

                suv = mat.node_tree.nodes.new('ShaderNodeUVMap')
                suv.uv_map = hex(1) + '_' + obj_name
                mat.node_tree.links.new(suv.outputs[0], t.inputs[0])
        else:
            print("ACHTUNG!!!! NO INDEX", ind, 'in map len', len(maps))
        shdrs[i]['mat'] = mat

    # check collection exists
    if col_name not in bpy.data.collections:
        c = bpy.data.collections.new(col_name)
        bpy.context.scene.collection.children.link(c)
    else:
        c = bpy.data.collections[col_name]

    created_meshes = []
    created_armatures = []

    # Create armature
    print('-create armature-')
    arm = None
    ao = None
    rootbone = ''
    if header.have_bones:
        arm = bpy.data.armatures.new(obj_name + '_arm')
        ao = bpy.data.objects.new(obj_name + '_arm', arm)
        c.objects.link(ao)
        created_armatures.append(ao)
        bpy.context.view_layer.objects.active = ao

        # Use explicit temp_override instead of implicit context/context.copy() for Blender 5.1.
        with bpy.context.temp_override(
            active_object=ao,
            object=ao,
            selected_objects=[ao],
            selected_editable_objects=[ao],
        ):
            bpy.ops.object.mode_set(mode='EDIT', toggle=False)
            bns = arm.edit_bones
            for i in range(0, header.bones_cnt):
                bhash = bones[i]['hash']
                if bhash in bhashlist:
                    bn = bns.new(bhashlist[bhash])
                else:
                    bn = bns.new(hex(bhash))
                if i == 0:
                    rootbone = bn.name

                bones[i]['obj'] = bn

                pid = bones[i]['pid']
                bnp = bones[pid]['obj'] if 0 <= pid < len(bones) else None
                if bnp is not None:
                    bn.parent = bnp

                bn.head = bones[i]['head']
                if load_opts.get('banim', False):
                    if i < header.bones_cnt - 1 and bones[i + 1]['pid'] == i:
                        bn.tail = bones[i + 1]['head']
                    else:
                        bn.tail = bones[i]['head'] + bones[i]['dir']
                else:
                    bn.tail = bn.head + Vector((0.0, 0.0, 0.05))

                # try to avoid zero length bones disappearing
                if bn.length < 0.0001:
                    bn.head = (bn.head[0], bn.head[1], bn.head[2] - 0.01)

            bpy.ops.object.mode_set(mode='OBJECT')

        # set euler rotation mode for bones which will be animated from animations
        if not load_opts.get('banim', False):
            for b in ao.pose.bones:
                b.rotation_mode = 'XYZ'

    # build by ops
    print('-build by ops-')
    obj_ind = 0
    bone_ind = 0
    mat = None
    outline_mat = None
    look_id = 0
    for op in ops:
        if op[1] == 0x60:  # select material
            mat = shdrs[op[0]]['mat']
            outline_mat = shdrs[op[0]].get('outmt', None)
        elif op[1] == 0x10:
            look_id = op[0]
        elif op[1] == 0x40:
            bone_ind = op[0]
        elif op[1] == 0x30:
            obj_ind = op[0]
            mobj = mobjs.objs[obj_ind]

            om_name = mat.name if mat else obj_name
            m = bpy.data.meshes.new(om_name)
            m.from_pydata(verts[mobj.min_vind:mobj.max_vind + 1], [], mobj.sfaces)
            # Removed Blender <4.1 use_auto_smooth / auto_smooth_angle (smooth shading set below).
            m.update()

            if mat:
                l = len(obj_name)
                o = bpy.data.objects.new(mat.name[l + 1:], m)
            else:
                o = bpy.data.objects.new(obj_name, m)
            c.objects.link(o)
            created_meshes.append(o)

            # Use color_attributes (Blender 4.0+/5.1 replacement for vertex_colors).
            clr_lay = m.color_attributes.new(name='Col', type='BYTE_COLOR', domain='CORNER')
            for lp in m.loops:
                rgba = vclrs[mobj.min_vind + lp.vertex_index]
                clr_lay.data[lp.index].color = (
                    rgba[0] / 255.0,
                    rgba[1] / 255.0,
                    rgba[2] / 255.0,
                    rgba[3] / 255.0,
                )

            if header.have_bones and arm:
                mod = o.modifiers.new(name="Armature", type='ARMATURE')
                mod.object = ao
                o.parent = ao

            # outline modifier
            if load_opts.get('outmd', True):
                mod = o.modifiers.new(name='Outline', type='SOLIDIFY')
                mod.thickness = -0.0015
                mod.use_rim = False
                mod.use_flip_normals = True
                mod.material_offset = 1

            for i in range(header.uv_cnt):
                uv = o.data.uv_layers.new(name=hex(i) + '_' + obj_name)
                for lp in m.loops:
                    uv.data[lp.index].uv = local_uvs[i][mobj.min_vind + lp.vertex_index]

            # WEIGHT STUFF
            for key in bwtest:
                g = None
                for itm in bwtest[key]:
                    if itm[1] > 0.001:
                        if itm[0][0] in mobj.verts_set:
                            if g is None:
                                if obj_bones:
                                    gname = obj_bones[bone_ind][key]
                                else:
                                    gname = bones[key]['hash']
                                if gname in bhashlist:
                                    g = o.vertex_groups.new(name=bhashlist[gname])
                                else:
                                    g = o.vertex_groups.new(name=hex(gname))
                            g.add([itm[0][0] - mobj.min_vind], itm[1], 'ADD')

            # assign material
            if mat:
                o.data.materials.append(mat)
            if outline_mat:
                o.data.materials.append(outline_mat)

            # cleanup mesh after all using explicit temp_override instead of implicit context.
            bpy.context.view_layer.objects.active = o
            with bpy.context.temp_override(
                active_object=o,
                object=o,
                selected_objects=[o],
                selected_editable_objects=[o],
            ):
                bpy.ops.object.mode_set(mode='EDIT')
                bpy.ops.mesh.select_all(action='SELECT')
                bpy.ops.mesh.delete_loose()
                bpy.ops.mesh.select_all(action='SELECT')
                bpy.ops.mesh.region_to_loop()
                bpy.ops.mesh.mark_seam(clear=False)
                # Blender 5.1 still exposes the merge-by-distance operator as bpy.ops.mesh.remove_doubles.
                bpy.ops.mesh.remove_doubles()
                bpy.ops.mesh.select_all(action='DESELECT')
                bpy.ops.object.mode_set(mode='OBJECT')

            o.data.polygons.foreach_set('use_smooth', [True] * len(o.data.polygons))
            o.data.update()
            print('------object done-----')
    print("------construction done--------")
    return {'meshes': created_meshes, 'armatures': created_armatures}


# recursion
def read_meshes(cat, coll_name):
    meshes = []
    armatures = []
    for itm in cat.items:
        if type(itm) == Catcat:
            sub = read_meshes(itm, coll_name)
            meshes.extend(sub['meshes'])
            armatures.extend(sub['armatures'])
        elif itm.ftype == CTY_MSH:
            res = read_mesh(itm.f, itm.name, coll_name, itm.pos)
            meshes.extend(res['meshes'])
            armatures.extend(res['armatures'])
    return {'meshes': meshes, 'armatures': armatures}


# recursion
def save_dds(cat, dirn):
    global maps
    dir_path = Path(dirn)
    for itm in cat.items:
        if type(itm) == Catcat:
            save_dds(itm, dir_path)
        elif itm.ftype == CTY_MAP or itm.ftype == CTY_TEX:
            # Use pathlib.Path for Windows-safe DDS extraction paths.
            ifn = dir_path / f"{itm.name}.dds"
            if not ifn.is_file():
                itm.save(ifn)

            hsh = cathash(itm.name)
            if hsh is not None:
                maps[hsh] = {'fn': str(ifn), 'bn': ifn.name, 'used': False}
                if itm.ftype == CTY_TEX:
                    bpy.data.images.load(str(ifn))


def import_cat_file(
    filepath: str,
    *,
    action_prefix: str = "",
    motion_only: bool = False,
    target_armature: bpy.types.Object | None = None,
    opts: dict | None = None,
):
    """Import meshes, textures, and/or slotted animations from a Senran Kagura .cat container."""
    global load_opts, maps
    load_opts = dict(DEFAULT_LOAD_OPTS)
    if opts:
        load_opts.update(opts)

    cat_path = Path(filepath)
    if not cat_path.is_file():
        raise FileNotFoundError(f"CAT file not found: {cat_path}")

    coll_name = cat_path.stem
    mesh_res = {'meshes': [], 'armatures': []}
    anim_res = []

    with cat_path.open('rb') as f:
        print('')
        print('>>>>>>>>>>>>parsing', cat_path, '<<<<<<<<<<<<<')
        cat = Catcat(f, motion_only=motion_only)

        if not motion_only:
            # Reset per-import map registry so stale hashes do not leak across calls.
            maps = {}
            stuff_dir = pth_top / pth_prog / coll_name
            stuff_dir.mkdir(parents=True, exist_ok=True)
            print('extracting dds ---------------------')
            save_dds(cat, stuff_dir)
            mesh_res = read_meshes(cat, coll_name)

        if motion_only or load_opts.get('anims', True):
            arm_target = target_armature
            if arm_target is None and mesh_res['armatures']:
                arm_target = mesh_res['armatures'][-1]
            anim_res = search_anim(
                cat,
                coll_name,
                action_prefix=action_prefix,
                target_armature=arm_target,
            )

    return {
        'filepath': str(cat_path),
        'collection': coll_name,
        'meshes': mesh_res['meshes'],
        'armatures': mesh_res['armatures'],
        'actions': [r['action'] for r in anim_res if r.get('action') is not None],
        'anim_report': anim_res,
    }


def main(fn, opts=None):
    import_cat_file(fn, opts=opts)
    return {'FINISHED'}


def _parse_cli_args():
    argv = sys.argv
    if '--' in argv:
        argv = argv[argv.index('--') + 1:]
    else:
        argv = []
    parser = argparse.ArgumentParser(description='Import Senran Kagura .cat files into Blender.')
    parser.add_argument('filepath', help='Path to .cat file')
    parser.add_argument('--action-prefix', default='', help='Prefix for created Blender actions')
    parser.add_argument('--motion-only', action='store_true', help='Skip mesh/texture parsing')
    return parser.parse_args(argv)


if __name__ == '__main__':
    args = _parse_cli_args()
    import_cat_file(
        args.filepath,
        action_prefix=args.action_prefix,
        motion_only=args.motion_only,
    )
