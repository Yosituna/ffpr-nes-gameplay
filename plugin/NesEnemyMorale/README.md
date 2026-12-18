# NES Enemy Morale (BepInEx 6 IL2CPP plugin)

Restores NES enemy fleeing. Before an enemy picks its normal action it runs if

    Morale - 2 x (leader's level) + rand(0..50) < 80

using each monster's NES Morale. A FEAR hit lowers the target's Morale by 40 for the rest of the
battle. When the check fails, the enemy's action becomes PR's flee ability (95) aimed at itself.

Pair it with the NES or PSX monster AI scripts in the Magicite mod: they have no flee action, so
the morale check is the only way enemies run. With PR's own scripts, their flat 5% flee stays too.

Morale values live in `BepInEx/config/nes_enemy_morale.csv` (`monster_id,morale`), written with the NES
defaults on first run. Edit it or add rows for mod-added monsters; unlisted monsters keep PR behavior.

An enemy flee always succeeds (`FleeAlwaysWorks`), as on NES; PR's flee function can otherwise "miss".

It patches `BattleFucntion16.IsEscape`, `ActSelectEnemy.SetActData`, `FearFunction.Calc` and `ActSelect.Init`. Settings
(including a `LogRolls` switch that prints every check) are in
`BepInEx/config/yoshitsune.ff1pr.nesenemymorale.cfg`.

## Install
Unzip into `steamapps/common/FINAL FANTASY PR`; the DLL lands in `BepInEx/plugins/NesEnemyMorale/`.

## Build
```
dotnet build -c Release -p:BepInExDir=<game>/BepInEx
```
