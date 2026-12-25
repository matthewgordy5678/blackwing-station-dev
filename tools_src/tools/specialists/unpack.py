import struct,zlib,sys,time
n=sys.argv[1]; b=open('E:/SteamLibrary/steamapps/common/Call of Duty Black Ops III/zone/%s.ff'%n,'rb').read()
at=0x248; out=open('I:/Blackwing_Work/specialists_1225/%s.zone'%n,'wb'); t=time.time(); k=0
while at+16<=len(b):
    c,u,a,o=struct.unpack_from('<4I',b,at)
    if not c and not u and k:
        nx=(at+0x7fffff)&~0x7fffff
        if nx==at or nx>=len(b): break
        at=nx; continue
    if o!=at or c>len(b): print('stop',hex(at),c,u,a,hex(o),k,b[at:at+48].hex()); break
    if u==0: at=(at+0x7fffff)&~0x7fffff; continue
    try: x=zlib.decompress(b[at+16:at+16+c])
    except zlib.error as e: print('bad',hex(at),c,u,a,hex(o),k,b[at:at+64].hex(),e); break
    assert len(x)==u; out.write(x); at+=16+a; k+=1
print(n,'blocks',k,'end',hex(at),'of',hex(len(b)),'size',out.tell(),'%.1f s'%(time.time()-t))
