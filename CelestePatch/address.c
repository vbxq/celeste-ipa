#include "address.h"

#include <stdbool.h>
#include <stdio.h>
#include <string.h>
#include <strings.h>

typedef struct {
    const char *scheme, *host, *path;  // path runs to the end: path, query, fragment
    size_t schemeLen, hostLen;
    const char *user;  // from after "//" to the host, with its "@"
    size_t userLen;
} Parts;

static bool Split(const char *url, Parts *p) {
    const char *mark = strstr(url, "://");
    if (!mark) return false;
    p->scheme = url;
    p->schemeLen = (size_t)(mark - url);
    const char *start = mark + 3;
    size_t whole = strcspn(start, "/?#");
    const char *at = memchr(start, '@', whole);
    p->user = start;
    p->userLen = at ? (size_t)(at + 1 - start) : 0;
    p->host = start + p->userLen;
    p->hostLen = whole - p->userLen;
    p->path = start + whole;
    return p->hostLen > 0;
}

static bool Is(const char *s, size_t n, const char *word) {
    return strlen(word) == n && strncasecmp(s, word, n) == 0;
}

static bool In(const char *s, size_t n, const char *const *list) {
    for (; *list; list++)
        if (Is(s, n, *list)) return true;
    return false;
}

static bool Under(const char *s, size_t n, const char *domain) {
    size_t d = strlen(domain);
    return Is(s, n, domain) || (n > d && s[n - d - 1] == '.' && strncasecmp(s + n - d, domain, d) == 0);
}

static bool Begins(const char *path, const char *const *list) {
    for (; *list; list++)
        if (strncmp(path, *list, strlen(*list)) == 0) return true;
    return false;
}

static CelesteAnswer Put(const Parts *p, const char *host, char *out, size_t room) {
    if (p->userLen == 0 && Is(p->host, p->hostLen, host)) return CELESTE_AS_IT_IS;
    int n = snprintf(out, room, "%.*s://%s%s", (int)p->schemeLen, p->scheme, host, p->path);
    return n > 0 && (size_t)n < room ? CELESTE_CHANGED : CELESTE_AS_IT_IS;
}

static const char *const kSite[] = {
    "discord.com", "ptb.discord.com", "canary.discord.com", "www.discord.com", "discordapp.com", "www.discordapp.com",
    "ptb.discordapp.com", "canary.discordapp.com", "discord.gg", CELESTE_NAME, CELESTE_FORMER, NULL,
};
static const char *const kCdn[] = {"cdn.discordapp.com", "cdn.discord.com", NULL};
static const char *const kMedia[] = {"media.discordapp.net", "images.discordapp.net", NULL};
static const char *const kTrackers[] = {"appsflyersdk.com", "appsflyer.com", "sentry.io", NULL};

// discord's own files: our media host keeps them at the paths of discord's cdn
static const char *const kCatalogue[] = {
    "/app-assets/", "/app-icons/", "/assets/", "/avatar-decoration-presets/",
    "/bad-domains/", "/detectables/", "/embed/", "/media/", NULL,
};
// our cdn still leads these four to discord
static const char *const kNowhere[] = {
    "/clyde-ai/", "/hot-spots/", "/build_overrides/", "/streamer-mode-blocked-words/", NULL,
};
// what somebody put at discord is only there
static const char *const kOfSomebody[] = {"/attachments/", "/ephemeral-attachments/", "/external/", NULL};

// the picture of an application made on celeste is an upload: it stays at our cdn
static bool OwnApplication(const char *path) {
    static const char kIcons[] = "/app-icons/";
    if (strncmp(path, kIcons, sizeof kIcons - 1) != 0) return false;
    path += sizeof kIcons - 1;
    size_t digits = strspn(path, "0123456789");
    return digits && strncmp(path + digits, "/c_", 3) == 0;
}

