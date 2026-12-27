// injected in the discord app: sends it to celeste
#import "Celeste.h"
#import "address.h"
#import <UIKit/UIKit.h>
#import <objc/message.h>
#import <objc/runtime.h>

static __thread int tAsItIs;

void CelesteAsItIs(void (^block)(void)) {
    tAsItIs++;
    block();
    tAsItIs--;
}

static NSString *Changed(NSString *text, CelesteAnswer (^ask)(const char *text, char *out, size_t room), BOOL *refused) {
    const char *utf8 = text.UTF8String;
    if (!utf8) return nil;
    size_t room = strlen(utf8) + 64;
    char *out = malloc(room);
    if (!out) return nil;
    CelesteAnswer answer = ask(utf8, out, room);
    NSString *to = answer == CELESTE_CHANGED ? [NSString stringWithUTF8String:out] : nil;
    free(out);
    if (refused) *refused = answer == CELESTE_REFUSED;
    return to;
}

static NSURL *Rewritten(NSURL *url) {
    if (!url || tAsItIs) return url;
    NSString *scheme = url.scheme;
    if (!scheme || !([scheme hasPrefix:@"http"] || [scheme hasPrefix:@"ws"] || [scheme hasPrefix:@"HTTP"])) return url;
    BOOL refused = NO;
    NSString *to = Changed(url.absoluteString, ^(const char *text, char *out, size_t room) {
        return CelesteAddress(text, CelesteSite(), out, room);
    }, &refused);
    __block NSURL *made = url;
    if (refused) {
        // an unknown scheme makes the request fail at once, as when there is no network
        CelesteAsItIs(^{ made = [[NSURL alloc] initWithString:@"celeste-refused://nowhere/"]; });
    } else if (to) {
        CelesteAsItIs(^{ made = [[NSURL alloc] initWithString:to] ?: url; });
    }
    return made;
}

static NSURLRequest *RewrittenRequest(NSURLRequest *request) {
    NSURL *to = Rewritten(request.URL);
    if (!request || to == request.URL) return request;
    NSMutableURLRequest *copy = [request mutableCopy];
    CelesteAsItIs(^{ copy.URL = to; });
    return copy;
}

static NSString *OwnLink(NSString *text) {
    if (![text isKindOfClass:NSString.class] || ![text hasPrefix:@"https://"]) return text;
    return Changed(text, ^(const char *t, char *out, size_t room) { return CelesteOwnLink(t, CelesteSite(), out, room); }, NULL) ?: text;
}

static unsigned gHooked, gMissed;

// replaces a method where the class itself has it; make gets the former one and returns the block that takes its place
static BOOL HookHere(Class cls, SEL sel, id (^make)(IMP former)) {
    unsigned n = 0;
    Method *list = class_copyMethodList(cls, &n);
    BOOL found = NO;
    for (unsigned i = 0; i < n && !found; i++) {
        if (method_getName(list[i]) != sel) continue;
        method_setImplementation(list[i], imp_implementationWithBlock(make(method_getImplementation(list[i]))));
        found = YES;
    }
    free(list);
    return found;
}

static void Hook(Class cls, SEL sel, id (^make)(IMP former)) {
    BOOL found = NO;
    for (Class c = cls; c && !found; c = class_getSuperclass(c)) found = HookHere(c, sel, make);
    if (found) gHooked++;
    else {
        gMissed++;
        NSLog(@"[Celeste] %s has no %s", cls ? class_getName(cls) : "(no class)", sel_getName(sel));
    }
}

static void HookClassMethod(const char *cls, SEL sel, id (^make)(IMP former)) {
    Class c = objc_getClass(cls);
    Hook(c ? object_getClass(c) : Nil, sel, make);
}

// a session is an instance of a hidden class that has some of these methods itself
static NSArray<Class> *SessionClasses(void) {
    NSMutableArray<Class> *found = [NSMutableArray arrayWithObject:NSURLSession.class];
    unsigned n = 0;
    Class *all = objc_copyClassList(&n);
    for (unsigned i = 0; i < n; i++)
        for (Class c = class_getSuperclass(all[i]); c; c = class_getSuperclass(c))
            if (c == NSURLSession.class) {
                [found addObject:all[i]];
                break;
            }
    free(all);
    return found;
}

