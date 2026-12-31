#import "Celeste.h"
#import "keys.h"
#import "signed.h"
#import <objc/runtime.h>
#include <memory>
#include <string>

// the first functions of facebook::jsi as react native 0.86 lays them out, enough to evaluate a script.
// ReactInstance::loadScript of discord 359.0 calls evaluateJavaScript at this place: look again with a new discord
namespace celeste {
struct Buffer {
    virtual ~Buffer() = default;
    virtual size_t size() const = 0;
    virtual const uint8_t *data() const = 0;
};
struct Value {
    int kind = 0;
    void *data = nullptr;
    Value() {}
    ~Value() {}
};
struct Runtime {
    virtual void *castInterface(const void *uuid) = 0;
    virtual Value evaluateJavaScript(const std::shared_ptr<const Buffer> &script, const std::string &name) = 0;
};
// hermes reads one byte past the end of a source and wants it to be zero
struct Script final : Buffer {
    explicit Script(NSData *source) : text([source mutableCopy]) { [text increaseLengthBy:1]; }
    size_t size() const override { return text.length - 1; }
    const uint8_t *data() const override { return static_cast<const uint8_t *>(text.bytes); }
    NSMutableData *text;
};
}  // namespace celeste

// tests/script_test.mm gives its own
#ifndef CELESTE_RELEASES
#define CELESTE_RELEASES @"https://github.com/vbxq/celeste-patcher/releases/"
#endif
static NSString *const kReleases = CELESTE_RELEASES;
static const char *const kKeys[] = {CELESTE_KEYS};
static const char kMark[] = "celeste-script:";

// the script a release gave, under the first letters of its sum, and the signature and the signed list that name it
static NSURL *Scripts(void) { return [CelesteFolder() URLByAppendingPathComponent:@"script" isDirectory:YES]; }
static NSURL *Words(void) { return [Scripts() URLByAppendingPathComponent:@"celeste.js.signed"]; }
static NSURL *Place(const CelesteEntry &entry) {
    NSMutableString *name = [NSMutableString string];
    for (int i = 0; i < 8; i++) [name appendFormat:@"%02x", entry.sha256[i]];
    return [Scripts() URLByAppendingPathComponent:[name stringByAppendingString:@"-celeste.js"]];
}
static NSURL *Starts(void) { return [CelesteFolder() URLByAppendingPathComponent:@"starts.txt"]; }

// a script says which one it is; one that does not was made before the iphone was known
static NSInteger Number(NSData *script) {
    if (!script) return 0;
    NSRange at = [script rangeOfData:[NSData dataWithBytes:kMark length:sizeof kMark - 1] options:0 range:NSMakeRange(0, script.length)];
    if (at.location == NSNotFound) return 0;
    NSInteger n = 0;
    const char *bytes = (const char *)script.bytes;
    for (NSUInteger i = NSMaxRange(at); i < script.length && bytes[i] >= '0' && bytes[i] <= '9' && n < 100000000; i++)
        n = n * 10 + (bytes[i] - '0');
    return n;
}

static NSData *Shipped(void) {
    return [NSData dataWithContentsOfURL:[NSBundle.mainBundle URLForResource:@"celeste" withExtension:@"js"]];
}

static void Remove(NSURL *file) {
    NSError *error = nil;
    if (![NSFileManager.defaultManager removeItemAtURL:file error:&error] && error.code != NSFileNoSuchFileError)
        NSLog(@"[Celeste] %@ stays: %@", file.lastPathComponent, error);
}

static BOOL Read(NSData *list, NSData *signature, CelesteEntry *entry) {
    NSString *words = [[NSString alloc] initWithData:signature encoding:NSASCIIStringEncoding] ?: @"";
    const char *why = CelesteReadList(list.bytes, list.length, words.UTF8String, "android", "celeste.js", kKeys, sizeof kKeys / sizeof *kKeys, entry);
    if (why) NSLog(@"[Celeste] %s", why);
    return !why;
}

