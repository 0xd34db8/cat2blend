'''
#HEADER ----------------
h_tmd0 = '' # 0x00 hader
h_p1 = '' #0x04 bytesX12
h_floats = [] # 0x10 floatsX6
h_size = 0  #0x28 header size from 'tdm0' 0xe0 and larger
#ADDRESSES -----------------
            #UNKNOWN zeros
a_OPs = 0   #0x40 uint64 address of .`.@ pattern READ OPERATIONS
a_CSB = 0   #0x48 uint64 address of CSB0 pattern SHADER
a_flx2 = 0  #0x50 uint64 address of .....? double floats
a_u0 = 0    #0x58 UNKNOWN
a_u1 = 0    #0x60 UNKNOWN cursor.cat got!
a_vgrps = 0 #0x68 uint64 address of vertex groups
a_faces = 0 #0x70 uint64 address of faces 
a_RRpat = 0 #0x78 uint64 address of RR pattern TEXTURES
a_u2    = 0 #0x80 UNKNOWN
a_FFpat = 0 #0x88 uint64 address of 0xFF pattern TEXTURES ORDER (reusage in shaders)
a_verts = 0 #0x90 uint64 address of vertices and their stuff
            #0x98 UNKNOWN
            #0xA0 UNKNOWN
#COUNTERS
c_andU = 0  #0xa8 xxxx&U. (repeat of starts min 0x5e0 or 0x610 (len 0x38) then trunk
            #0xac unknown
            #0xb0 unknown
c_OPs = 0   #0xb4 (byteX2 length .`.0.. pattern) trunk
c_CSB0 = 0  #0xb8 or BGS0 (len 0x14) trunk  SHADER and used maps
c_flx2 = 0  #0xbc pairs of floats 0x00000000 0x00000000 trunk
c_btxt = 0  #0xc0 bytes count INF BRK and other
c_uin2 = 0  #0xc4 8xbyte data count
c_vgrps = 0 #0xc8 vertex groups count aka d807 pattern
c_faces = 0 #0xCC trinagle count  uint32
c_RRpat = 0 #0xD0 count of pattern with RR        (FIXME: could be swapped with FF)
c_u1 = 0    #0xD4 (only zeros found) RESERVED???
c_FFpat = 0 #0xD8 count of pattern with 0xFF at    (FIXME: could be swapped with RR)
c_verts = 0 #0xDC vertex count  uint32
# EXTRA DATA
# unknown additional info
a_bl1s = 0  #0xe0 start address of CSB0 data pattern
a_bl1f = 0  #0xe8 finish assress of CSB0 data
a_bl2s = 0  #0xf0 start address unt64?
a_bl2f = 0  #0xf8 stop address of block
            #0xd0 block size???
c_tnsx = 0  #0x100 count of 0x10 bytes (data is after variable c_uin2)
c_btsx = 0  #0x104 (if applicable by size) array of bytes before d807 trunk

#END HEADER


d807 = 2008 #pre tri counting pattern uint32,D8,07,XX XX XX XX XX XX XX XX XX XX
# pattern xxx&U.. size 0x38
pat1 = 0 #patternt .`.0.. size 0x6
# read 8 byte (zeros)
# patternt xxxxBGS0...    size 0x14
# pattern  xxxxxxA...?...?    size 0x28
c_string = 1 #FIXME somewhere in header string count may be 2
'''


from struct import unpack

