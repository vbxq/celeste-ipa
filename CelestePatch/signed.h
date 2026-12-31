#pragma once
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

// one file of a release, read in a list that a key of ours has signed
typedef struct {
    char version[36];
    int rank;  // the place of the key: a later one outranks the first
    int64_t size, number;
    uint8_t sha256[32];
} CelesteEntry;

bool CelesteSigned(const uint8_t key[32], const void *text, size_t length, const uint8_t signature[64]);

// NULL when the entry was read, else what is wrong with the list
const char *CelesteReadList(const void *list, size_t length, const char *signature, const char *product, const char *file,
                            const char *const *keys, int count, CelesteEntry *entry);
bool CelesteIsAbove(const CelesteEntry *entry, int rank, int64_t number);
bool CelesteIsWhole(const CelesteEntry *entry, const void *body, size_t length);

#ifdef __cplusplus
}
#endif