// the highest key that has signed a list this app believed, written by itself: nothing that removes a script removes it.
// The key and not its place, which moves when a key is retired
static NSURL *SeenKey(void) { return [CelesteFolder() URLByAppendingPathComponent:@"script.key"]; }
static int SeenRank(void) {
    NSString *key = [NSString stringWithContentsOfURL:SeenKey() encoding:NSUTF8StringEncoding error:nil];
    for (int i = 0; key && i < (int)(sizeof kKeys / sizeof *kKeys); i++)
        if (!strcmp(key.UTF8String, kKeys[i])) return i;
    return 0;
}

static BOOL Believe(NSData *list, NSData *signature, CelesteEntry *entry) {
    if (!Read(list, signature, entry)) return NO;
    int seen = SeenRank();
    if (entry->rank < seen) {
        NSLog(@"[Celeste] the list is signed by a key that is not used any more");
        return NO;
    }
    NSError *error = nil;
    if (entry->rank > seen && ![@(kKeys[entry->rank]) writeToURL:SeenKey() atomically:YES encoding:NSUTF8StringEncoding error:&error]) {
        NSLog(@"[Celeste] the key is not remembered: %@", error);
        return NO;
    }
    return YES;
}

// what is kept is looked at again each time, its signature and its sum
static NSData *Kept(CelesteEntry *entry, NSData **list) {
    NSData *all = [NSData dataWithContentsOfURL:Words()];
    if (!all) return nil;
    NSRange line = [all rangeOfData:[NSData dataWithBytes:"\n" length:1] options:0 range:NSMakeRange(0, all.length)];
    if (line.location == NSNotFound) return nil;
    NSUInteger after = NSMaxRange(line);
    *list = [all subdataWithRange:NSMakeRange(after, all.length - after)];
    if (!Read(*list, [all subdataWithRange:NSMakeRange(0, line.location)], entry)) return nil;
    NSData *script = [NSData dataWithContentsOfURL:Place(*entry)];
    if (script && CelesteIsWhole(entry, script.bytes, script.length)) return script;
    NSLog(@"[Celeste] the script that was kept is not the one that was signed");
    return nil;
}

// the list is written last and names the file: whatever stops this, what was kept before is still whole
static void Keep(const CelesteEntry &entry, NSData *script, NSData *signature, NSData *list) {
    NSError *error = nil;
    NSMutableData *words = [NSMutableData dataWithData:signature];
    if (((const char *)words.bytes)[words.length - 1] != '\n') [words appendBytes:"\n" length:1];
    [words appendData:list];
    if (![NSFileManager.defaultManager createDirectoryAtURL:Scripts() withIntermediateDirectories:YES attributes:nil error:&error] ||
        ![script writeToURL:Place(entry) options:NSDataWritingAtomic error:&error] || ![words writeToURL:Words() options:NSDataWritingAtomic error:&error]) {
        NSLog(@"[Celeste] the new script is not kept: %@", error);
        return;
    }
    for (NSURL *file in [NSFileManager.defaultManager contentsOfDirectoryAtURL:Scripts() includingPropertiesForKeys:nil options:0 error:nil])
        if (![file.lastPathComponent isEqualToString:Place(entry).lastPathComponent] && ![file.lastPathComponent isEqualToString:Words().lastPathComponent]) Remove(file);
    NSLog(@"[Celeste] script %lld of %s is for the next start", entry.number, entry.version);
}

static BOOL Evaluate(celeste::Runtime &runtime, NSData *script, const char *name) {
    try {
        runtime.evaluateJavaScript(std::make_shared<const celeste::Script>(script), name);
        return YES;
    } catch (const std::exception &e) {
        NSLog(@"[Celeste] %s stopped: %s", name, e.what());
    } catch (...) {
        NSLog(@"[Celeste] %s stopped", name);
    }
    return NO;
}

static void CountStart(NSInteger n) {
    NSError *error = nil;
    if (![@(n).stringValue writeToURL:Starts() atomically:YES encoding:NSUTF8StringEncoding error:&error])
        NSLog(@"[Celeste] the start is not counted: %@", error);
}

