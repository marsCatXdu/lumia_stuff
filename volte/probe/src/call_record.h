#ifndef LUMIA_CALL_RECORD_H
#define LUMIA_CALL_RECORD_H
/* Only numeric status fields can cross a launch. There is no address,
 * call ID, persistent consent or operation in this structure. */
enum { REC_ARMED, REC_REQUESTED, REC_DIAL, REC_QMI, REC_WHY, REC_MS,
       REC_STATE, REC_KIND, REC_MODE, REC_SETUP, REC_ALERT, REC_IP, REC_TALK,
       REC_END, REC_REASON, REC_STOP, REC_EMPTY, REC_CHECK, REC_EXIT,
       REC_HIDE, REC_GAP, REC_ELAPSED, REC_COUNT };
typedef struct {
    U32 version,complete,write_hi,write_lo;
    U32 field[REC_COUNT];
} CallRecord;
int local_report_ok(void);
#endif
