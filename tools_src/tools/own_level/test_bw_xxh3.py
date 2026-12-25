"""py -3.15 -B test_bw_xxh3.py   (needs the xxhash package to compare with)"""
import random, time, unittest, xxhash, bw_xxh3 as X
class Same(unittest.TestCase):
    def test_lengths(s):
        r = random.Random(4)
        for n in [*range(241), 241, 255, 256, 257, 319, 320, 321, 1023, 1024, 1025, 1087, 1088, 1089, 2048, 2049, 5000, 65536, 4096 * 1024 + 1, 4097 * 1024, 9_000_001] + [r.randrange(241, 40000) for _ in range(150)]:
            d = r.randbytes(n); s.assertEqual(X.digest(d), xxhash.xxh3_64_digest(d), n)
    def test_speed(s):
        d = random.Random(1).randbytes(50_000_000); t = time.time(); s.assertEqual(X.digest(d), xxhash.xxh3_64_digest(d)); print('50 MB in %.1f s' % (time.time() - t))
unittest.main()
