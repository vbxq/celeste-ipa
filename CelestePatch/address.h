#ifndef CELESTE_ADDRESS_H
#define CELESTE_ADDRESS_H

#include <stddef.h>

#define CELESTE_NAME "celeste.gg"
#define CELESTE_FORMER "alpha.celeste.gg"

#ifdef __cplusplus
extern "C" {
#endif

typedef enum { CELESTE_AS_IT_IS = 0, CELESTE_CHANGED, CELESTE_REFUSED } CelesteAnswer;

// where a request of the app goes; site is the name celeste answers at
CelesteAnswer CelesteAddress(const char *url, const char *site, char *out, size_t room);

// the address the app understands for a link of celeste given to it, CELESTE_AS_IT_IS when it is not one
CelesteAnswer CelesteLinkForApp(const char *url, char *out, size_t room);

// a link the app made itself (a message, an event, a template, an invitation), with celeste's name
CelesteAnswer CelesteOwnLink(const char *text, const char *site, char *out, size_t room);

#ifdef __cplusplus
}
#endif

#endif