#Model header class
class Modelh:
    def __init__(self, f, offset):
        self.f = f
        self.offset = offset
        self.valid = False
        self.len = 0
        self.have_bones = False
        
        #move to offset
        if self.f.tell() != self.offset:
            self.f.seek(self.offset, 0)
            
        #check valid
        h_tmd0 = f.read(4).decode('ascii', errors='replace')        
        self.magic = h_tmd0
        if h_tmd0 == 'tmd0':
            self.valid = True
        else:
            # Stop early on non-tmd0 blocks instead of parsing garbage offsets.
            print("ERROR: INVALID MODEL MAGIC:", repr(h_tmd0))
            return
            
        #skip 2 byte
        f.seek(2, 1)
        #check ability
        self.type1 = unpack('<B', self.f.read(1))[0]
        self.type2 = unpack('<B', self.f.read(1))[0]
        print("HEADER TYPE: ", hex(self.type1), hex(self.type2))
        self.check_ability()
        if self.vblk_len == 0:
            self.valid = False
            print("ERROR: UNSUPPORTED HEADER")    
            return
        
        
        #check self size
        self.f.seek(self.offset + 0x28, 0)
        self.len = unpack('<I', self.f.read(4))[0]
        print("HEADER SIZE", hex(self.len))
        if self.len < 0xE0:
            self.valid = False
            print("ERROR: UNSUPPORTED (SMALLER) HEADER")
            return
        
        
        #read known part
        self.f.seek(self.offset + 0x40, 0)
        self.order_adr = unpack('<Q', self.f.read(8*1))[0]
        self.f.seek(self.offset + 0x48, 0)
        self.shadr_adr = unpack('<Q', self.f.read(8*1))[0]
        self.f.seek(self.offset + 0x68, 0)
        self.vgrp_adr, self.face_adr = unpack('<QQ', self.f.read(8*2))
        self.f.seek(self.offset + 0x78, 0)
        self.tex1_adr, unknown, self.tex2_adr = unpack('<QQQ', self.f.read(8*3))
        self.f.seek(self.offset + 0x90, 0)
        self.vert_adr = unpack('<Q', self.f.read(8*1))[0]
                
        #read face (vertex) goups and face count
        self.f.seek(self.offset + 0xb4, 0)
        self.order_cnt = unpack('<I', self.f.read(4*1))[0]
        self.f.seek(self.offset + 0xb8, 0)
        self.shadr_cnt = unpack('<I', self.f.read(4*1))[0]
        self.f.seek(self.offset + 0xc8, 0)
        self.vgrp_cnt, self.face_cnt = unpack('<II', self.f.read(4*2))
        self.f.seek(self.offset + 0xd0, 0)
        self.tex1_cnt, unknown, self.tex2_cnt = unpack('<III', self.f.read(4*3))
        #read vertex count
        self.f.seek(self.offset + 0xdc, 0)
        self.vert_cnt = unpack('<I', self.f.read(4*1))[0]
        
        
        if self.have_bones:
            self.f.seek(self.offset + 0xE0, 0)
            self.bgrp_adr, self.bgrpb_adr, self.bones_adr, self.bonesh_adr = unpack('<QQQQ', self.f.read(8*4))
            self.bgrp_cnt, self.bgrpb_cnt, self.bones_cnt, self.bonesh_cnt = unpack('<IIII', self.f.read(4*4))
            #some rigged models have no bgrp data
            #print('B_INFO:', self.bgrp_cnt, self.bgrpb_cnt, self.bones_cnt, self.bonesh_cnt)

    
    def check_ability(self):
        #FIXME: find the different - smaller then 0x18 (header E0) !!!
        self.vblk_len = 0
        if (self.type2 & 0b0101_0000) == 0b0101_0000:  #0x5X
            self.vblk_len = 0x18 #0x97 0x50
                    
        if (self.type2 & 0b0111_0100) == 0b0111_0100: #0x74:
            print("seems there are weights and bones")
            self.vblk_len += 0x8 #0x97 0x74
            self.have_bones = True

        self.face_len = 2            
        if (self.type2 & 0b0000_1000) == 0b0000_1000: #0xX8 mask of face index size
            self.face_len = 4

        if (self.type1 & 0b0000_1111) == 0b0000_1111: #0xXF
            self.vblk_len += 0x8
        
        self.uv_cnt = 1 #FIXME: COULD BE DIFFERENT IN SMALLER HEADERS
        if (self.type1 & 0b0010_0000) == 0b0010_0000: #0xBX
            self.vblk_len += 0x4 #additional uvs
            self.uv_cnt += 1
        
        if (self.type1 & 0b0100_0000) == 0b0100_0000: #0xFX
            self.vblk_len += 0x4 #additional uvs
            self.uv_cnt += 1
            



