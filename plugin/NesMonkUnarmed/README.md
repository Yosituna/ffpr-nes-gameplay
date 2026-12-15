# NES Monk Unarmed (BepInEx 6 IL2CPP plugin)

Companion to the FF1 NES Gameplay Magicite mod. Pixel Remaster computes an unarmed
Monk/Master's Attack (and unarmored Defense) from Vitality. With NES stat growth that
makes bare fists weaker than Wooden Nunchaku. This plugin restores the NES formulas:

- No weapon equipped: Attack = Level x 2
- No armor equipped: Defense = Level (the NES intent; the NES bug that checked the weapon slot is not copied)

It postfixes `Serial.FF1.Management.ParameterProvider.GetOffensivePower` /
`GetDefensePower` and the private Monk/Master helpers. Both formulas can be turned off in
`BepInEx/config/yoshitsune.ff1pr.nesmonkunarmed.cfg`.

## Install
Unzip into `steamapps/common/FINAL FANTASY PR` so the DLL lands in
`BepInEx/plugins/NesMonkUnarmed/`.

## Build
```
dotnet build -c Release -p:BepInExDir=<game>/BepInEx
```
`BepInExDir` must contain `core/` and `interop/` (the interop folder BepInEx generated for FF1).
