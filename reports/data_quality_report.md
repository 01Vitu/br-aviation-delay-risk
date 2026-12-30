# Qualidade dos dados de aviação

Critérios de qualidade atendidos

VRA ingeridos **48/48**. Arquivos brutos presentes **48**. Duplicatas finais **0**.

## Filtros e deduplicação

Contagens por ano de partida prevista. Na ausência da data, usa-se o mês do arquivo (fallback_rows). domestic aplica tipo N e filtered acrescenta DI 0. As colunas bad indicam falhas de conversão. Anos externos ficam fora da saída.

| year | raw_rows | domestic | filtered | fallback_rows | bad_scheduled_dep | bad_actual_dep | bad_scheduled_arr | bad_actual_arr | outside_period | final_rows | duplicates_removed |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 2022 | 874927 | 738972 | 716137 | 29652 | 0 | 0 | 0 | 0 | False | 716136 | 1 |
| 2023 | 979361 | 800291 | 775884 | 33102 | 0 | 0 | 0 | 0 | False | 775872 | 12 |
| 2024 | 987031 | 796011 | 773482 | 30942 | 0 | 0 | 0 | 0 | False | 773481 | 1 |
| 2025 | 1006104 | 805216 | 783306 | 28498 | 0 | 0 | 0 | 0 | False | 783304 | 2 |
| 2026 | 22 | 1 | 1 | 0 | 0 | 0 | 0 | 0 | True | 0 | 0 |

## Atrasos fora de [-120, 1440] minutos

| year | rows_found | invalid_dep | invalid_arr |
| --- | --- | --- | --- |
| 2022 | 716136 | 428 | 434 |
| 2023 | 775872 | 447 | 445 |
| 2024 | 773481 | 142 | 141 |
| 2025 | 783304 | 381 | 381 |

## Taxas de nulos após deduplicação

| campo | nulos |
| --- | --- |
| airline_icao | 0.0000% |
| flight_number | 0.0000% |
| di_code | 0.0000% |
| line_type_code | 0.0000% |
| aircraft_icao | 0.0000% |
| seats | 0.0000% |
| origin_icao | 0.0000% |
| scheduled_dep | 0.0000% |
| actual_dep | 2.6544% |
| dest_icao | 0.0000% |
| scheduled_arr | 0.0000% |
| actual_arr | 2.6544% |
| flight_status | 0.0000% |
| justification_code | 100.0000% |
| departure_status | 2.6544% |
| arrival_status | 2.6544% |
| reference | 0.0000% |
| airline_name | 100.0000% |
| origin_name | 0.0000% |
| dest_name | 0.0000% |
| authorization_code | 100.0000% |

## Distribuições antes dos filtros

### line_type_code

Valores fora do recorte ou para revisão — C, G, I, None

| year | observed | n |
| --- | --- | --- |
| 2022 | C | 21893 |
| 2022 | G | 23802 |
| 2022 | I | 90258 |
| 2022 | N | 738972 |
| 2022 | NULO | 2 |
| 2023 | C | 24044 |
| 2023 | G | 28855 |
| 2023 | I | 126171 |
| 2023 | N | 800291 |
| 2024 | C | 22816 |
| 2024 | G | 24719 |
| 2024 | I | 143484 |
| 2024 | N | 796011 |
| 2024 | NULO | 1 |
| 2025 | C | 15258 |
| 2025 | G | 21462 |
| 2025 | I | 163708 |
| 2025 | N | 805216 |
| 2025 | NULO | 460 |
| 2026 | C | 1 |
| 2026 | G | 13 |
| 2026 | I | 7 |
| 2026 | N | 1 |

### di_code

Valores fora do recorte ou para revisão — 1, 2, 3, 4, 6, 7, 9, D, E

| year | observed | n |
| --- | --- | --- |
| 2022 | 0 | 836205 |
| 2022 | 1 | 4061 |
| 2022 | 2 | 13214 |
| 2022 | 3 | 3352 |
| 2022 | 4 | 3552 |
| 2022 | 6 | 5504 |
| 2022 | 7 | 4175 |
| 2022 | 9 | 3737 |
| 2022 | D | 849 |
| 2022 | E | 278 |
| 2023 | 0 | 938331 |
| 2023 | 1 | 4778 |
| 2023 | 2 | 14626 |
| 2023 | 3 | 3714 |
| 2023 | 4 | 3816 |
| 2023 | 6 | 5714 |
| 2023 | 7 | 3190 |
| 2023 | 9 | 4006 |
| 2023 | D | 913 |
| 2023 | E | 273 |
| 2024 | 0 | 948598 |
| 2024 | 1 | 5764 |
| 2024 | 2 | 11723 |
| 2024 | 3 | 3832 |
| 2024 | 4 | 2993 |
| 2024 | 6 | 5803 |
| 2024 | 7 | 2726 |
| 2024 | 9 | 4435 |
| 2024 | D | 912 |
| 2024 | E | 245 |
| 2025 | 0 | 968925 |
| 2025 | 1 | 3749 |
| 2025 | 2 | 8404 |
| 2025 | 3 | 4306 |
| 2025 | 4 | 5948 |
| 2025 | 6 | 5650 |
| 2025 | 7 | 3862 |
| 2025 | 9 | 4281 |
| 2025 | D | 804 |
| 2025 | E | 175 |
| 2026 | 0 | 22 |

### flight_status

Valores fora do recorte ou para revisão — nenhum