#Animation header parser
'''
offset  len
0x00   0x04    header
0x08   b animation type mask X1 (basic?) X0 (body?)
0x18           adr_anim_info
0x38           adr_bones
0x40           cnt_bonegroup
0x48           adr_bonegroup
0x50           cnt_anim  x8 - something
0x58           adr_anim (cursor)


---anim info data---
0x0  <H  frame count
0x2  <I  line count
padding bytes


--bone transformation axis and type --
    0x9 times (loc_XYZ, rot_XYZ, scale_XYZ) truely x-zy
    --transform anim info ---
    0x0 <Q data index (or <I with start index?)
    0x8 <I count
    0xc <I last frame index

--data in object format--
0x0 <H frame index
0x2 b ? static 3
0x3 b ? static 1
0x4 <f float value active axis transformation

--data in body format--
mostly bone rotations
0x0 <H frame index
0x2 <h value /1024? 


'''
#animation data types
ADT_INT = 0
ADT_FLT = 1

class Animh:
    def __init__(self, f, offset):
        self.f = f
        self.offset = offset
        self.valid = False
        self.len = 0
        self.have_bones = False
        
        #move to offset
        if self.f.tell() != self.offset:
            self.f.seek(self.offset, 0)
            
        #check valid
        h_tmo = f.read(4).decode('ascii', errors='replace')        
        self.magic = h_tmo
        if h_tmo != 'tmo1':
            # Return early so check_ability() does not mark non-tmo1 headers valid.
            print("ERROR: INVALID ANIM MAGIC:", repr(h_tmo))
            return
        self.valid = True
            
        #skip 2 byte
        #f.seek(2, 1)
        #check ability
        self.type1, self.type2 = unpack('<II', self.f.read(4*2))
        print("HEADER TYPE: ", hex(self.type1), hex(self.type2))
        self.check_ability()
        if not self.valid:
            print("ERROR: UNSUPPORTED HEADER")    
            return
        # animation info counter
        self.f.seek(self.offset + 0x10, 0)
        self.ainfo_cnt = unpack('<Q', self.f.read(8*1))[0] #always 1
        # animation info addres 
        self.f.seek(self.offset + 0x18, 0)
        self.ainfo_adr = unpack('<Q', self.f.read(8*1))[0]
        # Capture reserved header qwords (0x20..0x38) for header-structure diagnostics.
        self.f.seek(self.offset + 0x20, 0)
        self.extra_hdr = unpack('<QQQ', self.f.read(8*3))
        self.f.seek(self.offset + self.ainfo_adr, 0)
        self.frm_cnt, self.bone_cnt = unpack('<HI', self.f.read(2+4))
        # bone list address
        self.f.seek(self.offset + 0x38, 0)
        self.bonel_adr = unpack('<Q', self.f.read(8*1))[0]
        # fcurv count
        self.f.seek(self.offset + 0x40, 0)
        self.fcurv_cnt = unpack('<Q', self.f.read(8*1))[0]
        # fcurv adr
        self.f.seek(self.offset + 0x48, 0)
        self.fcurv_adr = unpack('<Q', self.f.read(8*1))[0]
        # Fix original bug: 0x50 stores keyfr_cnt, not keyfr_adr.
        self.f.seek(self.offset + 0x50, 0)
        self.keyfr_cnt = unpack('<Q', self.f.read(8*1))[0]
        # keyframes adr
        self.f.seek(self.offset + 0x58, 0)
        self.keyfr_adr = unpack('<Q', self.f.read(8*1))[0]
        
        
    def check_ability(self):
        self.valid = False
        self.keyfr_len = 0x4 # actors length
        self.cntr_len = 0x2 #counter length
        self.byts_31 = 0x0
        if (self.type2 & 0b0000_0001) == 0b0000_0001:  #0x5X
            print('8 byte data anim')
            self.byts_31 = 0x2 #
            self.anim_dt = ADT_INT
            self.keyfr_len = 0x8
        else:
            print('4 byte data anim')
            self.anim_dt = ADT_FLT
            
        self.valid = True
