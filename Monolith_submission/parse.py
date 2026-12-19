import struct, sys, zlib, json
w = zlib.decompress(open(sys.argv[1], 'rb').read()[4:])
H = w[:0x40000]
n = struct.unpack_from('<I', w, 0x80000)[0]
B = {}
for i in range(n):
    k, b = struct.unpack_from('<IB', w, 0x80004 + 5*i); B[k] = b
blk = lambda x, y, z: B.get((z*512 + x)*96 + y)
M = 0xffffffff
def mix(h):
    h &= M; u = ((h >> 16) ^ h)*0x7feb352d & M
    u = ((u ^ (u >> 15))*0x846ca68b) & M; return u ^ (u >> 16)
dirs = [(0,-1), (1,0), (0,1), (-1,0)]
leak = {}
for k in range(81):
    h = mix(0x72a4d63b + k*0x9e3779b9)
    x = (k%9)*56 + 12 + (h & 31); z = (k//9)*56 + 12 + ((h >> 8) & 31)
    y = H[z*512 + x]
    if blk(x, y+2, z) != 0xf: continue
    t = 0
    while blk(x, y+2+t, z) == 0xf: t += 1
    op = [d for d, (dx, dz) in enumerate(dirs) if blk(x+dx, y+2, z+dz) == 0]
    if len(op) == 1 and 0 <= t-3 < 4:
        leak[k] = op[0] | ((t-3) << 2)
json.dump(leak, open(sys.argv[2], 'w')); print(len(leak), 'wells')