static void HookSessions(void) {
    SEL withURL[] = {@selector(dataTaskWithURL:), @selector(downloadTaskWithURL:), @selector(webSocketTaskWithURL:)};
    SEL withURLAnd[] = {@selector(dataTaskWithURL:completionHandler:), @selector(downloadTaskWithURL:completionHandler:),
                        @selector(webSocketTaskWithURL:protocols:)};
    SEL withRequest[] = {@selector(dataTaskWithRequest:), @selector(downloadTaskWithRequest:),
                         @selector(uploadTaskWithStreamedRequest:), @selector(webSocketTaskWithRequest:)};
    SEL withRequestAnd[] = {@selector(dataTaskWithRequest:completionHandler:), @selector(downloadTaskWithRequest:completionHandler:),
                            @selector(uploadTaskWithRequest:fromData:), @selector(uploadTaskWithRequest:fromFile:)};
    SEL withRequestAnd2[] = {@selector(uploadTaskWithRequest:fromData:completionHandler:),
                             @selector(uploadTaskWithRequest:fromFile:completionHandler:)};
    for (Class cls in SessionClasses()) {
        for (size_t i = 0; i < sizeof withURL / sizeof *withURL; i++) {
            SEL sel = withURL[i];
            gHooked += HookHere(cls, sel, ^id(IMP f) {
                return ^(id me, NSURL *url) { return ((id (*)(id, SEL, id))f)(me, sel, Rewritten(url)); };
            });
        }
        for (size_t i = 0; i < sizeof withURLAnd / sizeof *withURLAnd; i++) {
            SEL sel = withURLAnd[i];
            gHooked += HookHere(cls, sel, ^id(IMP f) {
                return ^(id me, NSURL *url, id a) { return ((id (*)(id, SEL, id, id))f)(me, sel, Rewritten(url), a); };
            });
        }
        for (size_t i = 0; i < sizeof withRequest / sizeof *withRequest; i++) {
            SEL sel = withRequest[i];
            gHooked += HookHere(cls, sel, ^id(IMP f) {
                return ^(id me, NSURLRequest *r) { return ((id (*)(id, SEL, id))f)(me, sel, RewrittenRequest(r)); };
            });
        }
        for (size_t i = 0; i < sizeof withRequestAnd / sizeof *withRequestAnd; i++) {
            SEL sel = withRequestAnd[i];
            gHooked += HookHere(cls, sel, ^id(IMP f) {
                return ^(id me, NSURLRequest *r, id a) { return ((id (*)(id, SEL, id, id))f)(me, sel, RewrittenRequest(r), a); };
            });
        }
        for (size_t i = 0; i < sizeof withRequestAnd2 / sizeof *withRequestAnd2; i++) {
            SEL sel = withRequestAnd2[i];
            gHooked += HookHere(cls, sel, ^id(IMP f) {
                return ^(id me, NSURLRequest *r, id a, id b) {
                    return ((id (*)(id, SEL, id, id, id))f)(me, sel, RewrittenRequest(r), a, b);
                };
            });
        }
    }
}

// the gateway's socket, the web views and the players of films are made from an address or a request, not from a session
static void HookAddresses(void) {
    HookClassMethod("NSURL", @selector(URLWithString:), ^id(IMP f) {
        return ^(id me, NSString *s) { return Rewritten(((NSURL * (*)(id, SEL, id)) f)(me, @selector(URLWithString:), s)); };
    });
    HookClassMethod("NSURL", @selector(URLWithString:relativeToURL:), ^id(IMP f) {
        return ^(id me, NSString *s, NSURL *base) {
            return Rewritten(((NSURL * (*)(id, SEL, id, id)) f)(me, @selector(URLWithString:relativeToURL:), s, base));
        };
    });
    // ios 17 and later
    SEL encoding = NSSelectorFromString(@"URLWithString:encodingInvalidCharacters:");
    if ([NSURL respondsToSelector:encoding])
        HookClassMethod("NSURL", encoding, ^id(IMP f) {
            return ^(id me, NSString *s, BOOL encode) {
                return Rewritten(((NSURL * (*)(id, SEL, id, BOOL)) f)(me, encoding, s, encode));
            };
        });
    Hook(NSURLRequest.class, @selector(initWithURL:), ^id(IMP f) {
        return ^(id me, NSURL *url) { return ((id (*)(id, SEL, id))f)(me, @selector(initWithURL:), Rewritten(url)); };
    });
    SEL full = @selector(initWithURL:cachePolicy:timeoutInterval:);
    Hook(NSURLRequest.class, full, ^id(IMP f) {
        return ^(id me, NSURL *url, NSURLRequestCachePolicy policy, NSTimeInterval wait) {
            return ((id (*)(id, SEL, id, NSURLRequestCachePolicy, NSTimeInterval))f)(me, full, Rewritten(url), policy, wait);
        };
    });
    Hook(NSMutableURLRequest.class, @selector(setURL:), ^id(IMP f) {
        return ^(id me, NSURL *url) { ((void (*)(id, SEL, id))f)(me, @selector(setURL:), Rewritten(url)); };
    });
}

