#ifndef LUMIA_WDS_H
#define LUMIA_WDS_H
typedef struct {
    U32 opened, transport, instance;
    S32 lookup, open_error, release_error;
} Wds;
typedef U32 (*ReadBatch)(const Client *,void *,Log,void *);
U32 read_wds(const Client *,Log,Wds *,ReadBatch,void *);
#endif
