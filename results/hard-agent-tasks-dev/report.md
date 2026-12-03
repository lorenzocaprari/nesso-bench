| task | fault | dataset | nesso hit | nesso position | nesso bytes | grep hit | grep position | grep bytes | paired |
| --- | --- | --- | --- | ---: | ---: | --- | ---: | ---: | --- |
| hard-para-01-otlp | payment-failure | otlp | no | - | 2532 | no | - | 1976 | tie |
| hard-para-02-otlp | payment-failure | otlp | no | - | 2530 | no | - | 1388 | tie |
| hard-para-03-otlp | product-catalog-lock-contention | otlp | yes | 1 | 3809 | no | - | 356 | win |
| hard-para-04-otlp | recommendation-cache-failure | otlp | no | - | 3038 | no | - | 269 | tie |
| hard-para-06-bgl | KERNNOETH | bgl | yes | 1 | 3762 | no | - | 1827 | win |
| hard-para-07-bgl | KERNSTOR | bgl | no | - | 3385 | no | - | 541 | tie |
| hard-para-08-bgl | MONPOW | bgl | no | - | 5218 | no | - | 1830 | tie |
| hard-para-09-bgl | MASABNORM | bgl | no | - | 3485 | no | - | 668 | tie |
| hard-para-11-bgl | KERNMC | bgl | yes | 7 | 3544 | no | - | 2324 | win |
| hard-para-12-bgl | APPCHILD | bgl | no | - | 3387 | no | - | 1127 | tie |
| hard-para-13-bgl | KERNRTSP | bgl | no | - | 3849 | no | - | 1990 | tie |
| hard-para-14-bgl | KERNSOCK | bgl | no | - | 3458 | no | - | 2845 | tie |
| hard-para-16-bgl | KERNMNTF | bgl | no | - | 3710 | no | - | 1556 | tie |
| hard-para-17-bgl | KERNTERM | bgl | no | - | 3737 | no | - | 668 | tie |
| hard-cause-01-otlp | payment-failure | otlp | no | - | 2606 | no | - | 2683 | tie |
| hard-cause-02-otlp | payment-failure | otlp | no | - | 2416 | no | - | 2683 | tie |
| hard-cause-03-otlp | product-catalog-lock-contention | otlp | no | - | 2600 | no | - | 3824 | tie |
| hard-cause-04-otlp | recommendation-cache-failure | otlp | no | - | 2736 | no | - | 4132 | tie |
| hard-cause-06-bgl | KERNNOETH | bgl | no | - | 3588 | no | - | 2845 | tie |
| hard-cause-07-bgl | KERNSTOR | bgl | no | - | 3547 | no | - | 1769 | tie |
| hard-cause-08-bgl | MONPOW | bgl | no | - | 3576 | no | - | 2910 | tie |
| hard-cause-09-bgl | MASABNORM | bgl | no | - | 3317 | no | - | 668 | tie |
| hard-cause-11-bgl | KERNMC | bgl | yes | 10 | 3437 | no | - | 2292 | win |
| hard-cause-12-bgl | APPCHILD | bgl | no | - | 4113 | no | - | 1127 | tie |
| hard-cause-13-bgl | KERNRTSP | bgl | no | - | 3258 | no | - | 668 | tie |
| hard-cause-14-bgl | KERNSOCK | bgl | yes | 1 | 3469 | no | - | 1654 | win |
| hard-cause-16-bgl | KERNMNTF | bgl | no | - | 3445 | no | - | 270 | tie |
| hard-cause-17-bgl | KERNTERM | bgl | no | - | 4095 | no | - | 402 | tie |

| arm | tasks with fault line | errors | total bytes | median bytes |
| --- | ---: | ---: | ---: | ---: |
| nesso | 5 / 28 | 0 | 95647 | 3463.5 |
| grep | 0 / 28 | 0 | 47292 | 1711.5 |

Paired per task, nesso against grep: 5 win, 23 tie, 0 loss.

Development-only report of the dev split; not a published result.
