#import "Celeste.h"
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

static NSString *const kNewest = @"https://github.com/vbxq/celeste-patcher/releases/latest/download/celeste.js";
static const char kMark[] = "celeste-script:";

static NSURL *Kept(void) { return [CelesteFolder() URLByAppendingPathComponent:@"celeste.js"]; }
static NSURL *KeptTag(void) { return [CelesteFolder() URLByAppendingPathComponent:@"celeste.js.etag"]; }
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

static void Forget(void) {
    for (NSURL *file in @[ Kept(), KeptTag() ]) {
        NSError *error = nil;
        if (![NSFileManager.defaultManager removeItemAtURL:file error:&error] && error.code != NSFileNoSuchFileError)
            NSLog(@"[Celeste] %@ stays: %@", file.lastPathComponent, error);
    }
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

static void FetchNewest(NSInteger running) {
    BOOL have = [NSFileManager.defaultManager fileExistsAtPath:Kept().path];
    NSString *tag = have ? [NSString stringWithContentsOfURL:KeptTag() encoding:NSUTF8StringEncoding error:nil] : nil;
    CelesteFetch(kNewest, tag ? @{@"If-None-Match" : tag} : nil, YES, ^(NSHTTPURLResponse *response, NSData *data) {
        if (response.statusCode != 200) return;
        NSInteger number = Number(data);
        if (number <= running) return;
        NSError *error = nil;
        NSString *newTag = [response valueForHTTPHeaderField:@"Etag"];
        if (![data writeToURL:Kept() options:NSDataWritingAtomic error:&error] ||
            (newTag && ![newTag writeToURL:KeptTag() atomically:YES encoding:NSUTF8StringEncoding error:&error])) {
            NSLog(@"[Celeste] the new script is not kept: %@", error);
            Forget();
            return;
        }
        NSLog(@"[Celeste] script %ld is for the next start", (long)number);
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

    NSData *script = Shipped(), *kept = [NSData dataWithContentsOfURL:Kept()];
    if (kept) {
        if (starts < 3 && Number(kept) > Number(script)) script = kept;
        else Forget();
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
    if (!Evaluate(runtime, script, "celeste") && script == kept) Forget();
    NSLog(@"[Celeste] script %ld ran, the site is %s", (long)number, CelesteSite());

    dispatch_after(dispatch_time(DISPATCH_TIME_NOW, 5 * NSEC_PER_SEC), dispatch_get_global_queue(QOS_CLASS_UTILITY, 0), ^{
        FetchNewest(number);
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
