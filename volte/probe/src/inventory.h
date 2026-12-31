#ifndef LUMIA_INVENTORY_H
#define LUMIA_INVENTORY_H

enum { DATA_ID, IMS_ID, ALT_ID, V_TAG, M_TAG, COUNT_KINDS };
typedef struct { U32 matched, total; } Count;
typedef struct {
    U32 types, listed, read, p1, p2, unknown;
    Count counts[COUNT_KINDS];
    const Wide *error_kind;
    U32 error;
} Inventory;
static inline int has_key(U32 group) { return group==1 || group==2; }
U32 inventory(Log,const Roles *,Inventory *);

#endif
