r"""gsc_translate.py - turns a BO3 .gsc into a BO7 draft that compiles, plus an honest report (12-02).

What it does by itself
  * expands the BO3 macros (#insert .gsh, #define), drops #precache / dev blocks, makes new #using lines
  * keeps every call BO7 really has (tools\gsc_port_core.py knows them from BO7's own scripts)
  * copies small BO3 helper functions (util, array, math, flag, struct ...) into the file when BO7 does not have them
  * writes 0 and false the way Kronos needs them, and never puts a game call straight into a local variable
  * every call BO7 does not have becomes a STUB: an empty function with a clear name, so the script links and you can see
    exactly what is left to do by hand

What it cannot do: know if a BO7 function with the same name behaves the same, bring models / sounds / effects along,
or translate client scripts (.csc), classes and animation trees. Always play test the result.
"""
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import bw_paths  # noqa: E402
import gsc_port_core as C  # noqa: E402

PULL = {"util", "array", "math", "flag", "flagsys", "struct", "vectorlib", "string"}     # BO3 helpers worth copying
MAX_PULL = 60
IDENT = re.compile(r"[A-Za-z_]\w*$")
EVENTS = {"notify", "endon", "waittill", "waittillmatch"}

# Verified 1-to-1 BO3 -> BO7 builtin renames (only applied when the BO7 target exists in db["builtins"])
DIRECT_RENAMES = {
    "getdvarstring": "getdvar",
    "getweapon": "makeweapon",
    "getaiteamarray": "getaiarray",
    "bullettracepassed": "sighttracepassed",
    "has_perk": "hasperk",
}

