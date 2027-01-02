// cc -Wall -Wextra -Werror tests/address_test.c CelestePatch/address.c -o /tmp/address_test && /tmp/address_test
#include "../CelestePatch/address.h"

#include <stdio.h>
#include <string.h>

typedef CelesteAnswer (*Ask)(const char *, const char *, char *, size_t);
static CelesteAnswer Link(const char *url, const char *site, char *out, size_t room) {
    (void)site;
    return CelesteLinkForApp(url, out, room);
}

static int failed, played;
static void Is(Ask ask, const char *from, const char *want) {
    char out[2048];
    CelesteAnswer a = ask(from, "celeste.gg", out, sizeof out);
    const char *got = a == CELESTE_REFUSED ? "refused" : a == CELESTE_CHANGED ? out : "as it is";
    played++;
    if (strcmp(got, want) != 0) {
        failed++;
        printf("FAIL %s\n  want %s\n  got  %s\n", from, want, got);
    }
}

int main(void) {
    // the api, the gateway
    Is(CelesteAddress, "https://discord.com/api/v9/users/@me?x=1#y", "https://celeste.gg/api/v9/users/@me?x=1#y");
    Is(CelesteAddress, "HTTPS://Discord.com/api", "HTTPS://celeste.gg/api");
    Is(CelesteAddress, "https://alpha.celeste.gg/api/v9/gateway", "https://celeste.gg/api/v9/gateway");
    Is(CelesteAddress, "https://celeste.gg/api/v9/gateway", "as it is");
    Is(CelesteAddress, "https://discord.com", "https://celeste.gg");
    Is(CelesteAddress, "wss://gateway.discord.gg/?v=9", "wss://alpha-gateway.celeste.gg/?v=9");
    Is(CelesteAddress, "wss://gateway-fr-1.celeste.gg/?v=9", "as it is");
    Is(CelesteAddress, "wss://remote-auth-gateway.discord.gg/?v=2", "wss://remote-auth-gateway.celeste.gg/?v=2");
    Is(CelesteAddress, "https://status.discord.com/api/v2/incidents/unresolved.json", "https://status.celeste.gg/api/v2/incidents/unresolved.json");
    // whole names only
    Is(CelesteAddress, "https://support.discord.com/hc/en-us", "as it is");
    Is(CelesteAddress, "https://notdiscord.com/", "as it is");
    Is(CelesteAddress, "https://example.com/?u=https://discord.com/api", "as it is");
    Is(CelesteAddress, "https://discord.com.example.org/", "as it is");
    Is(CelesteAddress, "file:///var/discord.com/api", "as it is");
    Is(CelesteAddress, "https://discord.com/ra/abc", "as it is");
    // discord's own files are at our media host, whichever cdn's name they are asked at
    Is(CelesteAddress, "https://cdn.discordapp.com/avatar-decoration-presets/a_1.png?size=96", "https://media.celeste.gg/avatar-decoration-presets/a_1.png?size=96");
    Is(CelesteAddress, "https://cdn.celeste.gg/assets/content/05e7.mp3", "https://media.celeste.gg/assets/content/05e7.mp3");
    Is(CelesteAddress, "https://cdn.discordapp.com/detectables/games-v1.json", "https://media.celeste.gg/detectables/games-v1.json");
    Is(CelesteAddress, "https://cdn.discordapp.com/bad-domains/hashes.json", "https://media.celeste.gg/bad-domains/hashes.json");
    Is(CelesteAddress, "https://cdn.discordapp.com/embed/avatars/0.png", "https://media.celeste.gg/embed/avatars/0.png");
    Is(CelesteAddress, "https://cdn.discordapp.com/media/v1/collectibles-shop/1/animated", "https://media.celeste.gg/media/v1/collectibles-shop/1/animated");
    Is(CelesteAddress, "https://cdn.discordapp.com/app-icons/12/ab.png", "https://media.celeste.gg/app-icons/12/ab.png");
    Is(CelesteAddress, "https://cdn.discordapp.com/app-icons/12/c_ab.png", "https://cdn.celeste.gg/app-icons/12/c_ab.png");
    Is(CelesteAddress, "https://cdn.celeste.gg/app-icons/12/c_ab.png", "as it is");
    Is(CelesteAddress, "https://media.discordapp.net/stickers/1.png", "https://media.celeste.gg/stickers/1.png");
    // the rest of the cdn is ours, no family is left to discord
    Is(CelesteAddress, "https://cdn.discordapp.com/avatars/1/a.png", "https://cdn.celeste.gg/avatars/1/a.png");
    Is(CelesteAddress, "https://cdn.discord.com/badge-icons/a.png", "https://cdn.celeste.gg/badge-icons/a.png");
    Is(CelesteAddress, "https://cdn.discordapp.com/quests/1/a.png", "https://cdn.celeste.gg/quests/1/a.png");
    Is(CelesteAddress, "https://cdn.discordapp.com/changelogs/config_0.json", "https://cdn.celeste.gg/changelogs/config_0.json");
    Is(CelesteAddress, "https://cdn.discordapp.com/clyde-ai/a.png", "refused");
    Is(CelesteAddress, "https://cdn.celeste.gg/hot-spots/a.json", "refused");
    Is(CelesteAddress, "https://cdn.discordapp.com/", "as it is");
    // what somebody put at discord is only there
    Is(CelesteAddress, "https://cdn.discordapp.com/attachments/1/2/a.png", "as it is");
    Is(CelesteAddress, "https://cdn.celeste.gg/attachments/1/2/a.png", "as it is");
    Is(CelesteAddress, "https://media.discordapp.net/external/Tv-D/https/i.ytimg.com/vi/a/hq720.jpg?width=400", "as it is");
    // the picture of an activity, as the script gives it: its signature stays whole
    Is(CelesteAddress, "https://media.celeste.gg/external/12c0/https/i.ytimg.com/vi/a/hq720.jpg?ex=6b397360&is=6b3821e0&hm=89e6", "as it is");
    // trackers, crash reports, discord's updates
    Is(CelesteAddress, "https://xrmlnp.launches.appsflyersdk.com/api/v6.1/iosevent", "refused");
    Is(CelesteAddress, "https://o64374.ingest.sentry.io/api/230973/envelope/", "refused");
    Is(CelesteAddress, "https://06e0@discord.com/error-reporting-proxy/ios/230973", "refused");
    Is(CelesteAddress, "https://discord.com/ios/359.0/manifest.json", "refused");
    Is(CelesteAddress, "https:/discord.com/ios/359.0/manifest.json", "refused");
    // links given to the app
    Is(Link, "celeste://abc", "https://celeste.gg/abc");
    Is(Link, "celeste://invite/abc", "https://celeste.gg/abc");
    Is(Link, "celeste://-/channels/1/2/3", "https://discord.com/channels/1/2/3");
    Is(Link, "https://alpha.celeste.gg/invite/abc?event=1", "https://celeste.gg/abc?event=1");
    Is(Link, "https://celeste.gg/channels/@me/1", "https://discord.com/channels/@me/1");
    Is(Link, "https://celeste.gg/", "as it is");
    Is(Link, "celeste://", "as it is");
    Is(Link, "https://example.com/abc", "as it is");
    // what is copied
    Is(CelesteOwnLink, "https://discord.com/channels/1/2/3", "https://celeste.gg/channels/1/2/3");
    Is(CelesteOwnLink, "look at https://discord.com/channels/1/2/3", "as it is");
    Is(CelesteOwnLink, "https://discord.com/channels/1/2/3 look", "as it is");
    Is(CelesteOwnLink, "https://discord.com/blog/x", "as it is");
    printf("%d of %d\n", played - failed, played);
    return failed != 0;
}
