| task | fault | dataset | nesso hit | nesso position | nesso bytes | grep hit | grep position | grep bytes | paired |
| --- | --- | --- | --- | ---: | ---: | --- | ---: | ---: | --- |
| hard-para-01-otlp | payment-failure | otlp | yes | 1 | 3045 | no | - | 3835 | win |
| hard-para-02-otlp | payment-failure | otlp | yes | 1 | 3048 | yes | 1 | 3470 | win |
| hard-para-03-otlp | product-catalog-lock-contention | otlp | yes | 1 | 3057 | no | - | 356 | win |
| hard-para-04-otlp | recommendation-cache-failure | otlp | no | - | 3362 | no | - | 269 | tie |
| hard-para-06-bgl | KERNNOETH | bgl | yes | 1 | 3662 | no | - | 1827 | win |
| hard-para-07-bgl | KERNSTOR | bgl | no | - | 3285 | no | - | 541 | tie |
| hard-para-08-bgl | MONPOW | bgl | no | - | 5118 | no | - | 1830 | tie |
| hard-para-09-bgl | MASABNORM | bgl | no | - | 3385 | no | - | 668 | tie |
| hard-para-11-bgl | KERNMC | bgl | yes | 7 | 3444 | no | - | 2324 | win |
| hard-para-12-bgl | APPCHILD | bgl | no | - | 3287 | no | - | 1127 | tie |
| hard-para-13-bgl | KERNRTSP | bgl | no | - | 3749 | no | - | 1990 | tie |
| hard-para-14-bgl | KERNSOCK | bgl | no | - | 3358 | no | - | 2845 | tie |
| hard-para-16-bgl | KERNMNTF | bgl | no | - | 3610 | no | - | 1556 | tie |
| hard-para-17-bgl | KERNTERM | bgl | no | - | 3637 | no | - | 668 | tie |
| hard-cause-01-otlp | payment-failure | otlp | yes | 3 | 3079 | no | - | 2683 | win |
| hard-cause-02-otlp | payment-failure | otlp | no | - | 3130 | no | - | 2683 | tie |
| hard-cause-03-otlp | product-catalog-lock-contention | otlp | yes | 4 | 3837 | no | - | 3826 | win |
| hard-cause-04-otlp | recommendation-cache-failure | otlp | no | - | 3382 | no | - | 4128 | tie |
| hard-cause-06-bgl | KERNNOETH | bgl | no | - | 3488 | no | - | 2845 | tie |
| hard-cause-07-bgl | KERNSTOR | bgl | no | - | 3447 | no | - | 1769 | tie |
| hard-cause-08-bgl | MONPOW | bgl | no | - | 3476 | no | - | 2910 | tie |
| hard-cause-09-bgl | MASABNORM | bgl | no | - | 3217 | no | - | 668 | tie |
| hard-cause-11-bgl | KERNMC | bgl | yes | 10 | 3337 | no | - | 2292 | win |
| hard-cause-12-bgl | APPCHILD | bgl | no | - | 4013 | no | - | 1127 | tie |
| hard-cause-13-bgl | KERNRTSP | bgl | no | - | 3158 | no | - | 668 | tie |
| hard-cause-14-bgl | KERNSOCK | bgl | yes | 1 | 3369 | no | - | 1654 | win |
| hard-cause-16-bgl | KERNMNTF | bgl | no | - | 3345 | no | - | 270 | tie |
| hard-cause-17-bgl | KERNTERM | bgl | no | - | 3995 | no | - | 402 | tie |

| arm | tasks with fault line | errors | total bytes | median bytes |
| --- | ---: | ---: | ---: | ---: |
| nesso | 9 / 28 | 0 | 97320 | 3375.5 |
| grep | 1 / 28 | 0 | 51231 | 1798 |

Paired per task, nesso against grep: 9 win, 19 tie, 0 loss.

Development-only report of the dev split; not a published result.