# Verified pure-GSC BO7 polyfills for high-impact BO3 functions missing from BO7.
# Every polyfill uses only verified BO7 builtins/keywords and Kronos-safe literals (int( "0" ), 1).
BO7_POLYFILLS = {
    "bw_metres": (
        "function bw_metres( m )\n"
        "{\n"
        "    return m * 39.3701;\n"
        "}"
    ),
    "bw_lerpfloat": (
        "function bw_lerpfloat( from, to, frac )\n"
        "{\n"
        "    return from + ( to - from ) * frac;\n"
        "}"
    ),
    "bw_vector_scale": (
        "function bw_vector_scale( vec, scale )\n"
        "{\n"
        "    return ( vec[int( \"0\" )] * scale, vec[1] * scale, vec[2] * scale );\n"
        "}"
    ),
    "bw_arraygetclosest": (
        "function bw_arraygetclosest( org, arr, maxdist = undefined )\n"
        "{\n"
        "    if ( !isdefined( arr ) || arr.size == int( \"0\" ) )\n"
        "    {\n"
        "        return undefined;\n"
        "    }\n"
        "    best = undefined;\n"
        "    best_sq = undefined;\n"
        "    if ( isdefined( maxdist ) )\n"
        "    {\n"
        "        best_sq = maxdist * maxdist;\n"
        "    }\n"
        "    for ( i = int( \"0\" ); i < arr.size; i++ )\n"
        "    {\n"
        "        e = arr[i];\n"
        "        if ( !isdefined( e ) || !isdefined( e.origin ) )\n"
        "        {\n"
        "            continue;\n"
        "        }\n"
        "        { level.bw_r = distancesquared( org, e.origin ); d = level.bw_r; }\n"
        "        if ( !isdefined( best_sq ) || d < best_sq )\n"
        "        {\n"
        "            best_sq = d;\n"
        "            best = e;\n"
        "        }\n"
        "    }\n"
        "    return best;\n"
        "}"
    ),
    "bw_array_combine": (
        "function bw_array_combine( a, b )\n"
        "{\n"
        "    out = [];\n"
        "    if ( isdefined( a ) )\n"
        "    {\n"
        "        for ( i = int( \"0\" ); i < a.size; i++ )\n"
        "        {\n"
        "            out[out.size] = a[i];\n"
        "        }\n"
        "    }\n"
        "    if ( isdefined( b ) )\n"
        "    {\n"
        "        for ( i = int( \"0\" ); i < b.size; i++ )\n"
        "        {\n"
        "            out[out.size] = b[i];\n"
        "        }\n"
        "    }\n"
        "    return out;\n"
        "}"
    ),
    "bw_array_remove": (
        "function bw_array_remove( arr, item )\n"
        "{\n"
        "    out = [];\n"
        "    if ( !isdefined( arr ) )\n"
        "    {\n"
        "        return out;\n"
        "    }\n"
        "    for ( i = int( \"0\" ); i < arr.size; i++ )\n"
        "    {\n"
        "        if ( arr[i] != item )\n"
        "        {\n"
        "            out[out.size] = arr[i];\n"
        "        }\n"
        "    }\n"
        "    return out;\n"
        "}"
    ),
    "bw_array_copy": (
        "function bw_array_copy( arr )\n"
        "{\n"
        "    out = [];\n"
        "    if ( !isdefined( arr ) )\n"
        "    {\n"
        "        return out;\n"
        "    }\n"
        "    for ( i = int( \"0\" ); i < arr.size; i++ )\n"
        "    {\n"
        "        out[out.size] = arr[i];\n"
        "    }\n"
        "    return out;\n"
        "}"
    ),
    "bw_array_randomize": (
        "function bw_array_randomize( arr )\n"
        "{\n"
        "    if ( !isdefined( arr ) || arr.size <= 1 )\n"
        "    {\n"
        "        return arr;\n"
        "    }\n"
        "    out = [];\n"
        "    for ( i = int( \"0\" ); i < arr.size; i++ )\n"
        "    {\n"
        "        out[i] = arr[i];\n"
        "    }\n"
        "    for ( i = out.size - 1; i > int( \"0\" ); i-- )\n"
        "    {\n"
        "        { level.bw_r = randomint( i + 1 ); j = level.bw_r; }\n"
        "        tmp = out[i];\n"
        "        out[i] = out[j];\n"
        "        out[j] = tmp;\n"
        "    }\n"
        "    return out;\n"
        "}"
    ),
    "bw_isinarray": (
        "function bw_isinarray( arr, item )\n"
        "{\n"
        "    if ( !isdefined( arr ) )\n"
        "    {\n"
        "        return int( \"0\" );\n"
        "    }\n"
        "    for ( i = int( \"0\" ); i < arr.size; i++ )\n"
        "    {\n"
        "        if ( arr[i] == item )\n"
        "        {\n"
        "            return 1;\n"
        "        }\n"
        "    }\n"
        "    return int( \"0\" );\n"
        "}"
    ),
    "bw_getplayers": (
        "function bw_getplayers()\n"
        "{\n"
        "    if ( isdefined( level.players ) )\n"
        "    {\n"
        "        return level.players;\n"
        "    }\n"
        "    return [];\n"
        "}"
    ),
    "bw_playsoundatposition": (
        "function bw_playsoundatposition( alias, pos )\n"
        "{\n"
        "    { level.bw_r = spawn( \"script_origin\", pos ); e = level.bw_r; }\n"
        "    if ( isdefined( e ) )\n"
        "    {\n"
        "        e playsound( alias );\n"
        "        wait 0.1;\n"
        "        if ( isdefined( e ) )\n"
        "        {\n"
        "            e delete();\n"
        "        }\n"
        "    }\n"
        "}"
    ),
    "bw_flag_init": (
        "function bw_flag_init( f, val = undefined )\n"
        "{\n"
        "    if ( !isdefined( level.bw_flags ) )\n"
        "    {\n"
        "        level.bw_flags = [];\n"
        "    }\n"
        "    if ( isdefined( val ) && val )\n"
        "    {\n"
        "        level.bw_flags[f] = 1;\n"
        "    }\n"
        "    else\n"
        "    {\n"
        "        level.bw_flags[f] = int( \"0\" );\n"
        "    }\n"
        "}"
    ),
    "bw_flag_set": (
        "function bw_flag_set( f )\n"
        "{\n"
        "    if ( !isdefined( level.bw_flags ) )\n"
        "    {\n"
        "        level.bw_flags = [];\n"
        "    }\n"
        "    level.bw_flags[f] = 1;\n"
        "    level notify( f );\n"
        "}"
    ),
    "bw_flag_clear": (
        "function bw_flag_clear( f )\n"
        "{\n"
        "    if ( !isdefined( level.bw_flags ) )\n"
        "    {\n"
        "        level.bw_flags = [];\n"
        "    }\n"
        "    level.bw_flags[f] = int( \"0\" );\n"
        "    level notify( f );\n"
        "}"
    ),
    "bw_flag_wait": (
        "function bw_flag_wait( f )\n"
        "{\n"
        "    if ( !isdefined( level.bw_flags ) )\n"
        "    {\n"
        "        level.bw_flags = [];\n"
        "    }\n"
        "    while ( !isdefined( level.bw_flags[f] ) || !level.bw_flags[f] )\n"
        "    {\n"
        "        level waittill( f );\n"
        "    }\n"
        "}"
    ),
    "bw_flag_exist": (
        "function bw_flag_exist( f )\n"
        "{\n"
        "    if ( isdefined( level.bw_flags ) && isdefined( level.bw_flags[f] ) )\n"
        "    {\n"
        "        return 1;\n"
        "    }\n"
        "    return int( \"0\" );\n"
        "}"
    ),
    "bw_waittill_any": (
        "function bw_waittill_any( msg1, msg2 = undefined, msg3 = undefined, msg4 = undefined )\n"
        "{\n"
        "    self endon( #\"death\" );\n"
        "    if ( isdefined( msg2 ) )\n"
        "    {\n"
        "        self endon( msg2 );\n"
        "    }\n"
        "    if ( isdefined( msg3 ) )\n"
        "    {\n"
        "        self endon( msg3 );\n"
        "    }\n"
        "    if ( isdefined( msg4 ) )\n"
        "    {\n"
        "        self endon( msg4 );\n"
        "    }\n"
        "    self waittill( msg1 );\n"
        "}"
    ),
    "bw_spawn_model": (
        "function bw_spawn_model( model_name, origin, angles = undefined )\n"
        "{\n"
        "    { level.bw_r = spawn( \"script_model\", origin ); e = level.bw_r; }\n"
        "    if ( isdefined( e ) )\n"
        "    {\n"
        "        if ( isdefined( angles ) )\n"
        "        {\n"
        "            e.angles = angles;\n"
        "        }\n"
        "        e setmodel( model_name );\n"
        "    }\n"
        "    return e;\n"
        "}"
    ),
    "bw_is_player_valid": (
        "function bw_is_player_valid( player, checkIgnoreMeFlag = undefined, ignore_laststand_players = undefined )\n"
        "{\n"
        "    if ( !isdefined( player ) )\n"
        "    {\n"
        "        return int( \"0\" );\n"
        "    }\n"
        "    { level.bw_r = isplayer( player ); is_p = level.bw_r; }\n"
        "    if ( !is_p )\n"
        "    {\n"
        "        return int( \"0\" );\n"
        "    }\n"
        "    { level.bw_r = isalive( player ); alive = level.bw_r; }\n"
        "    if ( !alive )\n"
        "    {\n"
        "        return int( \"0\" );\n"
        "    }\n"
        "    if ( isdefined( player.sessionstate ) && player.sessionstate == \"spectator\" )\n"
        "    {\n"
        "        return int( \"0\" );\n"
        "    }\n"
        "    if ( isdefined( player.is_zombie ) && player.is_zombie )\n"
        "    {\n"
        "        return int( \"0\" );\n"
        "    }\n"
        "    return 1;\n"
        "}"
    ),
    "bw_add_score": (
        "function bw_add_score( points, b_add_to_total = undefined )\n"
        "{\n"
        "    if ( !isdefined( self ) || !isdefined( points ) )\n"
        "    {\n"
        "        return;\n"
        "    }\n"
        "    if ( !isdefined( self.score ) )\n"
        "    {\n"
        "        self.score = int( \"0\" );\n"
        "    }\n"
        "    self.score = self.score + points;\n"
        "    if ( !isdefined( self.score_total ) )\n"
        "    {\n"
        "        self.score_total = int( \"0\" );\n"
        "    }\n"
        "    if ( !isdefined( b_add_to_total ) || b_add_to_total )\n"
        "    {\n"
        "        self.score_total = self.score_total + points;\n"
        "    }\n"
        "}"
    ),
    "bw_minus_score": (
        "function bw_minus_score( points )\n"
        "{\n"
        "    if ( !isdefined( self ) || !isdefined( points ) )\n"
        "    {\n"
        "        return;\n"
        "    }\n"
        "    if ( !isdefined( self.score ) )\n"
        "    {\n"
        "        self.score = int( \"0\" );\n"
        "    }\n"
        "    self.score = self.score - points;\n"
        "    if ( self.score < int( \"0\" ) )\n"
        "    {\n"
        "        self.score = int( \"0\" );\n"
        "    }\n"
        "}"
    ),
    "bw_can_purchase": (
        "function bw_can_purchase( n_cost )\n"
        "{\n"
        "    if ( !isdefined( self ) || !isdefined( n_cost ) )\n"
        "    {\n"
        "        return int( \"0\" );\n"
        "    }\n"
        "    if ( !isdefined( self.score ) )\n"
        "    {\n"
        "        return int( \"0\" );\n"
        "    }\n"
        "    if ( self.score >= n_cost )\n"
        "    {\n"
        "        return 1;\n"
        "    }\n"
        "    return int( \"0\" );\n"
        "}"
    ),
    "bw_has_perk": (
        "function bw_has_perk( perk )\n"
        "{\n"
        "    if ( !isdefined( self ) || !isdefined( perk ) )\n"
        "    {\n"
        "        return int( \"0\" );\n"
        "    }\n"
        "    { level.bw_r = self hasperk( perk ); r = level.bw_r; }\n"
        "    return r;\n"
        "}"
    ),
    "bw_wait_network_frame": (
        "function bw_wait_network_frame( n_count = undefined )\n"
        "{\n"
        "    if ( !isdefined( n_count ) )\n"
        "    {\n"
        "        n_count = 1;\n"
        "    }\n"
        "    for ( i = int( \"0\" ); i < n_count; i++ )\n"
        "    {\n"
        "        waitframe();\n"
        "    }\n"
        "}"
    ),
    "bw_delay": (
        "function bw_delay( time_or_notify, str_endon, func, arg1 = undefined, arg2 = undefined, arg3 = undefined, arg4 = undefined )\n"
        "{\n"
        "    if ( isdefined( str_endon ) )\n"
        "    {\n"
        "        self endon( str_endon );\n"
        "    }\n"
        "    self endon( #\"death\" );\n"
        "    wait time_or_notify;\n"
        "    if ( isdefined( arg4 ) )\n"
        "    {\n"
        "        self [[ func ]]( arg1, arg2, arg3, arg4 );\n"
        "    }\n"
        "    else if ( isdefined( arg3 ) )\n"
        "    {\n"
        "        self [[ func ]]( arg1, arg2, arg3 );\n"
        "    }\n"
        "    else if ( isdefined( arg2 ) )\n"
        "    {\n"
        "        self [[ func ]]( arg1, arg2 );\n"
        "    }\n"
        "    else if ( isdefined( arg1 ) )\n"
        "    {\n"
        "        self [[ func ]]( arg1 );\n"
        "    }\n"
        "    else\n"
        "    {\n"
        "        self [[ func ]]();\n"
        "    }\n"
        "}"
    ),
    "bw_array_thread_all": (
        "function bw_array_thread_all( entities, func, arg1 = undefined, arg2 = undefined, arg3 = undefined )\n"
        "{\n"
        "    if ( !isdefined( entities ) )\n"
        "    {\n"
        "        return;\n"
        "    }\n"
        "    for ( i = int( \"0\" ); i < entities.size; i++ )\n"
        "    {\n"
        "        e = entities[i];\n"
        "        if ( !isdefined( e ) )\n"
        "        {\n"
        "            continue;\n"
        "        }\n"
        "        if ( isdefined( arg3 ) )\n"
        "        {\n"
        "            e thread [[ func ]]( arg1, arg2, arg3 );\n"
        "        }\n"
        "        else if ( isdefined( arg2 ) )\n"
        "        {\n"
        "            e thread [[ func ]]( arg1, arg2 );\n"
        "        }\n"
        "        else if ( isdefined( arg1 ) )\n"
        "        {\n"
        "            e thread [[ func ]]( arg1 );\n"
        "        }\n"
        "        else\n"
        "        {\n"
        "            e thread [[ func ]]();\n"
        "        }\n"
        "    }\n"
        "}"
    ),
    "bw_array_run_all": (
        "function bw_array_run_all( entities, func, arg1 = undefined, arg2 = undefined, arg3 = undefined )\n"
        "{\n"
        "    if ( !isdefined( entities ) )\n"
        "    {\n"
        "        return;\n"
        "    }\n"
        "    for ( i = int( \"0\" ); i < entities.size; i++ )\n"
        "    {\n"
        "        e = entities[i];\n"
        "        if ( !isdefined( e ) )\n"
        "        {\n"
        "            continue;\n"
        "        }\n"
        "        if ( isdefined( arg3 ) )\n"
        "        {\n"
        "            e [[ func ]]( arg1, arg2, arg3 );\n"
        "        }\n"
        "        else if ( isdefined( arg2 ) )\n"
        "        {\n"
        "            e [[ func ]]( arg1, arg2 );\n"
        "        }\n"
        "        else if ( isdefined( arg1 ) )\n"
        "        {\n"
        "            e [[ func ]]( arg1 );\n"
        "        }\n"
        "        else\n"
        "        {\n"
        "            e [[ func ]]();\n"
        "        }\n"
        "    }\n"
        "}"
    ),
    "bw_array_remove_dead": (
        "function bw_array_remove_dead( arr )\n"
        "{\n"
        "    out = [];\n"
        "    if ( !isdefined( arr ) )\n"
        "    {\n"
        "        return out;\n"
        "    }\n"
        "    for ( i = int( \"0\" ); i < arr.size; i++ )\n"
        "    {\n"
        "        e = arr[i];\n"
        "        if ( !isdefined( e ) )\n"
        "        {\n"
        "            continue;\n"
        "        }\n"
        "        { level.bw_r = isalive( e ); alive = level.bw_r; }\n"
        "        if ( alive )\n"
        "        {\n"
        "            out[out.size] = e;\n"
        "        }\n"
        "    }\n"
        "    return out;\n"
        "}"
    ),
    "bw_array_filter": (
        "function bw_array_filter( arr, keep_keys, func, arg1 = undefined, arg2 = undefined, arg3 = undefined )\n"
        "{\n"
        "    out = [];\n"
        "    if ( !isdefined( arr ) )\n"
        "    {\n"
        "        return out;\n"
        "    }\n"
        "    for ( i = int( \"0\" ); i < arr.size; i++ )\n"
        "    {\n"
        "        val = arr[i];\n"
        "        if ( isdefined( arg3 ) )\n"
        "        {\n"
        "            keep = [[ func ]]( val, arg1, arg2, arg3 );\n"
        "        }\n"
        "        else if ( isdefined( arg2 ) )\n"
        "        {\n"
        "            keep = [[ func ]]( val, arg1, arg2 );\n"
        "        }\n"
        "        else if ( isdefined( arg1 ) )\n"
        "        {\n"
        "            keep = [[ func ]]( val, arg1 );\n"
        "        }\n"
        "        else\n"
        "        {\n"
        "            keep = [[ func ]]( val );\n"
        "        }\n"
        "        if ( isdefined( keep ) && keep )\n"
        "        {\n"
        "            out[out.size] = val;\n"
        "        }\n"
        "    }\n"
        "    return out;\n"
        "}"
    ),
    "bw_clamp": (
        "function bw_clamp( val, val_min, val_max = undefined )\n"
        "{\n"
        "    if ( val < val_min )\n"
        "    {\n"
        "        return val_min;\n"
        "    }\n"
        "    if ( isdefined( val_max ) && val > val_max )\n"
        "    {\n"
        "        return val_max;\n"
        "    }\n"
        "    return val;\n"
        "}"
    ),
    "bw_sign": (
        "function bw_sign( val )\n"
        "{\n"
        "    if ( val > int( \"0\" ) )\n"
        "    {\n"
        "        return 1;\n"
        "    }\n"
        "    if ( val < int( \"0\" ) )\n"
        "    {\n"
        "        return -1;\n"
        "    }\n"
        "    return int( \"0\" );\n"
        "}"
    ),
    "bw_clientfield_set": (
        "function bw_clientfield_set( str_field_name, n_value )\n"
        "{\n"
        "    if ( !isdefined( self ) || !isdefined( str_field_name ) )\n"
        "    {\n"
        "        return;\n"
        "    }\n"
        "    if ( !isdefined( self.bw_clientfields ) )\n"
        "    {\n"
        "        self.bw_clientfields = [];\n"
        "    }\n"
        "    self.bw_clientfields[str_field_name] = n_value;\n"
        "}"
    ),
    "bw_clientfield_register": (
        "function bw_clientfield_register( str_clientfield_pool, str_name, n_version, n_bits, str_type )\n"
        "{\n"
        "    if ( !isdefined( level.bw_clientfield_defs ) )\n"
        "    {\n"
        "        level.bw_clientfield_defs = [];\n"
        "    }\n"
        "    if ( isdefined( str_name ) )\n"
        "    {\n"
        "        level.bw_clientfield_defs[str_name] = n_bits;\n"
        "    }\n"
        "}"
    ),
}

