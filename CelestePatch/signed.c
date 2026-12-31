#include "signed.h"

#include <stdlib.h>
#include <string.h>
#ifdef __APPLE__
#include <CommonCrypto/CommonDigest.h>
#define SHA256_CTX CC_SHA256_CTX
#define SHA512_CTX CC_SHA512_CTX
#define SHA256(data, size, out) CC_SHA256(data, (CC_LONG)(size), out)
#define SHA512_Init CC_SHA512_Init
#define SHA512_Update(ctx, data, size) CC_SHA512_Update(ctx, data, (CC_LONG)(size))
#define SHA512_Final CC_SHA512_Final
#else
#define OPENSSL_SUPPRESS_DEPRECATED
#include <openssl/sha.h>
#endif

// the check of ed25519 as TweetNaCl 20140427 writes it (public domain, Bernstein, van Gastel, Janssen, Lange, Schwabe, Smetsers):
// iOS gives it to Swift alone
typedef int64_t gf[16];
static const gf gf0, gf1 = {1},
    D = {0x78a3, 0x1359, 0x4dca, 0x75eb, 0xd8ab, 0x4141, 0x0a4d, 0x0070, 0xe898, 0x7779, 0x4079, 0x8cc7, 0xfe73, 0x2b6f, 0x6cee, 0x5203},
    D2 = {0xf159, 0x26b2, 0x9b94, 0xebd6, 0xb156, 0x8283, 0x149a, 0x00e0, 0xd130, 0xeef3, 0x80f2, 0x198e, 0xfce7, 0x56df, 0xd9dc, 0x2406},
    X = {0xd51a, 0x8f25, 0x2d60, 0xc956, 0xa7b2, 0x9525, 0xc760, 0x692c, 0xdc5c, 0xfdd6, 0xe231, 0xc0a4, 0x53fe, 0xcd6e, 0x36d3, 0x2169},
    Y = {0x6658, 0x6666, 0x6666, 0x6666, 0x6666, 0x6666, 0x6666, 0x6666, 0x6666, 0x6666, 0x6666, 0x6666, 0x6666, 0x6666, 0x6666, 0x6666},
    I = {0xa0b0, 0x4a0e, 0x1b27, 0xc4ee, 0xe478, 0xad2f, 0x1806, 0x2f43, 0xd7a7, 0x3dfb, 0x0099, 0x2b4d, 0xdf0b, 0x4fc1, 0x2480, 0x2b83};

static void set(gf r, const gf a) { memcpy(r, a, sizeof(gf)); }

static void carry(gf o) {
    for (int i = 0; i < 16; i++) {
        o[i] += 1LL << 16;
        int64_t c = o[i] >> 16;
        o[(i + 1) * (i < 15)] += c - 1 + 37 * (c - 1) * (i == 15);
        o[i] -= c * 65536;
    }
}

static void swap_if(gf p, gf q, int b) {
    for (int i = 0; i < 16; i++) {
        int64_t t = -(int64_t)b & (p[i] ^ q[i]);
        p[i] ^= t;
        q[i] ^= t;
    }
}

static void pack(uint8_t *o, const gf n) {
    gf m, t;
    set(t, n);
    carry(t), carry(t), carry(t);
    for (int j = 0; j < 2; j++) {
        m[0] = t[0] - 0xffed;
        for (int i = 1; i < 15; i++) {
            m[i] = t[i] - 0xffff - ((m[i - 1] >> 16) & 1);
            m[i - 1] &= 0xffff;
        }
        m[15] = t[15] - 0x7fff - ((m[14] >> 16) & 1);
        int b = (m[15] >> 16) & 1;
        m[14] &= 0xffff;
        swap_if(t, m, 1 - b);
    }
    for (int i = 0; i < 16; i++) {
        o[2 * i] = t[i] & 0xff;
        o[2 * i + 1] = (t[i] >> 8) & 0xff;
    }
}

static bool differ(const gf a, const gf b) {
    uint8_t c[32], d[32];
    pack(c, a), pack(d, b);
    return memcmp(c, d, 32) != 0;
}

