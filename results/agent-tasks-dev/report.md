| task | fault | dataset | nesso hit | nesso position | nesso bytes | grep hit | grep position | grep bytes | paired |
| --- | --- | --- | --- | ---: | ---: | --- | ---: | ---: | --- |
| exact-01-otlp | recommendation-cache-failure | otlp | yes | 1 | 2714 | yes | 2 | 4092 | win |
| exact-01-containers | recommendation-cache-failure | containers | yes | 1 | 1371 | yes | 1 | 966 | loss |
| exact-02-otlp | payment-failure | otlp | no | - | 2760 | no | - | 4267 | tie |
| exact-02-containers | payment-failure | containers | yes | 2 | 5517 | yes | 8 | 3725 | loss |
| exact-03-otlp | product-catalog-lock-contention | otlp | yes | 1 | 2890 | yes | 1 | 627 | loss |
| exact-04-otlp | recommendation-cache-failure | otlp | yes | 1 | 2714 | yes | 2 | 4150 | win |
| exact-04-containers | recommendation-cache-failure | containers | yes | 1 | 1371 | yes | 1 | 966 | loss |
| para-01-otlp | payment-failure | otlp | yes | 5 | 2872 | no | - | 3378 | win |
| para-01-containers | payment-failure | containers | yes | 5 | 7419 | no | - | 291 | win |
| para-02-otlp | recommendation-cache-failure | otlp | yes | 2 | 2690 | no | - | 269 | win |
| para-02-containers | recommendation-cache-failure | containers | yes | 3 | 4070 | no | - | 154 | win |
| para-03-otlp | product-catalog-lock-contention | otlp | yes | 1 | 2877 | yes | 1 | 627 | loss |
| para-04-otlp | recommendation-cache-failure | otlp | yes | 2 | 2710 | no | - | 5785 | win |
| para-04-containers | recommendation-cache-failure | containers | yes | 3 | 4060 | no | - | 1597 | win |
| cause-01-otlp | payment-failure | otlp | yes | 1 | 2844 | no | - | 634 | win |
| cause-01-containers | payment-failure | containers | yes | 5 | 7416 | yes | 5 | 6003 | loss |
| cause-02-otlp | recommendation-cache-failure | otlp | no | - | 2901 | no | - | 8044 | tie |
| cause-02-containers | recommendation-cache-failure | containers | yes | 2 | 4050 | no | - | 1498 | win |
| cause-03-otlp | product-catalog-lock-contention | otlp | yes | 1 | 2859 | yes | 1 | 627 | loss |
| cause-04-otlp | recommendation-cache-failure | otlp | yes | 3 | 2720 | no | - | 5785 | win |
| cause-04-containers | recommendation-cache-failure | containers | yes | 3 | 4060 | no | - | 9032 | win |

| arm | tasks with fault line | errors | total bytes | median bytes |
| --- | ---: | ---: | ---: | ---: |
| nesso | 19 / 21 | 0 | 72885 | 2872 |
| grep | 9 / 21 | 0 | 62517 | 1597 |

Paired per task, nesso against grep: 12 win, 2 tie, 7 loss.

Development-only report of the dev split; not a published result.