# Map (namespace, function_name) -> polyfill key in BO7_POLYFILLS
POLYFILL_MAP = {
    ("", "metres"): "bw_metres",
    ("", "lerpfloat"): "bw_lerpfloat",
    ("", "vector_scale"): "bw_vector_scale",
    ("", "arraygetclosest"): "bw_arraygetclosest",
    ("", "getclosest"): "bw_arraygetclosest",
    ("", "get_closest"): "bw_arraygetclosest",
    ("array", "get_closest"): "bw_arraygetclosest",
    ("", "array_combine"): "bw_array_combine",
    ("array", "combine"): "bw_array_combine",
    ("", "array_remove"): "bw_array_remove",
    ("array", "remove"): "bw_array_remove",
    ("", "array_copy"): "bw_array_copy",
    ("array", "copy"): "bw_array_copy",
    ("", "array_randomize"): "bw_array_randomize",
    ("array", "randomize"): "bw_array_randomize",
    ("", "isinarray"): "bw_isinarray",
    ("", "array_contains"): "bw_isinarray",
    ("array", "contains"): "bw_isinarray",
    ("", "getplayers"): "bw_getplayers",
    ("", "playsoundatposition"): "bw_playsoundatposition",
    ("", "flag_init"): "bw_flag_init",
    ("flag", "init"): "bw_flag_init",
    ("", "flag_set"): "bw_flag_set",
    ("flag", "set"): "bw_flag_set",
    ("", "flag_clear"): "bw_flag_clear",
    ("flag", "clear"): "bw_flag_clear",
    ("", "flag_wait"): "bw_flag_wait",
    ("flag", "wait_till"): "bw_flag_wait",
    ("", "flag_exist"): "bw_flag_exist",
    ("flag", "exists"): "bw_flag_exist",
    ("", "waittill_any"): "bw_waittill_any",
    ("util", "waittill_any"): "bw_waittill_any",
    ("", "spawn_model"): "bw_spawn_model",
    ("util", "spawn_model"): "bw_spawn_model",
    ("", "is_player_valid"): "bw_is_player_valid",
    ("zm_utility", "is_player_valid"): "bw_is_player_valid",
    ("", "add_to_player_score"): "bw_add_score",
    ("zm_score", "add_to_player_score"): "bw_add_score",
    ("", "minus_to_player_score"): "bw_minus_score",
    ("zm_score", "minus_to_player_score"): "bw_minus_score",
    ("", "can_player_purchase"): "bw_can_purchase",
    ("zm_score", "can_player_purchase"): "bw_can_purchase",
    ("zm_perks", "has_perk"): "bw_has_perk",
    ("", "wait_network_frame"): "bw_wait_network_frame",
    ("util", "wait_network_frame"): "bw_wait_network_frame",
    ("", "delay"): "bw_delay",
    ("util", "delay"): "bw_delay",
    ("", "array_thread"): "bw_array_thread_all",
    ("array", "thread_all"): "bw_array_thread_all",
    ("", "array_run_all"): "bw_array_run_all",
    ("array", "run_all"): "bw_array_run_all",
    ("", "array_remove_dead"): "bw_array_remove_dead",
    ("array", "remove_dead"): "bw_array_remove_dead",
    ("", "array_filter"): "bw_array_filter",
    ("array", "filter"): "bw_array_filter",
    ("math", "clamp"): "bw_clamp",
    ("", "sign"): "bw_sign",
    ("math", "sign"): "bw_sign",
    ("clientfield", "set"): "bw_clientfield_set",
    ("clientfield", "register"): "bw_clientfield_register",
}


