-- Blackwing Pass tier data (from BO3 sheets/battle_pass.json, Season 0: 30 tiers x 5000 XP).
-- Owner 11-28: "dont lock anything behind the battlepass": every reward is an extra, nothing in the game waits on it.
-- Every hero stays playable without the pass: the hero tiers are portrait calling cards, never unlocks.
-- Rewards are paid by scripts/zm_blackwing_battlepass.gsc (host, first spawn of every match + right away when claimed
-- in a match). That GSC keeps its own copy of the Essence amounts (level.bw_bp_ess) and perk tiers (level.bw_bp_perk):
-- change both together.
-- kind: essence = +amount starting Essence every match once claimed (real)
--       title   = a title you can equip (shown on the pass page and in the tier toasts)
--       card    = a portrait calling card you can equip (BO3 gave Salvage on these tiers; BO7 has no safe Salvage give)
--       perk    = that BO7 perk FREE at the start of every match once claimed (real; BO3 did the same at first spawn)
--                 (11-29: was "badge" = keepsake; the page shows kind "perk" by its name, desc = text for the page)
do
  local P = {
    season = 0,
    season_name = "SEASON 0: OUTBREAK",
    clock_text = "Season 0: the countdown starts when the map is fully released",
    tier_xp = 5000,
    tiers = {
      { kind = "essence", amount = 250 },
      { kind = "card", name = "Han Solo", img = "bw_face_bf17_han" },
      { kind = "essence", amount = 250 },
      { kind = "card", name = "Leia Organa", img = "bw_face_bf17_leia" },
      { kind = "title", name = "Cadet" },
      { kind = "essence", amount = 250 },
      { kind = "card", name = "Chewbacca", img = "bw_face_bf17_chewbacca" },
      { kind = "essence", amount = 250 },
      { kind = "card", name = "Lando Calrissian", img = "bw_face_bf17_lando" },
      { kind = "title", name = "Trooper" },
      { kind = "essence", amount = 500 },
      { kind = "card", name = "Luke Skywalker", img = "bw_face_bf17_luke" },
      { kind = "essence", amount = 500 },
      { kind = "card", name = "Yoda", img = "bw_face_bf17_yoda" },
      { kind = "perk", name = "Free Quick Revive", perk = "specialty_quickrevive", img = "bw_perk_quick_revive",
        desc = "Once claimed: a free Quick Revive at the start of every Zombies match." },
      { kind = "essence", amount = 500 },
      { kind = "card", name = "Boba Fett", img = "bw_face_bf17_boba" },
      { kind = "essence", amount = 500 },
      { kind = "card", name = "Iden Versio", img = "bw_face_bf17_iden" },
      { kind = "title", name = "Commander" },
      { kind = "essence", amount = 500 },
      { kind = "card", name = "Darth Maul", img = "bw_face_bf17_maul" },
      { kind = "essence", amount = 750 },
      { kind = "card", name = "General Grievous", img = "bw_face_bf17_grievous" },
      { kind = "perk", name = "Free Juggernog", perk = "specialty_juggernog", img = "bw_perk_juggernog",
        desc = "Once claimed: a free Juggernog at the start of every Zombies match." },
      { kind = "essence", amount = 750 },
      { kind = "card", name = "Kylo Ren", img = "bw_face_bf17_kylo" },
      { kind = "essence", amount = 1000 },
      { kind = "card", name = "Rey", img = "bw_face_bf17_rey" },
      { kind = "title", name = "Master of the Outbreak", img = "bw_face_eaw_vader" },
    },
  }
  rawset(_G, "BLACKWING_PASS_DATA", P)
end
