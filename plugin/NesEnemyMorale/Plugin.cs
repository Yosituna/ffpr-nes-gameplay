using System;
using System.Collections.Generic;
using System.IO;
using BepInEx;
using BepInEx.Configuration;
using BepInEx.Logging;
using BepInEx.Unity.IL2CPP;
using HarmonyLib;
using Il2CppInterop.Runtime.InteropTypes.Arrays;
using Last.Battle;
using Last.Battle.Function;
using Last.Data;
using Last.Data.Master;
using Last.Data.User;
using Last.Management;

namespace NesEnemyMorale
{
    // NES enemy fleeing for FINAL FANTASY Pixel Remaster.
    //
    // On NES, before choosing an action an enemy runs if
    //     Morale - 2 * (leader's level) + rand(0..50) < 80
    // and FEAR lowers the target's Morale by 40. PR instead gives scripted enemies a flat
    // chance to use its flee ability (95), and FEAR has no effect on fleeing.
    //
    // This plugin runs the NES check whenever an enemy picks its normal action and, if it
    // fails, swaps the action for ability 95 aimed at itself. FEAR hits lower that enemy's
    // Morale for the rest of the battle. Use it with the NES or PSX monster AI scripts, which
    // have no flee action of their own.
    [BepInPlugin(Guid, "NES Enemy Morale", Version)]
    public class Plugin : BasePlugin
    {
        public const string Guid = "yoshitsune.ff1pr.nesenemymorale";
        public const string Version = "1.2.0";

        internal static ManualLogSource Logger;
        internal static ConfigEntry<bool> Enabled;
        internal static ConfigEntry<int> FleeAbilityId;
        internal static ConfigEntry<int> FearAmount;
        internal static ConfigEntry<bool> LogRolls;
        internal static ConfigEntry<bool> FleeAlwaysWorks;

        // NES morale by PR monster id (id = NES enemy index + 1; 129 is PR's second Vampire).
        // Morale by monster id, loaded from BepInEx/config/nes_enemy_morale.csv (written with the
        // NES defaults on first run). Monsters not listed keep the game's own behavior.
        internal static readonly Dictionary<int, int> MoraleById = new Dictionary<int, int>();

        internal static readonly int[] Morale =
        {
            0, 106, 120, 105, 108, 120, 200, 134, 200, 200, 136, 200, 200, 110, 142, 200,
            255, 106, 121, 200, 110, 200, 124, 156, 104, 106, 122, 146, 116, 126, 134, 107,
            110, 200, 112, 200, 124, 136, 136, 200, 124, 160, 160, 184, 120, 124, 160, 160,
            200, 124, 200, 200, 200, 150, 200, 148, 150, 111, 176, 116, 180, 200, 200, 132,
            134, 200, 200, 200, 200, 200, 124, 152, 144, 200, 109, 111, 150, 132, 146, 144,
            172, 148, 124, 124, 150, 150, 144, 150, 138, 142, 138, 142, 176, 200, 138, 152,
            200, 150, 200, 200, 200, 154, 200, 200, 126, 130, 255, 200, 200, 200, 200, 200,
            200, 200, 255, 200, 158, 106, 200, 200, 255, 255, 255, 255, 255, 255, 255, 255,
            255, 200
        };

        private static void LoadMorale()
        {
            string path = Path.Combine(Paths.ConfigPath, "nes_enemy_morale.csv");
            if (!File.Exists(path))
            {
                using (var w = new StreamWriter(path))
                {
                    w.WriteLine("monster_id,morale");
                    for (int id = 1; id < Morale.Length; id++) w.WriteLine($"{id},{Morale[id]}");
                }
                Logger.LogInfo($"Wrote default NES morale table to {path}");
            }
            foreach (var line in File.ReadAllLines(path))
            {
                var parts = line.Split(',');
                if (parts.Length < 2) continue;
                if (int.TryParse(parts[0].Trim(), out int id) && int.TryParse(parts[1].Trim(), out int m))
                    MoraleById[id] = m;
            }
            Logger.LogInfo($"Loaded morale for {MoraleById.Count} monsters from {path}");
        }

        public override void Load()
        {
            Logger = Log;
            Enabled = Config.Bind("Fleeing", "Enabled", true, "Enemies flee by the NES morale check.");
            FleeAbilityId = Config.Bind("Fleeing", "FleeAbilityId", 95, "Ability an enemy uses to run away.");
            FearAmount = Config.Bind("Fleeing", "FearAmount", 40, "Morale lost to each FEAR hit (NES: 40).");
            FleeAlwaysWorks = Config.Bind("Fleeing", "FleeAlwaysWorks", true, "An enemy's flee never fails (NES). PR's flee can 'miss'.");
            LogRolls = Config.Bind("Debug", "LogRolls", false, "Log every morale check to the BepInEx console.");
            LoadMorale();
            new Harmony(Guid).PatchAll(typeof(Plugin).Assembly);
            Log.LogInfo($"NES Enemy Morale {Version} loaded");
        }
    }