static int odd(const gf a) {
    uint8_t d[32];
    pack(d, a);
    return d[0] & 1;
}

static void add(gf o, const gf a, const gf b) { for (int i = 0; i < 16; i++) o[i] = a[i] + b[i]; }
static void sub(gf o, const gf a, const gf b) { for (int i = 0; i < 16; i++) o[i] = a[i] - b[i]; }

static void mul(gf o, const gf a, const gf b) {
    int64_t t[31] = {0};
    for (int i = 0; i < 16; i++) for (int j = 0; j < 16; j++) t[i + j] += a[i] * b[j];
    for (int i = 0; i < 15; i++) t[i] += 38 * t[i + 16];
    memcpy(o, t, sizeof(gf));
    carry(o), carry(o);
}

static void invert(gf o, const gf i) {
    gf c;
    set(c, i);
    for (int a = 253; a >= 0; a--) {
        mul(c, c, c);
        if (a != 2 && a != 4) mul(c, c, i);
    }
    set(o, c);
}

static void pow2523(gf o, const gf i) {
    gf c;
    set(c, i);
    for (int a = 250; a >= 0; a--) {
        mul(c, c, c);
        if (a != 1) mul(c, c, i);
    }
    set(o, c);
}

static void plus(gf p[4], gf q[4]) {
    gf a, b, c, d, t, e, f, g, h;
    sub(a, p[1], p[0]), sub(t, q[1], q[0]), mul(a, a, t);
    add(b, p[0], p[1]), add(t, q[0], q[1]), mul(b, b, t);
    mul(c, p[3], q[3]), mul(c, c, D2);
    mul(d, p[2], q[2]), add(d, d, d);
    sub(e, b, a), sub(f, d, c), add(g, d, c), add(h, b, a);
    mul(p[0], e, f), mul(p[1], h, g), mul(p[2], g, f), mul(p[3], e, h);
}

static void times(gf p[4], gf q[4], const uint8_t *s) {
    set(p[0], gf0), set(p[1], gf1), set(p[2], gf1), set(p[3], gf0);
    for (int i = 255; i >= 0; i--) {
        int b = (s[i / 8] >> (i & 7)) & 1;
        for (int n = 0; n < 4; n++) swap_if(p[n], q[n], b);
        plus(q, p);
        plus(p, p);
        for (int n = 0; n < 4; n++) swap_if(p[n], q[n], b);
    }
}

static const int64_t L[32] = {0xed, 0xd3, 0xf5, 0x5c, 0x1a, 0x63, 0x12, 0x58, 0xd6, 0x9c, 0xf7, 0xa2, 0xde, 0xf9, 0xde, 0x14, [31] = 0x10};

static void mod_l(uint8_t r[32], const uint8_t h[64]) {
    int64_t x[64], c;
    for (int i = 0; i < 64; i++) x[i] = h[i];
    for (int i = 63; i >= 32; i--) {
        int j;
        c = 0;
        for (j = i - 32; j < i - 12; j++) {
            x[j] += c - 16 * x[i] * L[j - (i - 32)];
            c = (x[j] + 128) >> 8;
            x[j] -= c * 256;
        }
        x[j] += c;
        x[i] = 0;
    }
    c = 0;
    for (int j = 0; j < 32; j++) {
        x[j] += c - (x[31] >> 4) * L[j];
        c = x[j] >> 8;
        x[j] &= 255;
    }
    for (int j = 0; j < 32; j++) x[j] -= c * L[j];
    for (int i = 0; i < 32; i++) {
        x[i + 1] += x[i] >> 8;
        r[i] = x[i] & 255;
    }
}

