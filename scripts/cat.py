#this is main module

from pathlib import Path
from struct import unpack
import os

#kinds of offset 0x14 byte in catalog
catlog = True
CTY_MSH = 0x01 #meshes
CTY_MTL = 0x08 #matireal and bin
CTY_MAP = 0x02 #maps in level 2
CTY_ANIM= 0x03 #tmo1 animation
CTY_MOT = 0x04 #Motion
CTY_FX  = 0x05 #Effects
CTY_TEX = 0x06 #Textures

class Catfile:
    def __init__(self, f, name, pos, l, ftype, parent = None):
        global catlog
        self.level = parent.level + 1
        self.f = f
        self.name = name
        self.pos = pos
        self.l = l
        self.ftype = ftype        
        self.parent = parent
        print("LVL:", self.level, " FILE:", name, " Pos:", hex(pos))
        #ACHTUNG DO NOT READ FILE ON CREATION
    #save to file
    def save(self, fn):
        print('saving: ', self.name)
        self.f.seek(self.pos, 0)
        # Use pathlib.Path for cross-platform Windows/POSIX file creation.
        out_path = Path(fn)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        with out_path.open('wb') as w:
            w.write(self.f.read(self.l))
        return None
    #get file data
    def get(self, fn):
        return None #mmap.mmap(f.fileno(), l, prot=mmap.PROT_READ, access=
        
