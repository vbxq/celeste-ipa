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
// asks an address as it is written, past the hooks
void CelesteFetch(NSString *address, NSDictionary<NSString *, NSString *> *headers, BOOL follow,
                  void (^done)(NSHTTPURLResponse *response, NSData *data));

// Patch.m: what is made in the block keeps the address it is given
void CelesteAsItIs(void (^block)(void));

#ifdef __cplusplus
}
#endif