static void HookLinks(void) {
    // a link somebody wrote is opened as it was written
    SEL open = NSSelectorFromString(@"openURLString:options:resolve:reject:");
    Hook(objc_getClass("DCDLinkingModule"), open, ^id(IMP f) {
        return ^(id me, NSString *url, id options, id resolve, id reject) {
            CelesteAsItIs(^{ ((void (*)(id, SEL, id, id, id, id))f)(me, open, url, options, resolve, reject); });
        };
    });
    // a link of celeste given to the app, when it starts and while it runs
    Hook(objc_getClass("UIOpenURLContext"), @selector(URL), ^id(IMP f) {
        return ^(id me) {
            NSURL *url = ((NSURL * (*)(id, SEL)) f)(me, @selector(URL));
            NSString *to = Changed(url.absoluteString ?: @"", ^(const char *t, char *out, size_t room) {
                return CelesteLinkForApp(t, out, room);
            }, NULL);
            __block NSURL *made = url;
            if (to) CelesteAsItIs(^{ made = [[NSURL alloc] initWithString:to] ?: url; });
            return made;
        };
    });
    // what is copied or shared: only the links the app makes itself
    for (NSString *name in @[ @"RNCClipboard", @"RCTClipboard" ])
        Hook(NSClassFromString(name), @selector(setString:), ^id(IMP f) {
            return ^(id me, NSString *s) { ((void (*)(id, SEL, id))f)(me, @selector(setString:), OwnLink(s)); };
        });
    SEL share = @selector(initWithActivityItems:applicationActivities:);
    Hook(UIActivityViewController.class, share, ^id(IMP f) {
        return ^(id me, NSArray *items, NSArray *activities) {
            NSMutableArray *own = [NSMutableArray array];
            for (id item in items) {
                if ([item isKindOfClass:NSURL.class] && ![item isFileURL]) {
                    NSString *was = [item absoluteString], *to = OwnLink(was);
                    [own addObject:to == was ? item : ([NSURL URLWithString:to] ?: item)];
                } else {
                    [own addObject:OwnLink(item)];
                }
            }
            return ((id (*)(id, SEL, id, id))f)(me, share, items ? own : nil, activities);
        };
    });
}

static void HookTrackers(void) {
    SEL start = NSSelectorFromString(@"start"), startThen = NSSelectorFromString(@"startWithCompletionHandler:");
    Class flyer = objc_getClass("AppsFlyerLib");
    Hook(flyer, start, ^id(IMP f) { return ^(id me) {}; });
    Hook(flyer, startThen, ^id(IMP f) { return ^(id me, id done) {}; });
    // answered no without the question: 2 is denied
    HookClassMethod("ATTrackingManager", NSSelectorFromString(@"requestTrackingAuthorizationWithCompletionHandler:"), ^id(IMP f) {
        return ^(id me, void (^done)(NSUInteger)) { if (done) done(2); };
    });
    HookClassMethod("ATTrackingManager", NSSelectorFromString(@"trackingAuthorizationStatus"), ^id(IMP f) {
        return ^NSUInteger(id me) { return 2; };
    });
}

// a sideloaded app never holds group.com.hammerandchisel.discord, the system then answers nil
static void HookFolder(void) {
    SEL sel = @selector(containerURLForSecurityApplicationGroupIdentifier:);
    Hook(NSFileManager.class, sel, ^id(IMP f) {
        return ^NSURL *(NSFileManager *me, NSString *group) {
            NSURL *url = ((NSURL * (*)(id, SEL, id)) f)(me, sel, group);
            if (url) return url;
            NSURL *documents = [me URLsForDirectory:NSDocumentDirectory inDomains:NSUserDomainMask].lastObject;
            NSURL *own = [documents URLByAppendingPathComponent:@"AppGroup" isDirectory:YES];
            NSError *error = nil;
            if (!own || ![me createDirectoryAtURL:own withIntermediateDirectories:YES attributes:nil error:&error]) {
                NSLog(@"[Celeste] no folder for the group %@: %@", group, error);
                return nil;
            }
            return own;
        };
    });
}

__attribute__((constructor)) static void CelesteStart(void) {
    @autoreleasepool {
        HookAddresses();
        HookSessions();
        HookLinks();
        HookTrackers();
        HookFolder();
        CelesteHookScript();
        CelesteLearnSite();
        NSLog(@"[Celeste] %u hooks, %u missed, the site is %s", gHooked, gMissed, CelesteSite());
    }
}
