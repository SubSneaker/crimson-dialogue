// Live observations in re/inv/bounty. A named bounty being transported is
// distinct from an active notice, a nearby NPC, and proof of being alive.
static bool NamedBounty(uint32_t id)
{
    // Base-game CharacterInfo keys with both a Criminal record and a named
    // Bounty Notice. Excludes the monster/boss notices and unrelated criminals.
    static const uint32_t ids[] = {
        1000722, 1001229, 1001230, 1001231, 1001232, 1001234, 1001235, 1001236,
        1001476, 1001873, 1001875, 1001876, 1001877, 1001880, 1001881, 1001882,
        1001883, 1001884, 1001885, 1001886, 1001887, 1001890, 1001891, 1001894,
        1001895, 1001896, 1001897, 1001898, 1001899, 1001901, 1001903, 1001904,
        1001905, 1001906, 1001907, 1001909, 1001910, 1001913, 1001914, 1001915,
        1001919, 1001920, 1001922, 1001955, 1001956, 1002434, 1002894, 1003053,
        1003054, 1003055, 1003056, 1003057, 1003058, 1003059, 1003060, 1003115
    };
    return std::binary_search(std::begin(ids), std::end(ids), id);
}

static bool BountyInWorld(uintptr_t actor)
{
    uint8_t a = 0, b = 0;
    return actor && FRd(actor + layout::kActInWorldA, a) && a && FRd(actor + layout::kActInWorldB, b) && b;
}

// Traverse the carrier's children, then verify the reverse link. A rider
// also has link 4, so a mount must actually list the target as its cargo.
static BountyCarry BountyOn(uintptr_t carrier, uint32_t carrierKey, uintptr_t table, const float me[3], bool mount)
{
    if (!carrierKey || !BountyInWorld(carrier) || FRd32(carrier + 0x60) != carrierKey) return {};
    const uintptr_t cargo = mount ? PartOf(carrier, 0x48, g_base + 0x5ba2310) : 0;
    const uint32_t loaded = cargo ? FRd32(cargo + 0x4c) : 0;
    if (mount && !loaded) return {};
    const uintptr_t tree = PartOf(carrier, 0x1b8, g_base + 0x5b696d8);
    if (!tree) return {};
    const uint32_t count = FRd32(tree + 0x28);
    uint32_t children[64];
    if (!count || count > 64 || !FReadMem(FRdPtr(tree + 0x20), children, count * 4)) return {};
    for (uint32_t i = 0; i < count; ++i)
    {
        const uint32_t key = children[i];
        if (!key || (mount && key != loaded)) continue;
        const uintptr_t actor = FindActorByKey(key);
        if (!BountyInWorld(actor) || FRd32(actor + 0x60) != key) continue;
        const uintptr_t link = PartOf(actor, 0x1b8, g_base + 0x5b696d8);
        uint8_t type = 0;
        if (!link || !FRd(link + 0x18, type) || type != (mount ? 4 : 2) || FRd32(link + 0x1c) != carrierKey) continue;
        const uintptr_t status = PartOf(actor, g_sense.acStatusSlot, g_sense.vtStatusPart);
        uint16_t index = 0;
        uint32_t id = 0;
        float pos[3];
        if (status && FRd(status + g_sense.acIndex, index) && InfoKeyByIndex(table, index, &id) && NamedBounty(id) &&
            XformPosition(actor, pos)) return {key, carrierKey, Distance3(me, pos)};
    }
    return {};
}

static void ReadBounties(Situation& s)
{
    const SenseApi& a = g_sense;
    if (!a.bounty || !s.steeredKey) return;
    float me[3];
    const uintptr_t table = FRdPtr(a.acInfoGlobal);
    if (!IsPtr(table) || FRdPtr(table) != g_base + 0x5ed0be0 || !XformPosition(s.steered, me)) return;
    s.onBack = BountyOn(s.steered, s.steeredKey, table, me, false);
    // A horse can still be carrying the prisoner after its rider dismounts.
    const uintptr_t clan = PartOf(s.mainChar, a.acClanSlot, a.vtClanPart);
    if (!clan) return;
    const uint32_t count = FRd32(clan + 0x20);
    const uintptr_t list = FRdPtr(clan + 0x18);
    if (!IsPtr(list) || count > 2048) return;
    const uint32_t mainKey = FRd32(s.mainChar + 0x60);
    for (uint32_t i = 0; i < count; ++i)
    {
        const uintptr_t entry = FRdPtr(list + 8*i);
        if (!IsPtr(entry)) continue;
        const uint32_t key = FRd32(entry + 0x50);
        if (!key || key == s.steeredKey) continue;
        const uintptr_t actor = FindActorByKey(key);
        const uintptr_t merc = actor ? PartOf(actor, a.acMercSlot, a.vtMercPart) : 0;
        if (!merc) continue;
        const uint32_t owner = FRd32(merc + a.acOwner);
        uint64_t number = 0, expected = 0;
        if (!owner || (owner != mainKey && owner != s.steeredKey) || !FRd(merc + 0x20, number) || number == UINT64_MAX ||
            !FRd(entry + 0x28, expected) || expected != number) continue;
        const BountyCarry b = BountyOn(actor, key, table, me, true);
        if (b.key && (!s.onMount.key || b.distance < s.onMount.distance)) s.onMount = b;
    }
}
