#import <Foundation/Foundation.h>

#ifdef __cplusplus
extern "C" {
#endif

// Site.m: the name celeste answers at
const char *CelesteSite(void);
void CelesteLearnSite(void);

// Script.mm: the script shared with the android app
void CelesteHookScript(void);

NSURL *CelesteFolder(void);
// asks an address as it is written, past the hooks; an answer longer than most is no answer
void CelesteFetch(NSString *address, NSUInteger most, BOOL follow, void (^done)(NSInteger status, NSData *data));

// Patch.m: what is made in the block keeps the address it is given
void CelesteAsItIs(void (^block)(void));

#ifdef __cplusplus
}
#endif
