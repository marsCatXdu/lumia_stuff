#ifndef LUMIA_ROLES_H
#define LUMIA_ROLES_H

/* APN codes 1..5 identify equal strings in this run only. */
enum { NO_APN=0, EMPTY_APN=6, UNUSABLE_APN=7 };
enum { NO_HINT, OTHER_HINT, IMS_EXACT, IMS_LABEL, MMS_LABEL,
       SG_DATA, SG_MMS, SG_SHARED, SG_UT };
enum { NO_OEM, OEM_DATA, OEM_IMS, OEM_UT, OEM_OTHER };
enum { SLOT1, SLOT2, DEFAULTS, ATTACH, DEFAULT_ID, READ_COUNT };

typedef struct {
    Outcome result;
    U32 group, ip, hint;
} ApnRead;
typedef struct {
    Wds channel;
    ApnRead reads[READ_COUNT];
    U32 profile, ota;
} Roles;

void init_roles(Roles *);
U32 read_roles(const Client *,Log,Roles *);
U32 match_apn(const Byte *p,U32 n,U32 *hint);
void erase_apns(void);
#endif
