IPHONEOS_SDK ?= $(HOME)/theos/sdks/iPhoneOS16.5.sdk
IPHONEOS_DEPLOYMENT_TARGET ?= 16.0
ARCH ?= arm64

CC      := clang
FLAGS   := --target=$(ARCH)-apple-ios$(IPHONEOS_DEPLOYMENT_TARGET) \
           -isysroot $(IPHONEOS_SDK) \
           -Wall -Wextra -Wno-unused-parameter -Werror -Os -Iobj
OBJC    := -fobjc-arc
CXX     := -std=c++20 -stdlib=libc++

LDFLAGS := -shared -dynamiclib -fuse-ld=lld \
           -framework Foundation -framework UIKit -lc++ -lobjc \
           -install_name @rpath/CelestePatch.dylib

HEADERS := address.h Celeste.h signed.h obj/keys.h
OBJ     := obj/address.o obj/signed.o obj/Site.o obj/Patch.o obj/Script.o
DYLIB   := CelestePatch.dylib

.PHONY: all clean
all: $(DYLIB)

$(DYLIB): $(OBJ)
	$(CC) $(FLAGS) $(LDFLAGS) -o $@ $^
	@echo "built $@ ($$(stat -c '%s' $@) bytes, arch $(ARCH))"

obj/%.o: %.c $(HEADERS) | obj
	$(CC) $(FLAGS) -c -o $@ $<
obj/%.o: %.m $(HEADERS) | obj
	$(CC) $(FLAGS) $(OBJC) -c -o $@ $<
obj/%.o: %.mm $(HEADERS) | obj
	$(CC) $(FLAGS) $(OBJC) $(CXX) -c -o $@ $<

# the public halves of the keys that sign our releases, the later one outranks the first
obj/keys.h: ../signed/keys.txt | obj
	sed 's/.*/"&",/; 1s/^/#define CELESTE_KEYS /; $$!s/$$/ \\/' $< > $@

obj:
	@test -d "$(IPHONEOS_SDK)" || { echo "missing SDK: $(IPHONEOS_SDK)"; exit 1; }
	mkdir -p obj

clean:
	$(RM) $(DYLIB) $(OBJ)