| year | observed | n |
| --- | --- | --- |
| 2022 | CANCELADO | 33335 |
| 2022 | REALIZADO | 841592 |
| 2023 | CANCELADO | 50155 |
| 2023 | REALIZADO | 929206 |
| 2024 | CANCELADO | 41781 |
| 2024 | REALIZADO | 945250 |
| 2025 | CANCELADO | 27629 |
| 2025 | REALIZADO | 978475 |
| 2026 | CANCELADO | 11 |
| 2026 | REALIZADO | 11 |

Cabeçalhos adicionais — codeshare, siglaicaoempresaaerea

## Hubs por decolagens em 2022–2023

| hub_rank | icao_code | airport_name | municipality | uf | latitude | longitude | train_departures_2022_2023 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | SBGR | Guarulhos - Governador André Franco Montoro | GUARULHOS | São Paulo | -23.435556 | -46.473056 | 168584 |
| 2 | SBSP | São Paulo/Congonhas - Deputado Freitas Nobre | SÃO PAULO | São Paulo | -23.626111 | -46.656389 | 163085 |
| 3 | SBKP | Viracopos | CAMPINAS | São Paulo | -23.006944 | -47.134444 | 105251 |
| 4 | SBRJ | Santos Dumont | RIO DE JANEIRO | Rio de Janeiro | -22.91 | -43.1625 | 99836 |
| 5 | SBBR | Presidente Juscelino Kubitschek | BRASÍLIA | Distrito Federal | -15.871111 | -47.918611 | 98352 |
| 6 | SBCF | Tancredo Neves | CONFINS | Minas Gerais | -19.624444 | -43.971944 | 86778 |
| 7 | SBRF | AEROPORTO INTERNACIONAL RECIFE/GUARARAPES - GILBERTO FREYRE | RECIFE | Pernambuco | -8.1263889 | -34.922778 | 69598 |
| 8 | SBPA | Salgado Filho | PORTO ALEGRE | Rio Grande do Sul | -29.994722 | -51.171111 | 52685 |
| 9 | SBSV | DEPUTADO LUÍS EDUARDO MAGALHÃES | SALVADOR | Bahia | -12.908611 | -38.3225 | 50168 |
| 10 | SBCT | Afonso Pena | CURITIBA | Paraná | -25.531667 | -49.176111 | 47257 |
| 11 | SBFZ | Pinto Martins | FORTALEZA | Ceará | -3.7758333 | -38.532222 | 36594 |
| 12 | SBBE | INTERNACIONAL DE BELÉM/VAL DE CANS/JÚLIO CEZAR RIBEIRO | BELÉM | Pará | -1.3847222 | -48.478889 | 26440 |
| 13 | SBGO | Santa Genoveva | GOIÂNIA | Goiás | -16.6325 | -49.221111 | 25301 |
| 14 | SBFL | Hercílio Luz | FLORIANÓPOLIS | Santa Catarina | -27.670278 | -48.5525 | 25039 |
| 15 | SBGL | RIO DE JANEIRO/GALEÃO - ANTÔNIO CARLOS JOBIM | RIO DE JANEIRO | Rio de Janeiro | -22.81 | -43.250556 | 25025 |

## Clima horário por origem

Cobertura **100.0000%** (2272069 de 2272069 voos pela hora prevista). As colunas null indicam contagens de medições ausentes.

| icao_code | expected_hours | hours | distinct_hours | invalid_hours | first_hour | last_hour | null_temperature_2m | null_relative_humidity_2m | null_precipitation | null_surface_pressure | null_cloud_cover | null_wind_speed_10m | null_wind_gusts_10m |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| SBBE | 35064 | 35064 | 35064 | 0 | 2022-01-01 00:00:00 | 2025-12-31 23:00:00 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| SBBR | 35064 | 35064 | 35064 | 0 | 2022-01-01 00:00:00 | 2025-12-31 23:00:00 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| SBCF | 35064 | 35064 | 35064 | 0 | 2022-01-01 00:00:00 | 2025-12-31 23:00:00 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| SBCT | 35064 | 35064 | 35064 | 0 | 2022-01-01 00:00:00 | 2025-12-31 23:00:00 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| SBFL | 35064 | 35064 | 35064 | 0 | 2022-01-01 00:00:00 | 2025-12-31 23:00:00 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| SBFZ | 35064 | 35064 | 35064 | 0 | 2022-01-01 00:00:00 | 2025-12-31 23:00:00 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| SBGL | 35064 | 35064 | 35064 | 0 | 2022-01-01 00:00:00 | 2025-12-31 23:00:00 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| SBGO | 35064 | 35064 | 35064 | 0 | 2022-01-01 00:00:00 | 2025-12-31 23:00:00 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| SBGR | 35064 | 35064 | 35064 | 0 | 2022-01-01 00:00:00 | 2025-12-31 23:00:00 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| SBKP | 35064 | 35064 | 35064 | 0 | 2022-01-01 00:00:00 | 2025-12-31 23:00:00 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| SBPA | 35064 | 35064 | 35064 | 0 | 2022-01-01 00:00:00 | 2025-12-31 23:00:00 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| SBRF | 35064 | 35064 | 35064 | 0 | 2022-01-01 00:00:00 | 2025-12-31 23:00:00 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| SBRJ | 35064 | 35064 | 35064 | 0 | 2022-01-01 00:00:00 | 2025-12-31 23:00:00 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| SBSP | 35064 | 35064 | 35064 | 0 | 2022-01-01 00:00:00 | 2025-12-31 23:00:00 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| SBSV | 35064 | 35064 | 35064 | 0 | 2022-01-01 00:00:00 | 2025-12-31 23:00:00 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