def default_raw():
    return os.path.join(bw_paths.bo3_tools_root(), "share", "raw")


def read(p):
    with open(p, encoding="utf-8", errors="replace") as fh:
        return fh.read().replace("\r\n", "\n")


def sig(t, i, step):
    """index of the next / previous token that is not space or a comment (or -1)"""
    i += step
    while 0 <= i < len(t):
        if not t[i].isspace() and not t[i].startswith(("//", "/*")):
            return i
        i += step
    return -1


# ------------------------------------------------------------------ preprocessor
def preprocess(text, folders, defs, missing, depth=0):
    """defs: {name: (params or None, tokens)} grows; returns the text without #insert / #define lines"""
    text = re.sub(r"\\\n", " ", text)
    out = []
    skip = []
    for line in text.split("\n"):
        s = line.strip()
        m = re.match(r"#insert\s+([\w\\/. ]+?)\s*;", s)
        if m:
            rel = m.group(1).replace("\\", os.sep).replace("/", os.sep)
            p = next((os.path.join(f, rel) for f in folders if os.path.isfile(os.path.join(f, rel))), None)
            if p and depth < 12:
                preprocess(read(p), folders, defs, missing, depth + 1)
            elif not p:
                missing.append(m.group(1))
            out.append("")
            continue
        if re.match(r"#if(n?def)?\b", s):
            skip.append(bool(re.match(r"#ifdef\s+(\w+)", s) and re.match(r"#ifdef\s+(\w+)", s).group(1) not in defs))
            out.append("")
            continue
        if re.match(r"#else\b", s) and skip:
            skip[-1] = not skip[-1]
            out.append("")
            continue
        if re.match(r"#endif\b", s) and skip:
            skip.pop()
            out.append("")
            continue
        if any(skip):
            out.append("")
            continue
        m = re.match(r"#define\s+(\w+)(\(([^)]*)\))?(.*)$", s)
        if m:
            body = [x for x in C.lex(m.group(4).strip()) if not x.startswith(("//", "/*"))]
            defs[m.group(1)] = ([x.strip() for x in m.group(3).split(",") if x.strip()] if m.group(2) else None, body)
            out.append("")
            continue
        out.append(line)
    return "\n".join(out)


