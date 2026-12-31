#ifndef LUMIA_COMPARE_H
#define LUMIA_COMPARE_H
static void clear(void *p, U32 n) {
    for (U32 i=0;i<n;++i) ((volatile Byte *)p)[i]=0;
}
static int same_type(const Byte *a, const Byte *b) {
    for (U32 i=0;i<16;++i) if (a[i]!=b[i]) return 0;
    return 1;
}
#endif