// the point of the key, its x negated
static bool unpack_minus(gf r[4], const uint8_t p[32]) {
    gf t, chk, num, den, den2, den4, den6;
    set(r[2], gf1);
    for (int i = 0; i < 16; i++) r[1][i] = p[2 * i] + ((int64_t)p[2 * i + 1] << 8);
    r[1][15] &= 0x7fff;
    mul(num, r[1], r[1]), mul(den, num, D), sub(num, num, r[2]), add(den, r[2], den);
    mul(den2, den, den), mul(den4, den2, den2), mul(den6, den4, den2);
    mul(t, den6, num), mul(t, t, den);
    pow2523(t, t);
    mul(t, t, num), mul(t, t, den), mul(t, t, den), mul(r[0], t, den);
    mul(chk, r[0], r[0]), mul(chk, chk, den);
    if (differ(chk, num)) mul(r[0], r[0], I);
    mul(chk, r[0], r[0]), mul(chk, chk, den);
    if (differ(chk, num)) return false;
    if (odd(r[0]) == (p[31] >> 7)) sub(r[0], gf0, r[0]);
    mul(r[3], r[0], r[1]);
    return true;
}

static bool below_l(const uint8_t s[32]) {
    for (int i = 31; i >= 0; i--)
        if (s[i] != L[i]) return s[i] < L[i];
    return false;
}

bool CelesteSigned(const uint8_t key[32], const void *text, size_t length, const uint8_t signature[64]) {
    gf p[4], q[4], base[4];
    uint8_t hash[64], h[32], r[32];
    // the same signature may not be written in two ways
    if (!below_l(signature + 32) || !unpack_minus(q, key)) return false;
    SHA512_CTX sha;
    SHA512_Init(&sha);
    SHA512_Update(&sha, signature, 32);
    SHA512_Update(&sha, key, 32);
    SHA512_Update(&sha, text, length);
    SHA512_Final(hash, &sha);
    mod_l(h, hash);
    times(p, q, h);
    set(base[0], X), set(base[1], Y), set(base[2], gf1), mul(base[3], X, Y);
    times(q, base, signature + 32);
    plus(p, q);
    gf z, x, y;
    invert(z, p[2]);
    mul(x, p[0], z), mul(y, p[1], z);
    pack(r, y);
    r[31] ^= odd(x) << 7;
    return memcmp(r, signature, 32) == 0;
}

static bool unhex(const char *text, size_t length, uint8_t *out) {
    for (size_t i = 0; i < length; i++) {
        int value = 0;
        for (int k = 0; k < 2; k++) {
            char c = text[2 * i + k];
            if (c >= '0' && c <= '9') value = value * 16 + c - '0';
            else if (c >= 'a' && c <= 'f') value = value * 16 + c - 'a' + 10;
            else return false;
        }
        out[i] = value;
    }
    return true;
}

// a list is an object of texts, whole numbers, objects and rows; a text of ours has no escape
typedef struct {
    const char *at, *end;
} Reader;
typedef struct {
    const char *text;
    size_t length;
} Word;

static char next(Reader *r) {
    while (r->at < r->end && (*r->at == ' ' || *r->at == '\n' || *r->at == '\r' || *r->at == '\t')) r->at++;
    return r->at < r->end ? *r->at : 0;
}
static bool take(Reader *r, char c) { return next(r) == c && r->at++; }

static bool word(Reader *r, Word *out) {
    if (!take(r, '"')) return false;
    out->text = r->at;
    while (r->at < r->end && *r->at != '"' && *r->at != '\\') r->at++;
    out->length = r->at - out->text;
    return r->at < r->end && *r->at++ == '"';
}
static bool is(Word w, const char *text) { return w.length == strlen(text) && memcmp(w.text, text, w.length) == 0; }

static bool whole(Reader *r, int64_t *out) {
    *out = 0;
    if (next(r) < '0' || *r->at > '9') return false;
    while (r->at < r->end && *r->at >= '0' && *r->at <= '9') {
        if (*out > INT64_MAX / 10 - 1) return false;
        *out = *out * 10 + (*r->at++ - '0');
    }
    return true;
}