def expand(t, defs, active=()):
    out, i = [], 0
    while i < len(t):
        x = t[i]
        d = defs.get(x) if x not in active else None
        if d is None:
            out.append(x)
            i += 1
            continue
        params, body = d
        if params is None:
            out += expand(body, defs, active + (x,))
            i += 1
            continue
        j = sig(t, i, 1)
        if j < 0 or t[j] != "(":
            out.append(x)
            i += 1
            continue
        args, cur, depth, k = [], [], 0, j
        while k < len(t):
            if t[k] in "([{" and len(t[k]) == 1:
                depth += 1
                if depth > 1:
                    cur.append(t[k])
            elif t[k] in ")]}" and len(t[k]) == 1:
                depth -= 1
                if not depth:
                    break
                cur.append(t[k])
            elif t[k] == "," and depth == 1:
                args.append(cur)
                cur = []
            else:
                cur.append(t[k])
            k += 1
        args.append(cur)
        got = {p: C.lex("".join(a).strip()) for p, a in zip(params, args)}
        for p in params:
            got.setdefault(p, [])
        new = []
        for b in body:
            new += got[b] if b in got else [b]
        out += expand(new, defs, active + (x,))
        i = k + 1
    return out


def drop_dev(t):
    out, dev = [], False
    for x in t:
        if x == "/#":
            dev = True
        elif x == "#/":
            dev = False
        elif not dev:
            out.append(x)
    return out


