"""Battlefront II (2017) heroes: the bodies body_make_bf17.py made new from the original parts (bodies_src/bf17/<key>.npz)."""
import json, os, re
import numpy as np
import body_tools as T
SRC = T.DATA + '/bf17/'
HERO = {21: 'clone17', 23: 'storm17', 25: 'scout17', 367: 'luke', 368: 'han', 369: 'leia', 370: 'boba', 371: 'maul', 373: 'palpatine', 374: 'anakin', 376: 'dooku', 377: 'kylo', 378: 'rey',
        379: 'finn', 380: 'phasma', 381: 'iden', 382: 'lando', 383: 'bossk', 384: 'chewbacca', 385: 'deathtrooper', 386: 'arc', 387: 'fo_stormtrooper', 388: 'sith_trooper', 389: 'snowtrooper',
        390: 'repcom', 391: 'wookiee', 397: 'del', 398: 'hask', 399: 'zay', 400: 'shriv', 401: 'imperial_officer', 402: 'isb_agent', 403: 'honor_guard', 404: 'rocket_trooper', 405: 'pilot',
        406: 'resistance_spy', 407: 'gunner', 408: 'gleb', 409: 'c3po', 410: 'jump_cop', 415: 'flametrooper', 416: 'fo_snowtrooper', 567: 'sandtrooper', 568: 'clone_scout', 569: 'rebel_trooper',
        570: 'navy_crewman', 571: 'civilian', 572: 'gleb_gang', 574: 'rodian', 575: 'twilek', 576: 'zabrak', 577: 'nikto', 578: 'quarren', 579: 'sullustan', 580: 'weequay', 581: 'mirialan',
        582: 'abednedo', 583: 'aqualish', 584: 'dressellian', 585: 'ishitib', 586: 'duros', 32: 'obi', 372: 'yoda', 396: 'bb9e', 411: 'gamorrean', 412: 'jawa', 413: 'kaminoan', 414: 'ewok', 573: 'messenger', 593: 'sentry'}


def name_of(pic):
    """the material name the BO3 project gave this picture"""
    s = re.sub(r'_(cs|c|ca|cm|rgba|da)$', '', re.sub('^t_', '', os.path.splitext(os.path.basename(pic))[0].lower()))
    return 'zm_outbreak_hero_bf17t_' + re.sub('[^a-z0-9]+', '_', s).strip('_')


def remade(parts, h, book):
    """the guessed rig of the BO3 body can not be mended corner by corner: take the body that was fitted again"""
    d = np.load(SRC + HERO[h['idx']] + '.npz'); meshes, new = [], {}; here = {b[0]: i for i, b in enumerate(parts[0][0])}
    to = np.array([here.get(b[0], 0) for b in json.load(open(SRC + 'bo3_bones.json'))], 'i2')      # three older heroes have a shorter list of bones
    for i, pic in enumerate(d['pics']):
        n = str(pic)[1:] if str(pic)[0] == '=' else name_of(str(pic)); a = {c: d['%s%d' % (c, i)] for c in ('vp', 'vn', 'u0', 'f', 'wb', 'wv')}; a['wb'] = to[a['wb']]; meshes.append(T.mesh(n, *a.values()))
        if str(pic)[0] != '=' and (n not in book.j['material'] or str(pic).startswith('F:')):
            new[n] = str(pic)
    return [(parts[0][0], meshes, T.painted(book, new) if new else parts[0][2])]


FIX = {i: remade for i in HERO}
