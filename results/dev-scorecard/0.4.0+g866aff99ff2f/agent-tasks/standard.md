| task | fault | dataset | nesso hit | nesso position | nesso bytes | grep hit | grep position | grep bytes | paired |
| --- | --- | --- | --- | ---: | ---: | --- | ---: | ---: | --- |
| exact-01-otlp | recommendation-cache-failure | otlp | yes | 1 | 2134 | yes | 4 | 4102 | win |
| exact-01-containers | recommendation-cache-failure | containers | yes | 1 | 1349 | yes | 1 | 966 | loss |
| exact-02-otlp | payment-failure | otlp | no | - | 2739 | no | - | 4274 | tie |
| exact-02-containers | payment-failure | containers | yes | 1 | 5424 | yes | 8 | 3725 | loss |
| exact-03-otlp | product-catalog-lock-contention | otlp | yes | 1 | 3434 | yes | 1 | 1672 | loss |
| exact-04-otlp | recommendation-cache-failure | otlp | yes | 1 | 2134 | yes | 4 | 4095 | win |
| exact-04-containers | recommendation-cache-failure | containers | yes | 1 | 1349 | yes | 1 | 966 | loss |
| exact-06-otlp | ad-manual-gc | otlp | yes | 3 | 2442 | yes | 6 | 3516 | win |
| exact-06-containers | ad-manual-gc | containers | yes | 1 | 2002 | yes | 2 | 1257 | loss |
| exact-07-otlp | payment-unreachable | otlp | no | - | 2731 | no | - | 4595 | tie |
| exact-07-containers | payment-unreachable | containers | yes | 1 | 3970 | yes | 3 | 3336 | loss |
| exact-08-otlp | cart-failure | otlp | yes | 3 | 2636 | no | - | 4590 | win |
| para-01-otlp | payment-failure | otlp | yes | 1 | 3325 | no | - | 3835 | win |
| para-01-containers | payment-failure | containers | yes | 1 | 5900 | no | - | 291 | win |
| para-02-otlp | recommendation-cache-failure | otlp | yes | 1 | 3476 | no | - | 269 | win |
| para-02-containers | recommendation-cache-failure | containers | yes | 1 | 3960 | no | - | 154 | win |
| para-03-otlp | product-catalog-lock-contention | otlp | yes | 1 | 3303 | yes | 1 | 1672 | loss |
| para-04-otlp | recommendation-cache-failure | otlp | yes | 1 | 3330 | yes | 5 | 5781 | win |
| para-04-containers | recommendation-cache-failure | containers | yes | 1 | 3970 | no | - | 11977 | win |
| para-06-otlp | ad-manual-gc | otlp | yes | 9 | 3317 | yes | 1 | 2090 | loss |
| para-06-containers | ad-manual-gc | containers | no | - | 3742 | yes | 1 | 2503 | loss |
| para-07-otlp | payment-unreachable | otlp | yes | 1 | 3017 | no | - | 1589 | win |
| para-07-containers | payment-unreachable | containers | no | - | 4404 | no | - | 168 | tie |
| para-08-otlp | cart-failure | otlp | no | - | 3841 | no | - | 4128 | tie |
| para-08-containers | cart-failure | containers | no | - | 2890 | no | - | 4377 | tie |
| cause-01-otlp | payment-failure | otlp | yes | 1 | 3111 | no | - | 634 | win |
| cause-01-containers | payment-failure | containers | yes | 1 | 5900 | yes | 3 | 5619 | loss |
| cause-02-otlp | recommendation-cache-failure | otlp | no | - | 3542 | no | - | 8040 | tie |
| cause-02-containers | recommendation-cache-failure | containers | yes | 1 | 3970 | no | - | 1617 | win |
| cause-03-otlp | product-catalog-lock-contention | otlp | yes | 1 | 3559 | yes | 1 | 1672 | loss |
| cause-04-otlp | recommendation-cache-failure | otlp | yes | 1 | 3418 | yes | 5 | 5781 | win |
| cause-04-containers | recommendation-cache-failure | containers | yes | 1 | 3970 | yes | 10 | 9006 | win |
| cause-06-otlp | ad-manual-gc | otlp | yes | 1 | 3316 | no | - | 522 | win |
| cause-06-containers | ad-manual-gc | containers | yes | 1 | 4080 | no | - | 976 | win |
| cause-07-otlp | payment-unreachable | otlp | yes | 4 | 3168 | no | - | 5214 | win |
| cause-07-containers | payment-unreachable | containers | no | - | 4402 | no | - | 138 | tie |
| cause-08-otlp | cart-failure | otlp | no | - | 3920 | no | - | 2683 | tie |
| cause-08-containers | cart-failure | containers | no | - | 2820 | no | - | 204 | tie |

| arm | tasks with fault line | errors | total bytes | median bytes |
| --- | ---: | ---: | ---: | ---: |
| nesso | 28 / 38 | 0 | 129995 | 3374 |
| grep | 17 / 38 | 0 | 118034 | 2593 |

Paired per task, nesso against grep: 18 win, 9 tie, 11 loss.

Development-only report of the dev split; not a published result.