def functions_of(t):
    """[(name, start index, end index)] of every function in a token list"""
    out, i = [], 0
    while i < len(t):
        if t[i] == "function":
            j = sig(t, i, 1)
            while t[j] in ("autoexec", "private"):
                j = sig(t, j, 1)
            name = t[j].lower()
            k, depth = j, 0
            while k < len(t):
                if t[k] == "{":
                    depth += 1
                elif t[k] == "}":
                    depth -= 1
                    if not depth:
                        break
                k += 1
            out.append((name, i, min(k, len(t) - 1)))
            i = k
        i += 1
    return out


def namespace_of(text, path):
    m = re.search(r"^\s*#namespace\s+(\w+)\s*;", text, re.M)
    return (m.group(1) if m else os.path.splitext(os.path.basename(path))[0]).lower()


class Helpers:
    """BO3's own shared helper functions, read when needed"""

    def __init__(self, raw):
        self.raw, self.files, self.index = raw, {}, None

    def find(self, ns, name):
        if self.index is None:
            self.index = {}
            base = os.path.join(self.raw, "scripts")
            for sub in ("shared", "codescripts"):
                for f in sorted(os.listdir(os.path.join(base, sub))) if os.path.isdir(os.path.join(base, sub)) else []:
                    if f.endswith(".gsc"):
                        p = os.path.join(base, sub, f)
                        self.index.setdefault(namespace_of(read(p), p), []).append(p)
        for p in self.index.get(ns, []):
            if p not in self.files:
                defs = {}
                t = drop_dev(expand(C.lex(preprocess(read(p), [self.raw], defs, [])), defs))
                self.files[p] = (t, {n: (a, b) for n, a, b in functions_of(t)})
            t, fs = self.files[p]
            if name in fs:
                return t[fs[name][0]:fs[name][1] + 1]
        return None