    internal static class Patches
    {
        private static readonly System.Random rng = new System.Random();
        // Morale lost to FEAR, by the enemy's battle parameter object. Cleared when a unit starts a battle.
        private static readonly Dictionary<IntPtr, int> fearLoss = new Dictionary<IntPtr, int>();
        private static bool warned;

        private static void Guard(Exception e)
        {
            if (warned) return;
            warned = true;
            Plugin.Logger.LogError($"NES Enemy Morale patch failed, leaving the game's choice: {e}");
        }

        private static IntPtr ParamKey(BattleUnitData unit)
        {
            var p = unit?.BattleUnitDataInfo?.Parameter;
            return p == null ? IntPtr.Zero : p.Pointer;
        }

        private static int LeaderLevel()
        {
            OwnedCharacterData leader = UserDataManager.Instance()?.GetMemberData(0);
            var p = leader?.Parameter;
            return p == null ? 1 : p.ConfirmedLevel();
        }

        [HarmonyPatch(typeof(ActSelect), nameof(ActSelect.Init))]
        internal static class ResetOnInit
        {
            [HarmonyPostfix]
            static void Postfix(BattleUnitData battleUnitData)
            {
                try { fearLoss.Remove(ParamKey(battleUnitData)); }
                catch (Exception e) { Guard(e); }
            }
        }

        [HarmonyPatch(typeof(FearFunction), nameof(FearFunction.Calc))]
        internal static class Fear
        {
            [HarmonyPostfix]
            static void Postfix(CharacterParameterBase targetParameter)
            {
                try
                {
                    if (targetParameter == null) return;
                    var key = targetParameter.Pointer;
                    fearLoss.TryGetValue(key, out int lost);
                    fearLoss[key] = lost + Plugin.FearAmount.Value;
                    if (Plugin.LogRolls.Value) Plugin.Logger.LogInfo($"FEAR: morale -{Plugin.FearAmount.Value} (total -{fearLoss[key]})");
                }
                catch (Exception e) { Guard(e); }
            }
        }

        // PR's flee function decides success here; on NES an enemy that runs always gets away.
        [HarmonyPatch(typeof(BattleFucntion16), "IsEscape")]
        internal static class FleeSucceeds
        {
            [HarmonyPostfix]
            static void Postfix(BattleFucntion16 __instance, ref bool __result)
            {
                try
                {
                    if (__result || !Plugin.FleeAlwaysWorks.Value) return;
                    BattleUnitData user = __instance.battleActData?.AttackUnitData;
                    if (user == null || user.TryCast<BattleEnemyData>() == null) return;
                    __result = true;
                    if (Plugin.LogRolls.Value) Plugin.Logger.LogInfo("Enemy flee would have failed; forced to succeed");
                }
                catch (Exception e) { Guard(e); }
            }
        }

        [HarmonyPatch(typeof(ActSelectEnemy), nameof(ActSelectEnemy.SetActData))]
        internal static class ChooseAction
        {
            [HarmonyPrefix]
            static void Prefix(ActSelectEnemy __instance, ref int abilityId, ref Il2CppReferenceArray<BattleUnitData> target, BattleActData.ActType actType)
            {
                try
                {
                    if (!Plugin.Enabled.Value || actType != BattleActData.ActType.Normal) return;
                    int flee = Plugin.FleeAbilityId.Value;
                    if (abilityId == flee) return;
                    BattleUnitData unit = __instance.BattleUnitData;
                    Monster monster = unit?.GetMonster();
                    if (monster == null) return;
                    int id = monster.Id;
                    if (!Plugin.MoraleById.TryGetValue(id, out int baseMorale)) return;

                    // Vanilla FEAR (function 27, value 40) already raises the target's TemporaryFear;
                    // that is the morale loss. Our own tally is a fallback in case it stays at 0.
                    fearLoss.TryGetValue(ParamKey(unit), out int tally);
                    int temp = unit.BattleUnitDataInfo?.Parameter?.TemporaryFear ?? 0;
                    int lost = Math.Max(temp, tally);
                    int morale = Math.Max(0, baseMorale - lost);
                    int lv = LeaderLevel();
                    int roll = rng.Next(0, 51);
                    bool runs = morale - 2 * lv + roll < 80;
                    if (Plugin.LogRolls.Value)
                        Plugin.Logger.LogInfo($"Morale check monster {id}: {morale} (FEAR: game {temp}, plugin {tally}) - 2*{lv} + {roll} {(runs ? "< 80, runs" : ">= 80, stays")}");
                    if (!runs) return;

                    abilityId = flee;
                    target = new Il2CppReferenceArray<BattleUnitData>(new[] { unit });
                }
                catch (Exception e) { Guard(e); }
            }
        }
    }
}
