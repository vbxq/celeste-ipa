#import "Celeste.h"
#import "address.h"
#import <stdatomic.h>

// celeste.gg, or alpha.celeste.gg for as long as celeste.gg only leads there
static _Atomic(const char *) gSite = CELESTE_FORMER;

const char *CelesteSite(void) { return atomic_load(&gSite); }

NSURL *CelesteFolder(void) {
    static NSURL *folder;
    static dispatch_once_t once;
    dispatch_once(&once, ^{
        NSFileManager *fm = NSFileManager.defaultManager;
        NSURL *support = [fm URLsForDirectory:NSApplicationSupportDirectory inDomains:NSUserDomainMask].lastObject;
        folder = [support URLByAppendingPathComponent:@"Celeste" isDirectory:YES];
        NSError *error = nil;
        if (![fm createDirectoryAtURL:folder withIntermediateDirectories:YES attributes:nil error:&error])
            NSLog(@"[Celeste] no folder of our own: %@", error);
    });
    return folder;
}

@interface CelesteFetcher : NSObject <NSURLSessionTaskDelegate>
@property BOOL follow;
@end
@implementation CelesteFetcher
- (void)URLSession:(NSURLSession *)session
                          task:(NSURLSessionTask *)task
    willPerformHTTPRedirection:(NSHTTPURLResponse *)response
                    newRequest:(NSURLRequest *)request
             completionHandler:(void (^)(NSURLRequest *))completion {
    completion(self.follow ? request : nil);
}
@end

void CelesteFetch(NSString *address, NSDictionary<NSString *, NSString *> *headers, BOOL follow,
                  void (^done)(NSHTTPURLResponse *, NSData *)) {
    CelesteAsItIs(^{
        NSMutableURLRequest *request = [NSMutableURLRequest requestWithURL:[NSURL URLWithString:address]
                                                               cachePolicy:NSURLRequestReloadIgnoringLocalCacheData
                                                           timeoutInterval:follow ? 60 : 5];
        request.allHTTPHeaderFields = headers;
        CelesteFetcher *fetcher = [CelesteFetcher new];
        fetcher.follow = follow;
        NSURLSession *session = [NSURLSession sessionWithConfiguration:NSURLSessionConfiguration.ephemeralSessionConfiguration
                                                              delegate:fetcher
                                                         delegateQueue:nil];
        [[session dataTaskWithRequest:request
                    completionHandler:^(NSData *data, NSURLResponse *response, NSError *error) {
                        if (error) NSLog(@"[Celeste] %@ was not reached: %@", address, error.localizedDescription);
                        done([response isKindOfClass:NSHTTPURLResponse.class] ? (NSHTTPURLResponse *)response : nil, data);
                    }] resume];
        [session finishTasksAndInvalidate];
    });
}

// a redirected POST arrives as an empty GET, so the api is only asked at a name that answers by itself
void CelesteLearnSite(void) {
    NSURL *kept = [CelesteFolder() URLByAppendingPathComponent:@"site.txt"];
    NSString *was = [NSString stringWithContentsOfURL:kept encoding:NSUTF8StringEncoding error:nil];
    if ([was isEqualToString:@CELESTE_NAME]) atomic_store(&gSite, CELESTE_NAME);

    // away from the start of the app, which waits for nobody
    dispatch_async(dispatch_get_global_queue(QOS_CLASS_UTILITY, 0), ^{
        CelesteFetch(@"https://" CELESTE_NAME "/api/v9/gateway", nil, NO, ^(NSHTTPURLResponse *response, NSData *data) {
            NSInteger status = response.statusCode;
            const char *now = status >= 200 && status < 300 ? CELESTE_NAME : status >= 300 && status < 400 ? CELESTE_FORMER : NULL;
            if (!now) {
                NSLog(@"[Celeste] celeste.gg answered %ld, still at %s", (long)status, CelesteSite());
                return;
            }
            atomic_store(&gSite, now);
            NSError *error = nil;
            if (![@(now) writeToURL:kept atomically:YES encoding:NSUTF8StringEncoding error:&error])
                NSLog(@"[Celeste] the name is not kept: %@", error);
            NSLog(@"[Celeste] the site is at %s", now);
        });
    });
}
