# Lobby figure for picked operator packs
The menu script bw_on_pick read the saved picks from a file that the mod base_fixes writes. With base_fixes off, the lobby
never learned which hero pack it held. `patch.py FILE` changes make.py or a generated bw_on_pick_post.lua (a second run changes nothing).
`test_lobby.py SCRIPT` checks it in an emulated menu (needs lupa). Never played in the game.
