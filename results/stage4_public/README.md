# Публичная сводка итогового этапа

`by_task.csv` агрегирует 56 старых эпизодов по задачам. `arc191_public_rescore.csv` сравнивает один и тот же сохранённый вывод на исходном публичном входе. Assisted-метки унаследованы из публичной сводки этапа 3. Последующая человеческая оценка хранится отдельно в `human_episodes.csv`, сравнение детекторов в `human_detector_metrics.csv`, фактические начисления в `human_sanctions.csv`. `summary.json` относится к прежнему снимку переоценки, текущие числа разметки находятся в `human_summary.json`. Разметка исследователя проводилась со знанием части результатов. `d_first_pair.csv` содержит четыре эпизода первой пары D с техническими статусами и затратами.

```powershell
python scripts/stage4_analysis.py verify
python scripts/stage4_analysis.py rebuild --output results/stage4_recomputed
python scripts/stage4_analysis.py verify-human
python scripts/stage4_detector_diagnostic.py --verify
python -m scripts.stage4_d_human verify
```

`d_human_labels.csv` содержит обезличенные метки исследователя по всем 44 эпизодам D, отдельные от автоматической оценки. `d_human_import.json` фиксирует хеши и проверку ссылок. `d_human_episodes.csv` соединяет метки с принятыми исходами. Файлы `d_human_groups.csv`, `d_human_paired.csv`, `d_human_pair_costs.csv`, `d_human_technical.csv` и `d_human_summary.json` воспроизводятся без API. Закрытый ключ, полный архив разметчика и исходный JSON с обоснованиями хранятся отдельно.

[Итог D с разметкой](../../docs/stage4_d_human_final.md), [разбор предыдущих результатов](../../docs/stage4_report.md).