static void FetchNewest(NSData *keptList, int rank, int64_t running) {
    NSString *newest = [kReleases stringByAppendingString:@"latest/download/celeste.json"];
    CelesteFetch(newest, 65536, YES, ^(NSInteger status, NSData *list) {
        if (status != 200 || [list isEqualToData:keptList]) return;
        CelesteFetch([newest stringByAppendingString:@".sig"], 1024, YES, ^(NSInteger status, NSData *signature) {
            CelesteEntry entry;
            if (status != 200 || !Believe(list, signature, &entry) || !CelesteIsAbove(&entry, rank, running)) return;
            NSString *address = [NSString stringWithFormat:@"%@download/v%s/celeste.js", kReleases, entry.version];
            CelesteFetch(address, (NSUInteger)entry.size, YES, ^(NSInteger status, NSData *script) {
                if (status != 200) return;
                if (CelesteIsWhole(&entry, script.bytes, script.length)) Keep(entry, script, signature, list);
                else NSLog(@"[Celeste] the script that came is not the one that was signed");
            });
        });
    });
}

static void RunScript(celeste::Runtime &runtime) {
    // a start that does not last 15 s is counted: after three the script that came with the app, after five none
    NSInteger starts = [NSString stringWithContentsOfURL:Starts() encoding:NSUTF8StringEncoding error:nil].integerValue;
    CountStart(starts + 1);
    dispatch_after(dispatch_time(DISPATCH_TIME_NOW, 15 * NSEC_PER_SEC), dispatch_get_global_queue(QOS_CLASS_UTILITY, 0), ^{
        CountStart(0);
    });
    if (starts >= 5) {
        NSLog(@"[Celeste] %ld starts did not last, this one goes without the script", (long)starts);
        return;
    }

    CelesteEntry entry = {};
    NSData *list = nil, *script = Shipped(), *kept = Kept(&entry, &list);
    int rank = 0;
    if (kept && starts < 3 && CelesteIsAbove(&entry, 0, Number(script))) {
        script = kept;
        rank = entry.rank;
    } else {
        kept = list = nil;
        Remove(Scripts());
        // where the versions before kept theirs, without a signature
        for (NSString *name in @[ @"celeste.js", @"celeste.js.etag" ]) Remove([CelesteFolder() URLByAppendingPathComponent:name]);
    }
    if (!script) {
        NSLog(@"[Celeste] the app holds no script");
        return;
    }

    NSString *version = [NSBundle.mainBundle objectForInfoDictionaryKey:@"CelesteVersion"] ?: @"0";
    NSDictionary *loader = @{@"loaderName" : @"CelestePatch", @"loaderVersion" : version, @"site" : @(CelesteSite())};
    NSError *error = nil;
    NSMutableData *globals = [@"globalThis.__PYON_LOADER__=" dataUsingEncoding:NSUTF8StringEncoding].mutableCopy;
    NSData *json = [NSJSONSerialization dataWithJSONObject:loader options:0 error:&error];
    if (!json) {
        NSLog(@"[Celeste] the loader has no words: %@", error);
        return;
    }
    [globals appendData:json];
    if (!Evaluate(runtime, globals, "celeste-loader")) return;
    NSInteger number = Number(script);
    if (!Evaluate(runtime, script, "celeste") && script == kept) Remove(Scripts());
    NSLog(@"[Celeste] script %ld ran, the site is %s", (long)number, CelesteSite());

    dispatch_after(dispatch_time(DISPATCH_TIME_NOW, 5 * NSEC_PER_SEC), dispatch_get_global_queue(QOS_CLASS_UTILITY, 0), ^{
        FetchNewest(list, rank, number);
    });
}

void CelesteHookScript(void) {
    SEL ready = NSSelectorFromString(@"instance:didInitializeRuntime:");
    Method method = class_getInstanceMethod(objc_getClass("RCTHost"), ready);
    if (!method) {
        NSLog(@"[Celeste] this react native has no RCTHost, the script does not run");
        return;
    }
    typedef void (*Ready)(id, SEL, id, celeste::Runtime &);
    Ready original = (Ready)method_getImplementation(method);
    method_setImplementation(method, imp_implementationWithBlock(^(id host, id instance, celeste::Runtime &runtime) {
        original(host, ready, instance, runtime);
        @autoreleasepool {
            RunScript(runtime);
        }
    }));
}
