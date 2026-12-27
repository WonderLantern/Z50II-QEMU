/* SPDX-License-Identifier: GPL-2.0-or-later
 * Encode-only port of ycx81-z8-qemu. No inverse codec linked. */
#include "nikon-he-runtime.h"
#include "nikon-he-forward.inc"
#include <cstring>

static bool geometry(unsigned w,unsigned h) {
    return w>=64 && h>=8 && !((w|h)&1) && w<=16384 && h<=8192 &&
           uint64_t(w)*h<=50000000;
}

extern "C" int wl_he_encode14(const uint8_t *packed,size_t bytes,unsigned w,
    unsigned h,unsigned pitch,uint8_t *output,size_t capacity) {
    try {
        if(!packed || !output || !geometry(w,h) || pitch<(w*14+7)/8 ||
           bytes!=uint64_t(pitch)*h || capacity<256 || capacity>32*1024*1024)return 0;
        Bytes raw(uint64_t(w)*h*2);
        for(unsigned y=0;y<h;y++)for(unsigned x=0;x<w;x++) {
            size_t at=size_t(y)*pitch+x*14/8;unsigned shift=(x*14)&7;
            uint32_t v=packed[at]|unsigned(packed[at+1])<<8;
            if(shift>2)v|=unsigned(packed[at+2])<<16;
            v=(v>>shift)&16383;size_t dst=(size_t(y)*w+x)*2;
            raw[dst]=v;raw[dst+1]=v>>8;
        }
        auto result=encode_frame(raw,w,h,diagnostic_header(w,h),capacity);
        std::memcpy(output,result.data(),capacity);return 1;
    }catch(...){return 0;}
}

extern "C" int wl_he_decode14(const uint8_t *, size_t, unsigned, unsigned,
                              uint16_t *, size_t)
{
    return 0;
}
