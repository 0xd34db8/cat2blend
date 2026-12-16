from zlib import crc32
'''
CRC32_INITIALS = {
#string_len: crc32_initial
    2:  0x65e3626d, # 00 02
    3:  0x5cd1d97d, #3, is unknown for now
    4:  0x6dd90a99, # neck root
    5:  0x0b840636, # obj12 obj13 obj44
    6:  0x50b362ef, # 00_spc 01_spc obj115
    7:  0xb979a551, # csl_nml non_add non_spc
    8:  0x101b2f58, # csl_body break_RR
    9:  0xce3f7ab5, # skin00_EE obj44_spc obj13_spc
    10: 0x51f4535b, # skirt00_EE
    11: 0x25391b1c, # height00_EE ef_scroll10
    12: 0x59a3c798, # wetbura00_EE bura00_00_EE clothes00_EE
    13: 0x1f90f357, # skin00_nml_EE pants00_00_EE
    14: 0x451a44fb, # skirt00_nml_EE
    15: 0xca72f004, # skirt00_brk0_EE skirt00_brk1_EE swim_blend00_EE
    16: 0xc758f1c7, # bura00_00_nml_EE clothes00_nml_EE clothes00_wet_EE pl11_weapon02_EE
    17: 0x8033134c, # acce_body03_00_EE clothes00_brk0_EE clothes00_brk1_EE pants00_00_nml_EE
    18: 0x591ee6a1, # 
    19: 0xa2b1d449, # obj_container_s_spc
    20: 0xd9cf5811, # pl11_weapon02_nml_EE
    21: 0x1668a9da, # richacce_head08_00_EE  acce_body03_00_nml_EE clothes00_brk1_wet_EE 
    22: 0x0b0cfaef, # pl34_eye_tensin_nml_EE
    23: 0xd84fa8fe, # tex_brkct_obj37_snowman
    24: 0x4de94396, # bg_obj_boxcar_GItex_mull
    25: 0x5448a65f, # richacce_head08_00_nml_EE tex_brkct_obj37_snowman_s
    26: 0x90825b9f, # bg10_kaminari_mon01cvA_add ????
    27: 0x9d241a3e, # bg_obj_yakuzacar_GItex_mull
    28: 0xf907fabf, # bg_obj_juisestand_GItex_mull 0x6696eadf
}
'''

#! initial values are different for different string length
#gacha!!! obj    
 
               
CRC32_SEEDS = ( #seed selected by string name
     # 0        1           2           3           4           5           6           7           8           9
    None,       None,       0x65e3626d, 0x5cd1d97d, 0x6dd90a99, 0x0b840636, 0x50b362ef, 0xb979a551, 0x101b2f58, 0xce3f7ab5, #0
    0x51f4535b, 0x25391b1c, 0x59a3c798, 0x1f90f357, 0x451a44fb, 0xca72f004, 0xc758f1c7, 0x8033134c, 0x591ee6a1, 0xa2b1d449, #10
    0xd9cf5811, 0x1668a9da, 0x0b0cfaef, 0xd84fa8fe, 0x4de94396, 0x5448a65f, 0x999b1fca, 0x9d241a3e, 0xf907fabf, None,       #20
    None,       None,       None,       None,       None,       None,       None,       None,       None,       None,       #for furure $)
    None,       None,       None,       None,       None,       None,       None,       None,       None,       None,       
)

bones_names = ( 
    b'ido', #not tested initial found now
    b'root',  b'hips', b'thorax', b'lback', b'elbow_R', b'hand_R', b'weapon_R', b'elbow_L', 
    b'hand_L', b'weapon_L', b'knee_R', b'ankle_R', b'toe_R', b'knee_L', b'ankle_L', b'toe_L', b'head', 
    b'uback', b'offset', b'neck', 
    b'finger_R_A02', b'finger_R_A01', b'finger_R_A00',
    b'finger_R_B02', b'finger_R_B01', b'finger_R_B00',
    b'finger_R_C02', b'finger_R_C01', b'finger_R_C00',
    b'finger_R_D02', b'finger_R_D01', b'finger_R_D00',
    b'finger_R_E02', b'finger_R_E01', b'finger_R_E00', 
    
    b'finger_L_A02', b'finger_L_A01', b'finger_L_A00',
    b'finger_L_B02', b'finger_L_B01', b'finger_L_B00',
    b'finger_L_C02', b'finger_L_C01', b'finger_L_C00',
    b'finger_L_D02', b'finger_L_D01', b'finger_L_D00',
    b'finger_L_E02', b'finger_L_E01', b'finger_L_E00',
    b'mouth_both_L00', b'mouth_both_R00',
    b'hips_AS00', b'hips_AS01', b'bust_R00', b'bust_L00', b'elbow_R_AS00', b'elbow_L_AS00', 
    b'groin_R_AS00', b'groin_L_AS00', b'knee_R_AS00', b'knee_L_AS00', b'groin_L', b'groin_R',
    b'shoulder_L', b'shoulder_R', b'elbow_R_AS01', b'elbow_L_AS01', b'clavicle_L', b'clavicle_R',
    b'eye_L', b'eye_R', b'jaw', b'pupil_L', b'pupil_R', b'tongue_04', b'tongue_03', b'tongue_02',
    b'tongue_01', b'tongue_00', b'cheek_00', b'cheek_01', b'nose', b'eyebrow_L00', b'eyebrow_R00',
    b'eyebrow_L01', b'eyebrow_R01', b'eyebrow_L02', b'eyebrow_R02',
    b'eyebrow_L03', b'eyebrow_R03', b'eyebrow_L04', b'eyebrow_R04',
    #unchecked but may be-
    b'idou_01', b'face', b'_face', b'hair', b'_hair', b'tear_L', b'tear_R', 
    #, b'', b'', b'', b'',
)

bhashlist = {}
#fast calculation base bone names
def load_bhashes():
    for bs in bones_names:
        #print(bs)
        bhashlist[ crc32( bs, CRC32_SEEDS[ len(bs) ] ) ] = bs.decode('utf-8')
    #print(bhashlist)

# Populate bone hash lookup table on module import so external callers don't need to call it manually.
load_bhashes()

def cathash(s):
    ba = bytearray(s.encode('cp932')) #when uncoded may change length due to double byte chars
    l = len(ba)
    # Guard against strings longer than CRC32_SEEDS to prevent IndexError.
    if l >= len(CRC32_SEEDS) or not CRC32_SEEDS[l]:
        print('ERROR! Can\'t calc model texture hash', s)
        print('PLEASE REVERSE it\'s initial value (RR patt, h.addr 0x78)')
        return None
    return crc32( ba, CRC32_SEEDS[ l ] )

def bcathash(bs):
    l = len(bs)
    # Guard against byte strings longer than CRC32_SEEDS to prevent IndexError.
    if l >= len(CRC32_SEEDS) or not CRC32_SEEDS[l]:
        print('ERROR! Can\'t calc model texture hash', bs)
        print('PLEASE REVERSE it\'s initial value (RR patt, h.addr 0x78)')
        return None
    
    return crc32( bs, CRC32_SEEDS[ l ] )