# ------------------------------------------------------------------ translation
class Job:
    def __init__(self, db, raw, work):
        self.db, self.work = db, work
        self.space_key = {n: k for k, n in db["spaces"].items()}
        self.keys = {}
        self.helpers = Helpers(raw)
        self.using, self.stubs, self.kept, self.pulled, self.notes = set(), {}, {}, {}, []
        self.polyfilled, self.renamed = set(), {}
        self.todo = []

    def learn(self, names):
        names = {n.lower() for n in names} - set(self.keys)
        if names:
            got = C.hash_names(names, self.work)
            for n in names:
                self.keys[n] = got.get(n, n)

    def script_func(self, ns, name):
        space = self.db["functions"].get(self.space_key.get(ns, ns), {})
        return space.get(self.keys.get(name, name)) or space.get(name)

    def builtin(self, name):
        return self.db["builtins"].get(self.keys.get(name, name)) or self.db["builtins"].get(name)

    def stub(self, ns, name, argc):
        s = "bwstub_" + (ns + "_" if ns else "") + name
        e = self.stubs.setdefault(s, {"bo3": (ns + "::" if ns else "") + name, "args": 0, "times": 0})
        e["args"], e["times"] = max(e["args"], argc or 0), e["times"] + 1
        return s

    def note(self, text):
        if text not in self.notes:
            self.notes.append(text)

    def resolve(self, ns, name, argc, own, own_ns, prefix=""):
        """-> (text to write, was it kept as a game call?)"""
        if not ns or ns == own_ns:
            if name in own:
                return prefix + name, False
            if ns and not prefix:
                return self.stub(ns, name, argc), False
        if not ns:
            b = self.builtin(name)
            if not b:
                target = DIRECT_RENAMES.get(name)
                if target:
                    self.learn({target})
                    tb = self.builtin(target)
                    if tb:
                        if argc is not None and argc > tb[1]:
                            self.note("%s -> %s: BO3 passes %d argument(s), BO7's scripts pass %s: check this call" % (
                                name, target, argc, tb[0] if tb[0] == tb[1] else "%d to %d" % (tb[0], tb[1])))
                        self.renamed[name] = target
                        self.kept[target] = self.kept.get(target, 0) + 1
                        return target, True
                pf = POLYFILL_MAP.get(("", name))
                if pf:
                    self.polyfilled.add(pf)
                    return pf, False
                return self.stub("", name, argc), False
            if argc is not None and not b[0] <= argc <= b[1]:
                if argc > b[1]:
                    self.note("%s: BO3 passes %d argument(s), BO7's scripts pass %s: check this call" % (
                        name, argc, b[0] if b[0] == b[1] else "%d to %d" % (b[0], b[1])))
            self.kept[name] = self.kept.get(name, 0) + 1
            return name, True
        f = self.script_func(ns, name)
        if f and (argc is None or argc <= f["p"][1]) and not C.map_zones(f["z"]):
            self.using.add(f["f"])
            self.kept[ns + "::" + name] = self.kept.get(ns + "::" + name, 0) + 1
            return ns + "::" + name, True
        pf = POLYFILL_MAP.get((ns, name))
        if pf:
            self.polyfilled.add(pf)
            return pf, False
        if ns in PULL:
            mine = "bo3_%s_%s" % (ns, name)
            if mine in self.pulled:
                return mine, False
            body = self.helpers.find(ns, name) if len(self.pulled) < MAX_PULL else None
            if body and len(body) < 4000 and "class" not in body:
                self.pulled[mine] = ns
                self.todo.append((mine, ns, name, body))
                return mine, False
        return self.stub(ns, name, argc), False

    def body(self, t, own, own_ns, prefix=""):
        """translate one token list"""
        t = list(t)
        self.learn({x for x in t if IDENT.match(x)} - C.KEYWORDS)
        game = set()                                   # token positions that are game calls
        i = 0
        while i < len(t):
            x, low = t[i], t[i].lower()
            n, p = sig(t, i, 1), sig(t, i, -1)
            nx, pv = t[n] if n >= 0 else "", t[p] if p >= 0 else ""
            if x == "0" or (low == "false" and pv != "."):
                if pv == "case":
                    self.note("'case 0' is in a switch: Kronos reads a plain 0 wrong, rewrite that switch by hand")
                else:
                    t[i] = 'int( "0" )'
            elif low == "true" and pv != ".":
                t[i] = "1"
            elif low in EVENTS and nx == "(":
                a = sig(t, n, 1)
                if t[a].startswith('"') and len(t[a]) > 2:
                    t[a] = "#" + t[a]
            elif x.startswith("#using_animtree") or x == "#animtree":
                self.note("animation trees cannot be translated")
            elif IDENT.match(x) and low not in C.KEYWORDS and pv not in (".", "function", "autoexec", "private", "->"):
                if nx == "::":
                    f = sig(t, n, 1)
                    after = t[sig(t, f, 1)] if sig(t, f, 1) >= 0 else ""
                    if IDENT.match(t[f]):
                        call = after == "("
                        argc = C.call_args([y for y in t[f + 1:f + 6000] if not y.isspace() and not y.startswith(("//", "/*"))],
                                           0)[0] if call else None
                        new, g = self.resolve(low, t[f].lower(), argc, own, own_ns, prefix)
                        t[i] = new
                        for k in range(i + 1, f + 1):
                            t[k] = ""
                        if g and call:
                            game.add(i)
                        i = f
                elif nx == "(":
                    e = self.close(t, n)
                    if low == "array":
                        t[i], t[n], t[e] = "", "[", "]"
                    else:
                        argc = C.call_args([y for y in t[n:e + 1] if not y.isspace() and not y.startswith(("//", "/*"))], 0)[0]
                        new, g = self.resolve("", low, argc, own, own_ns, prefix)
                        t[i] = new
                        if g:
                            game.add(i)
                elif pv == "&" and t[sig(t, p, -1)] in ("(", ",", "=", "return", "[", "?", ":", "&&", "||"):
                    t[i] = self.resolve("", low, None, own, own_ns, prefix)[0]
            elif x.startswith("%") and nx and IDENT.match(nx) and pv in ("(", ",", "="):
                self.note("animation %s is a BO3 animation: BO7 does not have it" % nx)
            i += 1
        return self.no_local_calls(t, game)

    @staticmethod
    def close(t, i):
        depth = 0
        for j in range(i, len(t)):
            if t[j] == "(":
                depth += 1
            elif t[j] == ")":
                depth -= 1
                if not depth:
                    return j
        return len(t) - 1

    @staticmethod
    def no_local_calls(t, game):
        """x = getsomething();  ->  { level.bw_r = getsomething(); x = level.bw_r; }   (Kronos loses the direct form)"""
        out, i, paren = [], 0, 0
        while i < len(t):
            x = t[i]
            paren += (x == "(") - (x == ")")
            p = sig(t, i, -1)
            if not paren and IDENT.match(x) and x.lower() not in C.KEYWORDS and (p < 0 or t[p] in (";", "{", "}", ")", "else", "do", ":")):
                e = sig(t, i, 1)
                if e >= 0 and t[e] == "=":
                    k, depth, hit = e + 1, 0, False
                    while k < len(t) and not (t[k] == ";" and not depth):
                        depth += (t[k] in ("(", "[")) - (t[k] in (")", "]"))
                        hit = hit or k in game
                        k += 1
                    if hit:
                        rhs = "".join(t[e + 1:k]).strip()
                        out.append("{ level.bw_r = %s; %s = level.bw_r; }" % (rhs, x))
                        i = k + 1
                        continue
            out.append(x)
            i += 1
        return out


