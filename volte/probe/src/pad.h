#ifndef LUMIA_PAD_H
#define LUMIA_PAD_H
#include "lte_trial.h"

/* Display only. There is no Call key on the entry screen. */
enum { PAD_NONE, PAD_ERASE, PAD_CANCEL, PAD_PEOPLE, PAD_REVIEW };
int pad_open(void *window);
int pad_draw(const U16 *digits,U32 down,U32 ready,U32 overflow);
U32 pad_hit(float x,float y);
void pad_close(void);
#endif