CelesteAnswer CelesteAddress(const char *url, const char *site, char *out, size_t room) {
    // the updater joins its address as a file path, which may leave https:/discord.com/ios/
    if (strncasecmp(url, "https:/discord.com/ios/", 23) == 0) return CELESTE_REFUSED;

    Parts p;
    if (!Split(url, &p)) return CELESTE_AS_IT_IS;
    static const char *const kSchemes[] = {"https", "http", "wss", "ws", NULL};
    if (!In(p.scheme, p.schemeLen, kSchemes)) return CELESTE_AS_IT_IS;

    for (const char *const *t = kTrackers; *t; t++)
        if (Under(p.host, p.hostLen, *t)) return CELESTE_REFUSED;

    if (In(p.host, p.hostLen, kSite)) {
        // the code shown by a computer that signs in is read as it is written
        if (strncmp(p.path, "/ra/", 4) == 0) return CELESTE_AS_IT_IS;
        // discord's updates of the app's program, and its crash reports
        static const char *const kNever[] = {"/ios/", "/error-reporting-proxy/", NULL};
        if (Begins(p.path, kNever)) return CELESTE_REFUSED;
        return Put(&p, site, out, room);
    }

    bool cdn = In(p.host, p.hostLen, kCdn), media = In(p.host, p.hostLen, kMedia);
    if (cdn || media || Is(p.host, p.hostLen, "cdn.celeste.gg")) {
        if (p.path[0] == 0 || strcmp(p.path, "/") == 0) return CELESTE_AS_IT_IS;
        if ((cdn || media) && Begins(p.path, kOfSomebody)) return CELESTE_AS_IT_IS;
        if (Begins(p.path, kNowhere)) return CELESTE_REFUSED;
        if (media || (Begins(p.path, kCatalogue) && !OwnApplication(p.path))) return Put(&p, "media.celeste.gg", out, room);
        return Put(&p, "cdn.celeste.gg", out, room);
    }
    if (Is(p.host, p.hostLen, "status.discord.com")) return Put(&p, "status.celeste.gg", out, room);
    if (Is(p.host, p.hostLen, "gateway.discord.gg")) return Put(&p, "alpha-gateway.celeste.gg", out, room);
    if (Is(p.host, p.hostLen, "remote-auth-gateway.discord.gg")) return Put(&p, "remote-auth-gateway.celeste.gg", out, room);
    return CELESTE_AS_IT_IS;
}

static bool Word(const char *path, size_t n, const char *const *list) {
    return n && In(path, n, list);
}

CelesteAnswer CelesteLinkForApp(const char *url, char *out, size_t room) {
    static const char *const kHosts[] = {CELESTE_NAME, "www.celeste.gg", CELESTE_FORMER, NULL};
    static const char *const kInside[] = {
        "channels", "template", "events", "users", "gifts", "login", "ra", "oauth2", "activities",
        "settings", "shop", "quests", "verify", "reset", "connections", NULL,
    };
    Parts p;
    const char *path;
    if (strncasecmp(url, "celeste:", 8) == 0) {
        // celeste://CODE, celeste://invite/CODE, celeste://-/channels/..
        path = url + 8;
        while (*path == '/') path++;
        if (path[0] == '-' && path[1] == '/') path += 2;
    } else {
        if (!Split(url, &p) || !In(p.host, p.hostLen, kHosts)) return CELESTE_AS_IT_IS;
        path = p.path;
        while (*path == '/') path++;
    }
    size_t first = strcspn(path, "/?#");
    if (!first) return CELESTE_AS_IT_IS;
    int n;
    if (Is(path, first, "invite") && path[first] == '/' && path[first + 1]) {
        n = snprintf(out, room, "https://" CELESTE_NAME "/%s", path + first + 1);
    } else if (Word(path, first, kInside)) {
        n = snprintf(out, room, "https://discord.com/%s", path);
    } else if (path[first] != '/') {
        n = snprintf(out, room, "https://" CELESTE_NAME "/%s", path);
    } else {
        return CELESTE_AS_IT_IS;
    }
    return n > 0 && (size_t)n < room ? CELESTE_CHANGED : CELESTE_AS_IT_IS;
}

CelesteAnswer CelesteOwnLink(const char *text, const char *site, char *out, size_t room) {
    static const char *const kHosts[] = {"discord.com", "ptb.discord.com", "canary.discord.com", NULL};
    static const char *const kMade[] = {"/channels/", "/events/", "/template/", "/invite/", NULL};
    Parts p;
    if (strncmp(text, "https://", 8) != 0 || strpbrk(text, " \t\r\n")) return CELESTE_AS_IT_IS;
    if (!Split(text, &p) || p.userLen || !In(p.host, p.hostLen, kHosts) || !Begins(p.path, kMade)) return CELESTE_AS_IT_IS;
    return Put(&p, site, out, room);
}