static bool skip(Reader *r, int depth) {
    Word w;
    int64_t n;
    char c = next(r);
    if (c == '"') return word(r, &w);
    if (c != '{' && c != '[') return whole(r, &n);
    char end = c == '{' ? '}' : ']';
    if (depth > 8) return false;
    r->at++;
    if (take(r, end)) return true;
    do {
        if (c == '{' && (!word(r, &w) || !take(r, ':'))) return false;
        if (!skip(r, depth + 1)) return false;
    } while (take(r, ','));
    return take(r, end);
}

static bool one_file(Reader *r, const char *file, CelesteEntry *entry, bool *found) {
    CelesteEntry read = *entry;
    Word name, value;
    bool named = false, sized = false, summed = false, numbered = false;
    if (!take(r, '{')) return false;
    do {
        if (!word(r, &name) || !take(r, ':')) return false;
        if (is(name, "name")) {
            if (!word(r, &value)) return false;
            named = is(value, file);
        } else if (is(name, "size")) {
            if (!(sized = whole(r, &read.size))) return false;
        } else if (is(name, "number")) {
            if (!(numbered = whole(r, &read.number))) return false;
        } else if (is(name, "sha256")) {
            if (!word(r, &value) || value.length != 64 || !(summed = unhex(value.text, 32, read.sha256))) return false;
        } else if (!skip(r, 0)) return false;
    } while (take(r, ','));
    if (named && sized && summed && numbered && !*found) {
        *entry = read;
        *found = true;
    }
    return take(r, '}');
}

static bool is_version(Word w) {
    int dots = 0;
    if (w.length > 32) return false;
    for (size_t i = 0; i < w.length; i++) {
        bool digit = w.text[i] >= '0' && w.text[i] <= '9';
        if (!digit && (w.text[i] != '.' || i == 0 || i + 1 == w.length || w.text[i - 1] == '.')) return false;
        dots += !digit;
    }
    return dots == 2;
}

const char *CelesteReadList(const void *list, size_t length, const char *signature, const char *product, const char *file,
                            const char *const *keys, int count, CelesteEntry *entry) {
    uint8_t sign[64], key[32];
    size_t signs = strlen(signature);
    while (signs && (signature[signs - 1] == '\n' || signature[signs - 1] == '\r')) signs--;
    if (signs != 128 || !unhex(signature, 64, sign)) return "the list has no signature";
    memset(entry, 0, sizeof *entry);
    entry->rank = -1;
    for (int i = 0; i < count && entry->rank < 0; i++)
        if (strlen(keys[i]) == 64 && unhex(keys[i], 32, key) && CelesteSigned(key, list, length, sign)) entry->rank = i;
    if (entry->rank < 0) return "the list is not signed by Celeste";

    Reader r = {list, (const char *)list + length};
    Word name, value;
    bool ours = false, versioned = false, found = false;
    const char *torn = "the list can not be read";
    if (!take(&r, '{')) return torn;
    do {
        if (!word(&r, &name) || !take(&r, ':')) return torn;
        if (is(name, "product")) {
            if (!word(&r, &value)) return torn;
            ours = is(value, product);
        } else if (is(name, "version")) {
            if (!word(&r, &value) || !is_version(value)) return torn;
            memcpy(entry->version, value.text, value.length);
            versioned = true;
        } else if (is(name, "files")) {
            if (!take(&r, '[')) return torn;
            do {
                if (!one_file(&r, file, entry, &found)) return torn;
            } while (take(&r, ','));
            if (!take(&r, ']')) return torn;
        } else if (!skip(&r, 0)) return torn;
    } while (take(&r, ','));
    if (!take(&r, '}') || next(&r)) return torn;
    if (!ours) return "the list is for another product";
    if (!versioned || !found) return "the list does not name the file";
    return NULL;
}

bool CelesteIsAbove(const CelesteEntry *entry, int rank, int64_t number) {
    return entry->rank != rank ? entry->rank > rank : entry->number > number;
}

bool CelesteIsWhole(const CelesteEntry *entry, const void *body, size_t length) {
    uint8_t sum[32];
    if (length != (uint64_t)entry->size) return false;
    SHA256(body, length, sum);
    return memcmp(sum, entry->sha256, 32) == 0;
}
