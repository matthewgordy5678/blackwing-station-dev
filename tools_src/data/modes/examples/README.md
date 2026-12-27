# Import a game mode

Open Games → Results → Import Game Mode in Blackwing Station, or Rule sets → Import Game Mode in Mode Maker. Choose a UTF-8 JSON, CFG or INI file containing one mode. Try Survival.ini here first.

Review the translated settings and skipped keys. Accepting creates an editable draft. Use Preview and Checks before Save rule sets. Shipping starts off. This workflow never installs a mode.

## Fields

- StartingPoints, StartingCash or mp_startmoney sets the initial points.
- MaxPoints or mp_maxmoney sets the cap.
- PointsPerKill, HeadshotBonus, RoundReward and BossReward add payouts. Existing stock payouts remain active.
- BossInterval schedules waves. FirstBossWave defaults to the interval. BossCount and BossHealthPercent adjust them. Mode Maker supplies an editable Tactical Droid substitute.
- ModeName labels the card. Set GameMode=extinction by itself for the Blackwing Extinction template.

Use whole numbers. JSON also accepts one level of settings under rules, settings, economy or waves. A CFG can use set, seta or a plain key followed by a value. Use one setting per line. Do not combine multiple modes or sections with conflicting values.

Only mapped rules carry over. Source scripts, AI, maps, original enemies, teams, win conditions and compiled binaries require separate support. The importer never runs source commands.
