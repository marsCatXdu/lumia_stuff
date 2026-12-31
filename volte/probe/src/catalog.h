#ifndef LUMIA_CATALOG_H
#define LUMIA_CATALOG_H
#include "probe.h"

enum { CATALOG_COUNT = 11 };

typedef struct {
    U32 qm_skip, qm_error, major, minor;
    U32 ipc_error, count, node;
} CatalogRow;
typedef struct { CatalogRow rows[CATALOG_COUNT]; } Catalog;

extern const U16 *const catalog_names[CATALOG_COUNT];
U32 read_catalog(Log log, Catalog *out);
#endif
