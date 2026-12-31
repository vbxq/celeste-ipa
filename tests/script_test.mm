// Script.mm and Site.m as the app has them, on a mac: a runtime that writes down what it is given, and releases served by tests/script_test.py
#include "../CelestePatch/Script.mm"
#include <vector>

void CelesteAsItIs(void (^block)(void)) { block(); }

struct Told final : celeste::Runtime {
    std::vector<std::string> ran;
    void *castInterface(const void *) override { return nullptr; }
    celeste::Value evaluateJavaScript(const std::shared_ptr<const celeste::Buffer> &script, const std::string &name) override {
        if (name == "celeste") ran.push_back(std::string((const char *)script->data(), script->size()));
        return {};
    }
};

// one start of the app: the first line of the script that ran, then the number of the one that is kept for the next start
int main() {
    @autoreleasepool {
        Told runtime;
        CountStart(getenv("STARTS") ? atoi(getenv("STARTS")) : 0);
        RunScript(runtime);
        printf("%s\n", runtime.ran.empty() ? "none" : runtime.ran[0].substr(0, runtime.ran[0].find('\n')).c_str());
        [NSThread sleepForTimeInterval:8];
        CelesteEntry entry = {};
        NSData *list = nil;
        printf("%s\n", Kept(&entry, &list) ? [NSString stringWithFormat:@"%lld", entry.number].UTF8String : "none");
    }
    return 0;
}
