using System;
using BepInEx;
using BepInEx.Configuration;
using BepInEx.Logging;
using BepInEx.Unity.IL2CPP;
using HarmonyLib;
using Last.Data.User;
using Serial.FF1.Management;

namespace NesMonkUnarmed
{
    // Restores the NES formulas for an unarmed Monk / Master in FINAL FANTASY Pixel Remaster:
    //   Attack  = Level * 2              (no weapon equipped)
    //   Defense = Level                  (no armor equipped; NES intent, without the NES
    //                                     bug that checked the weapon slot instead)
    // The Pixel Remaster instead derives these from Vitality, which breaks the NES stat
    // growth that the "FF1 NES Gameplay" Magicite mod restores.
    [BepInPlugin(Guid, "NES Monk Unarmed", Version)]
    public class Plugin : BasePlugin
    {
        public const string Guid = "yoshitsune.ff1pr.nesmonkunarmed";
        public const string Version = "1.0.0";

        internal static ManualLogSource Logger;
        internal static ConfigEntry<bool> FixAttack;
        internal static ConfigEntry<bool> FixDefense;

        // job.csv ids
        private const int JobMonk = 3;
        private const int JobMaster = 9;
        // content.csv type_id
        private const int ContentWeapon = 2;
        private const int ContentArmor = 3;
        // content ids of the "empty slot" placeholders
        private static readonly int[] EmptyContentIds = { 62, 130, 131, 132, 133 };

        public override void Load()
        {
            Logger = Log;
            FixAttack = Config.Bind("Formulas", "UnarmedAttack", true,
                "Unarmed Monk/Master Attack = Level x 2 (NES).");
            FixDefense = Config.Bind("Formulas", "UnarmoredDefense", true,
                "Monk/Master with no armor: Defense = Level (NES, bug fixed).");
            new Harmony(Guid).PatchAll(typeof(Plugin).Assembly);
            Log.LogInfo($"NES Monk Unarmed {Version} loaded (attack={FixAttack.Value}, defense={FixDefense.Value})");
        }

        internal static bool IsMonk(OwnedCharacterData data)
        {
            int job = data.JobId;
            return job == JobMonk || job == JobMaster;
        }

        internal static int Level(OwnedCharacterData data)
        {
            var p = data.Parameter;
            return p == null ? 1 : Math.Max(1, p.ConfirmedLevel());
        }

        // True if any equipped item has the given content type and is not an empty placeholder.
        internal static bool HasEquipped(OwnedCharacterData data, int contentType)
        {
            var equips = data.EquipmentData;
            if (equips == null) return false;
            foreach (var kv in equips)
            {
                var item = kv.Value;
                if (item == null) continue;
                int contentId = item.ContentId;
                if (contentId <= 0 || Array.IndexOf(EmptyContentIds, contentId) >= 0) continue;
                if (item.TypeId == contentType) return true;
            }
            return false;
        }

        private static bool loggedAttack, loggedDefense;

        internal static bool TryAttack(OwnedCharacterData data, out int value)
        {
            value = 0;
            if (!FixAttack.Value || data == null || !IsMonk(data) || HasEquipped(data, ContentWeapon)) return false;
            value = Level(data) * 2;
            if (!loggedAttack) { loggedAttack = true; Logger.LogInfo($"Unarmed attack override applied: {data.Name} Lv{Level(data)} -> {value}"); }
            return true;
        }

        internal static bool TryDefense(OwnedCharacterData data, out int value)
        {
            value = 0;
            if (!FixDefense.Value || data == null || !IsMonk(data) || HasEquipped(data, ContentArmor)) return false;
            value = Level(data);
            if (!loggedDefense) { loggedDefense = true; Logger.LogInfo($"Unarmored defense override applied: {data.Name} Lv{Level(data)} -> {value}"); }
            return true;
        }
    }

    internal static class Patches
    {
        private static bool warned;

        internal static void Guard(Exception e)
        {
            if (warned) return;
            warned = true;
            Plugin.Logger.LogError($"NES Monk Unarmed patch failed, leaving game value: {e}");
        }

        internal static void Attack(OwnedCharacterData data, ref int __result)
        {
            try { if (Plugin.TryAttack(data, out int v)) __result = v; }
            catch (Exception e) { Guard(e); }
        }

        internal static void Defense(OwnedCharacterData data, ref int __result)
        {
            try { if (Plugin.TryDefense(data, out int v)) __result = v; }
            catch (Exception e) { Guard(e); }
        }

        // The public override is what the menus and battle ask for. The private Monk /
        // Master helpers are patched too in case anything calls them directly.
        [HarmonyPatch(typeof(ParameterProvider), nameof(ParameterProvider.GetOffensivePower))]
        internal static class OffensivePower { [HarmonyPostfix] static void Postfix(OwnedCharacterData data, ref int __result) => Attack(data, ref __result); }

        [HarmonyPatch(typeof(ParameterProvider), nameof(ParameterProvider.GetMonkOffensivePower))]
        internal static class MonkOffensivePower { [HarmonyPostfix] static void Postfix(OwnedCharacterData data, ref int __result) => Attack(data, ref __result); }

        [HarmonyPatch(typeof(ParameterProvider), nameof(ParameterProvider.GetSuperMonkOffensivePower))]
        internal static class SuperMonkOffensivePower { [HarmonyPostfix] static void Postfix(OwnedCharacterData data, ref int __result) => Attack(data, ref __result); }

        [HarmonyPatch(typeof(ParameterProvider), nameof(ParameterProvider.GetDefensePower))]
        internal static class DefensePower { [HarmonyPostfix] static void Postfix(OwnedCharacterData data, ref int __result) => Defense(data, ref __result); }

        [HarmonyPatch(typeof(ParameterProvider), nameof(ParameterProvider.GetMonkDefensePower))]
        internal static class MonkDefensePower { [HarmonyPostfix] static void Postfix(OwnedCharacterData data, ref int __result) => Defense(data, ref __result); }

        [HarmonyPatch(typeof(ParameterProvider), nameof(ParameterProvider.GetSuperMonkDefensePower))]
        internal static class SuperMonkDefensePower { [HarmonyPostfix] static void Postfix(OwnedCharacterData data, ref int __result) => Defense(data, ref __result); }
    }
}