class Catcat:
    #FIXME Bura/00_00_H.cat problem !!!!!!!!!!!!!!!!!!!!!!!!!
    def __init__(self, f, pos = 0, parent = None, motion_only = False):
        global catlog
        self.log = True
        self.level = 0
        if parent != None:
            self.level = parent.level + 1
        print('LVL:', self.level, ' CATALOG pos:', hex(pos))#, " CAT :", self, 'parent:', parent)
        self.parent = parent
        self.items = []
        self.f = f
        self.pos = pos
        #EOF FOR NO CRASH
        self.f.seek(0, os.SEEK_END)
        self.end = f.tell()
        #parse catalog block
        self.f.seek(pos + 0xC, 0)
        #print("pos: ", hex(self.pos))
        self.iter_pos = self.pos + unpack( '<I', f.read(4) )[0]
        #print("iter: ", hex(self.iter_pos))
        self.length = unpack('<I', f.read(4) )[0]
        self.cty = unpack('<I', f.read(4) )[0] #content type inside
        print("Cont.type: ", hex(self.cty))
        self.raw_count = unpack('<I', f.read(4) )[0]
        print('sub count: ', hex(self.raw_count))
        
        #parse iterator block
        self.s_item_poses = []
        self.s_item_lens = []
        self.f.seek( self.iter_pos + 0x14, 0 )
        print(hex(self.iter_pos))
        for i in range(self.raw_count):
            print("NOW POS:", hex(self.f.tell()))
            self.s_item_poses.append(self.iter_pos + unpack('<I', self.f.read(4) )[0] )
        for i in range(self.raw_count):
            self.s_item_lens.append(unpack('<I', self.f.read(4) )[0] )
        
        # When motion_only=True, skip mesh/texture/material/effect containers so Burst Re:Newal
        # motion or mixed .cat containers do not trip on GNF textures or non-motion entries.
        if motion_only and (
            self.cty in (CTY_MSH, CTY_MAP, CTY_FX, CTY_TEX, CTY_MTL)
            or (self.cty == 0x0 and self.parent and self.parent.cty == CTY_MAP)
        ):
            print("SKIPPING NON-MOTION DATA (motion_only=True)")
            return

        #check parent was not defined some cty
        if self.cty == 0x0 and self.parent and self.parent.cty != 0x0:
            if self.parent.cty == CTY_MAP and self.raw_count > 0:
                print("THERE ARE MAPS")
                self.get_files(CTY_MAP)
            else:
                if self.raw_count == 0:  #hr16 got no maps
                    print('EMPTY DATA')
                else:
                    print("SOME ANOTHER DATA")
        elif self.cty == CTY_MSH:
            print("MESH DATA")
            #read names
            lst = self.get_names(self.s_item_poses[0], self.s_item_lens[0])
            print(lst)
            # Guard against mismatched name table vs item count.
            entry_count = min(len(lst), max(0, len(self.s_item_poses) - 1))
            #read files
            for i in range(entry_count):
                self.f.seek(self.s_item_poses[i+1], 0)
                self.items.append( Catfile(self.f, lst[i], self.s_item_poses[i+1], self.s_item_lens[i+1], self.cty, self) )            
        elif self.cty == CTY_MOT:
            print("MOTION DATA")
            #TODO: FINISH MOTION DATA IMPORTING
        elif self.cty == CTY_ANIM:
            print("ANIMANTION DATA")
            #read names
            lst = self.get_names(self.s_item_poses[0], self.s_item_lens[0])
            print(lst)
            # Guard against mismatched name table vs item count.
            entry_count = min(len(lst), max(0, len(self.s_item_poses) - 1))
            #read files
            for i in range(entry_count):
                self.f.seek(self.s_item_poses[i+1], 0)
                self.items.append( Catfile(self.f, lst[i], self.s_item_poses[i+1], self.s_item_lens[i+1], self.cty, self) )            
        elif self.cty == CTY_TEX:
            print("THERE ARE TEXTURES") #BRA SEPARATED TEXTURES
            self.get_files(CTY_TEX) #TODO: REFACTOR            
        elif self.cty == CTY_FX:           
            print('TEHERE ARE SOME EFFECTS')
        else:
            print("JUST DIR PARSE DEEPER")
            for i in range(self.raw_count):
                self.items.append( Catcat(f, self.s_item_poses[i], self, motion_only=motion_only) )                

    def get_names(self, pos, l):
        lst = []
        #get names
        self.f.seek(pos, 0) #turn back
        # Decode cp932 safely and strip null padding before splitting entries.
        s = self.f.read(l).decode("cp932", errors="replace").rstrip('\x00')
        
        #some of not have , between images and some have .dds
        splitstr = '\r\n'
        if '.dds' in s:
            splitstr = '.dds' + '\r\n'
        if ',\r\n' in s:
            splitstr = ',\r\n'
        elif '\r\n' not in s and '\n' in s:
            splitstr = '\n'
        
        lst = [item.rstrip(',') for item in s.split(splitstr)]
        if lst and lst[-1] == '': #remove last if empty
            lst.pop()
        return lst
    
    def get_files(self, f_type):
        #####COPY FROM U.PPER DATA  TODO: RESOLVE COLLISION
        if len(self.s_item_poses) < 2:
            return
        print('count to read->', hex(self.s_item_lens[0]))
        lst = self.get_names(self.s_item_poses[0], self.s_item_lens[0])
        print(lst)
        #read and parse complex file contains DDS
        self.f.seek(self.s_item_poses[1], 0)
        hl = unpack('<I', self.f.read(4) )[0] #header len (incl. header)
        dc = unpack('<I', self.f.read(4) )[0] #map counter
        bl = unpack('<I', self.f.read(4) )[0] #block len (incl. header)
        print(hl, dc, bl)
        # read only cause of file shift after file creation
        das = [] #dds data addresses 
        for i in range(dc): 
            #DDS relative addresses after header
            das.append( self.s_item_poses[1] + hl + unpack('<I', self.f.read(4) )[0] )
        #recalculate lengths
        dal = [] #dds data lengths                
        for i in range(dc):
            if i < (dc - 1):
                dal.append( das[i+1] - das[i] )
            else:
                dal.append( self.s_item_poses[1] + bl - das[i] )
        #print ('das ', das)
        #print ('dal ', dal)
        #Create files        
        for i in range(min(dc, len(lst))):
            self.items.append( Catfile(self.f, lst[i], das[i], dal[i], f_type, self) ) 
