| task | fault | dataset | nesso hit | nesso position | nesso bytes | grep hit | grep position | grep bytes | paired |
| --- | --- | --- | --- | ---: | ---: | --- | ---: | ---: | --- |
| exact-01-otlp | recommendation-cache-failure | otlp | yes | 1 | 2734 | yes | 2 | 4358 | win |
| exact-01-containers | recommendation-cache-failure | containers | yes | 1 | 1377 | yes | 1 | 966 | loss |
| exact-02-otlp | payment-failure | otlp | no | - | 2780 | yes | 42 | 17246 | loss |
| exact-02-containers | payment-failure | containers | yes | 2 | 5537 | yes | 8 | 3725 | loss |
| exact-03-otlp | product-catalog-lock-contention | otlp | yes | 1 | 2910 | yes | 1 | 627 | loss |
| exact-04-otlp | recommendation-cache-failure | otlp | yes | 1 | 2734 | yes | 2 | 4389 | win |
| exact-04-containers | recommendation-cache-failure | containers | yes | 1 | 1377 | yes | 1 | 966 | loss |
| para-01-otlp | payment-failure | otlp | yes | 5 | 2892 | yes | 11734 | 19463946 | win |
| para-01-containers | payment-failure | containers | yes | 5 | 7439 | yes | 2222 | 1753344 | win |
| para-02-otlp | recommendation-cache-failure | otlp | yes | 2 | 2710 | yes | 24340 | 19463946 | win |
| para-02-containers | recommendation-cache-failure | containers | yes | 3 | 4090 | yes | 5546 | 1936666 | win |
| para-03-otlp | product-catalog-lock-contention | otlp | yes | 1 | 2897 | yes | 15464 | 19027955 | win |
| para-04-otlp | recommendation-cache-failure | otlp | yes | 2 | 2730 | yes | 10273 | 7359998 | win |
| para-04-containers | recommendation-cache-failure | containers | yes | 3 | 4080 | yes | 3647 | 1416671 | win |
| cause-01-otlp | payment-failure | otlp | yes | 1 | 2864 | yes | 1132 | 1390164 | win |
| cause-01-containers | payment-failure | containers | yes | 5 | 7436 | yes | 708 | 445133 | win |
| cause-02-otlp | recommendation-cache-failure | otlp | no | - | 2921 | yes | 24340 | 19463946 | loss |
| cause-02-containers | recommendation-cache-failure | containers | yes | 2 | 4070 | yes | 6085 | 2101241 | win |
| cause-03-otlp | product-catalog-lock-contention | otlp | yes | 1 | 2879 | yes | 16554 | 19463946 | win |
| cause-04-otlp | recommendation-cache-failure | otlp | yes | 3 | 2740 | yes | 3483 | 2916956 | win |
| cause-04-containers | recommendation-cache-failure | containers | yes | 3 | 4080 | yes | 1663 | 673553 | win |

| arm | tasks with fault line | errors | total bytes | median bytes |
| --- | ---: | ---: | ---: | ---: |
| nesso | 19 / 21 | 0 | 73277 | 2892 |
| grep | 21 / 21 | 0 | 116909742 | 1416671 |

Paired per task, nesso against grep: 15 win, 0 tie, 6 loss.

Development-only report of the dev split; not a published result.
