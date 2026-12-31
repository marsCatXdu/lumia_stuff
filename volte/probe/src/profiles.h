#ifndef LUMIA_PROFILES_H
#define LUMIA_PROFILES_H
/* Local comparison result only. Keep all arbitrary strings out of this struct. */
enum { APN_MISSING, APN_EMPTY, APN_OTHER, APN_IMS, APN_LITERAL, APN_CASE };
#if STATUS_PROBE == 20
enum { SLOT_LIMIT=8 };
#else
enum { SLOT_LIMIT=2 };
#endif
typedef struct {
    Outcome result;
    U32 apn, pdp, pco, dhcp, im, disabled;
} Profile;
typedef struct {
    Outcome list;
    Profile slot[SLOT_LIMIT];
#if STATUS_PROBE == 20
    U32 total, selected, index[SLOT_LIMIT];
#endif
    U32 listed[2];
    Wds channel;
} Profiles;

void init_profiles(Profiles *);
U32 read_profiles(const Client *, Log, Profiles *);
#endif
