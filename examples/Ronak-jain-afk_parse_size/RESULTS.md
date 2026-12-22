# Parse size probe (#54)

```
python 3.12.7  reps=3 (median ms)
shape                         chars     median        min  parse_ok
huge string field            16,491        0.4        0.3      True
huge string field            32,875        0.6        0.6      True
huge string field            65,643        1.6        1.4      True
huge string field           131,179        3.2        3.1      True
huge string field           262,251        5.6        4.7      True
huge string field           524,395       10.5        9.4      True
huge string field         1,048,683       37.3       25.3      True
huge string field         2,097,259       54.5       40.8      True
huge string field         4,194,411       91.1       81.2      True
reasoning + JSON             16,384        0.4        0.4      True
reasoning + JSON             32,768        0.7        0.7      True
reasoning + JSON             65,536        1.5        1.4      True
reasoning + JSON            131,072        2.8        2.8      True
reasoning + JSON            262,144        5.8        5.8      True
reasoning + JSON            524,288       12.6       11.3      True
reasoning + JSON          1,048,576       23.6       22.8      True
reasoning + JSON          2,097,152       50.7       48.2      True
reasoning + JSON          4,194,304       91.1       90.5      True
1,000 unclosed openers       16,384       15.9       15.7     False
1,000 unclosed openers       32,768       19.1       18.0     False
1,000 unclosed openers       65,536       26.3       25.3     False
1,000 unclosed openers      131,072       36.7       36.0     False
1,000 unclosed openers      262,144       60.7       59.7     False
1,000 unclosed openers      524,288      111.5      108.3     False
1,000 unclosed openers    1,048,576      200.9      197.0     False
1,000 unclosed openers    2,097,152      380.2      379.8     False
1,000 unclosed openers    4,194,304      776.8      755.9     False
repeated deep failures       16,384       10.2       10.1     False
repeated deep failures       32,768       10.5       10.5     False
repeated deep failures       65,536       11.5       11.5     False
repeated deep failures      131,072       13.5       13.3     False
repeated deep failures      262,144       17.2       17.1     False
```

Run on d8ecbc4, after the failed-decode cap (#65), so timings differ from the v0.6.2 figures in CHANGELOG.md.