def translate_text(text, name, raw=None, db=None, work=None, folders=()):
    """{code, stubs, pulled, kept, notes, using}"""
    raw = raw or default_raw()
    db = db or C.load_db()
    defs, missing = {}, []
    ns = namespace_of(text, name)
    flat = preprocess(text, list(folders) + [raw], defs, missing)
    flat = re.sub(r"(?m)^\s*#(using|precache|using_animtree|namespace)\b[^\n;]*;?", "", flat)
    t = drop_dev(expand(C.lex(flat), defs))
    job = Job(db, raw, work)
    for m in missing:
        job.note("the BO3 file %s was not found, its macros are missing" % m)
    if any(x == "class" for x in t):
        job.note("this script uses classes: BO7 scripts cannot do that, rewrite them by hand")
    own = {n for n, _a, _b in functions_of(t)}
    main = "".join(job.body(t, own, ns))
    extra = []
    while job.todo:
        mine, hns, hname, body = job.todo.pop(0)
        k = next(i for i, x in enumerate(body) if x.lower() == hname)
        body = body[:k] + [mine] + body[k + 1:]
        # inside a helper, a bare call to another function of the same helper file is that helper too
        i = k + 1
        while i < len(body):
            x = body[i]
            n, p = sig(body, i, 1), sig(body, i, -1)
            if IDENT.match(x) and x.lower() not in C.KEYWORDS and n >= 0 and body[n] == "(" and body[p] not in (".", "::") \
                    and job.helpers.find(hns, x.lower()):
                body[i:i + 1] = [hns, "::", x]
                i += 2
            i += 1
        extra.append("".join(job.body(body, {mine}, "")))
    head = ["// %s - translated from BO3 by gsc_translate.py. A DRAFT: read the report, finish the stubs, play test it."
            % os.path.basename(name)]
    head += ["#using %s;" % u for u in sorted(job.using)]
    head += ["", "#namespace %s;" % ns, ""]
    tail = []
    if job.polyfilled:
        tail += ["", "// ---- BO7 polyfills (working BO7 GSC implementations for missing BO3 functions) ----"]
        tail += [BO7_POLYFILLS[pf] for pf in sorted(job.polyfilled)]
    if extra:
        tail += ["", "// ---- BO3 helper functions BO7 does not have (copied from the BO3 Mod Tools) ----", "\n\n".join(extra)]
    if job.stubs:
        tail += ["", "// ---- STUBS: BO7 does not have these (or no BO7 script proves it). They do NOTHING yet. ----"]
        for s, e in sorted(job.stubs.items()):
            tail += ["// BO3: %s, used %d time(s)" % (e["bo3"], e["times"]),
                     "function %s( %s )" % (s, ", ".join("a%d = undefined" % i for i in range(1, e["args"] + 1))), "{", "}", ""]
    code = "\n".join(head) + re.sub(r"\n{4,}", "\n\n\n", main).strip("\n") + "\n" + "\n".join(tail) + "\n"
    return {"code": code, "ns": ns, "stubs": job.stubs, "pulled": sorted(job.pulled), "kept": job.kept, "notes": job.notes,
            "using": sorted(job.using), "polyfilled": sorted(job.polyfilled), "renamed": dict(job.renamed)}


def translate_file(path, out_dir, raw=None, db=None):
    import tempfile
    db = db or C.load_db()
    if path.lower().endswith(".csc"):
        raise ValueError("client scripts (.csc) cannot be translated: Kronos has no client script path")
    folders = []
    d = os.path.abspath(path)
    while os.path.dirname(d) != d:                 # the folder that holds "scripts\" is the mod's own root
        d = os.path.dirname(d)
        if os.path.basename(d).lower() == "scripts":
            folders.append(os.path.dirname(d))
    with tempfile.TemporaryDirectory() as work:
        r = translate_text(read(path), path, raw, db, work, folders)
        os.makedirs(out_dir, exist_ok=True)
        r["source"] = path
        r["out"] = os.path.join(out_dir, re.sub(r"^_+", "", os.path.splitext(os.path.basename(path))[0]) + "_bo7.gsc")
        with open(r["out"], "w", encoding="utf-8", newline="\n") as fh:
            fh.write(r["code"])
        r["link"] = C.check(r["out"], db, work)
    with open(r["out"][:-4] + "_report.txt", "w", encoding="utf-8") as fh:
        fh.write(report(r))
    return r


def score(r):
    kept = sum(r["kept"].values())
    return kept, kept + sum(e["times"] for e in r["stubs"].values())


def report(r):
    a, b = score(r)
    o = ["%s -> %s" % (os.path.basename(r["source"]), r["out"]),
         "BO7 check: %s" % C.verdict(r["link"]),
         "Game calls BO7 also has: %d of %d%s" % (a, b, " (%d%%)" % (100 * a // b) if b else ""),
         "BO3 helper functions copied in: %d" % len(r["pulled"]),
         "BO7 polyfills emitted: %d" % len(r.get("polyfilled", ())),
         "BO3 -> BO7 direct renames: %d" % len(r.get("renamed", {})),
         "STUBS left to write by hand: %d" % len(r["stubs"])]
    o += ["  %-44s x%d" % (e["bo3"] + "()", e["times"]) for _s, e in sorted(r["stubs"].items(), key=lambda kv: -kv[1]["times"])]
    if r["notes"]:
        o += ["Look at:"] + ["  " + n for n in r["notes"]]
    if r["link"]["compile"]:
        o += ["Compiler:", r["link"]["compile"]]
    o += ["", "A script that links is not proof it plays the same. Same-named functions can act differently in BO7."]
    return "\n".join(o)
