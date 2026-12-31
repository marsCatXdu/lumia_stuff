#ifndef LUMIA_PROFILES_H
#define LUMIA_PROFILES_H
/* Local comparison result only. Keep all arbitrary strings out of this struct. */
enum { APN_MISSING, APN_EMPTY, APN_OTHER, APN_IMS };
typedef struct {
    Outcome result;
    U32 apn, pdp, pco, dhcp, im, disabled;
} Profile;
typedef struct {
    Outcome list;
    Profile slot[2];
    U32 listed[2], opened, transport, instance;
    S32 lookup, open_error, release_error;
} Profiles;

void init_profiles(Profiles *);
U32 read_profiles(const Client *, Log, Profiles *);
#endif
